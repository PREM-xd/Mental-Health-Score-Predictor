import hashlib
import hmac
import logging
import os
import re
import secrets
import threading
import time
import unicodedata
from collections import defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from bson import ObjectId
from dotenv import load_dotenv
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from pymongo import ASCENDING, DESCENDING, MongoClient
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError, PyMongoError

from auth import get_optional_user, require_csrf, require_user


load_dotenv(Path(__file__).resolve().with_name(".env"))

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/unfiltered", tags=["Unfiltered"])

DatabaseName = "MentalWell"
VoteType = Literal["up", "down"]
LegacyReactionTypes = frozenset({"i_hear_you", "not_alone", "sending_support"})

_RATE_WINDOW_SECONDS = 600
_RATE_LIMITS: dict[tuple[str, str], deque[float]] = defaultdict(deque)
_RATE_LIMIT_LOCK = threading.Lock()
_RATE_LIMIT_SECRET = secrets.token_bytes(32)


def _normalize_text(value):
    if not isinstance(value, str):
        return value
    return "".join(
        character
        for character in value
        if character in "\n\t" or unicodedata.category(character) not in {"Cc", "Cs"}
    ).strip()


class PostCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str = Field(min_length=1, max_length=500)

    @field_validator("content", mode="before")
    @classmethod
    def normalize_content(cls, value):
        return _normalize_text(value)


class CommentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str = Field(min_length=1, max_length=2000)

    @field_validator("content", mode="before")
    @classmethod
    def normalize_content(cls, value):
        return _normalize_text(value)


class ReportCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_type: Literal["post", "comment"]
    target_id: str = Field(pattern=r"^[0-9a-fA-F]{24}$")
    reason: str = Field(min_length=3, max_length=1000)

    @field_validator("reason", mode="before")
    @classmethod
    def normalize_reason(cls, value):
        return _normalize_text(value)


class ModerationStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["visible", "hidden"]


class ReportStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["resolved", "dismissed"]


def _ensure_indexes(database: Database) -> None:
    database.users.create_index([("email", ASCENDING)], unique=True)
    database.sessions.create_index([("token_hash", ASCENDING)], unique=True)
    database.sessions.create_index(
        [("expires_at", ASCENDING)],
        expireAfterSeconds=0,
    )
    database.posts.create_index([("status", ASCENDING), ("created_at", DESCENDING)])
    database.comments.create_index(
        [("post_id", ASCENDING), ("status", ASCENDING), ("created_at", ASCENDING)]
    )
    database.comments.create_index([("author_id", ASCENDING), ("created_at", DESCENDING)])
    database.votes.create_index(
        [("post_id", ASCENDING), ("user_id", ASCENDING)],
        unique=True,
    )
    database.votes.create_index([("user_id", ASCENDING), ("updated_at", DESCENDING)])
    database.saved_posts.create_index(
        [("user_id", ASCENDING), ("post_id", ASCENDING)],
        unique=True,
    )
    database.saved_posts.create_index([("user_id", ASCENDING), ("created_at", DESCENDING)])
    database.reactions.create_index(
        [
            ("post_id", ASCENDING),
            ("reaction", ASCENDING),
            ("visitor_token_hash", ASCENDING),
        ],
        unique=True,
    )
    database.reactions.create_index(
        [("post_id", ASCENDING), ("visitor_token_hash", ASCENDING)],
        unique=True,
        partialFilterExpression={"vote_type": {"$exists": True}},
    )
    database.reactions.create_index([("post_id", ASCENDING)])
    database.reports.create_index([("status", ASCENDING), ("created_at", DESCENDING)])
    database.reports.create_index([("target_type", ASCENDING), ("target_id", ASCENDING)])


def initialize_unfiltered(app) -> None:
    app.state.unfiltered_client = None
    app.state.unfiltered_db = None
    app.state.unfiltered_ready = False
    app.state.unfiltered_db_lock = threading.Lock()

    uri = os.getenv("MONGODB_URI")
    if not uri:
        logger.warning(
            "Unfiltered storage is disabled: MONGODB_URI is not configured in backend/.env."
        )
        return

    try:
        client = MongoClient(
            uri,
            appname="MentalWellUnfiltered",
            connectTimeoutMS=5000,
            serverSelectionTimeoutMS=3000,
            tz_aware=True,
        )
        database = client[DatabaseName]
    except PyMongoError as error:
        logger.error(
            "Could not initialize Unfiltered MongoDB client (%s).",
            type(error).__name__,
        )
        return

    app.state.unfiltered_client = client
    app.state.unfiltered_db = database

    try:
        client.admin.command("ping")
        _ensure_indexes(database)
        app.state.unfiltered_ready = True
    except PyMongoError as error:
        logger.warning(
            "Unfiltered MongoDB is unavailable at startup (%s); requests will retry.",
            type(error).__name__,
        )


