"""The dashboard's failed-admin-login counter and alert row.

The row is the only security signal an administrator without shell access gets:
the admin audit is a file. These tests pin the counting rules (configured account
names vs unknown names), the two windows, the threshold gate, and the retention
purge. They run against in-memory SQLite and never touch a real database.
"""

from __future__ import annotations

import os
from datetime import timedelta

os.environ.setdefault("TUD_DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("TUD_ALLOWED_ORIGINS", '["http://localhost:3000"]')

import pytest
from fastapi import HTTPException
from fastapi.security import HTTPBasicCredentials
from sqlmodel import Session, SQLModel, create_engine, select

from trac_timeuse import admin_auth_events, api
from trac_timeuse.api_deps.admin_auth import resolve_admin_identity
from trac_timeuse.models import (
    ADMIN_AUTH_ACCOUNT_KNOWN,
    ADMIN_AUTH_ACCOUNT_UNKNOWN,
    AdminAuthFailureBucket,
)
from trac_timeuse.utils import utc_now


@pytest.fixture
def session():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as test_session:
        yield test_session


@pytest.fixture
def configured_admin(monkeypatch):
    monkeypatch.setenv("TUD_API_ADMIN_USERNAME", "super_admin")
    monkeypatch.setenv("TUD_API_ADMIN_PASSWORD", "super_password")
    monkeypatch.setenv("TUD_API_SCIENTISTS", "[]")
    monkeypatch.delenv("TUD_API_BACKUP_USERS", raising=False)


def _bucket(moment, kind, attempts):
    return AdminAuthFailureBucket(
        window_start=moment, kind=kind, attempts=attempts
    )


def _credentials(username: str, password: str) -> HTTPBasicCredentials:
    return HTTPBasicCredentials(username=username, password=password)


def _add(session, moment, kind, attempts):
    session.add(_bucket(moment, kind, attempts))
    session.commit()


# --- counting -------------------------------------------------------------
def test_summary_counts_both_windows_and_both_kinds(session):
    now = utc_now()
    _add(session, now - timedelta(hours=1), ADMIN_AUTH_ACCOUNT_KNOWN, 2)
    _add(session, now - timedelta(hours=2), ADMIN_AUTH_ACCOUNT_UNKNOWN, 3)
    _add(session, now - timedelta(days=3), ADMIN_AUTH_ACCOUNT_KNOWN, 4)
    _add(session, now - timedelta(days=10), ADMIN_AUTH_ACCOUNT_KNOWN, 9)

    summary = admin_auth_events.failed_login_summary(session, now)

    assert summary == {
        "known_24h": 2,
        "unknown_24h": 3,
        "known_7d": 6,
        "unknown_7d": 3,
    }


def test_record_failed_login_aggregates_into_one_minute_bucket(
    session, monkeypatch
):
    moment = utc_now().replace(second=0, microsecond=0)
    monkeypatch.setattr(admin_auth_events, "utc_now", lambda: moment)

    admin_auth_events.record_failed_login(session, ADMIN_AUTH_ACCOUNT_KNOWN)
    admin_auth_events.record_failed_login(session, ADMIN_AUTH_ACCOUNT_KNOWN)

    rows = session.exec(select(AdminAuthFailureBucket)).all()
    assert len(rows) == 1
    assert rows[0].attempts == 2
    assert rows[0].kind == ADMIN_AUTH_ACCOUNT_KNOWN


def test_record_failed_login_without_a_session_is_a_noop():
    admin_auth_events.record_failed_login(None, ADMIN_AUTH_ACCOUNT_UNKNOWN)


# --- classification at the authentication gate ----------------------------
def test_wrong_password_for_a_configured_account_is_counted_as_known(
    session, configured_admin
):
    with pytest.raises(HTTPException) as exc_info:
        resolve_admin_identity(
            _credentials("super_admin", "wrong"), session=session
        )

    assert exc_info.value.status_code == 401
    summary = admin_auth_events.failed_login_summary(session)
    assert summary["known_24h"] == 1
    assert summary["unknown_24h"] == 0


def test_unknown_account_name_is_counted_as_unknown(session, configured_admin):
    with pytest.raises(HTTPException):
        resolve_admin_identity(
            _credentials("nobody_at_all", "whatever"), session=session
        )

    summary = admin_auth_events.failed_login_summary(session)
    assert summary["known_24h"] == 0
    assert summary["unknown_24h"] == 1


def test_successful_login_is_not_counted(session, configured_admin):
    identity = resolve_admin_identity(
        _credentials("super_admin", "super_password"), session=session
    )

    assert identity.username == "super_admin"
    assert admin_auth_events.failed_login_summary(session) == {
        "known_24h": 0,
        "unknown_24h": 0,
        "known_7d": 0,
        "unknown_7d": 0,
    }


# --- the dashboard row ----------------------------------------------------
def test_row_is_hidden_below_the_thresholds(session, monkeypatch):
    monkeypatch.setenv("TUD_ADMIN_AUTH_FAILURE_KNOWN_THRESHOLD", "10")
    monkeypatch.setenv("TUD_ADMIN_AUTH_FAILURE_UNKNOWN_THRESHOLD", "100")
    now = utc_now()
    _add(session, now - timedelta(hours=1), ADMIN_AUTH_ACCOUNT_KNOWN, 9)
    _add(session, now - timedelta(hours=1), ADMIN_AUTH_ACCOUNT_UNKNOWN, 99)

    assert api._auth_failure_attention(session, now) is None


def test_row_appears_when_the_known_account_threshold_is_reached(session, monkeypatch):
    monkeypatch.setenv("TUD_ADMIN_AUTH_FAILURE_KNOWN_THRESHOLD", "10")
    monkeypatch.setenv("TUD_ADMIN_AUTH_FAILURE_UNKNOWN_THRESHOLD", "100")
    now = utc_now()
    _add(session, now - timedelta(hours=1), ADMIN_AUTH_ACCOUNT_KNOWN, 10)

    summary = api._auth_failure_attention(session, now)

    assert summary is not None
    assert summary["known_24h"] == 10


def test_a_week_old_spike_still_shows_the_row(session, monkeypatch):
    """Someone who does not look daily must not miss an attack that stopped."""
    monkeypatch.setenv("TUD_ADMIN_AUTH_FAILURE_KNOWN_THRESHOLD", "10")
    monkeypatch.setenv("TUD_ADMIN_AUTH_FAILURE_UNKNOWN_THRESHOLD", "100")
    now = utc_now()
    _add(session, now - timedelta(days=3), ADMIN_AUTH_ACCOUNT_KNOWN, 12)

    summary = api._auth_failure_attention(session, now)

    assert summary is not None
    assert summary["known_24h"] == 0
    assert summary["known_7d"] == 12


def test_unknown_account_threshold_is_independent(session, monkeypatch):
    monkeypatch.setenv("TUD_ADMIN_AUTH_FAILURE_KNOWN_THRESHOLD", "10")
    monkeypatch.setenv("TUD_ADMIN_AUTH_FAILURE_UNKNOWN_THRESHOLD", "5")
    now = utc_now()
    _add(session, now - timedelta(hours=1), ADMIN_AUTH_ACCOUNT_UNKNOWN, 5)

    assert api._auth_failure_attention(session, now) is not None


# --- retention ------------------------------------------------------------
def test_purge_drops_only_buckets_past_retention(session):
    now = utc_now()
    _add(session, now - timedelta(days=1), ADMIN_AUTH_ACCOUNT_KNOWN, 1)
    _add(session, now - timedelta(days=30), ADMIN_AUTH_ACCOUNT_KNOWN, 1)

    admin_auth_events.purge_expired_admin_auth_failures(session, now)

    kinds = session.exec(select(AdminAuthFailureBucket.window_start)).all()
    assert len(kinds) == 1
