"""Manual external-task completion from the admin portal.

A provider callback can be lost (server hiccup, provider retry not configured).
The participant then stays in the ``tasks`` stage with no way forward. The admin
participant detail page can mark the assignment complete, which is the state the
stage machine already reads. These tests pin that contract against the real API:

* a manual confirmation advances the participant to ``done`` once nothing else
  is owed, and records ``confirmation_source="admin"`` plus the admin username;
* confirming twice is idempotent;
* ``confirm-all`` completes every remaining task in one audited batch;
* a manual confirmation can be undone, but a provider callback never can - and a
  late provider callback upgrades a manual confirmation to ``"callback"``;
* a proxy child never receives a manual confirmation, because tasks belong to
  the parent.

Requires a running backend (see ``./test_backend_integration.sh``).
"""

import json
import os
import uuid

import httpx
import pytest

from trac_timeuse.settings import settings

BASE_SCHEME = os.getenv("TUD_BASE_SCHEME", "http://localhost:3000")
BASE_URL = f"{BASE_SCHEME}/{settings.rootpath.strip('/')}".rstrip("/")
ADMIN_AUTH = (settings.admin_username, settings.admin_password)

TASK_KEY = "survey"


def _activities_config() -> dict:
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


def _external_task(participant_id: str, *, task_level: int = 1) -> dict:
    return {
        "task_key": TASK_KEY,
        "task_level": task_level,
        "name": {"en": "Fill in the survey"},
        "description": {"en": "One short survey."},
        "confirmation_type": "callback",
        "outbound_tokens": [
            {
                "name": "survey_token",
                "by_participant": {participant_id: "tok-manual-1"},
            }
        ],
        "outbound_url": "https://example.org/s?token={survey_token}",
    }


async def _create_study(
    client: httpx.AsyncClient,
    participant_id: str,
    *,
    external_tasks: list[dict] | None = None,
) -> str:
    study_name_short = f"it_manual_{uuid.uuid4().hex[:8]}"
    study = {
        "name": f"Manual tasks {study_name_short}",
        "name_short": study_name_short,
        "description": "Integration test - manual external-task completion.",
        "day_labels": [
            {"name": "day1", "display_order": 0, "display_names": {"en": "Day 1"}}
        ],
        "study_participant_ids": [participant_id],
        "participant_id_policy": "as_supplied",
        "allow_unlisted_participants": False,
        "default_language": "en",
        "supported_languages": ["en"],
        "activities_json_data": {"en": _activities_config()},
        "data_collection_start": "2024-01-01T00:00:00Z",
        "data_collection_end": "2030-12-31T23:59:59Z",
        "require_diary_before_external_tasks": True,
        "external_tasks": external_tasks or [_external_task(participant_id)],
    }
    payload = {
        "mode": "create_only",
        "transaction_mode": "all_or_nothing",
        "studies": [study],
    }
    response = await client.post(
        f"{BASE_URL}/api/admin/studies/import-config",
        json=payload,
        auth=ADMIN_AUTH,
    )
    assert response.status_code == 200, response.text
    return study_name_short


def _participant_url(study: str, participant_id: str, suffix: str = "") -> str:
    return f"{BASE_URL}/api/studies/{study}/participants/{participant_id}{suffix}"


def _admin_task_url(study: str, participant_id: str, suffix: str) -> str:
    return (
        f"{BASE_URL}/api/admin/studies/{study}/participants/{participant_id}"
        f"/external-tasks/{suffix}"
    )


async def _submit_diary(
    client: httpx.AsyncClient, study: str, participant_id: str
) -> None:
    start = await client.post(_participant_url(study, participant_id, "/study/start"))
    assert start.status_code == 200, start.text

    activities = await client.post(
        _participant_url(study, participant_id, "/activities"),
        json={
            "items": [
                {
                    "client_uuid": str(uuid.uuid4()),
                    "activity_code": 100,
                    "activity_name": "Activity 100",
                    "category": "General",
                    "start_minutes": 480,
                    "end_minutes": 600,
                    "day_label_indexes": [0],
                }
            ]
        },
    )
    assert activities.status_code in (200, 201), activities.text

    submit = await client.post(_participant_url(study, participant_id, "/diary/submit"))
    assert submit.status_code == 200, submit.text
    assert submit.json()["stage"] == "tasks"


async def _stage(client: httpx.AsyncClient, study: str, participant_id: str) -> str:
    response = await client.get(
        f"{BASE_URL}/api/studies/{study}/study-config",
        params={"participant_id": participant_id, "lang": "en"},
    )
    assert response.status_code == 200, response.text
    return response.json()["stage"]


async def _participant_task(
    client: httpx.AsyncClient, study: str, participant_id: str
) -> dict:
    response = await client.get(
        f"{BASE_URL}/api/studies/{study}/study-config",
        params={"participant_id": participant_id, "lang": "en"},
    )
    assert response.status_code == 200, response.text
    tasks = response.json().get("external_tasks") or []
    return next(task for task in tasks if task["task_key"] == TASK_KEY)


