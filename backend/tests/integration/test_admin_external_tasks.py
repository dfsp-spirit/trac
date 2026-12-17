"""Runtime management of external task definitions in the admin study page.

Requires a running backend (see ``./test_backend_integration.sh``)::

    TUD_BASE_SCHEME=http://localhost:3000 uv run pytest \
        tests/integration/test_admin_external_tasks.py

The definition editor lives once, on the study detail page; participant
management only links to it. These tests cover the three admin operations
(add, edit URL, delete) and the open-study token mode.
"""

import json
import os
import re
import uuid
from pathlib import Path

import httpx
import pytest

from trac_timeuse.settings import settings

BASE_SCHEME = os.getenv("TUD_BASE_SCHEME", "http://localhost:3000")
BASE_URL = f"{BASE_SCHEME}/{settings.rootpath.strip('/')}".rstrip("/")
ADMIN_AUTH = (settings.admin_username, settings.admin_password)


def _load_activities_template() -> dict:
    backend_root = Path(__file__).resolve().parents[2]
    return json.loads(
        (backend_root / "activities_default.json").read_text(encoding="utf-8")
    )


def _study_payload(name_short: str, *, open_study: bool) -> dict:
    return {
        "mode": "create_only",
        "transaction_mode": "all_or_nothing",
        "studies": [
            {
                "name": f"External Task Test {name_short}",
                "name_short": name_short,
                "description": "Integration test study for runtime external tasks",
                "day_labels": [
                    {
                        "name": "monday",
                        "display_order": 0,
                        "display_names": {"en": "Monday"},
                    }
                ],
                "study_participant_ids": [] if open_study else ["et_p1"],
                "participant_id_policy": ("alias" if open_study else "as_supplied"),
                "allow_unlisted_participants": open_study,
                "default_language": "en",
                "supported_languages": ["en"],
                "activities_json_data": {"en": _load_activities_template()},
                "data_collection_start": "2024-01-01T00:00:00Z",
                "data_collection_end": "2028-12-31T23:59:59Z",
            }
        ],
    }


@pytest.fixture
def external_task_studies():
    suffix = uuid.uuid4().hex[:8]
    closed_study = f"it_et_closed_{suffix}"
    open_study = f"it_et_open_{suffix}"

    with httpx.Client(timeout=60.0) as client:
        for name_short, is_open in ((closed_study, False), (open_study, True)):
            response = client.post(
                f"{BASE_URL}/api/admin/studies/import-config",
                json=_study_payload(name_short, open_study=is_open),
                auth=ADMIN_AUTH,
            )
            assert response.status_code == 200, response.text
            assert response.json()["summary"]["created"] == 1, response.text

    try:
        yield {"closed": closed_study, "open": open_study}
    finally:
        with httpx.Client(timeout=60.0) as client:
            for name_short in (open_study, closed_study):
                response = client.delete(
                    f"{BASE_URL}/api/admin/studies/{name_short}", auth=ADMIN_AUTH
                )
                assert response.status_code in (200, 404), response.text


