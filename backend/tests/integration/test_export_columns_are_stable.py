"""The analysis exports are a contract with the people who analyse the data.

A study team builds an R or pandas pipeline against these column names, keeps it
for the lifetime of the study, and runs it again after every update. Renaming or
removing a column breaks that pipeline silently - the import still succeeds, two
columns are just missing. Adding a column is always allowed (and the export
records that in its schema version, see ``formats.py``).

These tests therefore pin the *set* of columns, in order, for the exports a
researcher actually consumes:

* ``/api/admin/export/{study}/activities`` - the per-activity table (csv/json)
* ``/api/admin/export/{study}/participants`` - one row per participant
* ``/api/admin/activities`` - the join-free backup table

If one of these fails, the change is a breaking change for every existing
analysis script. Adding a column is fine: extend the pinned list in the same
commit that adds it.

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

ACTIVITIES_EXPORT_COLUMNS = [
    "activity_code",
    "activity_id_backend",
    "activity_name",
    "activity_path_full",
    "activity_updated_at",
    "catalogue_version",
    "category",
    "client_uuid",
    "created_at",
    "data_collection_end",
    "data_collection_start",
    "day_0_status",
    "day_label",
    "day_label_index",
    "duration_minutes",
    "end_minutes",
    "end_minutes_since_diary_start",
    "end_time",
    "frequency",
    "group_id",
    "parent_activity_code",
    "participant_all_days_meet_min_coverage",
    "participant_created_at",
    "participant_days_meeting_min_coverage",
    "participant_days_with_data",
    "participant_diary_completed_at",
    "participant_everything_completed_at",
    "participant_id",
    "participant_instructions_completed_at",
    "participant_role",
    "participant_study_submitted_at",
    "participant_total_days",
    "path_activity",
    "path_timeline",
    "start_minutes",
    "start_minutes_since_diary_start",
    "start_time",
    "study_day_start_minutes",
    "study_id",
    "study_name",
    "study_name_short",
    "supplied_participant_id",
    "timeline_description",
    "timeline_display_name",
    "timeline_min_coverage",
    "timeline_mode",
    "timeline_name",
]

PARTICIPANT_EXPORT_COLUMNS = [
    "day_0_status",
    "participant_all_days_meet_min_coverage",
    "participant_created_at",
    "participant_days_meeting_min_coverage",
    "participant_days_with_data",
    "participant_diary_completed_at",
    "participant_diary_entered_at",
    "participant_everything_completed_at",
    "participant_id",
    "participant_instructions_completed",
    "participant_instructions_completed_at",
    "participant_instructions_entered_at",
    "participant_role",
    "participant_skip_note",
    "participant_skip_reason_code",
    "participant_skipped_at",
    "participant_study_association_created_at",
    "participant_study_first_seen_at",
    "participant_study_started_at",
    "participant_study_submitted_at",
    "participant_total_days",
    "proxy_participant_id",
    "study_id",
    "study_name",
    "study_name_short",
    "supplied_participant_id",
]

EXTRACTION_ACTIVITY_COLUMNS = [
    "activity_code",
    "activity_id",
    "activity_name",
    "category",
    "created_at",
    "day_label",
    "day_label_index",
    "duration_minutes",
    "end_minutes",
    "end_time",
    "frequency",
    "parent_activity_code",
    "participant_id",
    "start_minutes",
    "start_time",
    "study_id",
    "study_name",
    "study_name_short",
    "supplied_participant_id",
    "timeline_display_name",
    "timeline_mode",
    "timeline_name",
]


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


def _study_payload(study_name_short: str, participant_id: str) -> dict:
    return {
        "mode": "create_only",
        "transaction_mode": "all_or_nothing",
        "studies": [
            {
                "name": f"Export columns {study_name_short}",
                "name_short": study_name_short,
                "description": "Integration test - export column contract",
                "day_labels": [
                    {
                        "name": "monday",
                        "display_order": 0,
                        "display_names": {"en": "Monday"},
                    }
                ],
                "participant_id_policy": "as_supplied",
                "study_participant_ids": [participant_id],
                "allow_unlisted_participants": False,
                "default_language": "en",
                "supported_languages": ["en"],
                "activities_json_data": {"en": _minimal_activities_payload()},
                "data_collection_start": "2024-01-01T00:00:00Z",
                "data_collection_end": "2028-12-31T23:59:59Z",
            }
        ],
    }


async def _study_with_one_activity(client: httpx.AsyncClient):
    """A closed study with exactly one logged activity, and its short name."""
    study_name_short = f"it_cols_{uuid.uuid4().hex[:8]}"
    participant_id = "p1"

    response = await client.post(
        f"{BASE_URL}/api/admin/studies/import-config",
        json=_study_payload(study_name_short, participant_id),
        auth=ADMIN_AUTH,
    )
    assert response.status_code == 200, response.text

    save = await client.post(
        f"{BASE_URL}/api/studies/{study_name_short}/participants/{participant_id}/activities",
        json={
            "items": [
                {
                    "timeline_key": "primary",
                    "activity_code": 100,
                    "activity_name": "Activity 100",
                    "category": "General",
                    "start_minutes": 600,
                    "end_minutes": 660,
                    "day_label_indexes": [0],
                }
            ]
        },
    )
    assert save.status_code == 201, save.text
    return study_name_short


def _header_line(text: str, delimiter: str) -> list:
    # Admin downloads carry a UTF-8 BOM so Excel detects the encoding.
    return text.lstrip("\ufeff").splitlines()[0].split(delimiter)


@pytest.mark.asyncio
async def test_the_activity_export_keeps_its_columns():
    async with httpx.AsyncClient(timeout=60.0) as client:
        study_name_short = await _study_with_one_activity(client)
        try:
            csv_response = await client.get(
                f"{BASE_URL}/api/admin/export/{study_name_short}/activities",
                auth=ADMIN_AUTH,
            )
            assert csv_response.status_code == 200, csv_response.text
            assert csv_response.text.startswith("\ufeff"), (
                "the activity export is opened in Excel; without a UTF-8 BOM "
                "Excel guesses the system code page and mangles every umlaut"
            )
            columns = _header_line(csv_response.text, ",")
            assert columns == ACTIVITIES_EXPORT_COLUMNS, (
                "the activity export header changed; adding a column is fine "
                "(extend the pinned list), renaming or removing one breaks "
                "every existing analysis script"
            )

            json_response = await client.get(
                f"{BASE_URL}/api/admin/export/{study_name_short}/activities",
                params={"format": "json"},
                auth=ADMIN_AUTH,
            )
            assert json_response.status_code == 200, json_response.text
            payload = json_response.json()
            # Both formats describe the same table; the envelope only wraps it.
            assert sorted(payload["data"][0]) == ACTIVITIES_EXPORT_COLUMNS
            assert payload["metadata"]["schema_version"] == 1
        finally:
            await client.delete(
                f"{BASE_URL}/api/admin/studies/{study_name_short}", auth=ADMIN_AUTH
            )


@pytest.mark.asyncio
async def test_the_participant_export_keeps_its_columns():
    async with httpx.AsyncClient(timeout=60.0) as client:
        study_name_short = await _study_with_one_activity(client)
        try:
            response = await client.get(
                f"{BASE_URL}/api/admin/export/{study_name_short}/participants",
                auth=ADMIN_AUTH,
            )
            assert response.status_code == 200, response.text
            assert response.text.startswith("\ufeff")
            assert _header_line(response.text, ",") == PARTICIPANT_EXPORT_COLUMNS
        finally:
            await client.delete(
                f"{BASE_URL}/api/admin/studies/{study_name_short}", auth=ADMIN_AUTH
            )


@pytest.mark.asyncio
async def test_the_extraction_api_keeps_its_columns():
    """The join-free backup table is read by a script on another server."""
    async with httpx.AsyncClient(timeout=60.0) as client:
        study_name_short = await _study_with_one_activity(client)
        try:
            response = await client.get(
                f"{BASE_URL}/api/admin/activities",
                params={"study": study_name_short, "participant": "p1"},
                auth=ADMIN_AUTH,
            )
            assert response.status_code == 200, response.text
            payload = response.json()
            assert payload["data"], payload
            assert sorted(payload["data"][0].keys()) == EXTRACTION_ACTIVITY_COLUMNS

            csv_response = await client.get(
                f"{BASE_URL}/api/admin/activities",
                params={
                    "study": study_name_short,
                    "participant": "p1",
                    "format": "csv",
                },
                auth=ADMIN_AUTH,
            )
            assert csv_response.status_code == 200, csv_response.text
            assert not csv_response.text.startswith("\ufeff"), (
                "the extraction API is read by a script, which would see the "
                "BOM as part of the first column name"
            )
        finally:
            await client.delete(
                f"{BASE_URL}/api/admin/studies/{study_name_short}", auth=ADMIN_AUTH
            )


@pytest.mark.asyncio
async def test_an_unknown_export_format_is_rejected():
    """A typo must not silently produce a CSV download."""
    async with httpx.AsyncClient(timeout=60.0) as client:
        study_name_short = await _study_with_one_activity(client)
        try:
            for path in (
                f"/api/admin/export/{study_name_short}/activities",
                f"/api/admin/export/{study_name_short}/participants",
                "/api/admin/activities",
            ):
                response = await client.get(
                    f"{BASE_URL}{path}",
                    params={"format": "xml"},
                    auth=ADMIN_AUTH,
                )
                assert response.status_code == 400, (path, response.text)
                assert "Unsupported format" in response.text, path
        finally:
            await client.delete(
                f"{BASE_URL}/api/admin/studies/{study_name_short}", auth=ADMIN_AUTH
            )
