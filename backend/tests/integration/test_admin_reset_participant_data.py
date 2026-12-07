import os
import uuid

import httpx
import pytest
from sqlmodel import Session, select

from trac_timeuse.database import engine
from trac_timeuse.models import Study, StudyParticipant
from trac_timeuse.settings import settings


BASE_SCHEME = os.getenv("TUD_BASE_SCHEME", "http://localhost:3000")
BASE_URL = f"{BASE_SCHEME}/{settings.rootpath.strip('/')}".rstrip("/")
ADMIN_AUTH = (settings.admin_username, settings.admin_password)


async def _get_first_activity_selection(
    client: httpx.AsyncClient, study_name_short: str
):
    cfg_response = await client.get(
        f"{BASE_URL}/api/studies/{study_name_short}/activities-config"
    )
    assert cfg_response.status_code == 200
    cfg = cfg_response.json()

    timeline_cfg = cfg.get("timeline") or {}
    for timeline_key, timeline_value in timeline_cfg.items():
        categories = timeline_value.get("categories") or []
        for category in categories:
            category_name = category.get("name")
            activities = category.get("activities") or []
            for activity in activities:
                activity_name = activity.get("name")
                activity_code = activity.get("code")
                if not activity_name:
                    continue
                return {
                    "timeline_key": timeline_key,
                    "timeline_mode": timeline_value.get("mode") or "single-choice",
                    "category_name": category_name,
                    "activity_name": activity_name,
                    "activity_code": activity_code,
                }

    raise AssertionError("Could not find any selectable activity in activities-config")


@pytest.mark.asyncio
async def test_admin_reset_participant_data_endpoint_resets_submission_and_flags():
    study_name_short = "default"
    participant_id = f"it_reset_{uuid.uuid4().hex[:8]}"

    async with httpx.AsyncClient() as client:
        assign_response = await client.post(
            f"{BASE_URL}/api/admin/studies/{study_name_short}/assign-participants",
            json={"participant_ids": [participant_id]},
            auth=ADMIN_AUTH,
        )
        assert assign_response.status_code == 200

        consent_response = await client.post(
            f"{BASE_URL}/api/studies/{study_name_short}/participants/{participant_id}/consent",
            json={"consent_given": True},
        )
        assert consent_response.status_code == 200

        instructions_response = await client.post(
            f"{BASE_URL}/api/studies/{study_name_short}/participants/{participant_id}/instructions/complete",
            json={"completed": True},
        )
        assert instructions_response.status_code == 200

        study_cfg_response = await client.get(
            f"{BASE_URL}/api/studies/{study_name_short}/study-config",
            params={"participant_id": participant_id},
        )
        assert study_cfg_response.status_code == 200
        study_cfg = study_cfg_response.json()
        day_label_names = [day_label["name"] for day_label in study_cfg["day_labels"]]
        assert day_label_names

        selection = await _get_first_activity_selection(client, study_name_short)

        # Every study day needs data before the study can be submitted.
        submit_response = await client.post(
            f"{BASE_URL}/api/studies/{study_name_short}/participants/{participant_id}/activities",
            json={
                "items": [
                    {
                        "timeline_key": selection["timeline_key"],
                        "activity_code": selection["activity_code"],
                        "activity_name": selection["activity_name"],
                        "category": selection["category_name"],
                        "start_minutes": 0,
                        "end_minutes": 10,
                        "day_label_indexes": list(range(len(day_label_names))),
                    }
                ]
            },
        )
        assert submit_response.status_code == 201

        # Submit the study: without a reset the participant would stay submitted
        # and the frontend would keep redirecting them away from the diary.
        study_submit_response = await client.post(
            f"{BASE_URL}/api/studies/{study_name_short}/participants/{participant_id}/diary/submit",
        )
        assert study_submit_response.status_code == 200

        cfg_before_reset_response = await client.get(
            f"{BASE_URL}/api/studies/{study_name_short}/study-config",
            params={"participant_id": participant_id},
        )
        assert cfg_before_reset_response.status_code == 200
        cfg_before_reset = cfg_before_reset_response.json()
        assert cfg_before_reset["instructions_completed"] is True
        assert cfg_before_reset["consent_given"] is True
        assert cfg_before_reset["participant_has_completed_study"] is True
        assert cfg_before_reset["study_submitted_at"] is not None

        # Seed the per-participant state the reset must also clear: a browser
        # snapshot and a skip reason. The study may not collect browser data,
        # but old rows can still exist (e.g. after the flag was turned off), and
        # a reset must not leave either behind.
        with Session(engine) as db:
            study = db.exec(
                select(Study).where(Study.name_short == study_name_short)
            ).one()
            association = db.exec(
                select(StudyParticipant).where(
                    StudyParticipant.study_id == study.id,
                    StudyParticipant.participant_id == participant_id,
                )
            ).one()
            association.client_info = {"user_agent": "it-reset-agent"}
            association.client_info_captured_at = association.created_at
            association.skipped_at = association.created_at
            association.skip_reason_code = "no_time_and_effort"
            association.skip_note = "seeded for the reset test"
            assert association.consent_text_revision is not None
            db.add(association)
            db.commit()

        reset_response = await client.delete(
            f"{BASE_URL}/api/admin/studies/{study_name_short}/participants/{participant_id}/data",
            auth=ADMIN_AUTH,
        )
        assert reset_response.status_code == 200
        reset_data = reset_response.json()
        assert reset_data["study_name_short"] == study_name_short
        assert reset_data["participant_id"] == participant_id
        assert reset_data["deleted_activity_rows"] >= 1
        assert "reset_external_task_assignment_rows" in reset_data
        assert reset_data["association_reset"] is True
        assert reset_data["submission_reset"] is True
        assert reset_data["client_info_cleared"] is True
        assert reset_data["skip_state_cleared"] is True

        with Session(engine) as db:
            association = db.exec(
                select(StudyParticipant).where(
                    StudyParticipant.participant_id == participant_id
                )
            ).one()
            assert association.client_info is None
            assert association.client_info_captured_at is None
            assert association.consent_text_revision is None
            assert association.skipped_at is None
            assert association.skip_reason_code is None
            assert association.skip_note is None

        activities_after_reset_response = await client.get(
            f"{BASE_URL}/api/studies/{study_name_short}/participants/{participant_id}/diary",
        )
        assert activities_after_reset_response.status_code == 200
        activities_after_reset = activities_after_reset_response.json()
        assert activities_after_reset["activities"] == []

        cfg_after_reset_response = await client.get(
            f"{BASE_URL}/api/studies/{study_name_short}/study-config",
            params={"participant_id": participant_id},
        )
        assert cfg_after_reset_response.status_code == 200
        cfg_after_reset = cfg_after_reset_response.json()
        assert cfg_after_reset["instructions_completed"] is False
        assert cfg_after_reset["consent_given"] is None
        assert cfg_after_reset["participant_has_completed_study"] is False
        assert cfg_after_reset["study_submitted_at"] is None

        # Resetting again is idempotent and reports that there was no
        # submission left to clear.
        second_reset_response = await client.delete(
            f"{BASE_URL}/api/admin/studies/{study_name_short}/participants/{participant_id}/data",
            auth=ADMIN_AUTH,
        )
        assert second_reset_response.status_code == 200
        second_reset_data = second_reset_response.json()
        assert second_reset_data["deleted_activity_rows"] == 0
        assert second_reset_data["submission_reset"] is False
        assert second_reset_data["client_info_cleared"] is False
        assert second_reset_data["skip_state_cleared"] is False
