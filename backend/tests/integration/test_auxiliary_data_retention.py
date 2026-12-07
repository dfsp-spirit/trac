"""Age-based deletion of the opt-in auxiliary datasets (admin endpoint)."""

import os
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlmodel import Session, func, select

from trac_timeuse.database import engine
from trac_timeuse.models import Activity, Study, StudyParticipant, UxEvent
from trac_timeuse.settings import settings

BASE_SCHEME = os.getenv("TUD_BASE_SCHEME", "http://localhost:3000")
BASE_URL = f"{BASE_SCHEME}/{settings.rootpath.strip('/')}".rstrip("/")
ADMIN_AUTH = (settings.admin_username, settings.admin_password)

# Some DBMSes (MariaDB DATETIME) keep whole seconds; timestamp fixtures must
# round-trip exactly on every supported backend.
NOW = datetime.now(UTC).replace(microsecond=0)
OLD = NOW - timedelta(days=40)
RECENT = NOW - timedelta(days=5)
DATASETS_BOTH = ["ux_events", "client_info"]


def _minimal_activities_payload() -> dict:
    return {
        "general": {"app_name": "TRAC", "version": "1.0", "language": "en"},
        "timeline": {
            "primary": {
                "name": "Primary",
                "description": "",
                "mode": "single-choice",
                "min_coverage": 0,
                "categories": [
                    {
                        "name": "General",
                        "activities": [
                            {
                                "name": "Activity 100",
                                "code": 100,
                                "search_terms": ["alias-100"],
                                "color": "#000000",
                                "childItems": [],
                            }
                        ],
                    }
                ],
            }
        },
    }


def _study_payload(name_short: str, participant_ids: list[str]) -> dict:
    return {
        "mode": "create_only",
        "transaction_mode": "all_or_nothing",
        "studies": [
            {
                "name": f"Retention {name_short}",
                "name_short": name_short,
                "allow_unlisted_participants": False,
                "participant_id_policy": "as_supplied",
                "study_participant_ids": participant_ids,
                "save_ux_events": True,
                "save_browser_identification": True,
                "default_language": "en",
                "supported_languages": ["en"],
                "day_labels": [
                    {
                        "name": "monday",
                        "display_order": 0,
                        "display_names": {"en": "Monday"},
                    }
                ],
                "activities_json_data": {"en": _minimal_activities_payload()},
                "data_collection_start": "2024-01-01T00:00:00Z",
                "data_collection_end": "2030-12-31T23:59:59Z",
            }
        ],
    }


async def _import_study(
    client: httpx.AsyncClient, name_short: str, participant_ids: list[str]
) -> None:
    response = await client.post(
        f"{BASE_URL}/api/admin/studies/import-config",
        json=_study_payload(name_short, participant_ids),
        auth=ADMIN_AUTH,
    )
    assert response.status_code == 200, response.text
    assert response.json()["summary"]["created"] == 1, response.text


def _seed_auxiliary_data(
    study_name_short: str,
    *,
    ux_times: list[datetime],
    client_info_times: dict[str, datetime],
) -> None:
    with Session(engine) as db:
        study = db.exec(select(Study).where(Study.name_short == study_name_short)).one()
        for index, received_at in enumerate(ux_times):
            db.add(
                UxEvent(
                    study_id=study.id,
                    load_id=f"load-{study_name_short}-{index}",
                    name="session.started",
                    occurred_at=received_at,
                    received_at=received_at,
                )
            )
        for participant_id, captured_at in client_info_times.items():
            row = db.exec(
                select(StudyParticipant).where(
                    StudyParticipant.study_id == study.id,
                    StudyParticipant.participant_id == participant_id,
                )
            ).one()
            row.client_info = {"user_agent": f"ua-{participant_id}"}
            row.client_info_captured_at = captured_at
            db.add(row)
        db.commit()


def _counts(study_name_short: str) -> dict:
    with Session(engine) as db:
        study = db.exec(select(Study).where(Study.name_short == study_name_short)).one()
        ux = db.exec(
            select(func.count())
            .select_from(UxEvent)
            .where(UxEvent.study_id == study.id)
        ).one()
        client_info = db.exec(
            select(func.count())
            .select_from(StudyParticipant)
            .where(
                StudyParticipant.study_id == study.id,
                StudyParticipant.client_info.is_not(None),
            )
        ).one()
        participants = db.exec(
            select(func.count())
            .select_from(StudyParticipant)
            .where(StudyParticipant.study_id == study.id)
        ).one()
        activities = db.exec(
            select(func.count())
            .select_from(Activity)
            .where(Activity.study_id == study.id)
        ).one()
        return {
            "ux_events": int(ux),
            "client_info": int(client_info),
            "participants": int(participants),
            "activities": int(activities),
        }


