import csv
import json
import os
import uuid
from io import StringIO, BytesIO
from typing import Optional
import zipfile

import httpx
import pytest
import pytest_asyncio

from trac_timeuse.settings import settings


BASE_SCHEME = os.getenv("TUD_BASE_SCHEME", "http://localhost:3000")
BASE_URL = f"{BASE_SCHEME}/{settings.rootpath.strip('/')}".rstrip("/")


async def _get_first_activity_selection(
    client: httpx.AsyncClient,
    study_name_short: str,
    participant_id: Optional[str] = None,
) -> dict:
    activities_response = await client.get(
        f"{BASE_URL}/api/studies/{study_name_short}/activities-config",
        params={"participant_id": participant_id} if participant_id else None,
    )
    assert activities_response.status_code == 200
    activities_data = activities_response.json()
    assert "timeline" in activities_data

    timeline_key = next(iter(activities_data["timeline"].keys()))
    timeline_cfg = activities_data["timeline"][timeline_key]
    timeline_mode = timeline_cfg["mode"]
    first_category = timeline_cfg["categories"][0]
    first_activity = first_category["activities"][0]
    first_code = first_activity["code"]

    return {
        "timeline_key": timeline_key,
        "timeline_mode": timeline_mode,
        "category_name": first_category["name"],
        "activity_name": first_activity["name"],
        "activity_code": first_code,
    }


@pytest_asyncio.fixture
async def prepared_submission_context():
    async with httpx.AsyncClient() as client:
        study_name_short = "default"

        study_cfg_response = await client.get(
            f"{BASE_URL}/api/studies/{study_name_short}/study-config"
        )
        assert study_cfg_response.status_code == 200
        study_cfg = study_cfg_response.json()
        assert "day_labels" in study_cfg

        selection = await _get_first_activity_selection(client, study_name_short)

        participant_id = f"it_{uuid.uuid4().hex[:8]}"

        create_response = await client.post(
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
                        "day_label_indexes": [0],
                    }
                ]
            },
        )
        assert create_response.status_code == 201
        create_data = create_response.json()
        for key in ["group_id", "created", "results", "activities"]:
            assert key in create_data

    return {
        "study_name_short": study_name_short,
        "participant_id": participant_id,
    }


@pytest_asyncio.fixture
async def adult_pilot_de2_with_activity():
    """Submit one activity for a participant in adult_pilot_de2 so the
    activities export returns data (required for per-task column checks)."""
    study_name_short = "adult_pilot_de2"
    async with httpx.AsyncClient() as client:
        participant_id = f"it_task_export_{uuid.uuid4().hex[:8]}"

        assign_resp = await client.post(
            f"{BASE_URL}/api/admin/studies/{study_name_short}/assign-participants",
            json={"participant_ids": [participant_id]},
            auth=(settings.admin_username, settings.admin_password),
        )
        assert assign_resp.status_code == 200

        study_cfg_resp = await client.get(
            f"{BASE_URL}/api/studies/{study_name_short}/study-config",
            params={"participant_id": participant_id},
        )
        assert study_cfg_resp.status_code == 200

        selection = await _get_first_activity_selection(
            client, study_name_short, participant_id
        )

        submit_resp = await client.post(
            f"{BASE_URL}/api/studies/{study_name_short}/participants/{participant_id}/activities",
            json={
                "items": [
                    {
                        "timeline_key": selection["timeline_key"],
                        "activity_code": selection["activity_code"],
                        "activity_name": selection["activity_name"],
                        "category": selection["category_name"],
                        "start_minutes": 0,
                        "end_minutes": 1440,
                        "day_label_indexes": [0],
                    }
                ]
            },
        )
        assert submit_resp.status_code == 201

    return study_name_short


@pytest.mark.asyncio
async def test_public_endpoints_are_available_with_expected_structure():
    async with httpx.AsyncClient() as client:
        root_response = await client.get(f"{BASE_URL}/api")
        assert root_response.status_code == 200
        root_data = root_response.json()
        assert "message" in root_data

        health_response = await client.get(f"{BASE_URL}/api/health")
        assert health_response.status_code == 200
        health_data = health_response.json()
        for key in ["status", "tud_version"]:
            assert key in health_data
        # Unauthenticated, so it must not report anything about the deployment.
        assert not {"all_studies_count", "open_studies_count"} & set(health_data)

        ready_response = await client.get(f"{BASE_URL}/api/ready")
        assert ready_response.status_code == 200
        ready_data = ready_response.json()
        assert ready_data["status"] == "ready"
        assert ready_data["database"] == "reachable"
        assert ready_data["schema"] == "current"
        assert "tud_version" in ready_data

        docs_redirect_response = await client.get(
            f"{BASE_URL}/api/docs", follow_redirects=False
        )
        assert docs_redirect_response.status_code in {302, 307}
        assert "location" in docs_redirect_response.headers

        favicon_response = await client.get(f"{BASE_URL}/favicon.ico")
        assert favicon_response.status_code in {200, 204}


