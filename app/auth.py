import hashlib
import secrets
import time
from functools import lru_cache
from typing import Annotated
from uuid import UUID, uuid4

import httpx
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import create_engine, delete, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database import engine
from app.models import Base
from app.tables import accounts, local, metadata, sessions

router = APIRouter(prefix="/v1")
passwords = PasswordHasher()


def sandbox():
    return settings.environment in ("local", "test") and not settings.database_url


@lru_cache
def local_engine(path):
    db = create_engine(
        "sqlite:///" + path, connect_args={"check_same_thread": False, "timeout": 8}
    )
    Base.metadata.create_all(db)
    local.create_all(db)
    metadata.create_all(db)
    return db


def transaction():
    if not sandbox() and not settings.database_url:
        raise HTTPException(503, "Database is not configured.")
    try:
        with (
            Session(local_engine(settings.local_path) if sandbox() else engine()) as db,
            db.begin(),
        ):
            if sandbox():
                db.connection().exec_driver_sql("BEGIN IMMEDIATE")
            yield db
    except IntegrityError:
        raise HTTPException(
            409, "A record with these details already exists."
        ) from None
    except SQLAlchemyError:
        raise HTTPException(
            503, "Database unavailable. Check migrations and connection."
        ) from None


DB = Annotated[Session, Depends(transaction, scope="function")]


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def require(ok, detail="Access denied.", code=403):
    if not ok:
        raise HTTPException(code, detail)


@router.get("/config")
def config():
    if sandbox():
        return {"mode": "local"}
    require(
        settings.supabase_url.startswith("https://")
        and settings.publishable_key.startswith("sb_publishable_")
        and settings.database_url,
        "Configure Supabase and PostgreSQL.",
        503,
    )
    return {
        "mode": "supabase",
        "url": settings.supabase_url,
        "key": settings.publishable_key,
    }


class Login(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=200)
    password: SecretStr = Field(min_length=10, max_length=200)
    creating: bool = Field(False, alias="register")


@router.post("/local/login")
def login(body: Login, db: DB):
    require(sandbox(), "Local login disabled.", 404)
    email = body.email.lower()
    password = body.password.get_secret_value()
    if body.creating:
        user = uuid4()
        db.execute(
            accounts.insert().values(
                id=user, email=email, password=passwords.hash(password)
            )
        )
    else:
        row = db.execute(select(accounts).where(accounts.c.email == email)).first()
        try:
            require(
                row and passwords.verify(row.password, password),
                "Invalid email or password.",
                401,
            )
        except VerificationError:
            raise HTTPException(401, "Invalid email or password.") from None
        user = row.id
    token = secrets.token_urlsafe(36)
    db.execute(delete(sessions).where(sessions.c.expires <= time.time()))
    db.execute(
        sessions.insert().values(
            digest=digest(token), user_id=user, expires=int(time.time()) + 86400
        )
    )
    return {"token": token}


def identity(db: DB, authorization: str = Header("")):
    require(authorization.startswith("Bearer "), "Sign in again.", 401)
    if sandbox():
        user = db.scalar(
            select(sessions.c.user_id).where(
                sessions.c.digest == digest(authorization[7:]),
                sessions.c.expires > time.time(),
            )
        )
        require(user, "Session expired.", 401)
        return user
    config()
    try:
        response = httpx.get(
            settings.supabase_url.rstrip("/") + "/auth/v1/user",
            headers={
                "Authorization": authorization,
                "apikey": settings.publishable_key,
            },
            timeout=5,
        )
        require(response.status_code == 200, "Session invalid.", 401)
        return UUID(response.json()["id"])
    except (httpx.HTTPError, ValueError, KeyError):
        raise HTTPException(503, "Identity service unavailable.") from None


User = Annotated[UUID, Depends(identity)]


@router.post("/local/logout")
def logout(db: DB, user: User, authorization: str = Header("")):
    require(sandbox())
    db.execute(delete(sessions).where(sessions.c.digest == digest(authorization[7:])))
    return {"signed_out": True}
