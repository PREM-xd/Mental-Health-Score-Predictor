from copy import deepcopy
from datetime import datetime, timedelta, timezone
import re
from types import SimpleNamespace

import pytest
from bson import ObjectId
from fastapi.testclient import TestClient
from pymongo.errors import DuplicateKeyError, OperationFailure

import auth
import main
import unfiltered
from unfiltered import get_database


class FakeCursor:
    def __init__(self, documents):
        self.documents = documents

    def sort(self, field, direction):
        self.documents.sort(
            key=lambda document: document.get(field),
            reverse=direction < 0,
        )
        return self

    def limit(self, count):
        self.documents = self.documents[:count]
        return self

    def __iter__(self):
        return iter(deepcopy(self.documents))


class FakeCollection:
    def __init__(self, name):
        self.name = name
        self.documents = []

    def create_index(self, *args, **kwargs):
        return None

    @staticmethod
    def matches(document, query):
        for key, expected in query.items():
            actual = document.get(key)
            if isinstance(expected, dict) and "$in" in expected:
                if actual not in expected["$in"]:
                    return False
            elif isinstance(expected, dict) and "$exists" in expected:
                if (key in document) is not expected["$exists"]:
                    return False
            elif isinstance(expected, dict) and "$gt" in expected:
                if actual is None or actual <= expected["$gt"]:
                    return False
            elif isinstance(expected, dict) and "$regex" in expected:
                flags = re.IGNORECASE if "i" in expected.get("$options", "") else 0
                if actual is None or re.search(expected["$regex"], actual, flags) is None:
                    return False
            elif actual != expected:
                return False
        return True

    def find(self, query=None):
        query = query or {}
        return FakeCursor(
            [
                document
                for document in self.documents
                if self.matches(document, query)
            ]
        )

    def find_one(self, query):
        for document in self.documents:
            if self.matches(document, query):
                return deepcopy(document)
        return None

    def insert_one(self, document):
        stored = deepcopy(document)
        stored.setdefault("_id", ObjectId())
        if self.name == "users" and any(
            existing["email"] == stored["email"] for existing in self.documents
        ):
            raise DuplicateKeyError("duplicate email")
        if self.name == "sessions" and any(
            existing["token_hash"] == stored["token_hash"]
            for existing in self.documents
        ):
            raise DuplicateKeyError("duplicate session")
        if self.name == "reactions":
            if "vote_type" in stored and any(
                existing.get("vote_type") is not None
                and existing["post_id"] == stored["post_id"]
                and existing["visitor_token_hash"] == stored["visitor_token_hash"]
                for existing in self.documents
            ):
                raise DuplicateKeyError("duplicate anonymous vote")
            unique_key = (
                stored["post_id"],
                stored["reaction"],
                stored["visitor_token_hash"],
            )
            if any(
                (
                    existing["post_id"],
                    existing["reaction"],
                    existing["visitor_token_hash"],
                ) == unique_key
                for existing in self.documents
            ):
                raise DuplicateKeyError("duplicate reaction")
        if self.name == "votes" and any(
            existing["post_id"] == stored["post_id"]
            and existing["user_id"] == stored["user_id"]
            for existing in self.documents
        ):
            raise DuplicateKeyError("duplicate user vote")
        if self.name == "saved_posts" and any(
            existing["user_id"] == stored["user_id"]
            and existing["post_id"] == stored["post_id"]
            for existing in self.documents
        ):
            raise DuplicateKeyError("duplicate saved post")
        self.documents.append(stored)
        return SimpleNamespace(inserted_id=stored["_id"])

    def update_one(self, query, update, upsert=False):
        overlapping_fields = (
            set(update.get("$set", {})) & set(update.get("$setOnInsert", {}))
        )
        if overlapping_fields:
            field = sorted(overlapping_fields)[0]
            raise OperationFailure(
                f"Updating the path '{field}' would create a conflict"
            )

        for document in self.documents:
            if self.matches(document, query):
                document.update(update.get("$set", {}))
                return SimpleNamespace(matched_count=1, modified_count=1)
        if not upsert:
            return SimpleNamespace(matched_count=0, modified_count=0)

        inserted = {
            key: value
            for key, value in query.items()
            if not isinstance(value, dict)
        }
        inserted.update(update.get("$setOnInsert", {}))
        inserted.update(update.get("$set", {}))
        self.insert_one(inserted)
        return SimpleNamespace(matched_count=0, modified_count=0)

    def delete_one(self, query):
        for index, document in enumerate(self.documents):
            if self.matches(document, query):
                del self.documents[index]
                return SimpleNamespace(deleted_count=1)
        return SimpleNamespace(deleted_count=0)

    def delete_many(self, query):
        before = len(self.documents)
        self.documents = [
            document
            for document in self.documents
            if not self.matches(document, query)
        ]
        return SimpleNamespace(deleted_count=before - len(self.documents))

    def count_documents(self, query):
        return sum(self.matches(document, query) for document in self.documents)