@pytest.mark.asyncio
async def test_study_and_participant_endpoints_are_available_with_expected_structure(
    prepared_submission_context,
):
    study_name_short = prepared_submission_context["study_name_short"]
    participant_id = prepared_submission_context["participant_id"]

    async with httpx.AsyncClient() as client:
        study_cfg_response = await client.get(
            f"{BASE_URL}/api/studies/{study_name_short}/study-config"
        )
        assert study_cfg_response.status_code == 200
        study_cfg = study_cfg_response.json()
        for key in [
            "study_name",
            "study_name_short",
            "allow_unlisted_participants",
            "allow_skip_timeuse",
            "show_skip_option_in_review_screen",
            "default_language",
            "supported_languages",
            "selected_language",
            "instructions_completed",
            "participant_has_completed_study",
            "external_tasks",
            "timelines",
            "day_labels",
            "study_days_count",
        ]:
            assert key in study_cfg

        assert isinstance(study_cfg["supported_languages"], list)
        assert study_cfg["default_language"] in study_cfg["supported_languages"]

        selected_lang = (
            "sv"
            if "sv" in study_cfg["supported_languages"]
            else study_cfg["default_language"]
        )
        study_cfg_lang_response = await client.get(
            f"{BASE_URL}/api/studies/{study_name_short}/study-config",
            params={"lang": selected_lang},
        )
        assert study_cfg_lang_response.status_code == 200
        study_cfg_lang = study_cfg_lang_response.json()
        assert study_cfg_lang["selected_language"] == selected_lang

        activities_cfg_response = await client.get(
            f"{BASE_URL}/api/studies/{study_name_short}/activities-config"
        )
        assert activities_cfg_response.status_code == 200
        activities_cfg = activities_cfg_response.json()
        for key in ["general", "timeline"]:
            assert key in activities_cfg

        activities_cfg_lang_response = await client.get(
            f"{BASE_URL}/api/studies/{study_name_short}/activities-config",
            params={"lang": selected_lang},
        )
        assert activities_cfg_lang_response.status_code == 200

        participant_activities_response = await client.get(
            f"{BASE_URL}/api/studies/{study_name_short}/participants/{participant_id}/diary",
        )
        assert participant_activities_response.status_code == 200
        participant_activities = participant_activities_response.json()
        for key in [
            "schema_version",
            "study",
            "timeline",
            "days",
            "day_groups",
            "activities",
        ]:
            assert key in participant_activities

        assert participant_activities["activities"]
        assert "frequency_key" in participant_activities["activities"][0]