async def _export_row(
    client: httpx.AsyncClient, study: str, participant_id: str
) -> dict:
    response = await client.get(
        f"{BASE_URL}/api/admin/export/{study}/participants",
        params={"format": "json"},
        auth=ADMIN_AUTH,
    )
    assert response.status_code == 200, response.text
    rows = response.json()["data"]
    return next(row for row in rows if row["participant_id"] == participant_id)


@pytest.mark.asyncio
async def test_manual_confirmation_advances_participant_and_is_idempotent():
    participant_id = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        study = await _create_study(client, participant_id)
        await _submit_diary(client, study, participant_id)
        assert await _stage(client, study, participant_id) == "tasks"

        details = await client.get(
            f"{BASE_URL}/admin/participant",
            params={"study_name_short": study, "participant_id": participant_id},
            auth=ADMIN_AUTH,
        )
        assert details.status_code == 200, details.text
        assert 'data-confirm-external-task="survey"' in details.text
        assert "Mark all remaining tasks complete" in details.text
        # The manual completion flow uses the styled dialog, not browser prompts.
        assert 'id="externalTaskModal"' in details.text
        assert 'id="externalTaskModalNote"' in details.text
        assert "window.prompt" not in details.text

        confirm_url = _admin_task_url(study, participant_id, f"{TASK_KEY}/confirm")
        first = await client.post(
            confirm_url,
            json={"note": "provider callback failed"},
            auth=ADMIN_AUTH,
        )
        assert first.status_code == 200, first.text
        first_data = first.json()
        assert first_data["is_confirmed"] is True
        assert first_data["already_confirmed"] is False
        assert first_data["confirmation_source"] == "admin"
        assert first_data["confirmed_by"] == settings.admin_username

        details_after = await client.get(
            f"{BASE_URL}/admin/participant",
            params={"study_name_short": study, "participant_id": participant_id},
            auth=ADMIN_AUTH,
        )
        assert details_after.status_code == 200, details_after.text
        assert "Undo manual completion" in details_after.text
        assert "manual" in details_after.text
        assert f"by {settings.admin_username}" in details_after.text
        assert "provider callback failed" in details_after.text

        assert (await _participant_task(client, study, participant_id))[
            "is_confirmed"
        ] is True
        assert await _stage(client, study, participant_id) == "done"

        second = await client.post(confirm_url, json={}, auth=ADMIN_AUTH)
        assert second.status_code == 200, second.text
        assert second.json()["already_confirmed"] is True
        assert second.json()["confirmed_at"] == first_data["confirmed_at"]

        row = await _export_row(client, study, participant_id)
        assert row[f"participant_task_{TASK_KEY}_confirmation_source"] == "admin"
        assert row[f"participant_task_{TASK_KEY}_confirmed_by"] == (
            settings.admin_username
        )


@pytest.mark.asyncio
async def test_manual_confirmation_can_be_undone_and_reopens_the_tasks_stage():
    participant_id = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        study = await _create_study(client, participant_id)
        await _submit_diary(client, study, participant_id)

        confirm_url = _admin_task_url(study, participant_id, f"{TASK_KEY}/confirm")
        confirmed = await client.post(confirm_url, json={}, auth=ADMIN_AUTH)
        assert confirmed.status_code == 200, confirmed.text
        assert await _stage(client, study, participant_id) == "done"

        undone = await client.post(
            _admin_task_url(study, participant_id, f"{TASK_KEY}/unconfirm"),
            auth=ADMIN_AUTH,
        )
        assert undone.status_code == 200, undone.text
        assert undone.json()["is_confirmed"] is False
        assert (await _participant_task(client, study, participant_id))[
            "is_confirmed"
        ] is False
        assert await _stage(client, study, participant_id) == "tasks"

        row = await _export_row(client, study, participant_id)
        assert row[f"participant_task_{TASK_KEY}_confirmation_source"] is None


@pytest.mark.asyncio
async def test_late_provider_callback_upgrades_manual_source_and_blocks_undo():
    participant_id = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        study = await _create_study(client, participant_id)
        await _submit_diary(client, study, participant_id)

        confirmed = await client.post(
            _admin_task_url(study, participant_id, f"{TASK_KEY}/confirm"),
            json={"note": "callback outage"},
            auth=ADMIN_AUTH,
        )
        assert confirmed.status_code == 200, confirmed.text
        assert confirmed.json()["confirmation_source"] == "admin"

        # The provider's callback arrives late. It is authoritative.
        callback = await client.post(
            _participant_url(study, participant_id, "/external-tasks/confirm"),
            json={"task_key": TASK_KEY, "assigned_token": "tok-manual-1"},
        )
        assert callback.status_code == 200, callback.text
        assert callback.json()["is_confirmed"] is True

        # The admin may no longer undo what the provider confirmed.
        refused = await client.post(
            _admin_task_url(study, participant_id, f"{TASK_KEY}/unconfirm"),
            auth=ADMIN_AUTH,
        )
        assert refused.status_code == 409, refused.text

        row = await _export_row(client, study, participant_id)
        assert row[f"participant_task_{TASK_KEY}_confirmation_source"] == "callback"
        # The manual recovery stays visible as an audit trace.
        assert row[f"participant_task_{TASK_KEY}_confirmed_by"] == (
            settings.admin_username
        )