class FakeDatabase:
    def __init__(self):
        self.users = FakeCollection("users")
        self.sessions = FakeCollection("sessions")
        self.posts = FakeCollection("posts")
        self.comments = FakeCollection("comments")
        self.votes = FakeCollection("votes")
        self.saved_posts = FakeCollection("saved_posts")
        self.reactions = FakeCollection("reactions")
        self.reports = FakeCollection("reports")


@pytest.fixture
def api(monkeypatch):
    database = FakeDatabase()
    unfiltered._RATE_LIMITS.clear()
    monkeypatch.setattr(main, "initialize_unfiltered", lambda app: None)
    monkeypatch.setattr(main, "close_unfiltered", lambda app: None)
    main.app.dependency_overrides[get_database] = lambda: database
    main.app.dependency_overrides[auth.get_auth_database] = lambda: database
    with TestClient(main.app) as client:
        yield client, database
    main.app.dependency_overrides.clear()


def csrf_headers(client):
    response = client.get("/api/auth/csrf")
    assert response.status_code == 200
    return {"X-CSRF-Token": response.json()["csrf_token"]}


def register_user(client, email="student@example.com", password="MentalWell2026!"):
    headers = csrf_headers(client)
    response = client.post(
        "/api/auth/register",
        headers=headers,
        json={
            "email": email,
            "password": password,
            "confirm_password": password,
        },
    )
    return response, headers


def create_post(client, content="A thought worth sharing."):
    response = client.post(
        "/api/unfiltered/posts",
        headers=csrf_headers(client),
        json={"content": content},
    )
    return response


def test_registration_hashes_password_and_sets_private_session(api):
    client, database = api
    response, _ = register_user(client)

    assert response.status_code == 201
    assert response.json() == {"authenticated": True, "identity": "Anonymous"}
    user = database.users.documents[0]
    assert user["email"] == "student@example.com"
    assert user["password_hash"].startswith("$argon2id$")
    assert user["password_hash"] != "MentalWell2026!"
    assert "email" not in response.json()
    assert "password_hash" not in response.json()

    session_cookie = client.cookies.get(auth.SESSION_COOKIE)
    assert session_cookie
    assert database.sessions.documents[0]["token_hash"] != session_cookie
    cookie_header = response.headers["set-cookie"]
    assert "HttpOnly" in cookie_header
    assert "SameSite=lax" in cookie_header
    assert "Path=/api" in cookie_header
    assert client.get("/api/auth/me").json() == {
        "authenticated": True,
        "identity": "Anonymous",
    }


def test_registration_validation_duplicate_and_csrf(api):
    client, database = api
    assert client.post(
        "/api/auth/register",
        json={
            "email": "new@example.com",
            "password": "MentalWell2026!",
            "confirm_password": "different12345",
        },
    ).status_code == 403

    headers = csrf_headers(client)
    invalid = client.post(
        "/api/auth/register",
        headers=headers,
        json={
            "email": "new@example.com",
            "password": "short",
            "confirm_password": "short",
        },
    )
    assert invalid.status_code == 422
    assert database.users.documents == []

    mismatch = client.post(
        "/api/auth/register",
        headers=csrf_headers(client),
        json={
            "email": "new@example.com",
            "password": "PrivatePassphrase2026!",
            "confirm_password": "OtherPrivatePhrase2026!",
        },
    )
    assert mismatch.status_code == 422
    assert "PrivatePassphrase2026!" not in mismatch.text
    assert "OtherPrivatePhrase2026!" not in mismatch.text

    first, _ = register_user(client)
    duplicate = client.post(
        "/api/auth/register",
        headers=csrf_headers(client),
        json={
            "email": "STUDENT@example.com",
            "password": "AnotherPass2026!",
            "confirm_password": "AnotherPass2026!",
        },
    )
    assert first.status_code == 201
    assert duplicate.status_code == 409
    assert len(database.users.documents) == 1