@pytest.mark.asyncio
async def test_admin_endpoints_are_available_with_auth_and_expected_structure(
    prepared_submission_context,
):
    study_name_short = prepared_submission_context["study_name_short"]

    async with httpx.AsyncClient() as client:
        unauthorized_admin = await client.get(f"{BASE_URL}/admin")
        assert unauthorized_admin.status_code == 401

        admin_response = await client.get(
            f"{BASE_URL}/admin",
            auth=(settings.admin_username, settings.admin_password),
        )
        assert admin_response.status_code == 200
        assert "text/html" in admin_response.headers.get("Content-Type", "")
        assert (
            f"{settings.rootpath.rstrip('/')}/api/admin/export/studies-runtime-config"
            in admin_response.text
        )

        export_response = await client.get(
            f"{BASE_URL}/api/admin/export/{study_name_short}/activities",
            params={"format": "json"},
            auth=(settings.admin_username, settings.admin_password),
        )
        assert export_response.status_code == 200
        export_data = export_response.json()
        for key in ["metadata", "data"]:
            assert key in export_data

        assert export_data["data"]
        first_export_record = export_data["data"][0]
        for key in [
            "study_requires_consent",
            "participant_consent_given",
            "participant_consent_decided_at",
            "participant_diary_completed_at",
            "participant_everything_completed_at",
            "frequency",
        ]:
            assert key in first_export_record

        export_csv_response = await client.get(
            f"{BASE_URL}/api/admin/export/{study_name_short}/activities",
            params={"format": "csv"},
            auth=(settings.admin_username, settings.admin_password),
        )
        assert export_csv_response.status_code == 200
        csv_rows = list(csv.DictReader(StringIO(export_csv_response.text)))
        assert csv_rows
        for key in [
            "study_requires_consent",
            "participant_consent_given",
            "participant_consent_decided_at",
            "participant_diary_completed_at",
            "participant_everything_completed_at",
            "frequency",
        ]:
            assert key in csv_rows[0]

        runtime_config_export_response = await client.get(
            f"{BASE_URL}/api/admin/export/studies-runtime-config",
            params={"study_name": study_name_short},
            auth=(settings.admin_username, settings.admin_password),
        )
        assert runtime_config_export_response.status_code == 200
        runtime_config_export_text = runtime_config_export_response.text
        assert "\n" in runtime_config_export_text
        assert '\n  "studies_config"' in runtime_config_export_text
        runtime_config_export_data = runtime_config_export_response.json()
        assert "studies_config" in runtime_config_export_data
        assert "activities" in runtime_config_export_data
        assert "studies" in runtime_config_export_data["studies_config"]
        assert len(runtime_config_export_data["studies_config"]["studies"]) == 1

        exported_study = runtime_config_export_data["studies_config"]["studies"][0]
        for key in [
            "name",
            "name_short",
            "supported_languages",
            "study_participant_ids",
            "activities_json_data",
            "require_consent",
            "allow_skip_timeuse",
            "show_skip_option_in_review_screen",
            "external_tasks",
            "study_text_consent",
            "study_text_end_noconsent",
        ]:
            assert key in exported_study

        assert isinstance(exported_study["supported_languages"], list)
        assert (
            exported_study["default_language"] in exported_study["supported_languages"]
        )

        assert isinstance(exported_study["activities_json_data"], dict)
        assert (
            exported_study["default_language"] in exported_study["activities_json_data"]
        )
        assert "activities_json_files" not in exported_study

        assert study_name_short in runtime_config_export_data["activities"]

        runtime_config_zip_response = await client.get(
            f"{BASE_URL}/api/admin/export/studies-runtime-config",
            params={"study_name": study_name_short, "mode": "split_zip"},
            auth=(settings.admin_username, settings.admin_password),
        )
        assert runtime_config_zip_response.status_code == 200
        assert "application/zip" in runtime_config_zip_response.headers.get(
            "Content-Type", ""
        )
        assert ".zip" in runtime_config_zip_response.headers.get(
            "Content-Disposition", ""
        )

        archive = zipfile.ZipFile(BytesIO(runtime_config_zip_response.content))
        archive_names = archive.namelist()
        assert "studies_config.json" in archive_names
        assert "export_manifest.json" in archive_names

        studies_config_zip_text = archive.read("studies_config.json").decode("utf-8")
        assert "\n" in studies_config_zip_text
        assert '\n  "studies"' in studies_config_zip_text
        studies_config_in_zip = json.loads(studies_config_zip_text)
        assert "studies" in studies_config_in_zip
        assert len(studies_config_in_zip["studies"]) == 1

        exported_zip_study = studies_config_in_zip["studies"][0]
        assert "activities_json_files" in exported_zip_study
        assert "activities_json_data" not in exported_zip_study

        activity_file_path = exported_zip_study["activities_json_files"]["en"]
        assert activity_file_path in archive_names
        activity_file_text = archive.read(activity_file_path).decode("utf-8")
        assert "\n" in activity_file_text
        assert '\n  "timeline"' in activity_file_text
        activity_file_payload = json.loads(activity_file_text)
        assert "timeline" in activity_file_payload

        export_manifest_text = archive.read("export_manifest.json").decode("utf-8")
        assert "\n" in export_manifest_text