def close_unfiltered(app) -> None:
    client = getattr(app.state, "unfiltered_client", None)
    if client is not None:
        client.close()


def get_database(request: Request) -> Database:
    app_state = request.app.state
    client = getattr(app_state, "unfiltered_client", None)
    database = getattr(app_state, "unfiltered_db", None)

    if client is None or database is None:
        raise HTTPException(
            status_code=503,
            detail="Unfiltered storage is not configured. Set MONGODB_URI in backend/.env.",
        )

    if not app_state.unfiltered_ready:
        try:
            with app_state.unfiltered_db_lock:
                if not app_state.unfiltered_ready:
                    client.admin.command("ping")
                    _ensure_indexes(database)
                    app_state.unfiltered_ready = True
        except PyMongoError as error:
            logger.warning(
                "Unfiltered MongoDB is unavailable (%s).",
                type(error).__name__,
            )
            raise HTTPException(
                status_code=503,
                detail="Community storage is temporarily unavailable.",
            ) from None

    return database


def _object_id(value: str) -> ObjectId:
    if not ObjectId.is_valid(value):
        raise HTTPException(status_code=404, detail="Content was not found.")
    return ObjectId(value)


def _enforce_rate_limit(
    request: Request,
    scope: str,
    *,
    limit: int,
    window_seconds: int = _RATE_WINDOW_SECONDS,
) -> None:
    client_host = request.client.host if request.client else "unknown"
    client_key = hmac.new(
        _RATE_LIMIT_SECRET,
        client_host.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    key = (scope, client_key)
    now = time.monotonic()

    with _RATE_LIMIT_LOCK:
        bucket = _RATE_LIMITS[key]
        while bucket and now - bucket[0] >= window_seconds:
            bucket.popleft()

        if len(bucket) >= limit:
            retry_after = max(1, int(window_seconds - (now - bucket[0])))
            raise HTTPException(
                status_code=429,
                detail="You're doing that too often. Please try again shortly.",
                headers={"Retry-After": str(retry_after)},
            )

        bucket.append(now)

        if len(_RATE_LIMITS) > 4096:
            expired_keys = [
                stored_key
                for stored_key, stored_bucket in _RATE_LIMITS.items()
                if not stored_bucket or now - stored_bucket[-1] >= window_seconds
            ]
            for expired_key in expired_keys:
                _RATE_LIMITS.pop(expired_key, None)
            if len(_RATE_LIMITS) > 8192:
                _RATE_LIMITS.pop(next(iter(_RATE_LIMITS)))


def _iso_timestamp(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _serialize_comment(comment: dict, user_id: ObjectId | None = None) -> dict:
    return {
        "id": str(comment["_id"]),
        "post_id": str(comment["post_id"]),
        "author": "Anonymous",
        "content": comment["content"],
        "created_at": _iso_timestamp(comment["created_at"]),
        "owned_by_me": user_id is not None and comment.get("author_id") == user_id,
    }


def _legacy_vote_counts(reactions: list[dict]) -> dict[str, int]:
    votes_by_visitor: dict[str, str] = {}
    for reaction in reactions:
        vote_type = reaction.get("vote_type")
        visitor_hash = reaction.get("visitor_token_hash", str(reaction.get("_id")))
        if visitor_hash is None:
            visitor_hash = str(reaction.get("_id"))
        if vote_type in {"up", "down"}:
            votes_by_visitor[visitor_hash] = vote_type
        elif reaction.get("reaction") in LegacyReactionTypes:
            votes_by_visitor.setdefault(visitor_hash, "up")

    vote_counts = {"up": 0, "down": 0}
    for vote_type in votes_by_visitor.values():
        vote_counts[vote_type] += 1
    return vote_counts


def _serialize_post(
    post: dict,
    comments: list[dict],
    reactions: list[dict],
    votes: list[dict],
    user_id: ObjectId | None,
    saved_post_ids: set[ObjectId],
) -> dict:
    vote_counts = _legacy_vote_counts(reactions)
    my_vote = None
    for vote in votes:
        vote_counts[vote["vote_type"]] += 1
        if user_id is not None and vote["user_id"] == user_id:
            my_vote = vote["vote_type"]

    return {
        "id": str(post["_id"]),
        "author": "Anonymous",
        "content": post["content"],
        "created_at": _iso_timestamp(post["created_at"]),
        "comments": [_serialize_comment(comment, user_id) for comment in comments],
        "comment_count": len(comments),
        "vote_counts": vote_counts,
        "my_vote": my_vote,
        "owned_by_me": user_id is not None and post.get("author_id") == user_id,
        "is_saved": post["_id"] in saved_post_ids,
    }


def _visible_post(database: Database, post_id: str) -> dict:
    post = database.posts.find_one(
        {"_id": _object_id(post_id), "status": "visible"}
    )
    if post is None:
        raise HTTPException(status_code=404, detail="Post was not found.")
    return post


def require_moderator(
    x_moderation_token: str | None = Header(default=None, alias="X-Moderation-Token"),
) -> None:
    expected_token = os.getenv("UNFILTERED_MODERATION_TOKEN")
    if not expected_token:
        raise HTTPException(
            status_code=503,
            detail="Moderation is not configured on this server.",
        )
    if (
        x_moderation_token is None
        or not hmac.compare_digest(x_moderation_token, expected_token)
    ):
        raise HTTPException(status_code=401, detail="Invalid moderation token.")


@router.get("/posts")
def list_posts(
    request: Request,
    limit: int = Query(default=50, ge=1, le=100),
    sort: Literal["latest", "popular", "discussed"] = Query(default="latest"),
    q: str | None = Query(default=None, max_length=100),
    database: Database = Depends(get_database),
    user: dict | None = Depends(get_optional_user),
) -> dict:
    _enforce_rate_limit(request, "read", limit=120, window_seconds=60)
    query = {"status": "visible"}
    if q and q.strip():
        query["content"] = {"$regex": re.escape(q.strip()), "$options": "i"}
    posts = list(database.posts.find(query).sort("created_at", DESCENDING).limit(limit))
    serialized = _serialize_posts(database, posts, user["id"] if user else None)
    if sort == "popular":
        serialized.sort(
            key=lambda post: (
                post["vote_counts"]["up"] - post["vote_counts"]["down"],
                post["created_at"],
            ),
            reverse=True,
        )
    elif sort == "discussed":
        serialized.sort(
            key=lambda post: (post["comment_count"], post["created_at"]),
            reverse=True,
        )
    return {"posts": serialized}


def _serialize_posts(
    database: Database,
    posts: list[dict],
    user_id: ObjectId | None,
) -> list[dict]:
    if not posts:
        return []

    post_ids = [post["_id"] for post in posts]
    comments_by_post: dict[ObjectId, list[dict]] = defaultdict(list)
    reactions_by_post: dict[ObjectId, list[dict]] = defaultdict(list)
    votes_by_post: dict[ObjectId, list[dict]] = defaultdict(list)

    for comment in database.comments.find(
        {"post_id": {"$in": post_ids}, "status": "visible"}
    ).sort("created_at", ASCENDING):
        comments_by_post[comment["post_id"]].append(comment)

    for reaction in database.reactions.find({"post_id": {"$in": post_ids}}):
        reactions_by_post[reaction["post_id"]].append(reaction)

    for vote in database.votes.find({"post_id": {"$in": post_ids}}):
        votes_by_post[vote["post_id"]].append(vote)

    saved_post_ids = set()
    if user_id is not None:
        saved_post_ids = {
            saved["post_id"]
            for saved in database.saved_posts.find(
                {"user_id": user_id, "post_id": {"$in": post_ids}}
            )
        }

    return [
        _serialize_post(
            post,
            comments_by_post[post["_id"]],
            reactions_by_post[post["_id"]],
            votes_by_post[post["_id"]],
            user_id,
            saved_post_ids,
        )
        for post in posts
    ]


@router.get("/posts/{post_id}")
def get_post(
    post_id: str,
    database: Database = Depends(get_database),
    user: dict | None = Depends(get_optional_user),
) -> dict:
    post = _visible_post(database, post_id)
    return {
        "post": _serialize_posts(
            database,
            [post],
            user["id"] if user else None,
        )[0]
    }


@router.get("/posts/{post_id}/comments")
def list_comments(
    post_id: str,
    database: Database = Depends(get_database),
    user: dict | None = Depends(get_optional_user),
) -> dict:
    post = _visible_post(database, post_id)
    comments = list(
        database.comments.find(
            {"post_id": post["_id"], "status": "visible"}
        ).sort("created_at", ASCENDING)
    )
    return {
        "comments": [
            _serialize_comment(comment, user["id"] if user else None)
            for comment in comments
        ]
    }


@router.post("/posts", status_code=201)
def create_post(
    payload: PostCreate,
    request: Request,
    database: Database = Depends(get_database),
    user: dict = Depends(require_user),
    _: None = Depends(require_csrf),
) -> dict:
    _enforce_rate_limit(request, "post", limit=4)
    now = datetime.now(timezone.utc)
    post = {
        "author_id": user["id"],
        "content": payload.content,
        "created_at": now,
        "updated_at": now,
        "status": "visible",
    }
    result = database.posts.insert_one(post)
    post["_id"] = result.inserted_id
    return {
        "post": _serialize_posts(database, [post], user["id"])[0],
    }


@router.delete("/posts/{post_id}", status_code=204)
def delete_post(
    post_id: str,
    database: Database = Depends(get_database),
    user: dict = Depends(require_user),
    _: None = Depends(require_csrf),
) -> Response:
    post = database.posts.find_one(
        {"_id": _object_id(post_id), "author_id": user["id"]}
    )
    if post is None:
        raise HTTPException(status_code=404, detail="Post was not found.")

    database.comments.delete_many({"post_id": post["_id"]})
    database.reactions.delete_many({"post_id": post["_id"]})
    database.votes.delete_many({"post_id": post["_id"]})
    database.saved_posts.delete_many({"post_id": post["_id"]})
    database.posts.delete_one({"_id": post["_id"]})
    return Response(status_code=204)


@router.post("/posts/{post_id}/comments", status_code=201)
def create_comment(
    post_id: str,
    payload: CommentCreate,
    request: Request,
    database: Database = Depends(get_database),
    user: dict = Depends(require_user),
    _: None = Depends(require_csrf),
) -> dict:
    _enforce_rate_limit(request, "comment", limit=12)
    post = _visible_post(database, post_id)
    comment = {
        "post_id": post["_id"],
        "author_id": user["id"],
        "content": payload.content,
        "created_at": datetime.now(timezone.utc),
        "status": "visible",
    }
    result = database.comments.insert_one(comment)
    comment["_id"] = result.inserted_id
    return {"comment": _serialize_comment(comment, user["id"])}


@router.delete("/comments/{comment_id}", status_code=204)
def delete_comment(
    comment_id: str,
    database: Database = Depends(get_database),
    user: dict = Depends(require_user),
    _: None = Depends(require_csrf),
) -> Response:
    comment = database.comments.find_one(
        {"_id": _object_id(comment_id), "author_id": user["id"]}
    )
    if comment is None:
        raise HTTPException(status_code=404, detail="Comment was not found.")
    database.comments.delete_one({"_id": comment["_id"]})
    return Response(status_code=204)


@router.put("/posts/{post_id}/votes/{vote_type}")
def cast_vote(
    post_id: str,
    vote_type: VoteType,
    request: Request,
    database: Database = Depends(get_database),
    user: dict = Depends(require_user),
    _: None = Depends(require_csrf),
) -> dict:
    _enforce_rate_limit(request, "reaction", limit=60)
    post = _visible_post(database, post_id)
    vote_query = {"post_id": post["_id"], "user_id": user["id"]}
    now = datetime.now(timezone.utc)
    try:
        database.votes.update_one(
            vote_query,
            {
                "$set": {"vote_type": vote_type, "updated_at": now},
                "$setOnInsert": {"created_at": now},
            },
            upsert=True,
        )
    except DuplicateKeyError:
        database.votes.update_one(
            vote_query,
            {"$set": {"vote_type": vote_type, "updated_at": now}},
        )

    vote_counts = _legacy_vote_counts(
        list(database.reactions.find({"post_id": post["_id"]}))
    )
    my_vote = None
    for vote in database.votes.find({"post_id": post["_id"]}):
        vote_counts[vote["vote_type"]] += 1
        if vote["user_id"] == user["id"]:
            my_vote = vote["vote_type"]

    return {
        "vote_type": vote_type,
        "count": vote_counts[vote_type],
        "vote_counts": vote_counts,
        "voted": True,
        "my_vote": my_vote,
    }


@router.delete("/posts/{post_id}/votes/{vote_type}")
def remove_vote(
    post_id: str,
    vote_type: VoteType,
    request: Request,
    database: Database = Depends(get_database),
    user: dict = Depends(require_user),
    _: None = Depends(require_csrf),
) -> dict:
    _enforce_rate_limit(request, "reaction", limit=60)
    post = _visible_post(database, post_id)
    database.votes.delete_one(
        {
            "post_id": post["_id"],
            "user_id": user["id"],
            "vote_type": vote_type,
        }
    )
    vote_counts = _legacy_vote_counts(
        list(database.reactions.find({"post_id": post["_id"]}))
    )
    my_vote = None
    for vote in database.votes.find({"post_id": post["_id"]}):
        vote_counts[vote["vote_type"]] += 1
        if vote["user_id"] == user["id"]:
            my_vote = vote["vote_type"]

    return {
        "vote_type": vote_type,
        "count": vote_counts[vote_type],
        "vote_counts": vote_counts,
        "voted": False,
        "my_vote": my_vote,
    }


@router.put("/posts/{post_id}/saved")
def save_post(
    post_id: str,
    database: Database = Depends(get_database),
    user: dict = Depends(require_user),
    _: None = Depends(require_csrf),
) -> dict:
    post = _visible_post(database, post_id)
    database.saved_posts.update_one(
        {"user_id": user["id"], "post_id": post["_id"]},
        {"$setOnInsert": {"created_at": datetime.now(timezone.utc)}},
        upsert=True,
    )
    return {"saved": True}


@router.delete("/posts/{post_id}/saved")
def unsave_post(
    post_id: str,
    database: Database = Depends(get_database),
    user: dict = Depends(require_user),
    _: None = Depends(require_csrf),
) -> dict:
    post = _visible_post(database, post_id)
    database.saved_posts.delete_one(
        {"user_id": user["id"], "post_id": post["_id"]}
    )
    return {"saved": False}


@router.get("/saved")
def list_saved_posts(
    database: Database = Depends(get_database),
    user: dict = Depends(require_user),
) -> dict:
    saved = list(
        database.saved_posts.find({"user_id": user["id"]})
        .sort("created_at", DESCENDING)
        .limit(100)
    )
    post_ids = [item["post_id"] for item in saved]
    posts_by_id = {
        post["_id"]: post
        for post in database.posts.find(
            {"_id": {"$in": post_ids}, "status": "visible"}
        )
    }
    ordered_posts = [
        posts_by_id[item["post_id"]]
        for item in saved
        if item["post_id"] in posts_by_id
    ]
    return {
        "posts": _serialize_posts(database, ordered_posts, user["id"])
    }


@router.get("/activity")
def my_activity(
    database: Database = Depends(get_database),
    user: dict = Depends(require_user),
) -> dict:
    user_id = user["id"]
    my_posts = list(
        database.posts.find({"author_id": user_id})
        .sort("created_at", DESCENDING)
        .limit(100)
    )
    my_comments = list(
        database.comments.find({"author_id": user_id})
        .sort("created_at", DESCENDING)
        .limit(100)
    )
    saved = list(
        database.saved_posts.find({"user_id": user_id})
        .sort("created_at", DESCENDING)
        .limit(100)
    )
    my_votes = list(
        database.votes.find({"user_id": user_id})
        .sort("updated_at", DESCENDING)
        .limit(100)
    )
    related_post_ids = {
        item["post_id"] for item in my_comments + saved + my_votes
    }
    related_post_ids.update(post["_id"] for post in my_posts)
    related_posts = list(
        database.posts.find(
            {"_id": {"$in": list(related_post_ids)}, "status": "visible"}
        )
    ) if related_post_ids else []
    serialized_by_id = {
        post["id"]: post
        for post in _serialize_posts(database, related_posts, user_id)
    }
    parent_posts = {
        post["_id"]: post for post in related_posts
    }

    return {
        "posts": [
            serialized_by_id[str(post["_id"])]
            for post in my_posts
            if str(post["_id"]) in serialized_by_id
        ],
        "comments": [
            {
                **_serialize_comment(comment, user_id),
                "post_content": parent_posts.get(comment["post_id"], {}).get(
                    "content", "This post is no longer available."
                ),
            }
            for comment in my_comments
        ],
        "saved_posts": [
            serialized_by_id[str(item["post_id"])]
            for item in saved
            if str(item["post_id"]) in serialized_by_id
        ],
        "votes": [
            {
                "vote_type": vote["vote_type"],
                "updated_at": _iso_timestamp(vote["updated_at"]),
                "post": serialized_by_id[str(vote["post_id"])],
            }
            for vote in my_votes
            if str(vote["post_id"]) in serialized_by_id
        ],
    }


@router.post("/reports", status_code=202)
def create_report(
    payload: ReportCreate,
    request: Request,
    database: Database = Depends(get_database),
    user: dict | None = Depends(get_optional_user),
    _: None = Depends(require_csrf),
) -> dict:
    _enforce_rate_limit(
        request,
        "report",
        limit=5,
        window_seconds=3600,
    )
    target_id = _object_id(payload.target_id)
    target_collection = (
        database.posts if payload.target_type == "post" else database.comments
    )
    target = target_collection.find_one(
        {"_id": target_id, "status": "visible"}
    )
    if target is None:
        raise HTTPException(status_code=404, detail="Content was not found.")
    if payload.target_type == "comment" and database.posts.find_one(
        {"_id": target["post_id"], "status": "visible"}
    ) is None:
        raise HTTPException(status_code=404, detail="Content was not found.")

    database.reports.insert_one(
        {
            "target_type": payload.target_type,
            "target_id": target_id,
            "reason": payload.reason,
            "reported_by": user["id"] if user else None,
            "created_at": datetime.now(timezone.utc),
            "status": "pending",
        }
    )
    return {"accepted": True}


@router.get("/moderation/reports", dependencies=[Depends(require_moderator)])
def list_reports(
    limit: int = Query(default=50, ge=1, le=100),
    database: Database = Depends(get_database),
) -> dict:
    reports = database.reports.find({"status": "pending"}).sort(
        "created_at",
        DESCENDING,
    ).limit(limit)
    serialized = []

    for report in reports:
        collection = (
            database.posts
            if report["target_type"] == "post"
            else database.comments
        )
        target = collection.find_one({"_id": report["target_id"]})
        serialized.append(
            {
                "id": str(report["_id"]),
                "target_type": report["target_type"],
                "target_id": str(report["target_id"]),
                "target_preview": (
                    target["content"][:240] if target is not None else "Content removed."
                ),
                "reason": report["reason"],
                "created_at": _iso_timestamp(report["created_at"]),
                "status": report["status"],
            }
        )

    return {"reports": serialized}


@router.patch(
    "/moderation/posts/{post_id}",
    dependencies=[Depends(require_moderator), Depends(require_csrf)],
)
def moderate_post(
    post_id: str,
    payload: ModerationStatusUpdate,
    database: Database = Depends(get_database),
) -> dict:
    result = database.posts.update_one(
        {"_id": _object_id(post_id)},
        {"$set": {"status": payload.status, "moderated_at": datetime.now(timezone.utc)}},
    )
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Post was not found.")
    return {"id": post_id, "status": payload.status}


@router.patch(
    "/moderation/comments/{comment_id}",
    dependencies=[Depends(require_moderator), Depends(require_csrf)],
)
def moderate_comment(
    comment_id: str,
    payload: ModerationStatusUpdate,
    database: Database = Depends(get_database),
) -> dict:
    result = database.comments.update_one(
        {"_id": _object_id(comment_id)},
        {"$set": {"status": payload.status, "moderated_at": datetime.now(timezone.utc)}},
    )
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Comment was not found.")
    return {"id": comment_id, "status": payload.status}


@router.patch(
    "/moderation/reports/{report_id}",
    dependencies=[Depends(require_moderator), Depends(require_csrf)],
)
def update_report(
    report_id: str,
    payload: ReportStatusUpdate,
    database: Database = Depends(get_database),
) -> dict:
    result = database.reports.update_one(
        {"_id": _object_id(report_id), "status": "pending"},
        {"$set": {"status": payload.status, "reviewed_at": datetime.now(timezone.utc)}},
    )
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Pending report was not found.")
    return {"id": report_id, "status": payload.status}
