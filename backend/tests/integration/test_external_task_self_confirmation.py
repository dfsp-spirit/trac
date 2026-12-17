"""Participant self-confirmation for callback tasks.

A provider callback can be lost even when both systems are configured
correctly. For a task that opts in, the participant may then confirm completion
themselves after opening the task and waiting the configured delay. The server
owns every rule: permission, diary lock, task-level lock, launch requirement and
delay. The result is recorded as ``confirmation_source="self_reported"`` so an
admin can tell it apart from a provider callback and undo it; a late provider
callback upgrades it to ``"callback"``.

Requires a running backend (see ``./test_backend_integration.sh``).
"""

import os
import uuid

import httpx
import pytest

from trac_timeuse.settings import settings

BASE_SCHEME = os.getenv("TUD_BASE_SCHEME", "http://localhost:3000")
BASE_URL = f"{BASE_SCHEME}/{settings.rootpath.strip('/')}".rstrip("/")
ADMIN_AUTH = (settings.admin_username, settings.admin_password)

TASK_KEY = "survey"
TOKEN = "tok-self-1"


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
                                "color": "#000000",
                                "childItems": [],
                            }
                        ],
                    }
                ],
            }
        },
    }


def _external_task(
    participant_id: str,
    *,
    allow_self_confirmation: bool = True,
    delay_minutes: int = 0,
    task_level: int = 1,
    confirmation_type: str = "callback",
) -> dict:
    return {
        "task_key": TASK_KEY,
        "task_level": task_level,
        "name": {"en": "Fill in the survey"},
        "description": {"en": "One short survey."},
        "confirmation_type": confirmation_type,
        "allow_self_confirmation": allow_self_confirmation,
        "self_confirmation_delay_minutes": delay_minutes,
        "outbound_tokens": [
            {"name": "survey_token", "by_participant": {participant_id: TOKEN}}
        ],
        "outbound_url": "https://example.org/s?token={survey_token}",
    }


async def _create_study(
    client: httpx.AsyncClient,
    participant_id: str,
    *,
    task: dict | None = None,
    require_diary_before_external_tasks: bool = True,
) -> str:
    study_name_short = f"it_self_{uuid.uuid4().hex[:8]}"
    study = {
        "name": f"Self-confirm tasks {study_name_short}",
        "name_short": study_name_short,
        "description": "Integration test - participant self-confirmation.",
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
        "require_diary_before_external_tasks": require_diary_before_external_tasks,
        "external_tasks": [task or _external_task(participant_id)],
    }
    response = await client.post(
        f"{BASE_URL}/api/admin/studies/import-config",
        json={
            "mode": "create_only",
            "transaction_mode": "all_or_nothing",
            "studies": [study],
        },
        auth=ADMIN_AUTH,
    )
    assert response.status_code == 200, response.text
    return study_name_short


def _participant_url(study: str, participant_id: str, suffix: str = "") -> str:
    return f"{BASE_URL}/api/studies/{study}/participants/{participant_id}{suffix}"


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
    submit = await client.post(
        _participant_url(study, participant_id, "/diary/submit")
    )
    assert submit.status_code == 200, submit.text
    assert submit.json()["stage"] == "tasks"


async def _study_config(client: httpx.AsyncClient, study: str, participant_id: str) -> dict:
    response = await client.get(
        f"{BASE_URL}/api/studies/{study}/study-config",
        params={"participant_id": participant_id, "lang": "en"},
    )
    assert response.status_code == 200, response.text
    return response.json()


async def _task(client: httpx.AsyncClient, study: str, participant_id: str) -> dict:
    config = await _study_config(client, study, participant_id)
    return next(t for t in config.get("external_tasks") or [] if t["task_key"] == TASK_KEY)


async def _launch(client: httpx.AsyncClient, study: str, participant_id: str) -> None:
    task = await _task(client, study, participant_id)
    launch_url = task["continuation_url"]
    assert launch_url
    if launch_url.startswith("/"):
        launch_url = f"{BASE_SCHEME}{launch_url}"
    response = await client.get(launch_url, follow_redirects=False)
    assert response.status_code in {302, 307}, response.text


def _self_confirm_url(study: str, participant_id: str) -> str:
    return _participant_url(
        study, participant_id, f"/external-tasks/{TASK_KEY}/self-confirm"
    )


def _admin_task_url(study: str, participant_id: str, suffix: str) -> str:
    return (
        f"{BASE_URL}/api/admin/studies/{study}/participants/{participant_id}"
        f"/external-tasks/{suffix}"
    )


async def _export_row(
    client: httpx.AsyncClient, study: str, participant_id: str
) -> dict:
    response = await client.get(
        f"{BASE_URL}/api/admin/export/{study}/participants",
        params={"format": "json"},
        auth=ADMIN_AUTH,
    )
    assert response.status_code == 200, response.text
    return next(
        row
        for row in response.json()["data"]
        if row["participant_id"] == participant_id
    )


