"""The participant details page, the roster's Reset data button, and what
"Remove user" actually removes.

The roster table is deliberately narrow, so the long tail (consent revision,
per-day coverage, task tokens, browser snapshot, sessions) is one click away on
``/admin/participant``. The same page is the cheapest way to prove what the two
write paths do:

* **Reset data** (``DELETE .../participants/{pid}/data``) must leave nothing
  behind that would tell the participant ever used their invitation link, while
  keeping the participant row, their ids/name and their task tokens.
* **Remove user** (``DELETE .../participants/{pid}``) must delete the row *and*
  every participant-scoped table: diary rows, task assignments and sessions.
  Those three live in separate tables, so a missed ``DELETE`` would leave rows
  that still show up in exports.

Requires a running backend (see ``./test_backend_integration.sh``).
"""

import json
import os
import uuid
from pathlib import Path

import httpx
import pytest
from sqlmodel import Session, select

from trac_timeuse.database import engine
from trac_timeuse.models import (
    Activity,
    DayLabel,
    ParticipantSession,
    Study,
    StudyExternalTask,
    StudyExternalTaskAssignment,
    StudyParticipant,
)
from trac_timeuse.settings import settings

BASE_SCHEME = os.getenv("TUD_BASE_SCHEME", "http://localhost:3000")
BASE_URL = f"{BASE_SCHEME}/{settings.rootpath.strip('/')}".rstrip("/")
ADMIN_AUTH = (settings.admin_username, settings.admin_password)

PARTICIPANT_ID = "it_details_p1"
DISPLAY_NAME = "Detail Test"


def _load_activities_template() -> dict:
    backend_root = Path(__file__).resolve().parents[2]
    return json.loads(
        (backend_root / "activities_default.json").read_text(encoding="utf-8")
    )


async def _create_study(client: httpx.AsyncClient, study_name_short: str) -> None:
    """A closed study with consent, one day, one task and a session timeout.

    Consent makes the family of state the details page shows non-trivial, the
    day label makes the per-day table render, the task gives the reset something
    to keep, and the timeout makes ``POST /session`` create a real row.
    """
    payload = {
        "mode": "create_only",
        "transaction_mode": "all_or_nothing",
        "studies": [
            {
                "name": f"Participant Details Study {study_name_short}",
                "name_short": study_name_short,
                "description": "Integration fixture for the participant details page.",
                "day_labels": [
                    {
                        "name": "day1",
                        "display_order": 0,
                        "display_names": {"en": "Day 1"},
                    }
                ],
                "participant_id_policy": "as_supplied",
                "study_participant_ids": [PARTICIPANT_ID],
                "participant_display_names": {PARTICIPANT_ID: DISPLAY_NAME},
                "allow_unlisted_participants": False,
                "require_consent": True,
                "study_text_consent": {"en": "I agree to take part."},
                "external_tasks": [
                    {
                        "task_key": "payment",
                        "name": {"en": "Payment survey"},
                        "description": {"en": "Hand over to the payment survey."},
                        "outbound_url": (
                            "https://example.org/pay?pid={participant_id}"
                            "&study={study_name}&task={task_key}"
                            "&survey_token={survey_token}"
                        ),
                        "confirmation_type": "none",
                        "outbound_tokens": [
                            {
                                "name": "survey_token",
                                "by_participant": {PARTICIPANT_ID: "tok-details-1"},
                            }
                        ],
                    }
                ],
                "default_language": "en",
                "supported_languages": ["en"],
                "activities_json_data": {"en": _load_activities_template()},
                "data_collection_start": "2024-01-01T00:00:00Z",
                "data_collection_end": "2029-01-01T00:00:00Z",
                "inactivity_timeout_minutes": 5,
                "save_browser_identification": True,
            }
        ],
    }
    response = await client.post(
        f"{BASE_URL}/api/admin/studies/import-config",
        json=payload,
        auth=ADMIN_AUTH,
    )
    assert response.status_code == 200, response.text
    assert response.json()["summary"]["created"] == 1