@pytest.mark.asyncio
async def test_confirm_all_completes_every_remaining_task():
    participant_id = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        first_task = _external_task(participant_id, task_level=1)
        second_task = dict(first_task)
        second_task.update(
            task_key="followup",
            task_level=2,
            name={"en": "Follow-up survey"},
            outbound_tokens=[
                {
                    "name": "followup_token",
                    "by_participant": {participant_id: "tok-manual-2"},
                }
            ],
            outbound_url="https://example.org/f?token={followup_token}",
        )
        study = await _create_study(
            client, participant_id, external_tasks=[first_task, second_task]
        )
        await _submit_diary(client, study, participant_id)
        assert await _stage(client, study, participant_id) == "tasks"

        response = await client.post(
            _admin_task_url(study, participant_id, "confirm-all"),
            json={"note": "provider outage"},
            auth=ADMIN_AUTH,
        )
        assert response.status_code == 200, response.text
        data = response.json()
        assert data["confirmed_count"] == 2
        assert set(data["task_keys"]) == {"survey", "followup"}
        assert await _stage(client, study, participant_id) == "done"

        row = await _export_row(client, study, participant_id)
        for task_key in ("survey", "followup"):
            assert row[f"participant_task_{task_key}_confirmation_source"] == "admin"


@pytest.mark.asyncio
async def test_reset_data_clears_manual_confirmation_provenance():
    participant_id = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        study = await _create_study(client, participant_id)
        await _submit_diary(client, study, participant_id)

        confirmed = await client.post(
            _admin_task_url(study, participant_id, f"{TASK_KEY}/confirm"),
            json={"note": "recovered"},
            auth=ADMIN_AUTH,
        )
        assert confirmed.status_code == 200, confirmed.text

        reset = await client.delete(
            f"{BASE_URL}/api/admin/studies/{study}/participants/{participant_id}/data",
            auth=ADMIN_AUTH,
        )
        assert reset.status_code == 200, reset.text

        row = await _export_row(client, study, participant_id)
        assert row[f"participant_task_{TASK_KEY}_completed_at"] is None
        assert row[f"participant_task_{TASK_KEY}_confirmation_source"] is None
        assert row[f"participant_task_{TASK_KEY}_confirmed_by"] is None

        details = await client.get(
            f"{BASE_URL}/admin/participant",
            params={"study_name_short": study, "participant_id": participant_id},
            auth=ADMIN_AUTH,
        )
        assert details.status_code == 200, details.text
        assert 'data-confirm-external-task="survey"' in details.text
        assert "recovered" not in details.text


@pytest.mark.asyncio
async def test_manual_confirmation_refuses_a_proxy_child():
    name_short = f"it_manual_proxy_{uuid.uuid4().hex[:8]}"
    payload = {
        "studies": [
            {
                "name": f"Manual proxy {name_short}",
                "name_short": name_short,
                "report_mode": "proxy",
                "allow_unlisted_participants": False,
                "is_listed_publicly": False,
                "allow_skip_timeuse": True,
                "default_language": "en",
                "supported_languages": ["en"],
                "day_labels": [
                    {
                        "name": "day1",
                        "display_order": 0,
                        "display_names": {"en": "Day 1"},
                    }
                ],
                "participant_id_policy": "as_supplied",
                "study_participant_ids": [],
                "activities_json_data": {"en": _activities_config()},
                "data_collection_start": "2024-01-01T00:00:00Z",
                "data_collection_end": "2030-12-31T23:59:59Z",
                "external_tasks": [
                    {
                        "task_key": TASK_KEY,
                        "task_level": 1,
                        "name": {"en": "Fill in the survey"},
                        "confirmation_type": "callback",
                        "outbound_tokens": [
                            {"name": "survey_token", "by_participant": {}}
                        ],
                        "outbound_url": "https://example.org/s?token={survey_token}",
                    }
                ],
            }
        ]
    }
    async with httpx.AsyncClient() as client:
        created = await client.post(
            f"{BASE_URL}/api/admin/studies/create-from-files",
            auth=ADMIN_AUTH,
            data={"mode": "full_study_embedded"},
            files={
                "studies_config_file": (
                    "studies_config.json",
                    json.dumps(payload).encode("utf-8"),
                    "application/json",
                )
            },
        )
        assert created.status_code == 200, created.text

        roster = (
            "parent_id,subject_id,subject_name,latest_possible_submission_at\n"
            "p1,c1,Ada,2099-01-01T00:00:00+00:00\n"
        )
        upload = await client.post(
            f"{BASE_URL}/api/admin/studies/{name_short}/import-participants",
            auth=ADMIN_AUTH,
            files={"file": ("roster.csv", roster.encode("utf-8"), "text/csv")},
        )
        assert upload.status_code == 200, upload.text

        refused = await client.post(
            _admin_task_url(name_short, "c1", f"{TASK_KEY}/confirm"),
            json={},
            auth=ADMIN_AUTH,
        )
        assert refused.status_code == 400, refused.text
        assert "child" in refused.text.lower()