def test_expired_session_is_rejected(api):
    client, database = api
    register_user(client)
    database.sessions.documents[0]["expires_at"] = (
        datetime.now(timezone.utc) - timedelta(seconds=1)
    )
    assert client.get("/api/auth/me").json()["authenticated"] is False
    denied = client.post(
        "/api/unfiltered/posts",
        headers=csrf_headers(client),
        json={"content": "Expired sessions cannot post."},
    )
    assert denied.status_code == 401


def test_login_is_generic_logout_expires_session_and_session_survives_refresh(api):
    client, database = api
    register_user(client)
    csrf = csrf_headers(client)
    client.post("/api/auth/logout", headers=csrf)
    assert client.get("/api/auth/me").json()["authenticated"] is False

    wrong = client.post(
        "/api/auth/login",
        headers=csrf_headers(client),
        json={"email": "student@example.com", "password": "incorrect-password"},
    )
    missing = client.post(
        "/api/auth/login",
        headers=csrf_headers(client),
        json={"email": "unknown@example.com", "password": "incorrect-password"},
    )
    assert wrong.status_code == missing.status_code == 401
    assert wrong.json() == missing.json()

    logged_in = client.post(
        "/api/auth/login",
        headers=csrf_headers(client),
        json={"email": "STUDENT@example.com", "password": "MentalWell2026!"},
    )
    assert logged_in.status_code == 200
    assert client.get("/api/auth/me").json()["authenticated"] is True
    assert len(database.sessions.documents) == 1

    logout = client.post("/api/auth/logout", headers=csrf_headers(client))
    assert logout.status_code == 204
    assert client.get("/api/auth/me").json()["authenticated"] is False
    assert database.sessions.documents == []


def test_public_feed_is_anonymous_but_writes_require_login(api):
    client, database = api
    assert client.get("/api/unfiltered/posts").status_code == 200
    unauthenticated = client.post(
        "/api/unfiltered/posts",
        headers=csrf_headers(client),
        json={"content": "A guest cannot publish."},
    )
    assert unauthenticated.status_code == 401

    register_user(client)
    created = create_post(client, "  A thought worth sharing.  ")
    assert created.status_code == 201
    post = created.json()["post"]
    stored = database.posts.documents[0]
    assert post["author"] == "Anonymous"
    assert post["content"] == "A thought worth sharing."
    assert stored["author_id"] == database.users.documents[0]["_id"]
    assert "author_id" not in post
    assert "email" not in post
    assert "password_hash" not in post
    assert "deletion_token" not in created.json()

    public_feed = client.get("/api/unfiltered/posts").json()["posts"]
    assert public_feed[0]["author"] == "Anonymous"
    assert public_feed[0]["owned_by_me"] is True


def test_post_deletion_is_account_owner_only_and_cleans_related_records(api):
    client, database = api
    register_user(client)
    post = create_post(client).json()["post"]
    post_id = ObjectId(post["id"])
    client.post(
        f"/api/unfiltered/posts/{post['id']}/comments",
        headers=csrf_headers(client),
        json={"content": "A reply."},
    )
    client.put(
        f"/api/unfiltered/posts/{post['id']}/votes/up",
        headers=csrf_headers(client),
    )
    client.put(
        f"/api/unfiltered/posts/{post['id']}/saved",
        headers=csrf_headers(client),
    )

    with TestClient(main.app) as other:
        register_user(other, "other@example.com")
        denied = other.delete(
            f"/api/unfiltered/posts/{post['id']}",
            headers=csrf_headers(other),
        )
        assert denied.status_code == 404

    deleted = client.delete(
        f"/api/unfiltered/posts/{post['id']}",
        headers=csrf_headers(client),
    )
    assert deleted.status_code == 204
    assert not any(item["post_id"] == post_id for item in database.comments.documents)
    assert not any(item["post_id"] == post_id for item in database.votes.documents)
    assert not any(item["post_id"] == post_id for item in database.saved_posts.documents)


