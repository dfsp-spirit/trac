"""The study page when the stored activities config predates the schema.

A payload written by an older release (activity-level ``label``) fails
validation. The page must explain the problem and offer a fix, and it may offer
deletion - but never as a single click: the admin has to type the study's
name_short, and the server checks it too.
"""

import asyncio
import os
from datetime import UTC, datetime

import httpx
import pytest
from sqlmodel import Session, SQLModel, create_engine, select

os.environ.setdefault("TUD_DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("TUD_ALLOWED_ORIGINS", '["http://localhost:3000"]')
os.environ.setdefault("TUD_API_ADMIN_USERNAME", "admin")
os.environ.setdefault("TUD_API_ADMIN_PASSWORD", "admin")

from trac_timeuse import api
from trac_timeuse.api_deps import admin_auth
from trac_timeuse.models import Study, StudyActivityConfigBlob

STUDY_NAME_SHORT = "legacy_activities"


def _legacy_activities_payload() -> dict:
    """A schema-v3 payload with one removed key, as an old import left it."""
    return {
        "general": {"schema_version": 3},
        "timeline": {
            "primary": {
                "name": "Primary",
                "mode": "single-choice",
                "categories": [
                    {
                        "name": "Everyday",
                        "activities": [
                            {"name": "Schlafen", "code": 1, "label": "Schlafen"},
                        ],
                    }
                ],
            }
        },
    }


@pytest.fixture()
def session(tmp_path):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)

    with Session(engine) as db:
        study = Study(
            name="Legacy activities study",
            name_short=STUDY_NAME_SHORT,
            activities_json_url="db_blob://legacy_activities/en",
            data_collection_start=datetime(2024, 1, 1, tzinfo=UTC),
            data_collection_end=datetime(2027, 1, 1, tzinfo=UTC),
            default_language="en",
        )
        db.add(study)
        db.flush()
        db.add(
            StudyActivityConfigBlob(
                study_id=study.id,
                language="en",
                content_hash="legacy",
                activities_json_data=_legacy_activities_payload(),
            )
        )
        db.commit()
        db.refresh(study)

    with Session(engine) as db:
        yield db


@pytest.fixture()
def app(session):
    api.app.dependency_overrides[api.get_session] = lambda: session
    api.app.dependency_overrides[admin_auth.require_admin_identity] = lambda: (
        admin_auth.AdminIdentity(username="admin", role=admin_auth.ROLE_SUPER_ADMIN)
    )
    api.app.dependency_overrides[admin_auth.verify_admin] = lambda: "admin"
    try:
        yield api.app
    finally:
        api.app.dependency_overrides.clear()


def _request(method: str, path: str, **kwargs) -> httpx.Response:
    async def send() -> httpx.Response:
        transport = httpx.ASGITransport(app=api.app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as client:
            return await client.request(method, path, **kwargs)

    return asyncio.run(send())


def _study_exists(session: Session) -> bool:
    return (
        session.exec(select(Study).where(Study.name_short == STUDY_NAME_SHORT)).first()
        is not None
    )


def test_the_page_explains_the_error_and_offers_a_guarded_delete(app):
    response = _request("GET", f"/admin/study/{STUDY_NAME_SHORT}")

    assert response.status_code == 200
    body = response.text
    assert "Study configuration cannot be read" in body
    assert STUDY_NAME_SHORT in body
    # The removed key is named, so the admin sees what to fix.
    assert "label" in body
    assert "search_terms" in body
    # Deletion needs the typed name and starts disabled.
    assert 'name="confirm_name_short"' in body
    assert "disabled" in body


def test_a_wrong_name_does_not_delete_anything(app, session):
    response = _request(
        "POST",
        f"/admin/study/{STUDY_NAME_SHORT}/delete",
        data={"confirm_name_short": "wrong"},
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert "delete_error=name_mismatch" in response.headers["location"]
    assert _study_exists(session)


def test_the_mismatch_is_reported_on_the_page(app):
    response = _request(
        "GET",
        f"/admin/study/{STUDY_NAME_SHORT}",
        params={"delete_error": "name_mismatch"},
    )

    assert response.status_code == 200
    assert "Nothing was deleted" in response.text


def test_the_exact_name_deletes_the_study(app, session):
    response = _request(
        "POST",
        f"/admin/study/{STUDY_NAME_SHORT}/delete",
        data={"confirm_name_short": STUDY_NAME_SHORT},
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert response.headers["location"].endswith("/admin/studies")
    assert not _study_exists(session)