async def _seed_activity(client: httpx.AsyncClient, study: str) -> None:
    config = await client.get(
        f"{BASE_URL}/api/studies/{study}/activities-config",
        params={"participant_id": PARTICIPANT_ID},
    )
    assert config.status_code == 200, config.text
    timeline_key, timeline = next(iter(config.json()["timeline"].items()))
    category = timeline["categories"][0]
    activity = category["activities"][0]
    saved = await client.post(
        f"{BASE_URL}/api/studies/{study}/participants/{PARTICIPANT_ID}/activities",
        json={
            "items": [
                {
                    "timeline_key": timeline_key,
                    "activity_code": activity["code"],
                    "activity_name": activity["name"],
                    "category": category["name"],
                    "start_minutes": 600,
                    "end_minutes": 610,
                    "day_label_indexes": [0],
                }
            ]
        },
    )
    assert saved.status_code == 201, saved.text


def _participant_row_counts(study_name_short: str) -> dict:
    """Rows in every participant-scoped table, for one study."""
    with Session(engine) as db:
        study = db.exec(
            select(Study).where(Study.name_short == study_name_short)
        ).one()
        return {
            "associations": len(
                db.exec(
                    select(StudyParticipant).where(
                        StudyParticipant.study_id == study.id,
                        StudyParticipant.participant_id == PARTICIPANT_ID,
                    )
                ).all()
            ),
            "activities": db.exec(
                select(Activity).where(
                    Activity.study_id == study.id,
                    Activity.participant_id == PARTICIPANT_ID,
                )
            ).all(),
            "assignments": db.exec(
                select(StudyExternalTaskAssignment)
                .join(
                    StudyExternalTask,
                    StudyExternalTask.id
                    == StudyExternalTaskAssignment.external_task_id,
                )
                .where(
                    StudyExternalTask.study_id == study.id,
                    StudyExternalTaskAssignment.participant_id == PARTICIPANT_ID,
                )
            ).all(),
            "sessions": db.exec(
                select(ParticipantSession).where(
                    ParticipantSession.study_id == study.id,
                    ParticipantSession.participant_id == PARTICIPANT_ID,
                )
            ).all(),
        }


