import hashlib
import hmac
import logging
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from dotenv import load_dotenv
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError


load_dotenv(Path(__file__).resolve().with_name(".env"))

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/auth", tags=["Authentication"])

SESSION_COOKIE = "mentalwell_session"
CSRF_COOKIE = "mentalwell_csrf"
SESSION_SECONDS = 7 * 24 * 60 * 60
PASSWORD_HASHER = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)
COOKIE_SECURE = os.getenv("AUTH_COOKIE_SECURE", "false").strip().lower() == "true"
_csrf_secret = os.getenv("AUTH_CSRF_SECRET")
if _csrf_secret:
    CSRF_SECRET = _csrf_secret.encode("utf-8")
else:
    CSRF_SECRET = secrets.token_bytes(32)
    logger.warning(
        "AUTH_CSRF_SECRET is unset; using a process-local secret. "
        "Configure it in backend/.env for stable multi-worker deployments."
    )
_DUMMY_PASSWORD_HASH = PASSWORD_HASHER.hash(secrets.token_urlsafe(32))


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr = Field(max_length=254)
    password: str = Field(min_length=12, max_length=128)
    confirm_password: str = Field(min_length=12, max_length=128)

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value):
        return value.strip().lower() if isinstance(value, str) else value

    @field_validator("password")
    @classmethod
    def validate_password_strength(cls, value):
        if not any(character.isalpha() for character in value) or not any(
            character.isdigit() for character in value
        ):
            raise ValueError("Use a password with at least one letter and one number.")
        return value

    @model_validator(mode="after")
    def passwords_match(self):
        if self.password != self.confirm_password:
            raise ValueError("Passwords do not match.")
        return self


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value):
        return value.strip().lower() if isinstance(value, str) else value


def _auth_rate_limit(request: Request, scope: str, limit: int) -> None:
    from unfiltered import _enforce_rate_limit

    _enforce_rate_limit(
        request,
        f"auth:{scope}",
        limit=limit,
        window_seconds=600,
    )


def get_auth_database(request: Request) -> Database:
    from unfiltered import get_database

    return get_database(request)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _new_csrf_token() -> str:
    nonce = secrets.token_urlsafe(32)
    signature = hmac.new(CSRF_SECRET, nonce.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{nonce}.{signature}"


def _valid_csrf_token(token: str | None) -> bool:
    if not token or "." not in token:
        return False
    nonce, signature = token.rsplit(".", 1)
    if (
        not re.fullmatch(r"[A-Za-z0-9_-]{20,128}", nonce)
        or not re.fullmatch(r"[0-9a-f]{64}", signature)
    ):
        return False
    expected = hmac.new(CSRF_SECRET, nonce.encode("ascii"), hashlib.sha256).hexdigest()
    return hmac.compare_digest(signature, expected)


def require_csrf(request: Request) -> None:
    cookie_token = request.cookies.get(CSRF_COOKIE)
    header_token = request.headers.get("X-CSRF-Token")
    if (
        not cookie_token
        or not header_token
        or not hmac.compare_digest(cookie_token, header_token)
        or not _valid_csrf_token(cookie_token)
    ):
        raise HTTPException(status_code=403, detail="Security token is invalid. Refresh and try again.")


def get_optional_user(
    request: Request,
    database: Annotated[Database, Depends(get_auth_database)],
) -> dict | None:
    session_token = request.cookies.get(SESSION_COOKIE)
    if not session_token:
        return None

    session = database.sessions.find_one(
        {
            "token_hash": _token_hash(session_token),
            "expires_at": {"$gt": datetime.now(timezone.utc)},
        }
    )
    if session is None:
        return None

    user = database.users.find_one(
        {"_id": session["user_id"], "is_active": True}
    )
    if user is None:
        return None
    return {"id": user["_id"]}


def require_user(
    user: Annotated[dict | None, Depends(get_optional_user)],
) -> dict:
    if user is None:
        raise HTTPException(status_code=401, detail="Please log in to continue.")
    return user


def _set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=SESSION_SECONDS,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="lax",
        path="/api",
    )


def _create_session(database: Database, response: Response, user_id) -> None:
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    database.sessions.insert_one(
        {
            "token_hash": _token_hash(token),
            "user_id": user_id,
            "created_at": now,
            "expires_at": now + timedelta(seconds=SESSION_SECONDS),
        }
    )
    _set_session_cookie(response, token)


@router.get("/csrf")
def issue_csrf_token(request: Request, response: Response) -> dict:
    token = request.cookies.get(CSRF_COOKIE)
    if not _valid_csrf_token(token):
        token = _new_csrf_token()
    response.set_cookie(
        CSRF_COOKIE,
        token,
        max_age=SESSION_SECONDS,
        httponly=False,
        secure=COOKIE_SECURE,
        samesite="lax",
        path="/api",
    )
    return {"csrf_token": token}


@router.post("/register", status_code=201)
def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    database: Annotated[Database, Depends(get_auth_database)],
    _: Annotated[None, Depends(require_csrf)],
) -> dict:
    _auth_rate_limit(request, "register", limit=5)
    now = datetime.now(timezone.utc)
    user = {
        "email": str(payload.email).lower(),
        "password_hash": PASSWORD_HASHER.hash(payload.password),
        "created_at": now,
        "updated_at": now,
        "is_active": True,
    }
    try:
        result = database.users.insert_one(user)
    except DuplicateKeyError:
        raise HTTPException(
            status_code=409,
            detail="An account with that email already exists.",
        ) from None

    user_id = result.inserted_id
    _create_session(database, response, user_id)
    return {"authenticated": True, "identity": "Anonymous"}


@router.post("/login")
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    database: Annotated[Database, Depends(get_auth_database)],
    _: Annotated[None, Depends(require_csrf)],
) -> dict:
    _auth_rate_limit(request, "login", limit=10)
    user = database.users.find_one({"email": str(payload.email).lower()})
    stored_hash = user["password_hash"] if user is not None else _DUMMY_PASSWORD_HASH
    try:
        password_matches = PASSWORD_HASHER.verify(stored_hash, payload.password)
    except (InvalidHashError, VerificationError, VerifyMismatchError):
        password_matches = False

    if not password_matches or user is None or not user.get("is_active", False):
        raise HTTPException(status_code=401, detail="Email or password is incorrect.")

    if PASSWORD_HASHER.check_needs_rehash(stored_hash):
        database.users.update_one(
            {"_id": user["_id"]},
            {
                "$set": {
                    "password_hash": PASSWORD_HASHER.hash(payload.password),
                    "updated_at": datetime.now(timezone.utc),
                }
            },
        )

    _create_session(database, response, user["_id"])
    return {"authenticated": True, "identity": "Anonymous"}


@router.get("/me")
def current_session(
    user: Annotated[dict | None, Depends(get_optional_user)],
) -> dict:
    return {
        "authenticated": user is not None,
        "identity": "Anonymous" if user is not None else None,
    }


@router.post("/logout", status_code=204)
def logout(
    request: Request,
    response: Response,
    database: Annotated[Database, Depends(get_auth_database)],
    _: Annotated[None, Depends(require_csrf)],
) -> Response:
    session_token = request.cookies.get(SESSION_COOKIE)
    if session_token:
        database.sessions.delete_one({"token_hash": _token_hash(session_token)})
    response.delete_cookie(
        SESSION_COOKIE,
        path="/api",
        secure=COOKIE_SECURE,
        httponly=True,
        samesite="lax",
    )
    response.status_code = 204
    return response