@pytest.mark.asyncio
async def test_preview_then_delete_only_old_auxiliary_data():
    study = f"it_aux_{uuid.uuid4().hex[:8]}"
    other = f"it_aux_other_{uuid.uuid4().hex[:8]}"

    async with httpx.AsyncClient(timeout=60.0) as client:
        try:
            await _import_study(client, study, ["p_old", "p_recent", "p_diary"])
            await _import_study(client, other, ["p_other"])

            # A diary row on the same participant proves the purge does not
            # touch research data.
            saved = await client.post(
                f"{BASE_URL}/api/studies/{study}/participants/p_diary/activities",
                json={
                    "items": [
                        {
                            "timeline_key": "primary",
                            "activity_code": 100,
                            "activity_name": "Activity 100",
                            "category": "General",
                            "start_minutes": 600,
                            "end_minutes": 610,
                            "day_label_indexes": [0],
                        }
                    ]
                },
            )
            assert saved.status_code == 201, saved.text

            _seed_auxiliary_data(
                study,
                ux_times=[OLD, RECENT],
                client_info_times={"p_old": OLD, "p_recent": RECENT},
            )
            _seed_auxiliary_data(
                other,
                ux_times=[OLD],
                client_info_times={"p_other": OLD},
            )
            before = _counts(study)

            preview = await client.post(
                f"{BASE_URL}/api/admin/studies/{study}/auxiliary-data/purge",
                json={
                    "datasets": DATASETS_BOTH,
                    "older_than_days": 30,
                    "dry_run": True,
                },
                auth=ADMIN_AUTH,
            )
            assert preview.status_code == 200, preview.text
            preview_data = preview.json()
            assert preview_data["dry_run"] is True
            assert preview_data["ux_events"] == {"matched": 1, "deleted": 0}
            assert preview_data["client_info"] == {"matched": 1, "cleared": 0}
            assert preview_data["cutoff"]
            assert _counts(study) == before, "the preview must not change anything"

            deleted = await client.post(
                f"{BASE_URL}/api/admin/studies/{study}/auxiliary-data/purge",
                json={
                    "datasets": DATASETS_BOTH,
                    "older_than_days": 30,
                    "dry_run": False,
                },
                auth=ADMIN_AUTH,
            )
            assert deleted.status_code == 200, deleted.text
            deleted_data = deleted.json()
            assert deleted_data["dry_run"] is False
            assert deleted_data["ux_events"] == {"matched": 1, "deleted": 1}
            assert deleted_data["client_info"] == {"matched": 1, "cleared": 1}

            after = _counts(study)
            assert after["ux_events"] == 1, "the recent UX row must survive"
            assert after["client_info"] == 1, "the recent snapshot must survive"
            # The participant rows and the diary are untouched.
            assert after["participants"] == before["participants"]
            assert after["activities"] == before["activities"] == 1

            with Session(engine) as db:
                old_row = db.exec(
                    select(StudyParticipant).where(
                        StudyParticipant.participant_id == "p_old"
                    )
                ).one()
                recent_row = db.exec(
                    select(StudyParticipant).where(
                        StudyParticipant.participant_id == "p_recent"
                    )
                ).one()
                assert old_row.client_info is None
                assert old_row.client_info_captured_at is None
                assert recent_row.client_info is not None
                remaining_ux = db.exec(
                    select(UxEvent).where(UxEvent.study_id == old_row.study_id)
                ).all()
                assert len(remaining_ux) == 1
                assert remaining_ux[0].received_at.replace(tzinfo=UTC) == RECENT

            # Another study is never touched.
            other_counts = _counts(other)
            assert other_counts["ux_events"] == 1
            assert other_counts["client_info"] == 1

            # A second run is a no-op for the now-empty old window.
            again = await client.post(
                f"{BASE_URL}/api/admin/studies/{study}/auxiliary-data/purge",
                json={
                    "datasets": DATASETS_BOTH,
                    "older_than_days": 30,
                    "dry_run": False,
                },
                auth=ADMIN_AUTH,
            )
            assert again.status_code == 200, again.text
            assert again.json()["ux_events"] == {"matched": 0, "deleted": 0}
            assert again.json()["client_info"] == {"matched": 0, "cleared": 0}
        finally:
            for name_short in (study, other):
                await client.delete(
                    f"{BASE_URL}/api/admin/studies/{name_short}", auth=ADMIN_AUTH
                )


@pytest.mark.asyncio
async def test_invalid_purge_requests_are_rejected():
    study = f"it_aux_invalid_{uuid.uuid4().hex[:8]}"

    async with httpx.AsyncClient(timeout=60.0) as client:
        try:
            await _import_study(client, study, [])
            url = f"{BASE_URL}/api/admin/studies/{study}/auxiliary-data/purge"

            zero_days = await client.post(
                url,
                json={"datasets": ["ux_events"], "older_than_days": 0},
                auth=ADMIN_AUTH,
            )
            assert zero_days.status_code == 422, zero_days.text

            unknown = await client.post(
                url,
                json={"datasets": ["unknown"], "older_than_days": 30},
                auth=ADMIN_AUTH,
            )
            assert unknown.status_code == 400, unknown.text
            assert "Unknown dataset" in unknown.text

            empty = await client.post(
                url,
                json={"datasets": [], "older_than_days": 30},
                auth=ADMIN_AUTH,
            )
            assert empty.status_code == 400, empty.text

            missing_study = await client.post(
                f"{BASE_URL}/api/admin/studies/nope-not-here/auxiliary-data/purge",
                json={"datasets": DATASETS_BOTH, "older_than_days": 30},
                auth=ADMIN_AUTH,
            )
            assert missing_study.status_code == 404, missing_study.text
        finally:
            await client.delete(
                f"{BASE_URL}/api/admin/studies/{study}", auth=ADMIN_AUTH
            )