@pytest.mark.asyncio
async def test_export_activities_includes_completion_timestamps():
    """Export must include participant_diary_completed_at and
    participant_everything_completed_at in every row.  Values must be
    consistent per-participant and idempotent across repeated calls.
    Uses a study without external tasks so no per-task columns appear."""
    study_name_short = "default"

    async with httpx.AsyncClient() as client:
        # --- first call ---
        resp1 = await client.get(
            f"{BASE_URL}/api/admin/export/{study_name_short}/activities",
            params={"format": "csv"},
            auth=(settings.admin_username, settings.admin_password),
        )
        assert resp1.status_code == 200

        rows1 = list(csv.DictReader(StringIO(resp1.text)))
        assert rows1

        required = (
            "participant_diary_completed_at",
            "participant_everything_completed_at",
        )
        for key in required:
            assert key in rows1[0], f"missing column {key} in first CSV row"

        for row in rows1:
            for key in required:
                val = row[key]
                # must be either empty/None or a valid ISO-format datetime string
                assert (
                    val is None or val == "" or "T" in val
                ), f"unexpected value for {key}: {val!r}"
            # consistency: everything-completed implies diary-completed
            if row["participant_everything_completed_at"]:
                assert row[
                    "participant_diary_completed_at"
                ], "everything_completed_at set but diary_completed_at is empty"

        # same participant should have the same timestamps in every row
        comp_by_pid = {}
        for row in rows1:
            pid = row["participant_id"]
            comp = (
                row["participant_diary_completed_at"],
                row["participant_everything_completed_at"],
            )
            if pid in comp_by_pid:
                assert (
                    comp_by_pid[pid] == comp
                ), f"inconsistent completion timestamps for {pid}"
            else:
                comp_by_pid[pid] = comp

        # --- second call (idempotent) ---
        resp2 = await client.get(
            f"{BASE_URL}/api/admin/export/{study_name_short}/activities",
            params={"format": "csv"},
            auth=(settings.admin_username, settings.admin_password),
        )
        assert resp2.status_code == 200

        rows2 = list(csv.DictReader(StringIO(resp2.text)))
        assert [r.keys() for r in rows1[:1]] == [r.keys() for r in rows2[:1]]
        assert len(rows1) == len(rows2)


@pytest.mark.asyncio
async def test_export_includes_per_task_completion_timestamps(
    adult_pilot_de2_with_activity,
):
    """For a study with external tasks, the export must include dynamic
    per-task columns like participant_task_depression_survey_completed_at."""
    study_name_short = adult_pilot_de2_with_activity

    async with httpx.AsyncClient() as client:
        resp = await client.get(
            f"{BASE_URL}/api/admin/export/{study_name_short}/activities",
            params={"format": "csv"},
            auth=(settings.admin_username, settings.admin_password),
        )
        assert resp.status_code == 200

        rows = list(csv.DictReader(StringIO(resp.text)))
        assert rows

        # "adult_pilot_de2" has depression_survey and payment_info
        expected_task_cols = [
            "participant_task_depression_survey_completed_at",
            "participant_task_payment_info_completed_at",
        ]
        for col in expected_task_cols:
            assert col in rows[0], f"missing dynamic column {col}"

        for row in rows:
            for col in expected_task_cols:
                val = row[col]
                assert (
                    val is None or val == "" or "T" in val
                ), f"unexpected value for {col}: {val!r}"


@pytest.mark.asyncio
async def test_admin_activities_export_end_times_are_wrapped_to_24h():
    """Activities on the 04:00 -> 04:00 (+1) timeline store end_minutes up to
    1680 (= 04:00 next day). The export must wrap these to a 24 h clock so that
    invalid times like "28:00" (or "24:00" for end_minutes=1440) never appear."""
    # "default" is an open study (data collection window includes "now"),
    # so participants do not need to be pre-assigned.
    study_name_short = "default"

    async with httpx.AsyncClient() as client:
        participant_id = f"it_task_timewrap_{uuid.uuid4().hex[:8]}"

        study_cfg_resp = await client.get(
            f"{BASE_URL}/api/studies/{study_name_short}/study-config",
            params={"participant_id": participant_id},
        )
        assert study_cfg_resp.status_code == 200

        selection = await _get_first_activity_selection(
            client, study_name_short, participant_id
        )

        # Edge cases for the 04:00 -> 04:00(+1) timeline:
        #  - end at 04:00(+1): end_minutes 1680 -> expected end_time "04:00"
        #  - end at 00:00(+1): end_minutes 1440 -> expected end_time "00:00"
        #  - span across midnight: 23:00 -> 01:00 (1380 -> 1500) -> "01:00"
        cases = [
            {"start_minutes": 240, "end_minutes": 1680, "expected_end_time": "04:00"},
            {"start_minutes": 240, "end_minutes": 1440, "expected_end_time": "00:00"},
            {"start_minutes": 1380, "end_minutes": 1500, "expected_end_time": "01:00"},
        ]

        # One activity per day: the first case spans a whole day, so putting
        # them on separate days keeps them from hitting the overlap limit.
        items = [
            {
                "timeline_key": selection["timeline_key"],
                "activity_code": selection["activity_code"],
                "activity_name": selection["activity_name"],
                "category": selection["category_name"],
                "start_minutes": case["start_minutes"],
                "end_minutes": case["end_minutes"],
                "day_label_indexes": [day_index],
            }
            for day_index, case in enumerate(cases)
        ]

        submit_resp = await client.post(
            f"{BASE_URL}/api/studies/{study_name_short}/participants/{participant_id}/activities",
            json={"items": items},
        )
        assert submit_resp.status_code == 201, submit_resp.text

        # Export and verify the wrapped times.
        export_resp = await client.get(
            f"{BASE_URL}/api/admin/export/{study_name_short}/activities",
            params={"format": "json"},
            auth=(settings.admin_username, settings.admin_password),
        )
        assert export_resp.status_code == 200
        export_data = export_resp.json()

        records = [
            r for r in export_data["data"] if r["participant_id"] == participant_id
        ]
        assert len(records) == len(cases)

        for record in records:
            for field in ("start_time", "end_time"):
                hour_str = record[field].split(":")[0]
                assert int(hour_str) < 24, (
                    f"Invalid {field} '{record[field]}' in exported record: "
                    f"{record['start_minutes']}-{record['end_minutes']} min"
                )

        by_end_minutes = {r["end_minutes"]: r for r in records}
        assert by_end_minutes[1680]["end_time"] == "04:00"
        assert by_end_minutes[1440]["end_time"] == "00:00"
        assert by_end_minutes[1500]["end_time"] == "01:00"