def test_closed_study_external_task_definition_crud(external_task_studies):
    study = external_task_studies["closed"]
    tasks_url = f"{BASE_URL}/api/admin/studies/{study}/external-tasks"
    task_url = f"{tasks_url}/payment"

    with httpx.Client(timeout=60.0) as client:
        created = client.post(
            tasks_url,
            json={
                "task_key": "payment",
                "name": "Payment survey",
                "outbound_url": "https://example.org/s?token={token}",
                "task_level": 1,
                "confirmation_type": "none",
            },
            auth=ADMIN_AUTH,
        )
        assert created.status_code == 201, created.text
        assert created.json()["token_mode"] == "by_participant"
        assert created.json()["token_group_name"] == "token"

        # The key is unique per study.
        duplicate = client.post(
            tasks_url,
            json={
                "task_key": "payment",
                "name": "Another payment",
                "outbound_url": "https://example.org/s?token={token}",
            },
            auth=ADMIN_AUTH,
        )
        assert duplicate.status_code == 409, duplicate.text

        # The config-file validator stays authoritative at runtime.
        invalid = client.post(
            tasks_url,
            json={
                "task_key": "broken",
                "name": "Broken",
                "outbound_url": "https://example.org/s?pid={participant_id}",
            },
            auth=ADMIN_AUTH,
        )
        assert invalid.status_code == 400, invalid.text

        # A closed-study task starts empty; the existing CSV import fills it.
        imported = client.post(
            f"{BASE_URL}/api/admin/studies/{study}/import-external-tokens",
            files={
                "file": (
                    "tokens.csv",
                    b"pid,payment\net_p1,tok-payment-1\n",
                    "text/csv",
                )
            },
            auth=ADMIN_AUTH,
        )
        assert imported.status_code == 200, imported.text

        page = client.get(f"{BASE_URL}/admin/study/{study}", auth=ADMIN_AUTH)
        assert page.status_code == 200, page.text
        assert "Add external task" in page.text
        assert "Payment survey" in page.text
        assert "Assigned tokens:</strong> 1" in page.text
        assert "Delete task" in page.text

        new_url = "https://example.org/v2?token={token}"
        updated = client.patch(
            task_url, json={"outbound_url": new_url}, auth=ADMIN_AUTH
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["outbound_url"] == new_url

        page_after_edit = client.get(f"{BASE_URL}/admin/study/{study}", auth=ADMIN_AUTH)
        assert new_url in page_after_edit.text

        deleted = client.delete(task_url, auth=ADMIN_AUTH)
        assert deleted.status_code == 200, deleted.text
        assert deleted.json()["deleted_assignments"] == 1
        assert deleted.json()["deleted_confirmed_assignments"] == 0
        assert deleted.json()["deleted_pool_tokens"] == 0

        page_after_delete = client.get(
            f"{BASE_URL}/admin/study/{study}", auth=ADMIN_AUTH
        )
        assert f'id="et-card-{study}-payment"' not in page_after_delete.text
        assert client.delete(task_url, auth=ADMIN_AUTH).status_code == 404


def test_study_page_shows_only_a_token_preview(external_task_studies):
    """The task tab is a configuration overview, not the token list.

    A study with hundreds of participants has one assignment per participant,
    and the same tokens are listed on Participant Management. Rendering all of
    them made the tab enormous, so the study page shows the first ten, keeps the
    exact count, and points at the complete list.
    """
    study = external_task_studies["closed"]
    tasks_url = f"{BASE_URL}/api/admin/studies/{study}/external-tasks"

    # Twelve participants, so the preview has to cut two rows away.
    csv_rows = "".join(f"prev_p{n:02d},tok-{n:02d}\n" for n in range(12))

    with httpx.Client(timeout=60.0) as client:
        created = client.post(
            tasks_url,
            json={
                "task_key": "preview",
                "name": "Preview survey",
                "outbound_url": "https://example.org/p?token={token}",
                "task_level": 1,
                "confirmation_type": "none",
            },
            auth=ADMIN_AUTH,
        )
        assert created.status_code == 201, created.text

        imported = client.post(
            f"{BASE_URL}/api/admin/studies/{study}/import-external-tokens",
            files={
                "file": (
                    "tokens.csv",
                    f"pid,preview\n{csv_rows}".encode(),
                    "text/csv",
                )
            },
            auth=ADMIN_AUTH,
        )
        assert imported.status_code == 200, imported.text

        page = client.get(f"{BASE_URL}/admin/study/{study}", auth=ADMIN_AUTH)

    assert page.status_code == 200, page.text

    # The first ten assignments are shown, the last two are not.
    for index in range(10):
        assert f"tok-{index:02d}" in page.text, index
    for index in (10, 11):
        assert f"tok-{index:02d}" not in page.text, index

    # The count is the truth, not the preview length, and the page says so.
    assert "Assigned tokens:</strong> 12" in page.text
    flat = re.sub(r"\s+", " ", page.text)
    assert "Showing the first 10 of 12 assigned tokens." in flat
    assert "#pm-tokens" in page.text


def test_open_study_task_uses_pool_and_is_linked_from_tokens_tab(
    external_task_studies,
):
    study = external_task_studies["open"]
    tasks_url = f"{BASE_URL}/api/admin/studies/{study}/external-tasks"

    with httpx.Client(timeout=60.0) as client:
        created = client.post(
            tasks_url,
            json={
                "task_key": "survey",
                "name": "Survey",
                "outbound_url": "https://example.org/survey?token={token}",
            },
            auth=ADMIN_AUTH,
        )
        assert created.status_code == 201, created.text
        assert created.json()["token_mode"] == "open_pool"

        exported = client.get(
            f"{BASE_URL}/api/admin/export/studies-runtime-config",
            params={"study_name": study},
            auth=ADMIN_AUTH,
        )
        assert exported.status_code == 200, exported.text
        exported_task = exported.json()["studies_config"]["studies"][0][
            "external_tasks"
        ][0]
        assert exported_task["task_key"] == "survey"
        assert exported_task["outbound_tokens"][0]["open_pool"] == []

        # Definitions are edited only on the study page; the token tab links there.
        tokens_page = client.get(
            f"{BASE_URL}/admin/participant-management",
            params={"study_name_short": study},
            auth=ADMIN_AUTH,
        )
        assert tokens_page.status_code == 200, tokens_page.text
        assert f"/admin/study/{study}#externaltasks-{study}" in tokens_page.text, (
            "participant management should link to the single task editor"
        )
        assert "Manage external task definitions" in tokens_page.text


def test_external_task_self_confirmation_config_and_validation(external_task_studies):
    study = external_task_studies["closed"]
    tasks_url = f"{BASE_URL}/api/admin/studies/{study}/external-tasks"
    task_url = f"{tasks_url}/survey"

    with httpx.Client(timeout=60.0) as client:
        created = client.post(
            tasks_url,
            json={
                "task_key": "survey",
                "name": "Survey",
                "outbound_url": "https://example.org/s?token={token}",
                "task_level": 1,
                "confirmation_type": "callback",
                "allow_self_confirmation": True,
                "self_confirmation_delay_minutes": 12,
            },
            auth=ADMIN_AUTH,
        )
        assert created.status_code == 201, created.text
        assert created.json()["allow_self_confirmation"] is True
        assert created.json()["self_confirmation_delay_minutes"] == 12

        page = client.get(f"{BASE_URL}/admin/study/{study}", auth=ADMIN_AUTH)
        assert page.status_code == 200, page.text
        assert "Self-confirmation:</strong> allowed after 12 min" in page.text

        updated = client.patch(
            task_url,
            json={
                "allow_self_confirmation": True,
                "self_confirmation_delay_minutes": 0,
            },
            auth=ADMIN_AUTH,
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["allow_self_confirmation"] is True
        assert updated.json()["self_confirmation_delay_minutes"] == 0

        # Switching to "none" while self-confirmation is still enabled is refused.
        inconsistent = client.patch(
            task_url,
            json={"confirmation_type": "none"},
            auth=ADMIN_AUTH,
        )
        assert inconsistent.status_code == 400, inconsistent.text

        switched = client.patch(
            task_url,
            json={
                "confirmation_type": "none",
                "allow_self_confirmation": False,
            },
            auth=ADMIN_AUTH,
        )
        assert switched.status_code == 200, switched.text
        assert switched.json()["confirmation_type"] == "none"
        assert switched.json()["allow_self_confirmation"] is False

        invalid_create = client.post(
            tasks_url,
            json={
                "task_key": "manual_only",
                "name": "Manual only",
                "outbound_url": "https://example.org/m?token={token}",
                "confirmation_type": "none",
                "allow_self_confirmation": True,
            },
            auth=ADMIN_AUTH,
        )
        assert invalid_create.status_code == 400, invalid_create.text