@pytest.mark.asyncio
async def test_self_confirmation_requires_launch_then_records_and_can_be_undone():
    participant_id = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient(follow_redirects=False) as client:
        try:
            study = await _create_study(client, participant_id)
            await _submit_diary(client, study, participant_id)

            before_launch = await client.post(
                _self_confirm_url(study, participant_id),
                json={"confirmed": True},
            )
            assert before_launch.status_code == 409, before_launch.text
            assert "opened" in before_launch.json()["detail"]

            task = await _task(client, study, participant_id)
            assert task["allow_self_confirmation"] is True
            assert task["self_confirmation_delay_minutes"] == 0
            assert task["self_confirmation_available_at"] is None

            await _launch(client, study, participant_id)
            launched = await _task(client, study, participant_id)
            assert launched["launched_at"] is not None
            assert launched["self_confirmation_available_at"] is not None

            confirmed = await client.post(
                _self_confirm_url(study, participant_id),
                json={"confirmed": True},
            )
            assert confirmed.status_code == 200, confirmed.text
            data = confirmed.json()
            assert data["is_confirmed"] is True
            assert data["confirmation_source"] == "self_reported"
            assert data["confirmed_at"] is not None
            assert (await _study_config(client, study, participant_id))["stage"] == "done"

            again = await client.post(
                _self_confirm_url(study, participant_id),
                json={"confirmed": True},
            )
            assert again.status_code == 200, again.text
            assert again.json()["confirmation_source"] == "self_reported"

            row = await _export_row(client, study, participant_id)
            assert row[f"participant_task_{TASK_KEY}_confirmation_source"] == (
                "self_reported"
            )
            assert row[f"participant_task_{TASK_KEY}_confirmed_by"] is None

            details = await client.get(
                f"{BASE_URL}/admin/participant",
                params={"study_name_short": study, "participant_id": participant_id},
                auth=ADMIN_AUTH,
            )
            assert details.status_code == 200, details.text
            assert "self-reported" in details.text.lower()
            assert "Undo self-reported completion" in details.text

            undone = await client.post(
                _admin_task_url(study, participant_id, f"{TASK_KEY}/unconfirm"),
                auth=ADMIN_AUTH,
            )
            assert undone.status_code == 200, undone.text
            assert undone.json()["is_confirmed"] is False
            assert (await _study_config(client, study, participant_id))["stage"] == "tasks"
            row = await _export_row(client, study, participant_id)
            assert row[f"participant_task_{TASK_KEY}_confirmation_source"] is None
        finally:
            await client.delete(
                f"{BASE_URL}/api/admin/studies/{study}", auth=ADMIN_AUTH
            )


@pytest.mark.asyncio
async def test_self_confirmation_enforces_delay_and_task_opt_in():
    participant_id = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient(follow_redirects=False) as client:
        try:
            delayed_study = await _create_study(
                client,
                participant_id,
                task=_external_task(participant_id, delay_minutes=60),
            )
            await _submit_diary(client, delayed_study, participant_id)
            await _launch(client, delayed_study, participant_id)
            too_early = await client.post(
                _self_confirm_url(delayed_study, participant_id),
                json={"confirmed": True},
            )
            assert too_early.status_code == 409, too_early.text
            assert "not available yet" in too_early.json()["detail"]

            disallowed_study = await _create_study(
                client,
                participant_id,
                task=_external_task(participant_id, allow_self_confirmation=False),
            )
            await _submit_diary(client, disallowed_study, participant_id)
            await _launch(client, disallowed_study, participant_id)
            disallowed = await client.post(
                _self_confirm_url(disallowed_study, participant_id),
                json={"confirmed": True},
            )
            assert disallowed.status_code == 409, disallowed.text
            assert "not enabled" in disallowed.json()["detail"]

            page = await client.get(
                f"{BASE_URL}/admin/study/{delayed_study}", auth=ADMIN_AUTH
            )
            assert page.status_code == 200, page.text
            assert "Self-confirmation:</strong> allowed after 60 min" in page.text
        finally:
            await client.delete(
                f"{BASE_URL}/api/admin/studies/{delayed_study}", auth=ADMIN_AUTH
            )
            await client.delete(
                f"{BASE_URL}/api/admin/studies/{disallowed_study}", auth=ADMIN_AUTH
            )


@pytest.mark.asyncio
async def test_self_confirmation_requires_explicit_confirmation_and_diary():
    participant_id = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient(follow_redirects=False) as client:
        try:
            study = await _create_study(client, participant_id)
            not_started = await client.post(
                _self_confirm_url(study, participant_id),
                json={"confirmed": True},
            )
            assert not_started.status_code == 409, not_started.text
            assert "diary" in not_started.json()["detail"].lower()

            await _submit_diary(client, study, participant_id)
            await _launch(client, study, participant_id)
            not_explicit = await client.post(
                _self_confirm_url(study, participant_id),
                json={"confirmed": False},
            )
            assert not_explicit.status_code == 400, not_explicit.text
            assert "Explicit confirmation" in not_explicit.json()["detail"]
        finally:
            await client.delete(
                f"{BASE_URL}/api/admin/studies/{study}", auth=ADMIN_AUTH
            )


@pytest.mark.asyncio
async def test_late_provider_callback_upgrades_self_report_and_blocks_undo():
    participant_id = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient(follow_redirects=False) as client:
        try:
            study = await _create_study(client, participant_id)
            await _submit_diary(client, study, participant_id)
            await _launch(client, study, participant_id)

            self_confirmed = await client.post(
                _self_confirm_url(study, participant_id),
                json={"confirmed": True},
            )
            assert self_confirmed.status_code == 200, self_confirmed.text
            assert self_confirmed.json()["confirmation_source"] == "self_reported"

            callback = await client.post(
                _participant_url(study, participant_id, "/external-tasks/confirm"),
                json={"task_key": TASK_KEY, "assigned_token": TOKEN},
            )
            assert callback.status_code == 200, callback.text
            assert callback.json()["is_confirmed"] is True

            refused = await client.post(
                _admin_task_url(study, participant_id, f"{TASK_KEY}/unconfirm"),
                auth=ADMIN_AUTH,
            )
            assert refused.status_code == 409, refused.text

            row = await _export_row(client, study, participant_id)
            assert row[f"participant_task_{TASK_KEY}_confirmation_source"] == "callback"
        finally:
            await client.delete(
                f"{BASE_URL}/api/admin/studies/{study}", auth=ADMIN_AUTH
            )