@pytest.mark.asyncio
async def test_admin_activities_export_has_minutes_since_diary_start():
    """The activities export carries the derived, non-authoritative
    start/end_minutes_since_diary_start columns: minutes since the start of the
    first reporting day, so they keep growing across day labels instead of
    restarting every day. Rows must also come back ordered by day display order."""
    # "default" is an open study (data collection window includes "now"),
    # so participants do not need to be pre-assigned.
    study_name_short = "default"

    async with httpx.AsyncClient() as client:
        participant_id = f"it_since_start_{uuid.uuid4().hex[:8]}"

        study_cfg_resp = await client.get(
            f"{BASE_URL}/api/studies/{study_name_short}/study-config",
            params={"participant_id": participant_id},
        )
        assert study_cfg_resp.status_code == 200
        day_labels = study_cfg_resp.json()["day_labels"]
        assert len(day_labels) >= 2, "test needs at least two day labels"
        assert day_labels[0]["name"] != day_labels[1]["name"]

        selection = await _get_first_activity_selection(
            client, study_name_short, participant_id
        )

        def activity_item(
            start_minutes: int, end_minutes: int, day_index: int
        ) -> dict:
            return {
                "timeline_key": selection["timeline_key"],
                "activity_code": selection["activity_code"],
                "activity_name": selection["activity_name"],
                "category": selection["category_name"],
                "start_minutes": start_minutes,
                "end_minutes": end_minutes,
                "day_label_indexes": [day_index],
            }

        # Day 0 gets two records (04:00 and 02:00), day 1 gets one. Stored
        # start/end are minute-of-day; on a 04:00 study day 02:00 maps to
        # minute 1320 of the study-relative axis.
        submissions = [
            (day_labels[0]["display_order"], [(240, 300), (120, 180)]),
            (day_labels[1]["display_order"], [(240, 300)]),
        ]
        for day_index, ranges in submissions:
            submit_resp = await client.post(
                f"{BASE_URL}/api/studies/{study_name_short}/participants/{participant_id}/activities",
                json={
                    "items": [
                        activity_item(s, e, day_index) for s, e in ranges
                    ]
                },
            )
            assert submit_resp.status_code == 201, submit_resp.text

        export_resp = await client.get(
            f"{BASE_URL}/api/admin/export/{study_name_short}/activities",
            params={"format": "json"},
            auth=(settings.admin_username, settings.admin_password),
        )
        assert export_resp.status_code == 200
        records = [
            r
            for r in export_resp.json()["data"]
            if r["participant_id"] == participant_id
        ]
        assert len(records) == 3

        # The default study is a 04:00 study; the axis origin is exported so an
        # analysis can move the values to any other anchor.
        assert {r["study_day_start_minutes"] for r in records} == {240}

        by_key = {(r["day_label_index"], r["start_minutes"]): r for r in records}
        assert set(by_key) == {(0, 240), (0, 120), (1, 240)}

        assert by_key[(0, 240)]["start_minutes_since_diary_start"] == 0
        assert by_key[(0, 120)]["start_minutes_since_diary_start"] == 1320
        assert by_key[(1, 240)]["start_minutes_since_diary_start"] == 1440
        assert by_key[(1, 240)]["end_minutes_since_diary_start"] == 1500

        # The derived values stay continuous: same clock time one day later is
        # exactly one day further along the axis, and end - start is preserved.
        for record in records:
            assert (
                record["end_minutes_since_diary_start"]
                - record["start_minutes_since_diary_start"]
                == record["duration_minutes"]
            )

        # Rows are ordered by day display order, not by the internal day label id.
        ordered = sorted(
            records, key=lambda r: (r["day_label_index"], r["start_minutes"])
        )
        assert records == ordered

        # Both formats carry the new columns; CSV adds them by itself because
        # its header is the union of the record keys.
        csv_resp = await client.get(
            f"{BASE_URL}/api/admin/export/{study_name_short}/activities",
            params={"format": "csv"},
            auth=(settings.admin_username, settings.admin_password),
        )
        assert csv_resp.status_code == 200
        csv_rows = list(csv.DictReader(StringIO(csv_resp.text)))
        csv_record = next(r for r in csv_rows if r["participant_id"] == participant_id)
        assert csv_record["start_minutes_since_diary_start"]
        assert csv_record["end_minutes_since_diary_start"]
        assert csv_record["day_label_index"]
        assert csv_record["study_day_start_minutes"] == "240"

        # Metadata can be dropped without losing the derived columns (they are
        # core data), but then the axis origin is gone too.
        no_meta_resp = await client.get(
            f"{BASE_URL}/api/admin/export/{study_name_short}/activities",
            params={"format": "json", "include_metadata": "false"},
            auth=(settings.admin_username, settings.admin_password),
        )
        assert no_meta_resp.status_code == 200
        no_meta_record = next(
            r
            for r in no_meta_resp.json()["data"]
            if r["participant_id"] == participant_id and r["start_minutes"] == 240
        )
        assert "study_day_start_minutes" not in no_meta_record
        assert no_meta_record["start_minutes_since_diary_start"] == 0