@pytest.mark.asyncio
async def test_participant_details_page_reset_and_remove():
    study = f"it_details_{uuid.uuid4().hex[:8]}"

    async with httpx.AsyncClient(timeout=60.0) as client:
        try:
            await _create_study(client, study)

            # The fixture study enables the inactivity timeout, so every
            # participant write needs a session first (the client keeps the
            # cookie). This is also the session row the reset must delete.
            session_response = await client.post(
                f"{BASE_URL}/api/studies/{study}/participants/{PARTICIPANT_ID}/session"
            )
            assert session_response.status_code == 200, session_response.text
            assert session_response.json()["active"] is True

            await _seed_activity(client, study)

            # Consent, a finished diary, a confirmed task and a device snapshot:
            # all four are "participation state" the reset has to clear.
            consent_response = await client.post(
                f"{BASE_URL}/api/studies/{study}/participants/{PARTICIPANT_ID}/consent",
                json={"consent_given": True},
            )
            assert consent_response.status_code == 200, consent_response.text

            with Session(engine) as db:
                study_row = db.exec(
                    select(Study).where(Study.name_short == study)
                ).one()
                participant = db.exec(
                    select(StudyParticipant).where(
                        StudyParticipant.study_id == study_row.id,
                        StudyParticipant.participant_id == PARTICIPANT_ID,
                    )
                ).one()
                participant.study_submitted_at = participant.created_at
                participant.instructions_completed = True
                participant.instructions_completed_at = participant.created_at
                participant.client_info = {
                    "user_agent": "it-details-agent",
                    "platform": "Linux",
                    "capture_count": 2,
                    "schema_version": 1,
                    "screen": {"width": 1920, "height": 1080},
                }
                participant.client_info_captured_at = participant.created_at
                db.add(participant)

                task_row = db.exec(
                    select(StudyExternalTask).where(
                        StudyExternalTask.study_id == study_row.id
                    )
                ).one()
                assignment = db.exec(
                    select(StudyExternalTaskAssignment).where(
                        StudyExternalTaskAssignment.external_task_id == task_row.id,
                        StudyExternalTaskAssignment.participant_id == PARTICIPANT_ID,
                    )
                ).one()
                assignment.is_confirmed = True
                assignment.confirmed_at = participant.created_at
                db.add(assignment)
                db.commit()

            # The roster table is narrow now: details and reset live per row.
            roster = await client.get(
                f"{BASE_URL}/admin/participant-management",
                params={"study_name_short": study},
                auth=ADMIN_AUTH,
            )
            assert roster.status_code == 200, roster.text
            assert "<th>Name</th>" not in roster.text
            assert "Consent Decided At" not in roster.text
            assert "<th>Last Activity</th>" not in roster.text
            assert f'data-reset-participant="{PARTICIPANT_ID}"' in roster.text
            assert (
                f"/admin/participant?study_name_short={study}"
                f"&amp;participant_id={PARTICIPANT_ID}"
            ) in roster.text

            # --- Details page, with everything seeded -----------------------
            details = await client.get(
                f"{BASE_URL}/admin/participant",
                params={
                    "study_name_short": study,
                    "participant_id": PARTICIPANT_ID,
                },
                auth=ADMIN_AUTH,
            )
            assert details.status_code == 200, details.text
            body = details.text
            assert PARTICIPANT_ID in body
            assert DISPLAY_NAME in body
            assert "tok-details-1" in body
            assert "it-details-agent" in body
            assert "Given" in body
            assert "Submitted" in body
            assert "Active" in body  # the session row
            assert "payment" in body and "Confirmed" in body

            # --- Reset data: participation state goes, the person stays -----
            reset = await client.delete(
                f"{BASE_URL}/api/admin/studies/{study}/participants/"
                f"{PARTICIPANT_ID}/data",
                auth=ADMIN_AUTH,
            )
            assert reset.status_code == 200, reset.text
            summary = reset.json()
            assert summary["deleted_activity_rows"] >= 1
            assert summary["association_reset"] is True
            assert summary["submission_reset"] is True
            assert summary["client_info_cleared"] is True

            after_reset = await client.get(
                f"{BASE_URL}/admin/participant",
                params={
                    "study_name_short": study,
                    "participant_id": PARTICIPANT_ID,
                },
                auth=ADMIN_AUTH,
            )
            assert after_reset.status_code == 200, after_reset.text
            body = after_reset.text
            assert PARTICIPANT_ID in body
            assert DISPLAY_NAME in body
            # Consent, diary, snapshot and sessions are gone ...
            assert "Not decided" in body
            assert "In progress" in body
            assert "Activities logged" in body
            assert "No browser snapshot is stored" in body
            assert "No server sessions recorded" in body
            # ... while the task, its token and its (now unconfirmed) state stay.
            assert "tok-details-1" in body
            assert "Not confirmed" in body

            # Reset kept the row and the assignment, but cleared the state.
            counts = _participant_row_counts(study)
            assert counts["associations"] == 1
            assert counts["activities"] == []
            assert len(counts["assignments"]) == 1
            assert counts["assignments"][0].assigned_token == "tok-details-1"
            assert counts["assignments"][0].is_confirmed is False
            assert counts["sessions"] == []

            # --- Remove user: the row and every participant-scoped table -----
            remove = await client.delete(
                f"{BASE_URL}/api/admin/studies/{study}/participants/{PARTICIPANT_ID}",
                auth=ADMIN_AUTH,
            )
            assert remove.status_code == 200, remove.text
            removed = remove.json()
            assert removed["deleted_assignments"] == 1

            counts = _participant_row_counts(study)
            assert counts["associations"] == 0
            assert counts["activities"] == []
            assert counts["assignments"] == []
            assert counts["sessions"] == []

            # The page for a participant who no longer exists is a plain 404...
            gone = await client.get(
                f"{BASE_URL}/admin/participant",
                params={
                    "study_name_short": study,
                    "participant_id": PARTICIPANT_ID,
                },
                auth=ADMIN_AUTH,
            )
            assert gone.status_code == 404

            # ... while the study and its task definition (with the token that
            # belongs to the study configuration) are untouched.
            with Session(engine) as db:
                study_row = db.exec(
                    select(Study).where(Study.name_short == study)
                ).one()
                assert db.exec(
                    select(DayLabel).where(DayLabel.study_id == study_row.id)
                ).all()
                assert db.exec(
                    select(StudyExternalTask).where(
                        StudyExternalTask.study_id == study_row.id
                    )
                ).all()
        finally:
            await client.delete(
                f"{BASE_URL}/api/admin/studies/{study}", auth=ADMIN_AUTH
            )
