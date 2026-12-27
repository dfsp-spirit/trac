"""The study statistics page renders aggregates, never participant ids."""

import json
import os
import uuid
from pathlib import Path

import httpx
import pytest

from trac_timeuse.settings import settings


BASE_SCHEME = os.getenv("TUD_BASE_SCHEME", "http://localhost:3000")
BASE_URL = f"{BASE_SCHEME}/{settings.rootpath.strip('/')}".rstrip("/")
ADMIN_AUTH = (settings.admin_username, settings.admin_password)
IPHONE_UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Mobile/15E148 "
    "Safari/604.1"
)
SAMSUNG_UA = (
    "Mozilla/5.0 (Linux; Android 14; SM-A525F) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
)


def _all_activity_names(cfg: dict) -> list:
    names = []
    for timeline_cfg in cfg["timeline"].values():
        for category_cfg in timeline_cfg["categories"]:
            for activity in category_cfg["activities"]:
                names.append(activity["name"])
    return names


def _load_activities_template() -> dict:
    backend_root = Path(__file__).resolve().parents[2]
    return json.loads(
        (backend_root / "activities_default.json").read_text(encoding="utf-8")
    )


def _first_activity_selection(cfg: dict) -> dict:
    timeline_key = next(iter(cfg["timeline"].keys()))
    timeline_cfg = cfg["timeline"][timeline_key]
    first_category = timeline_cfg["categories"][0]
    first_activity = first_category["activities"][0]
    return {
        "timeline_key": timeline_key,
        "timeline_mode": timeline_cfg["mode"],
        "category_name": first_category["name"],
        "activity_name": first_activity["name"],
        "activity_code": first_activity["code"],
    }


@pytest.fixture
def created_studies_for_cleanup():
    created = []
    yield created
    if not created:
        return
    with httpx.Client(timeout=60.0) as client:
        for study_name_short in reversed(list(dict.fromkeys(created))):
            response = client.delete(
                f"{BASE_URL}/api/admin/studies/{study_name_short}", auth=ADMIN_AUTH
            )
            if response.status_code not in (200, 404):
                raise AssertionError(
                    f"Unexpected cleanup status for '{study_name_short}': "
                    f"{response.status_code}"
                )