@pytest.mark.asyncio
async def test_export_includes_instructions_completed_at():
    """The activities export must include participant_instructions_completed_at
    (the best available 'start of diary filling' proxy) and it should be set
    when the participant completed the instructions page."""
    study_name_short = "default"

    async with httpx.AsyncClient() as client:
        participant_id = f"it_task_instr_{uuid.uuid4().hex[:8]}"

        # Participant clicks "Continue" on the instructions page.
        instr_resp = await client.post(
            f"{BASE_URL}/api/studies/{study_name_short}/participants/{participant_id}/instructions/complete",
            json={"completed": True},
        )
        assert instr_resp.status_code == 200, instr_resp.text
        assert instr_resp.json()["instructions_completed_at"] is not None

        study_cfg_resp = await client.get(
            f"{BASE_URL}/api/studies/{study_name_short}/study-config",
            params={"participant_id": participant_id},
        )
        assert study_cfg_resp.status_code == 200

        selection = await _get_first_activity_selection(
            client, study_name_short, participant_id
        )
        submit_resp = await client.post(
            f"{BASE_URL}/api/studies/{study_name_short}/participants/{participant_id}/activities",
            json={
                "items": [
                    {
                        "timeline_key": selection["timeline_key"],
                        "activity_code": selection["activity_code"],
                        "activity_name": selection["activity_name"],
                        "category": selection["category_name"],
                        "start_minutes": 240,
                        "end_minutes": 1680,
                        "day_label_indexes": [0],
                    }
                ]
            },
        )
        assert submit_resp.status_code == 201, submit_resp.text

        export_resp = await client.get(
            f"{BASE_URL}/api/admin/export/{study_name_short}/activities",
            params={"format": "json"},
            auth=(settings.admin_username, settings.admin_password),
        )
        assert export_resp.status_code == 200
        export_data = export_resp.json()

        records = [
            r for r in export_data["data"] if r["participant_id"] == participant_id
        ]
        assert records
        for record in records:
            instr_at = record["participant_instructions_completed_at"]
            assert instr_at, "participant_instructions_completed_at must be set"
            assert "T" in instr_at, f"expected ISO datetime, got {instr_at!r}"

        # The column must also exist (as empty) for participants who never
        # completed instructions: check another participant has the key at all.
        assert "participant_instructions_completed_at" in export_data["data"][0]