def test_comments_are_persistent_anonymous_and_owner_only(api):
    client, database = api
    register_user(client)
    post = create_post(client).json()["post"]
    created = client.post(
        f"/api/unfiltered/posts/{post['id']}/comments",
        headers=csrf_headers(client),
        json={"content": "I'm glad you shared this."},
    )
    comment = created.json()["comment"]
    assert created.status_code == 201
    assert comment["author"] == "Anonymous"
    assert comment["post_id"] == post["id"]
    assert database.comments.documents[0]["author_id"] == database.users.documents[0]["_id"]
    assert "author_id" not in comment

    with TestClient(main.app) as other:
        register_user(other, "other@example.com")
        denied = other.delete(
            f"/api/unfiltered/comments/{comment['id']}",
            headers=csrf_headers(other),
        )
        assert denied.status_code == 404

    deleted = client.delete(
        f"/api/unfiltered/comments/{comment['id']}",
        headers=csrf_headers(client),
    )
    assert deleted.status_code == 204
    assert client.get(f"/api/unfiltered/posts/{post['id']}/comments").json()["comments"] == []


def test_votes_are_unique_per_user_switchable_and_removable(api):
    client, database = api
    register_user(client)
    post = create_post(client).json()["post"]
    upvote_endpoint = f"/api/unfiltered/posts/{post['id']}/votes/up"
    downvote_endpoint = f"/api/unfiltered/posts/{post['id']}/votes/down"

    first = client.put(upvote_endpoint, headers=csrf_headers(client))
    duplicate = client.put(upvote_endpoint, headers=csrf_headers(client))
    assert first.json()["count"] == duplicate.json()["count"] == 1
    assert len(database.votes.documents) == 1

    feed_post = client.get("/api/unfiltered/posts").json()["posts"][0]
    assert feed_post["vote_counts"] == {"up": 1, "down": 0}
    assert feed_post["my_vote"] == "up"

    switched = client.put(downvote_endpoint, headers=csrf_headers(client))
    assert switched.json()["count"] == 1
    assert switched.json()["my_vote"] == "down"
    assert len(database.votes.documents) == 1

    removed = client.delete(downvote_endpoint, headers=csrf_headers(client))
    assert removed.json()["vote_counts"] == {"up": 0, "down": 0}
    assert removed.json()["my_vote"] is None
    assert database.votes.documents == []


def test_save_activity_and_login_from_another_client(api):
    client, database = api
    register_user(client)
    post = create_post(client, "A saved thought.").json()["post"]
    saved_url = f"/api/unfiltered/posts/{post['id']}/saved"
    assert client.put(saved_url, headers=csrf_headers(client)).json()["saved"] is True
    assert client.put(saved_url, headers=csrf_headers(client)).json()["saved"] is True
    assert len(database.saved_posts.documents) == 1

    comment = client.post(
        f"/api/unfiltered/posts/{post['id']}/comments",
        headers=csrf_headers(client),
        json={"content": "A reply."},
    ).json()["comment"]
    client.put(
        f"/api/unfiltered/posts/{post['id']}/votes/up",
        headers=csrf_headers(client),
    )

    with TestClient(main.app) as second_device:
        login_response = second_device.post(
            "/api/auth/login",
            headers=csrf_headers(second_device),
            json={"email": "student@example.com", "password": "MentalWell2026!"},
        )
        assert login_response.status_code == 200
        activity = second_device.get("/api/unfiltered/activity").json()
        assert [item["id"] for item in activity["posts"]] == [post["id"]]
        assert activity["comments"][0]["id"] == comment["id"]
        assert [item["id"] for item in activity["saved_posts"]] == [post["id"]]
        assert activity["votes"][0]["vote_type"] == "up"
        assert "user_id" not in repr(activity)

        assert second_device.delete(
            saved_url,
            headers=csrf_headers(second_device),
        ).json()["saved"] is False
        assert second_device.get("/api/unfiltered/saved").json()["posts"] == []


