"""Inline questionnaire tasks: config, participant flow, export and recovery.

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

TASK_KEY = "short_feedback"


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


def _inline_task() -> dict:
    return {
        "task_key": TASK_KEY,
        "task_type": "inline_questionnaire",
        "name": {"en": "Short questions"},
        "description": {"en": "A few questions after the diary."},
        "task_level": 1,
        "sections": [
            {
                "title": {"en": "About you"},
                "questions": [
                    {
                        "question_key": "age",
                        "type": "number",
                        "text": {"en": "Your age"},
                        "required": True,
                        "min": 18,
                        "max": 120,
                    },
                    {
                        "question_key": "education",
                        "type": "single_choice",
                        "text": {"en": "Highest education"},
                        "required": True,
                        "options": [
                            {"key": "school", "label": {"en": "School"}},
                            {"key": "university", "label": {"en": "University"}},
                        ],
                    },
                ],
            },
            {
                "title": {"en": "Feedback"},
                "questions": [
                    {
                        "question_key": "clarity",
                        "type": "scale_5",
                        "text": {"en": "The instructions were clear"},
                        "required": True,
                        "labels": {"1": {"en": "Disagree"}, "5": {"en": "Agree"}},
                    },
                    {
                        "question_key": "improve",
                        "type": "text",
                        "text": {"en": "What should we improve?"},
                        "required": False,
                        "max_length": 500,
                    },
                ],
            },
        ],
    }


async def _create_study(
    client: httpx.AsyncClient,
    participant_id: str,
    *,
    open_study: bool = False,
) -> str:
    study_name_short = f"it_inline_{uuid.uuid4().hex[:8]}"
    study = {
        "name": f"Inline tasks {study_name_short}",
        "name_short": study_name_short,
        "description": "Integration test - inline questionnaire tasks.",
        "day_labels": [
            {"name": "day1", "display_order": 0, "display_names": {"en": "Day 1"}}
        ],
        "study_participant_ids": [] if open_study else [participant_id],
        "participant_id_policy": "alias" if open_study else "as_supplied",
        "allow_unlisted_participants": open_study,
        "default_language": "en",
        "supported_languages": ["en"],
        "activities_json_data": {"en": _activities_config()},
        "data_collection_start": "2024-01-01T00:00:00Z",
        "data_collection_end": "2030-12-31T23:59:59Z",
        "require_diary_before_external_tasks": True,
        "external_tasks": [_inline_task()],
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


async def _study_config(
    client: httpx.AsyncClient, study: str, participant_id: str
) -> dict:
    response = await client.get(
        f"{BASE_URL}/api/studies/{study}/study-config",
        params={"participant_id": participant_id, "lang": "en"},
    )
    assert response.status_code == 200, response.text
    return response.json()


async def _inline_task_payload(
    client: httpx.AsyncClient, study: str, participant_id: str
) -> dict:
    config = await _study_config(client, study, participant_id)
    return next(
        task for task in config.get("external_tasks") or [] if task["task_key"] == TASK_KEY
    )


async def _submit_inline(
    client: httpx.AsyncClient, study: str, participant_id: str, answers: dict
) -> httpx.Response:
    return await client.post(
        _participant_url(study, participant_id, f"/inline-tasks/{TASK_KEY}/submit"),
        json={"answers": answers},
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
async def test_inline_questionnaire_closed_study_flow():
    participant_id = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient(follow_redirects=False) as client:
        study = await _create_study(client, participant_id)
        try:
            await _submit_diary(client, study, participant_id)

            task = await _inline_task_payload(client, study, participant_id)
            assert task["task_type"] == "inline_questionnaire"
            assert task["assigned_token"] is None
            assert task["continuation_url"] == ""
            assert [section["title"] for section in task["sections"]] == [
                "About you",
                "Feedback",
            ]
            assert task["sections"][0]["questions"][0]["min"] == 18
            assert task["sections"][0]["questions"][1]["options"] == [
                {"key": "school", "label": "School"},
                {"key": "university", "label": "University"},
            ]
            assert task["sections"][1]["questions"][0]["labels"] == {
                "1": "Disagree",
                "5": "Agree",
            }

            missing = await _submit_inline(client, study, participant_id, {})
            assert missing.status_code == 400, missing.text
            assert "required" in missing.json()["detail"]

            invalid = await _submit_inline(
                client,
                study,
                participant_id,
                {"age": "old", "education": "school", "clarity": 4},
            )
            assert invalid.status_code == 400, invalid.text

            submitted = await _submit_inline(
                client,
                study,
                participant_id,
                {
                    "age": 34,
                    "education": "university",
                    "clarity": 4,
                    "improve": "More space",
                },
            )
            assert submitted.status_code == 200, submitted.text
            body = submitted.json()
            assert body["is_confirmed"] is True
            assert body["confirmation_source"] == "inline"
            assert body["confirmed_at"] is not None

            config = await _study_config(client, study, participant_id)
            assert config["stage"] == "done"
            confirmed_task = next(
                item for item in config["external_tasks"] if item["task_key"] == TASK_KEY
            )
            assert confirmed_task["is_confirmed"] is True

            again = await _submit_inline(
                client,
                study,
                participant_id,
                {"age": 35, "education": "school", "clarity": 2},
            )
            assert again.status_code == 409, again.text

            row = await _export_row(client, study, participant_id)
            assert row[f"participant_task_{TASK_KEY}_confirmation_source"] == "inline"
            assert row[f"participant_task_{TASK_KEY}_answer_age"] == 34
            assert row[f"participant_task_{TASK_KEY}_answer_education"] == "university"
            assert row[f"participant_task_{TASK_KEY}_answer_clarity"] == 4
            assert row[f"participant_task_{TASK_KEY}_answer_improve"] == "More space"

            # External-link-only endpoints reject inline tasks.
            launch = await client.get(
                _participant_url(
                    study, participant_id, f"/external-tasks/{TASK_KEY}/launch"
                )
            )
            assert launch.status_code == 400, launch.text
            callback = await client.post(
                _participant_url(study, participant_id, "/external-tasks/confirm"),
                json={"task_key": TASK_KEY, "assigned_token": "x"},
            )
            assert callback.status_code == 404, callback.text

            # The runtime config export round-trips the inline definition.
            runtime_export = await client.get(
                f"{BASE_URL}/api/admin/export/studies-runtime-config",
                params={"study_name": study},
                auth=ADMIN_AUTH,
            )
            assert runtime_export.status_code == 200, runtime_export.text
            exported_study = runtime_export.json()["studies_config"]["studies"][0]
            exported_task = exported_study["external_tasks"][0]
            assert exported_task["task_type"] == "inline_questionnaire"
            assert len(exported_task["sections"]) == 2
            assert "outbound_tokens" not in exported_task
            assert "outbound_url" not in exported_task

            # The admin participant page hides the internal token and offers undo.
            detail = await client.get(
                f"{BASE_URL}/admin/participant",
                params={"study_name_short": study, "participant_id": participant_id},
                auth=ADMIN_AUTH,
            )
            assert detail.status_code == 200, detail.text
            assert "inline" in detail.text.lower()
            assert "Undo submission (deletes answers)" in detail.text
            assert "internal" in detail.text

            undone = await client.post(
                f"{BASE_URL}/api/admin/studies/{study}/participants/{participant_id}"
                f"/external-tasks/{TASK_KEY}/unconfirm",
                auth=ADMIN_AUTH,
            )
            assert undone.status_code == 200, undone.text
            row_after_undo = await _export_row(client, study, participant_id)
            assert row_after_undo[f"participant_task_{TASK_KEY}_answer_age"] is None
            assert (
                row_after_undo[f"participant_task_{TASK_KEY}_confirmation_source"] is None
            )

            resubmitted = await _submit_inline(
                client,
                study,
                participant_id,
                {"age": 35, "education": "school", "clarity": 2},
            )
            assert resubmitted.status_code == 200, resubmitted.text

            # Runtime admin creation seeds assignments for existing participants
            # and exposes the task to the participant.
            tasks_url = f"{BASE_URL}/api/admin/studies/{study}/external-tasks"
            created = await client.post(
                tasks_url,
                json={
                    "task_key": "admin_inline",
                    "task_type": "inline_questionnaire",
                    "name": "Admin inline",
                    "task_level": 1,
                    "sections": [
                        {
                            "title": {"en": "One question"},
                            "questions": [
                                {
                                    "question_key": "note",
                                    "type": "text",
                                    "text": {"en": "Anything to add?"},
                                }
                            ],
                        }
                    ],
                },
                auth=ADMIN_AUTH,
            )
            assert created.status_code == 201, created.text
            assert created.json()["task_type"] == "inline_questionnaire"
            assert created.json()["token_mode"] == "internal"

            config = await _study_config(client, study, participant_id)
            admin_task = next(
                item
                for item in config["external_tasks"]
                if item["task_key"] == "admin_inline"
            )
            assert admin_task["is_confirmed"] is False
            assert admin_task["sections"][0]["questions"][0]["question_key"] == "note"

            admin_page = await client.get(
                f"{BASE_URL}/admin/study/{study}", auth=ADMIN_AUTH
            )
            assert admin_page.status_code == 200, admin_page.text
            assert "Inline questionnaire" in admin_page.text
            assert "Questions:" in admin_page.text
            assert 'id="etTaskType"' in admin_page.text

            rejected = await client.post(
                tasks_url,
                json={
                    "task_key": "broken_inline",
                    "task_type": "inline_questionnaire",
                    "name": "Broken",
                    "sections": [
                        {
                            "title": {"en": "Section"},
                            "questions": [
                                {
                                    "question_key": "note",
                                    "type": "text",
                                    "text": {"en": "Anything?"},
                                }
                            ],
                        }
                    ],
                    "outbound_url": "https://example.org/s?token={token}",
                },
                auth=ADMIN_AUTH,
            )
            assert rejected.status_code == 400, rejected.text
            assert "does not use outbound_url" in rejected.json()["detail"]

            renamed = await client.patch(
                f"{tasks_url}/admin_inline",
                json={"name": "Renamed inline"},
                auth=ADMIN_AUTH,
            )
            assert renamed.status_code == 200, renamed.text
            assert renamed.json()["name"] == "Renamed inline"

            forbidden_update = await client.patch(
                f"{tasks_url}/admin_inline",
                json={"allow_self_confirmation": True},
                auth=ADMIN_AUTH,
            )
            assert forbidden_update.status_code == 400, forbidden_update.text

            deleted_task = await client.delete(
                f"{tasks_url}/admin_inline", auth=ADMIN_AUTH
            )
            assert deleted_task.status_code == 200, deleted_task.text
        finally:
            cleanup = await client.delete(
                f"{BASE_URL}/api/admin/studies/{study}", auth=ADMIN_AUTH
            )
            assert cleanup.status_code in (200, 404), cleanup.text


@pytest.mark.asyncio
async def test_inline_questionnaire_open_study_creates_assignment_on_submit():
    participant_id = f"open_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient(follow_redirects=False) as client:
        study = await _create_study(client, participant_id, open_study=True)
        try:
            await _submit_diary(client, study, participant_id)

            # An open study has no pre-created assignments; the task is still
            # offered and gets its generated identity when the participant submits.
            task = await _inline_task_payload(client, study, participant_id)
            assert task["is_confirmed"] is False
            assert task["assigned_token"] is None
            assert len(task["sections"]) == 2

            submitted = await _submit_inline(
                client,
                study,
                participant_id,
                {"age": 28, "education": "university", "clarity": 5},
            )
            assert submitted.status_code == 200, submitted.text
            assert submitted.json()["confirmation_source"] == "inline"
            config = await _study_config(client, study, participant_id)
            assert config["stage"] == "done"
        finally:
            cleanup = await client.delete(
                f"{BASE_URL}/api/admin/studies/{study}", auth=ADMIN_AUTH
            )
            assert cleanup.status_code in (200, 404), cleanup.text
