"""Pytest configuration and shared fixtures for Twiggy Genie Phase 2 tests."""

from __future__ import annotations

import uuid
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.db.session import SessionLocal
from backend.app.main import app
from backend.app.models.user import User


def _assert_safe_cleanup() -> None:
    if get_settings().app_env.lower() == "production":
        raise RuntimeError("Refusing to execute test teardown cleanup in production environment.")


@pytest.fixture(scope="session")
def client() -> Generator[TestClient, None, None]:
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def db_session() -> Generator[Session, None, None]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def created_user_emails() -> Generator[list[str], None, None]:
    """Track test users created during a test and remove them cleanly afterward.

    Safety guard: only deletes @example.com synthetic emails and refuses in production.
    """
    emails: list[str] = []
    yield emails
    if emails:
        _assert_safe_cleanup()
        safe_emails = [e for e in emails if e.endswith("@example.com")]
        if len(safe_emails) != len(emails):
            raise RuntimeError("Refusing to delete non-test email address during teardown.")
        session = SessionLocal()
        try:
            session.execute(
                delete(User).where(User.email.in_(safe_emails), User.is_eval_user.is_(False))
            )
            session.commit()
        finally:
            session.close()


@pytest.fixture()
def created_user_ids() -> Generator[list[uuid.UUID], None, None]:
    """Track eval user IDs created during a test and clean them up afterward.

    Safety guard: only deletes rows explicitly marked is_eval_user=True.
    """
    ids: list[uuid.UUID] = []
    yield ids
    if ids:
        _assert_safe_cleanup()
        session = SessionLocal()
        try:
            session.execute(
                delete(User).where(User.id.in_(ids), User.is_eval_user.is_(True))
            )
            session.commit()
        finally:
            session.close()