def test_search_sorting_and_legacy_votes(api):
    client, database = api
    register_user(client)
    first = create_post(client, "First support note.").json()["post"]
    second = create_post(client, "Second support note.").json()["post"]
    first_id = ObjectId(first["id"])
    database.reactions.insert_one(
        {
            "post_id": first_id,
            "reaction": "i_hear_you",
            "visitor_token_hash": "legacy-hash",
            "created_at": datetime.now(timezone.utc),
        }
    )
    client.put(
        f"/api/unfiltered/posts/{second['id']}/votes/up",
        headers=csrf_headers(client),
    )
    client.post(
        f"/api/unfiltered/posts/{first['id']}/comments",
        headers=csrf_headers(client),
        json={"content": "First comment."},
    )
    client.post(
        f"/api/unfiltered/posts/{first['id']}/comments",
        headers=csrf_headers(client),
        json={"content": "Second comment."},
    )

    popular = client.get("/api/unfiltered/posts?sort=popular").json()["posts"]
    discussed = client.get("/api/unfiltered/posts?sort=discussed").json()["posts"]
    searched = client.get("/api/unfiltered/posts?q=second").json()["posts"]
    assert popular[0]["id"] == second["id"]
    assert discussed[0]["id"] == first["id"]
    assert len(searched) == 1 and searched[0]["id"] == second["id"]
    assert popular[1]["vote_counts"] == {"up": 1, "down": 0}
    old_records = client.get("/api/unfiltered/posts").json()["posts"]
    legacy_post = next(item for item in old_records if item["id"] == first["id"])
    assert legacy_post["owned_by_me"] is True
    assert "author_id" not in legacy_post


def test_reports_and_moderation_require_private_moderator_token(api, monkeypatch):
    client, _ = api
    monkeypatch.setenv("UNFILTERED_MODERATION_TOKEN", "test-moderator-secret")
    register_user(client)
    post = create_post(client, "Content for moderation.").json()["post"]
    reported = client.post(
        "/api/unfiltered/reports",
        headers=csrf_headers(client),
        json={
            "target_type": "post",
            "target_id": post["id"],
            "reason": "This post needs review.",
        },
    )

    assert reported.status_code == 202
    assert client.get("/api/unfiltered/moderation/reports").status_code == 401

    moderator = {
        "X-Moderation-Token": "test-moderator-secret",
        **csrf_headers(client),
    }
    reports = client.get(
        "/api/unfiltered/moderation/reports",
        headers={"X-Moderation-Token": "test-moderator-secret"},
    ).json()["reports"]
    assert reports[0]["target_preview"] == "Content for moderation."

    hidden = client.patch(
        f"/api/unfiltered/moderation/posts/{post['id']}",
        headers=moderator,
        json={"status": "hidden"},
    )
    assert hidden.status_code == 200
    assert client.get("/api/unfiltered/posts").json()["posts"] == []


def test_post_rate_limit_and_character_validation(api):
    client, _ = api
    register_user(client)
    invalid = client.post(
        "/api/unfiltered/posts",
        headers=csrf_headers(client),
        json={"content": "   "},
    )
    too_long = client.post(
        "/api/unfiltered/posts",
        headers=csrf_headers(client),
        json={"content": "x" * 501},
    )
    assert invalid.status_code == too_long.status_code == 422

    responses = [
        create_post(client, f"Post number {index}")
        for index in range(5)
    ]
    assert [response.status_code for response in responses[:4]] == [201] * 4
    assert responses[4].status_code == 429


def test_existing_prediction_endpoint_is_unchanged(api):
    client, _ = api
    response = client.post(
        "/predict",
        json={
            "age": 20,
            "gender": "Male",
            "country": "India",
            "academic_level": "Undergraduate",
            "most_used_platform": "Instagram",
            "purpose_of_use": "Education",
            "avg_daily_usage_hours": 4,
            "daily_unlocks": 50,
            "study_hours": 5,
            "physical_activity_hours": 1,
            "sleep_hours_per_night": 7,
            "stress_level": "Medium",
        },
    )
    assert response.status_code == 200
    assert "predicted_mental_health_score" in response.json()