@pytest.mark.asyncio
async def test_statistics_page_aggregates_and_never_renders_a_participant_id(
    created_studies_for_cleanup,
):
    study = f"it_stats_{uuid.uuid4().hex[:8]}"
    participant_id = f"it_statspid_{uuid.uuid4().hex[:8]}"
    silent_participant_id = f"it_statssilent_{uuid.uuid4().hex[:8]}"
    created_studies_for_cleanup.append(study)
    activities_cfg = _load_activities_template()

    payload = {
        "mode": "create_only",
        "transaction_mode": "all_or_nothing",
        "studies": [
            {
                "name": f"Statistics Test Study {study}",
                "name_short": study,
                "description": "Integration test for the study statistics page",
                "day_labels": [
                    {
                        "name": "day_1",
                        "display_order": 0,
                        "display_names": {"en": "Day 1"},
                    },
                    {
                        "name": "day_2",
                        "display_order": 1,
                        "display_names": {"en": "Day 2"},
                    },
                ],
                "study_participant_ids": [],
                "allow_unlisted_participants": True,
                "save_browser_identification": True,
                "default_language": "en",
                "supported_languages": ["en"],
                "activities_json_data": {"en": activities_cfg},
                "data_collection_start": "2024-01-01T00:00:00Z",
                "data_collection_end": "2028-12-31T23:59:59Z",
            }
        ],
    }

    async with httpx.AsyncClient(timeout=60.0) as client:
        imported = await client.post(
            f"{BASE_URL}/api/admin/studies/import-config",
            json=payload,
            auth=ADMIN_AUTH,
        )
        assert imported.status_code == 200, imported.text
        assert imported.json()["summary"]["created"] == 1

        started = await client.post(
            f"{BASE_URL}/api/studies/{study}/participants/{participant_id}/study/start"
        )
        assert started.status_code == 200, started.text
        entered = await client.post(
            f"{BASE_URL}/api/studies/{study}/participants/{participant_id}/stage/entered",
            json={"stage": "diary"},
        )
        assert entered.status_code == 200, entered.text

        instructions = await client.post(
            f"{BASE_URL}/api/studies/{study}/participants/{participant_id}/instructions/complete",
            json={"completed": True},
        )
        assert instructions.status_code == 200, instructions.text
        snapshot = await client.post(
            f"{BASE_URL}/api/studies/{study}/participants/{participant_id}/client-info",
            json={"user_agent": IPHONE_UA, "client_info": {"max_touch_points": 5}},
            headers={"User-Agent": IPHONE_UA},
        )
        assert snapshot.status_code == 200, snapshot.text
        assert snapshot.json()["saved"] is True

        # A second participant starts and opens the diary but never saves an
        # activity: the cohort the device breakdown is meant to explain.
        silent_started = await client.post(
            f"{BASE_URL}/api/studies/{study}/participants/{silent_participant_id}/study/start"
        )
        assert silent_started.status_code == 200, silent_started.text
        silent_entered = await client.post(
            f"{BASE_URL}/api/studies/{study}/participants/{silent_participant_id}/stage/entered",
            json={"stage": "diary"},
        )
        assert silent_entered.status_code == 200, silent_entered.text
        silent_snapshot = await client.post(
            f"{BASE_URL}/api/studies/{study}/participants/{silent_participant_id}/client-info",
            json={"user_agent": SAMSUNG_UA, "client_info": {"max_touch_points": 5}},
            headers={"User-Agent": SAMSUNG_UA},
        )
        assert silent_snapshot.status_code == 200, silent_snapshot.text
        assert silent_snapshot.json()["saved"] is True

        config = await client.get(
            f"{BASE_URL}/api/studies/{study}/activities-config",
            params={"lang": "en", "participant_id": participant_id},
        )
        assert config.status_code == 200, config.text
        selection = _first_activity_selection(config.json())
        unused_activity_name = next(
            name
            for name in _all_activity_names(activities_cfg)
            if name != selection["activity_name"]
        )

        for day_index in (0, 1):
            response = await client.post(
                f"{BASE_URL}/api/studies/{study}/participants/{participant_id}/activities",
                json={
                    "items": [
                        {
                            "timeline_key": selection["timeline_key"],
                            "activity_code": selection["activity_code"],
                            "activity_name": selection["activity_name"],
                            "category": selection["category_name"],
                            "start_minutes": 0,
                            "end_minutes": 30,
                            "day_label_indexes": [day_index],
                        }
                    ]
                },
            )
            assert response.status_code == 201, response.text

        page = await client.get(
            f"{BASE_URL}/admin/study/{study}/statistics", auth=ADMIN_AUTH
        )

    assert page.status_code == 200, page.text
    body = page.text
    assert "Participation funnel" in body
    assert "Started the study" in body
    assert "Completed, skipped and incomplete" in body
    assert "Participation by cohort and study day" in body
    assert "Where incomplete participants stopped" in body
    assert "Time per stage" in body
    assert "Start → Activity page" in body
    assert "Later returns" in body
    assert "Spread (p10–p90)" in body
    assert "timing-spread" in body
    assert "diary_status=in_progress" in body
    assert "Activity entries per participant and study day" in body
    assert "Day 1" in body and "Day 2" in body
    assert "Most logged activities" in body
    assert "Devices by participation outcome" in body
    assert "Device models by participation outcome" in body
    assert "Apple iPhone" in body
    assert "Samsung SM-A525F" in body
    assert "Incomplete, no activities" in body
    assert "Participants with no logged activity: where they stopped" in body
    assert "Activity page reached" in body
    assert "Unused activities" in body
    assert unused_activity_name in body
    # The page is built from aggregates only: no participant ids and no raw UA.
    assert participant_id not in body
    assert silent_participant_id not in body
    assert IPHONE_UA not in body
    assert SAMSUNG_UA not in body
    # The embedded chart data drives the canvas, not inline script.
    assert 'id="statistics-data"' in body
    assert '"started"' in body
