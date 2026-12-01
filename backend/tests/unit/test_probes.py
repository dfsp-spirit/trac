"""The two probes a deployment monitor uses, and what each one promises.

`/api/health` answers for the process alone, so it stays cheap and keeps
answering while the database is down; `/api/ready` answers for the whole
service and must therefore fail loudly. Getting that split wrong produces a
monitor that either reports a dead database as healthy or restarts a perfectly
good process because its database blipped.
"""

import httpx
import pytest
from sqlalchemy import exc as sa_exc

from trac_timeuse import __version__ as backend_version
from trac_timeuse import api
from trac_timeuse.database import alembic_head_revision


class _UnreachableSession:
    """Stands in for a session whose connection attempt failed."""

    def exec(self, *args, **kwargs):
        raise sa_exc.OperationalError(
            "SELECT 1", {}, Exception("could not connect to server")
        )


_UNSET = object()


class _RecordingSession:
    def __init__(self, revision=_UNSET):
        # Default: report the schema this checkout expects, so the probe passes.
        self.revision = alembic_head_revision() if revision is _UNSET else revision
        self.statements = []

    def exec(self, statement, *args, **kwargs):
        sql = str(statement)
        self.statements.append(sql)
        if "alembic_version" in sql:
            return _OneRow(self.revision)
        return _OneRow(1)


class _OneRow:
    def __init__(self, value=1):
        self._value = value

    def one(self):
        return (self._value,)

    def first(self):
        return (self._value,)


async def _get(path, session=None):
    overrides = {}
    if session is not None:
        overrides[api.get_session] = lambda: session
    api.app.dependency_overrides.update(overrides)
    try:
        transport = httpx.ASGITransport(app=api.app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as client:
            return await client.get(path)
    finally:
        api.app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_health_reports_the_version_without_touching_the_database():
    """A liveness probe must not inherit a dependency's outage."""
    session = _RecordingSession()

    response = await _get("/api/health", session=session)

    assert response.status_code == 200
    assert response.json() == {"status": "healthy", "tud_version": backend_version}
    assert session.statements == [], "the liveness probe queried the database"


@pytest.mark.asyncio
async def test_health_with_a_broken_database_still_answers():
    """Deleting the session override proves the route does not need one."""
    response = await _get("/api/health", session=_UnreachableSession())

    assert response.status_code == 200
    assert response.json()["status"] == "healthy"


@pytest.mark.asyncio
async def test_ready_succeeds_when_the_database_answers():
    response = await _get("/api/ready", session=_RecordingSession())

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "database": "reachable",
        "schema": "current",
        "tud_version": backend_version,
    }


@pytest.mark.asyncio
async def test_ready_fails_with_503_when_the_database_schema_is_outdated():
    """New code against an un-upgraded database must not report ready."""
    response = await _get(
        "/api/ready", session=_RecordingSession(revision="0001_initial_schema")
    )

    assert response.status_code == 503
    payload = response.json()
    assert payload["status"] == "not_ready"
    assert payload["database"] == "reachable"
    assert payload["schema"] == "mismatch"
    assert payload["schema_revision"] == "0001_initial_schema"
    assert payload["schema_head"] == alembic_head_revision()


@pytest.mark.asyncio
async def test_ready_fails_with_503_when_the_database_is_unversioned():
    response = await _get("/api/ready", session=_RecordingSession(revision=None))

    assert response.status_code == 503
    payload = response.json()
    assert payload["schema"] == "mismatch"
    assert payload["schema_revision"] is None


@pytest.mark.asyncio
async def test_ready_fails_with_503_when_the_database_is_unreachable():
    response = await _get("/api/ready", session=_UnreachableSession())

    assert response.status_code == 503
    payload = response.json()
    assert payload["status"] == "not_ready"
    assert payload["database"] == "unreachable"
    # Driver messages can echo the connect string, so only the type is logged.
    assert "could not connect" not in response.text


@pytest.mark.asyncio
async def test_neither_probe_reports_study_counts():
    """Both are unauthenticated, so neither may describe the deployment."""
    for path in ("/api/health", "/api/ready"):
        payload = (await _get(path, session=_RecordingSession())).json()
        assert not {"all_studies_count", "open_studies_count"} & set(payload)
