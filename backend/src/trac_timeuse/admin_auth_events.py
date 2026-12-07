"""Aggregated failed admin login counters for the dashboard.

Failed HTTP Basic authentication is a signal an operator may never see: some
deployments have no shell access, and the admin audit file is not reachable from
the web interface. The dashboard therefore shows two totals per window - attempts
that named a configured account and attempts that did not - for the last 24 hours
and the last 7 days.

Nothing per username or per address is stored. The app cannot see the real
client address behind a reverse proxy, blocking is the operator's job, and a
username-keyed row would let an attacker create unbounded data with random names.

Counting is best-effort: a database problem must never change the 401 the
authentication path is about to return.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Dict, Optional

from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, delete, func, select

from .models import (
    ADMIN_AUTH_ACCOUNT_KNOWN,
    ADMIN_AUTH_ACCOUNT_UNKNOWN,
    AdminAuthFailureBucket,
)
from .utils import coerce_utc_aware, utc_now

logger = logging.getLogger(__name__)

SHORT_WINDOW = timedelta(hours=24)
LONG_WINDOW = timedelta(days=7)
#: Buckets older than this are purged when the dashboard reads them. Twice the
#: long window leaves room for a clock skew without keeping a permanent history.
RETENTION = timedelta(days=14)


def _minute_bucket(moment: datetime) -> datetime:
    return moment.replace(second=0, microsecond=0)


def _safe_rollback(session: Session) -> None:
    """Roll back without letting a broken connection escape the auth path."""
    try:
        session.rollback()
    except Exception:  # noqa: BLE001 - rollback is already the recovery path
        pass


def _increment_bucket(session: Session, window_start: datetime, kind: str) -> None:
    bucket = session.exec(
        select(AdminAuthFailureBucket).where(
            AdminAuthFailureBucket.window_start == window_start,
            AdminAuthFailureBucket.kind == kind,
        )
    ).first()
    if bucket is None:
        session.add(
            AdminAuthFailureBucket(
                window_start=window_start, kind=kind, attempts=1
            )
        )
    else:
        bucket.attempts += 1
        session.add(bucket)


def record_failed_login(session: Optional[Session], kind: str) -> None:
    """Count one failed admin login in the current minute bucket.

    Called from the authentication path, so it never raises: if the counter
    cannot be written, the caller still returns the 401 it was going to return.
    ``session`` may be anything the dependency layer supplied; only a real
    session is used, which also keeps direct unit calls side-effect free.
    """
    if not isinstance(session, Session):
        return

    window_start = _minute_bucket(coerce_utc_aware(utc_now()))
    for attempt in range(2):
        try:
            _increment_bucket(session, window_start, kind)
            session.commit()
            return
        except IntegrityError:
            # Another worker created the same minute bucket first; retry once
            # so the attempt still lands in the existing row.
            _safe_rollback(session)
            if attempt == 1:
                logger.debug("Could not count a failed admin login: bucket race.")
                return
        except Exception as exc:  # noqa: BLE001 - a counter must never break a 401
            _safe_rollback(session)
            logger.debug("Could not count a failed admin login: %s", exc)
            return


def _totals_since(session: Session, cutoff: datetime) -> Dict[str, int]:
    rows = session.exec(
        select(
            AdminAuthFailureBucket.kind,
            func.sum(AdminAuthFailureBucket.attempts),
        )
        .where(AdminAuthFailureBucket.window_start >= cutoff)
        .group_by(AdminAuthFailureBucket.kind)
    ).all()
    totals = {ADMIN_AUTH_ACCOUNT_KNOWN: 0, ADMIN_AUTH_ACCOUNT_UNKNOWN: 0}
    for kind, total in rows:
        if kind in totals:
            totals[kind] = int(total or 0)
    return totals


def failed_login_summary(
    session: Session, now: Optional[datetime] = None
) -> Dict[str, int]:
    """The four dashboard numbers: known/unknown over the short and long window."""
    moment = coerce_utc_aware(now or utc_now())
    short = _totals_since(session, moment - SHORT_WINDOW)
    long = _totals_since(session, moment - LONG_WINDOW)
    return {
        "known_24h": short[ADMIN_AUTH_ACCOUNT_KNOWN],
        "unknown_24h": short[ADMIN_AUTH_ACCOUNT_UNKNOWN],
        "known_7d": long[ADMIN_AUTH_ACCOUNT_KNOWN],
        "unknown_7d": long[ADMIN_AUTH_ACCOUNT_UNKNOWN],
    }


def purge_expired_admin_auth_failures(
    session: Optional[Session], now: Optional[datetime] = None
) -> None:
    """Drop buckets older than the retention window; best-effort like the write."""
    if not isinstance(session, Session):
        return

    cutoff = coerce_utc_aware(now or utc_now()) - RETENTION
    try:
        session.exec(
            delete(AdminAuthFailureBucket).where(
                AdminAuthFailureBucket.window_start < cutoff
            )
        )
        session.commit()
    except Exception as exc:  # noqa: BLE001 - purging is best-effort
        _safe_rollback(session)
        logger.debug("Could not purge expired admin auth failure buckets: %s", exc)
