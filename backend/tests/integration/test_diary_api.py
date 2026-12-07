"""Integration tests for the incremental diary API (D18, D19, D27).

These exercise the endpoints a participant's browser actually calls, against a
real database and a running backend. The rules themselves are unit-tested in
tests/unit/test_coverage.py; what is pinned here is the contract: status codes,
per-target outcomes for a multi-day create, idempotent retries, the submitted
lock, and the fact that the old whole-day endpoint still writes rows the new one
can read (D25).
"""

import os
import uuid

import httpx
import pytest

from trac_timeuse.settings import settings


BASE_SCHEME = os.getenv("TUD_BASE_SCHEME", "http://localhost:3000")
BASE_URL = f"{BASE_SCHEME}/{settings.rootpath.strip('/')}".rstrip("/")
ADMIN_AUTH = (settings.admin_username, settings.admin_password)

DAY_NAMES = ["monday", "tuesday", "wednesday"]


def _activities_config(max_overlap: int = 2, min_coverage: int = 0) -> dict:
    return {
        "general": {"app_name": "TRAC", "version": "1.0", "language": "en"},
        "timeline": {
            "primary": {
                "name": "Primary",
                "description": "",
                "mode": "single-choice",
                "min_coverage": min_coverage,
                "max_overlap": max_overlap,
                "categories": [
                    {
                        "name": "General",
                        "activities": [
                            {
                                "name": f"Activity {code}",
                                "code": code,
                                "search_terms": [f"alias-{code}"],
                                "color": "#000000",
                                "childItems": [],
                            }
                            for code in (100, 101, 102)
                        ],
                    }
                ],
            }
        },
    }


async def _create_study(
    client: httpx.AsyncClient,
    *,
    max_overlap: int = 2,
    min_coverage: int = 0,
    config: dict | None = None,
    day_groups: list[dict] | None = None,
    num_recent_activities_shown: int | None = None,
    time_step_minutes: int | None = None,
    min_duration_minutes: int | None = None,
) -> str:
    study_name_short = f"it_diary_{uuid.uuid4().hex[:8]}"
    payload = {
        "mode": "create_only",
        "transaction_mode": "all_or_nothing",
        "studies": [
            {
                "name": f"Diary API {study_name_short}",
                "name_short": study_name_short,
                "description": "Integration test - incremental diary API",
                "day_labels": [
                    {
                        "name": name,
                        "display_order": index,
                        "display_names": {"en": name.title()},
                    }
                    for index, name in enumerate(DAY_NAMES)
                ],
                "study_participant_ids": [],
                # Open study: a participant exists as soon as they save.
                "allow_unlisted_participants": True,
                "default_language": "en",
                "supported_languages": ["en"],
                "activities_json_data": {
                    "en": config or _activities_config(max_overlap, min_coverage)
                },
                "data_collection_start": "2024-01-01T00:00:00Z",
                "data_collection_end": "2028-12-31T23:59:59Z",
                **({"day_groups": day_groups} if day_groups else {}),
                **(
                    {"num_recent_activities_shown": num_recent_activities_shown}
                    if num_recent_activities_shown is not None
                    else {}
                ),
                **(
                    {"time_step_minutes": time_step_minutes}
                    if time_step_minutes is not None
                    else {}
                ),
                **(
                    {"min_duration_minutes": min_duration_minutes}
                    if min_duration_minutes is not None
                    else {}
                ),
            }
        ],
    }
    response = await client.post(
        f"{BASE_URL}/api/admin/studies/import-config",
        json=payload,
        auth=ADMIN_AUTH,
    )
    assert response.status_code == 200, response.text
    return study_name_short


def _url(study: str, participant: str, suffix: str = "") -> str:
    return f"{BASE_URL}/api/studies/{study}/participants/{participant}{suffix}"


def _item(
    *,
    code: int = 100,
    start: int = 480,
    end: int = 600,
    days=(0,),
    client_uuid: str | None = None,
    timeline: str | None = None,
) -> dict:
    item = {
        "client_uuid": client_uuid or str(uuid.uuid4()),
        "activity_code": code,
        "activity_name": f"Activity {code}",
        "category": "General",
        "start_minutes": start,
        "end_minutes": end,
        "day_label_indexes": list(days),
    }
    if timeline is not None:
        item["timeline_key"] = timeline
    return item


def _two_timeline_config(
    *, primary_min_coverage: int = 0, secondary_min_coverage: int = 0
) -> dict:
    """A study with a "things done in parallel" second timeline.

    The codes are disjoint, as `ActivitiesConfig` requires: 900/901 belong to the
    secondary timeline only.
    """
    config = _activities_config(min_coverage=primary_min_coverage)
    config["timeline"]["secondary"] = {
        "name": "Secondary",
        "description": "",
        "mode": "single-choice",
        "min_coverage": secondary_min_coverage,
        "max_overlap": 2,
        "categories": [
            {
                "name": "In parallel",
                "activities": [
                    {
                        "name": f"Parallel {code}",
                        "code": code,
                        "search_terms": [f"alias-{code}"],
                        "color": "#111111",
                        "childItems": [],
                    }
                    for code in (900, 901)
                ],
            }
        ],
    }
    return config


async def _diary(client: httpx.AsyncClient, study: str, participant: str) -> dict:
    response = await client.get(_url(study, participant, "/diary"))
    assert response.status_code == 200, response.text
    return response.json()


def _frequency_config() -> dict:
    """Activity 100 offers a "how often?" answer; 101 and 102 do not - which is
    the pair a type change has to keep apart."""
    config = _activities_config()
    config["frequency_option_sets"] = {
        "weekly": [
            {"key": "every_week", "label": "Every week"},
            {"key": "every_second_week", "label": "Every second week"},
        ]
    }
    config["timeline"]["primary"]["categories"][0]["activities"][0]["frequency"] = (
        "weekly"
    )
    return config


def _activities_by_day(diary: dict) -> dict:
    grouped = {}
    for activity in diary["activities"]:
        grouped.setdefault(activity["day_label_index"], []).append(activity)
    return grouped


@pytest.mark.asyncio
async def test_empty_diary_lists_the_days_and_nothing_else():
    participant = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        study = await _create_study(client)
        diary = await _diary(client, study, participant)

    assert diary["schema_version"] == 1
    assert [day["index"] for day in diary["days"]] == [0, 1, 2]
    assert all(day["has_data"] is False for day in diary["days"])
    assert all(day["coverage_minutes"] == 0 for day in diary["days"])
    assert diary["activities"] == []
    assert diary["timeline"]["max_overlap"] == 2
    assert diary["study"]["submitted_at"] is None
    assert diary["study"]["num_recent_activities_shown"] == 5
    # The historical grid, so a study that says nothing behaves as before.
    assert diary["study"]["time_step_minutes"] == 10
    assert diary["study"]["min_duration_minutes"] == 10


@pytest.mark.asyncio
async def test_diary_payload_carries_the_recent_activity_limit():
    """The panel's "Used recently" row is a study setting, not a client constant.

    0 has to arrive as-is: a client that treated it as falsy would fall back to
    the default and show the row the study asked to hide.
    """
    participant = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        study = await _create_study(client, num_recent_activities_shown=0)
        diary = await _diary(client, study, participant)

    assert diary["study"]["num_recent_activities_shown"] == 0


@pytest.mark.asyncio
async def test_diary_payload_carries_the_time_grid():
    """The step (what the picker offers) and the minimum (what keeps blocks tappable).

    5 with a 10-minute minimum is the combination the setting exists for: typed
    quarter hours survive, entries stay large enough to use.
    """
    participant = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        study = await _create_study(
            client, time_step_minutes=5, min_duration_minutes=10
        )
        diary = await _diary(client, study, participant)

    assert diary["study"]["time_step_minutes"] == 5
    assert diary["study"]["min_duration_minutes"] == 10


@pytest.mark.asyncio
async def test_diary_payload_resolves_configured_day_groups_to_indexes():
    participant = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        study = await _create_study(
            client,
            day_groups=[
                {
                    "key": "first_days",
                    "names": {"en": "First days", "de": "Erste Tage"},
                    "days": ["monday", "tuesday"],
                }
            ],
        )
        diary = await _diary(client, study, participant)

    # The config names days; the participant client works with indexes.
    assert diary["day_groups"] == [
        {
            "key": "first_days",
            "names": {"en": "First days", "de": "Erste Tage"},
            "day_indexes": [0, 1],
        }
    ]


@pytest.mark.asyncio
async def test_diary_payload_has_no_day_groups_when_the_study_defines_none():
    participant = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        study = await _create_study(client)
        diary = await _diary(client, study, participant)

    assert diary["day_groups"] == []


@pytest.mark.asyncio
async def test_creating_one_activity_and_reading_it_back():
    participant = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        study = await _create_study(client)
        response = await client.post(
            _url(study, participant, "/activities"),
            json={"items": [_item(start=480, end=600)]},
        )
        assert response.status_code == 201, response.text
        created = response.json()
        assert created["created"] == 1
        assert created["results"][0]["status"] == "added"

        diary = await _diary(client, study, participant)

    assert len(diary["activities"]) == 1
    activity = diary["activities"][0]
    assert activity["start_minutes"] == 480
    assert activity["end_minutes"] == 600
    assert activity["day_label_index"] == 0
    assert diary["days"][0]["has_data"] is True
    assert diary["days"][0]["coverage_minutes"] == 120


@pytest.mark.asyncio
async def test_a_retried_create_does_not_duplicate_the_row():
    participant = f"p_{uuid.uuid4().hex[:6]}"
    item = _item()
    async with httpx.AsyncClient() as client:
        study = await _create_study(client)
        first = await client.post(
            _url(study, participant, "/activities"), json={"items": [item]}
        )
        second = await client.post(
            _url(study, participant, "/activities"), json={"items": [item]}
        )
        assert first.status_code == 201, first.text
        assert second.status_code == 201, second.text
        assert second.json()["created"] == 0
        assert second.json()["results"][0]["existing"] is True

        diary = await _diary(client, study, participant)

    assert len(diary["activities"]) == 1


@pytest.mark.asyncio
async def test_multi_day_create_shares_one_group_and_reports_each_day():
    participant = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        study = await _create_study(client)
        response = await client.post(
            _url(study, participant, "/activities"),
            json={"items": [_item(days=[0, 1, 2])]},
        )
        assert response.status_code == 201, response.text
        body = response.json()

        diary = await _diary(client, study, participant)

    assert body["created"] == 3
    assert [result["status"] for result in body["results"]] == [
        "added",
        "added",
        "added",
    ]
    assert len({activity["group_id"] for activity in diary["activities"]}) == 1
    assert sorted(_activities_by_day(diary)) == [0, 1, 2]


@pytest.mark.asyncio
async def test_a_duplicate_slot_is_skipped_not_created():
    participant = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        study = await _create_study(client)
        await client.post(
            _url(study, participant, "/activities"),
            json={"items": [_item(code=100, start=480, end=600)]},
        )
        response = await client.post(
            _url(study, participant, "/activities"),
            json={"items": [_item(code=100, start=480, end=600)]},
        )
        body = response.json()

    assert body["created"] == 0
    assert body["results"][0]["status"] == "skipped"
    assert body["results"][0]["code"] == "activity.duplicate"


@pytest.mark.asyncio
async def test_the_overlap_limit_is_enforced_per_minute():
    participant = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        study = await _create_study(client)
        await client.post(
            _url(study, participant, "/activities"),
            json={"items": [_item(code=100, start=480, end=600)]},
        )
        await client.post(
            _url(study, participant, "/activities"),
            json={"items": [_item(code=101, start=480, end=600)]},
        )
        third = await client.post(
            _url(study, participant, "/activities"),
            json={"items": [_item(code=102, start=480, end=600)]},
        )
        body = third.json()

    assert body["created"] == 0
    assert body["results"][0]["code"] == "overlap.limit_reached"
    assert body["results"][0]["max_overlap"] == 2


@pytest.mark.asyncio
async def test_a_study_can_raise_its_overlap_limit():
    participant = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        study = await _create_study(client, max_overlap=3)
        for code in (100, 101, 102):
            response = await client.post(
                _url(study, participant, "/activities"),
                json={"items": [_item(code=code, start=480, end=600)]},
            )
            assert response.status_code == 201, response.text
            assert response.json()["created"] == 1

        diary = await _diary(client, study, participant)

    assert len(diary["activities"]) == 3
    assert diary["timeline"]["max_overlap"] == 3


@pytest.mark.asyncio
async def test_an_activity_may_not_run_into_the_last_midnight():
    participant = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        study = await _create_study(client)
        response = await client.post(
            _url(study, participant, "/activities"),
            json={"items": [_item(start=1320, end=1920, days=[2])]},
        )
        body = response.json()

    assert body["created"] == 0
    assert body["results"][0]["code"] == "day.ends_at_midnight"


@pytest.mark.asyncio
async def test_coverage_is_a_union_so_parallel_activities_count_once():
    participant = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        study = await _create_study(client)
        await client.post(
            _url(study, participant, "/activities"),
            json={"items": [_item(code=100, start=480, end=660)]},
        )
        await client.post(
            _url(study, participant, "/activities"),
            json={"items": [_item(code=101, start=540, end=720)]},
        )
        diary = await _diary(client, study, participant)

    # 08:00-11:00 and 09:00-12:00 cover 08:00-12:00 once.
    assert diary["days"][0]["coverage_minutes"] == 240


@pytest.mark.asyncio
async def test_a_cross_midnight_activity_covers_both_days():
    participant = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        study = await _create_study(client)
        await client.post(
            _url(study, participant, "/activities"),
            json={"items": [_item(start=1320, end=1920, days=[0])]},
        )
        diary = await _diary(client, study, participant)

    assert diary["days"][0]["coverage_minutes"] == 120, "22:00 to midnight"
    assert diary["days"][1]["coverage_minutes"] == 480, "midnight to 08:00"


@pytest.mark.asyncio
async def test_patch_moves_an_activity_to_another_day():
    participant = f"p_{uuid.uuid4().hex[:6]}"
    item = _item(days=[0])
    async with httpx.AsyncClient() as client:
        study = await _create_study(client)
        created = await client.post(
            _url(study, participant, "/activities"), json={"items": [item]}
        )
        client_uuid = created.json()["activities"][0]["client_uuid"]

        response = await client.patch(
            _url(study, participant, f"/activities/{client_uuid}"),
            json={"day_label_index": 1, "start_minutes": 600, "end_minutes": 660},
        )
        assert response.status_code == 200, response.text
        diary = await _diary(client, study, participant)

    assert diary["activities"][0]["day_label_index"] == 1
    assert diary["activities"][0]["start_minutes"] == 600
    assert diary["days"][0]["has_data"] is False
    assert diary["days"][1]["coverage_minutes"] == 60


@pytest.mark.asyncio
async def test_patch_changes_what_an_activity_is_and_can_drop_its_parent():
    """The row keeps its day and times and becomes a different catalogue entry.

    A sub-activity's parent has to fall away with the old type - otherwise the
    export and the admin page keep reporting "Sport -> Swimming" for an entry
    the participant turned into "Reading".
    """
    participant = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        study = await _create_study(client)
        created = await client.post(
            _url(study, participant, "/activities"),
            json={"items": [_item(code=100, start=480, end=540)]},
        )
        client_uuid = created.json()["activities"][0]["client_uuid"]

        with_parent = await client.patch(
            _url(study, participant, f"/activities/{client_uuid}"),
            json={"parent_activity_code": 100},
        )
        assert with_parent.status_code == 200, with_parent.text
        assert with_parent.json()["parent_activity_code"] == 100

        changed = await client.patch(
            _url(study, participant, f"/activities/{client_uuid}"),
            json={
                "activity_code": 101,
                "activity_name": "Activity 101",
                "parent_activity_code": None,
            },
        )
        assert changed.status_code == 200, changed.text
        diary = await _diary(client, study, participant)

    row = diary["activities"][0]
    assert row["activity_code"] == 101
    assert row["activity_name"] == "Activity 101"
    assert row["parent_activity_code"] is None, "the old type's parent must not survive"
    assert row["start_minutes"] == 480 and row["end_minutes"] == 540
    assert len(diary["activities"]) == 1, "a type change edits the row, it does not add one"


@pytest.mark.asyncio
async def test_patch_distinguishes_an_omitted_frequency_from_a_cleared_one():
    """Omitting a field keeps the stored value; sending it as null clears it.

    The form answers "how often?" with an explicit "every week (default)", and a
    type whose catalogue row offers no frequency must not inherit the old one.
    """
    participant = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        study = await _create_study(client, config=_frequency_config())
        created = await client.post(
            _url(study, participant, "/activities"),
            json={"items": [_item(code=100, start=480, end=540)]},
        )
        client_uuid = created.json()["activities"][0]["client_uuid"]

        chosen = await client.patch(
            _url(study, participant, f"/activities/{client_uuid}"),
            json={"frequency_key": "every_second_week"},
        )
        assert chosen.status_code == 200, chosen.text

        # A time-only patch says nothing about the frequency, so it keeps it.
        moved = await client.patch(
            _url(study, participant, f"/activities/{client_uuid}"),
            json={"start_minutes": 500, "end_minutes": 560},
        )
        assert moved.status_code == 200, moved.text
        assert moved.json()["frequency_key"] == "every_second_week"

        # The new type offers no frequency, so the form sends null.
        retyped = await client.patch(
            _url(study, participant, f"/activities/{client_uuid}"),
            json={
                "activity_code": 101,
                "activity_name": "Activity 101",
                "frequency_key": None,
            },
        )
        assert retyped.status_code == 200, retyped.text
        diary = await _diary(client, study, participant)

    row = diary["activities"][0]
    assert row["activity_code"] == 101
    assert row["frequency_key"] is None, "a type without frequency has to clear the old key"


@pytest.mark.asyncio
async def test_a_changed_code_may_not_come_from_another_timeline():
    """A type change stays in the row's own timeline, like a create does."""
    participant = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        study = await _create_study(client, config=_two_timeline_config())
        created = await client.post(
            _url(study, participant, "/activities"),
            json={"items": [_item(code=900, start=480, end=540, timeline="secondary")]},
        )
        assert created.status_code == 201, created.text
        client_uuid = created.json()["activities"][0]["client_uuid"]

        response = await client.patch(
            _url(study, participant, f"/activities/{client_uuid}"),
            json={"activity_code": 100, "activity_name": "Activity 100"},
        )
        diary = await _diary(client, study, participant)

    assert response.status_code == 400, response.text
    assert response.json()["detail"]["code"] == "invalid_activity_code"
    assert diary["activities"][0]["activity_code"] == 900, "a refused change writes nothing"


@pytest.mark.asyncio
async def test_delete_and_delete_group():
    participant = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        study = await _create_study(client)
        single = await client.post(
            _url(study, participant, "/activities"),
            json={"items": [_item(code=100, days=[0])]},
        )
        client_uuid = single.json()["activities"][0]["client_uuid"]
        deleted = await client.delete(
            _url(study, participant, f"/activities/{client_uuid}")
        )
        assert deleted.json() == {"deleted": 1}
        again = await client.delete(
            _url(study, participant, f"/activities/{client_uuid}")
        )
        assert again.json() == {"deleted": 0}

        group = await client.post(
            _url(study, participant, "/activities"),
            json={"items": [_item(code=101, days=[0, 1, 2])]},
        )
        group_id = group.json()["group_id"]
        removed = await client.delete(
            _url(study, participant, f"/activity-groups/{group_id}")
        )
        assert removed.json() == {"deleted": 3}

        diary = await _diary(client, study, participant)

    assert diary["activities"] == []


@pytest.mark.asyncio
async def test_a_submitted_diary_is_read_only():
    participant = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        study = await _create_study(client)
        created = await client.post(
            _url(study, participant, "/activities"),
            json={"items": [_item(days=[0, 1, 2])]},
        )
        client_uuid = created.json()["activities"][0]["client_uuid"]

        submit = await client.post(_url(study, participant, "/diary/submit"))
        assert submit.status_code == 200, submit.text

        blocked = await client.post(
            _url(study, participant, "/activities"),
            json={"items": [_item(code=101, start=0, end=60, days=[0])]},
        )
        moved = await client.patch(
            _url(study, participant, f"/activities/{client_uuid}"),
            json={"start_minutes": 0},
        )
        removed = await client.delete(
            _url(study, participant, f"/activities/{client_uuid}")
        )
        diary = await _diary(client, study, participant)

    assert blocked.status_code == 403
    assert blocked.json()["detail"]["code"] == "study_already_submitted"
    assert moved.status_code == 403
    assert removed.status_code == 403
    # Reading still works, and says so.
    assert diary["study"]["submitted_at"] is not None
    assert len(diary["activities"]) == 3


@pytest.mark.asyncio
async def test_submitting_an_incomplete_diary_names_the_days_that_are_open():
    participant = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        study = await _create_study(client, min_coverage=120)
        # Day 0 is complete, day 1 has half the requirement, day 2 is empty.
        await client.post(
            _url(study, participant, "/activities"),
            json={"items": [_item(start=480, end=600, days=[0])]},
        )
        await client.post(
            _url(study, participant, "/activities"),
            json={"items": [_item(code=101, start=480, end=540, days=[1])]},
        )
        response = await client.post(_url(study, participant, "/diary/submit"))
        diary = await _diary(client, study, participant)

    assert response.status_code == 400, response.text
    detail = response.json()["detail"]
    assert detail["code"] == "days.incomplete"
    assert detail["incomplete_day_indices"] == [1, 2]
    assert detail["days_complete"] == 1
    assert detail["total_days"] == 3
    assert diary["study"]["submitted_at"] is None, "a refused submit locks nothing"


@pytest.mark.asyncio
async def test_submitting_a_complete_diary_locks_it_and_is_idempotent():
    participant = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        study = await _create_study(client, min_coverage=120)
        await client.post(
            _url(study, participant, "/activities"),
            json={"items": [_item(start=480, end=600, days=[0, 1, 2])]},
        )
        first = await client.post(_url(study, participant, "/diary/submit"))
        second = await client.post(_url(study, participant, "/diary/submit"))
        diary = await _diary(client, study, participant)

    assert first.status_code == 200, first.text
    assert first.json()["already_submitted"] is False
    assert second.status_code == 200, "a retry after a lost response is not an error"
    assert second.json()["already_submitted"] is True
    assert second.json()["study_submitted_at"] == first.json()["study_submitted_at"]
    assert diary["study"]["submitted_at"] is not None
    assert all(day["meets_requirement"] for day in diary["days"])


@pytest.mark.asyncio
async def test_the_submit_gate_matches_the_coverage_the_diary_reports():
    participant = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        study = await _create_study(client, min_coverage=120)
        # Two parallel activities: 08:00-10:00 is 120 minutes of the day, not 240.
        await client.post(
            _url(study, participant, "/activities"),
            json={"items": [_item(start=480, end=600, days=[0])]},
        )
        await client.post(
            _url(study, participant, "/activities"),
            json={"items": [_item(code=101, start=480, end=600, days=[0])]},
        )
        diary = await _diary(client, study, participant)
        response = await client.post(_url(study, participant, "/diary/submit"))

    assert diary["days"][0]["coverage_minutes"] == 120, "the union counts once"
    assert diary["days"][0]["meets_requirement"] is True
    assert response.status_code == 400, "days 1 and 2 are still empty"
    assert response.json()["detail"]["incomplete_day_indices"] == [1, 2]


@pytest.mark.asyncio
async def test_a_second_timeline_is_invisible_when_the_diary_asks_for_one():
    """`timelines=resolved` is the rewrite's mode (D1): one timeline, one rule.

    The two reads have to differ in three places at once - the rows, the coverage
    sum, and the requirement the day is judged against - or a participant would
    either see data they did not enter or never reach a complete day.
    """
    participant = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        study = await _create_study(
            client,
            config=_two_timeline_config(
                primary_min_coverage=60, secondary_min_coverage=120
            ),
        )
        primary = await client.post(
            _url(study, participant, "/activities"),
            json={"items": [_item(code=100, start=480, end=600, timeline="primary")]},
        )
        secondary = await client.post(
            _url(study, participant, "/activities"),
            json={"items": [_item(code=900, start=480, end=540, timeline="secondary")]},
        )
        assert primary.status_code == 201, primary.text
        assert secondary.status_code == 201, secondary.text

        everything = await _diary(client, study, participant)
        single_response = await client.get(
            _url(study, participant, "/diary"), params={"timelines": "resolved"}
        )
        assert single_response.status_code == 200, single_response.text
        single = single_response.json()

    assert {activity["timeline_key"] for activity in everything["activities"]} == {
        "primary",
        "secondary",
    }
    assert everything["days"][0]["coverage_minutes"] == 180
    assert everything["days"][0]["meets_requirement"] is False, (
        "with both timelines in view the secondary requirement is unmet"
    )

    assert [activity["timeline_key"] for activity in single["activities"]] == ["primary"]
    assert single["timeline"]["key"] == "primary"
    assert single["days"][0]["coverage_minutes"] == 120
    assert single["days"][0]["meets_requirement"] is True, (
        "a timeline the participant cannot see must not hold the day back"
    )


@pytest.mark.asyncio
async def test_a_code_from_another_timeline_is_refused():
    """Sending `timeline_key` makes the write target explicit, so a code that
    belongs to another timeline is an error instead of a silent re-homing."""
    participant = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        study = await _create_study(client, config=_two_timeline_config())
        wrong = await client.post(
            _url(study, participant, "/activities"),
            json={"items": [_item(code=900, start=480, end=540, timeline="primary")]},
        )
        right = await client.post(
            _url(study, participant, "/activities"),
            json={"items": [_item(code=900, start=480, end=540, timeline="secondary")]},
        )
        diary = await _diary(client, study, participant)

    assert wrong.status_code == 400, wrong.text
    assert wrong.json()["detail"]["code"] == "invalid_activity_code"
    assert wrong.json()["detail"]["activity_codes"] == [900]
    assert right.status_code == 201, right.text
    assert [activity["timeline_key"] for activity in diary["activities"]] == ["secondary"]


@pytest.mark.asyncio
async def test_an_unknown_timelines_value_is_refused():
    participant = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        study = await _create_study(client)
        response = await client.get(
            _url(study, participant, "/diary"), params={"timelines": "some"}
        )

    assert response.status_code == 400, response.text


# --------------------------------------------------------------------------- #
# Copying a day (D18, D19)
# --------------------------------------------------------------------------- #
def _copy(study: str, participant: str) -> str:
    return _url(study, participant, "/day-copies")


@pytest.mark.asyncio
async def test_copying_a_day_onto_two_days_replaces_what_was_there():
    """One request, per-target outcomes, one group id, and the replaced rows come
    back - which is what the client needs to offer an undo that restores them."""
    participant = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        study = await _create_study(client)
        await client.post(
            _url(study, participant, "/activities"),
            json={"items": [_item(code=100, start=480, end=600, days=[0])]},
        )
        await client.post(
            _url(study, participant, "/activities"),
            json={"items": [_item(code=101, start=600, end=660, days=[2])]},
        )

        response = await client.post(
            _copy(study, participant),
            json={"source_day_index": 0, "target_day_indexes": [1, 2]},
        )
        assert response.status_code == 201, response.text
        payload = response.json()
        diary = await _diary(client, study, participant)

    assert [item["day_label_index"] for item in payload["results"]] == [1, 2]
    assert all(item["status"] == "copied" for item in payload["results"])
    assert payload["results"][0]["replaced"] == 0
    assert payload["results"][1]["replaced"] == 1
    assert len(payload["activities"]) == 2
    assert len(payload["replaced"]) == 1
    assert payload["replaced"][0]["activity_code"] == 101
    assert {activity["group_id"] for activity in payload["activities"]} == {payload["group_id"]}
    assert all(
        activity["group_id"] == payload["group_id"] for activity in payload["activities"]
    )

    grouped = _activities_by_day(diary)
    for day_index in (0, 1, 2):
        assert len(grouped[day_index]) == 1
        assert grouped[day_index][0]["activity_code"] == 100
        assert grouped[day_index][0]["start_minutes"] == 480
        assert grouped[day_index][0]["end_minutes"] == 600

    # The copy is an independent set of rows, so the source row still exists.
    assert len({activity["client_uuid"] for activity in diary["activities"]}) == 3


@pytest.mark.asyncio
async def test_copying_a_night_entry_onto_the_last_day_is_refused_for_that_day():
    participant = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        study = await _create_study(client)
        await client.post(
            _url(study, participant, "/activities"),
            json={"items": [_item(code=100, start=1380, end=1500, days=[0])]},
        )

        response = await client.post(
            _copy(study, participant),
            json={"source_day_index": 0, "target_day_indexes": [1, 2]},
        )
        diary = await _diary(client, study, participant)

    assert response.status_code == 201, response.text
    results = {item["day_label_index"]: item for item in response.json()["results"]}
    assert results[1]["status"] == "copied"
    assert results[2]["status"] == "skipped"
    assert results[2]["code"] == "day.ends_at_midnight"
    assert [activity["day_label_index"] for activity in diary["activities"]] == [0, 1]


@pytest.mark.asyncio
async def test_copying_an_empty_day_is_a_rule_not_a_failure():
    participant = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        study = await _create_study(client)
        response = await client.post(
            _copy(study, participant),
            json={"source_day_index": 0, "target_day_indexes": [1]},
        )

    assert response.status_code == 400, response.text
    assert response.json()["detail"]["code"] == "day.copy_source_empty"


@pytest.mark.asyncio
async def test_a_copy_is_refused_once_the_diary_is_submitted():
    """A copy rewrites a whole day, so it honours the submission lock like every
    other write (the legacy endpoint needed a regression test for exactly this)."""
    participant = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        study = await _create_study(client, min_coverage=60)
        await client.post(
            _url(study, participant, "/activities"),
            json={"items": [_item(code=100, start=480, end=600, days=[0, 1, 2])]},
        )
        submitted = await client.post(_url(study, participant, "/diary/submit"))
        assert submitted.status_code == 200, submitted.text

        response = await client.post(
            _copy(study, participant),
            json={"source_day_index": 0, "target_day_indexes": [1]},
        )

    assert response.status_code == 403, response.text
    assert response.json()["detail"]["code"] == "study_already_submitted"


# --------------------------------------------------------------------------- #
# Copying selected activities (desktop selection)
# --------------------------------------------------------------------------- #
def _copy_selected(study: str, participant: str) -> str:
    return _url(study, participant, "/selected-copies")


def _uuid_on(diary: dict, day_index: int, code: int) -> str:
    return next(
        activity["client_uuid"]
        for activity in diary["activities"]
        if activity["day_label_index"] == day_index and activity["activity_code"] == code
    )


@pytest.mark.asyncio
async def test_copying_a_selection_fills_a_free_parallel_lane_without_replacing():
    participant = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        study = await _create_study(client, max_overlap=2)
        await client.post(
            _url(study, participant, "/activities"),
            json={"items": [_item(code=100, start=480, end=600, days=[0])]},
        )
        await client.post(
            _url(study, participant, "/activities"),
            json={"items": [_item(code=101, start=480, end=600, days=[1])]},
        )
        before = await _diary(client, study, participant)

        response = await client.post(
            _copy_selected(study, participant),
            json={
                "client_uuids": [_uuid_on(before, 0, 100)],
                "target_day_indexes": [1],
            },
        )
        diary = await _diary(client, study, participant)

    assert response.status_code == 201, response.text
    result = response.json()["results"][0]
    assert result["status"] == "copied"
    assert result["copied"] == 1
    assert result["replaced"] == 0
    assert response.json()["replaced"] == []
    assert sorted(
        activity["activity_code"]
        for activity in diary["activities"]
        if activity["day_label_index"] == 1
    ) == [100, 101]


@pytest.mark.asyncio
async def test_a_fully_covered_row_is_replaced_and_returned_for_the_undo():
    participant = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        study = await _create_study(client, max_overlap=1)
        await client.post(
            _url(study, participant, "/activities"),
            json={"items": [_item(code=100, start=480, end=600, days=[0])]},
        )
        await client.post(
            _url(study, participant, "/activities"),
            json={"items": [_item(code=101, start=500, end=560, days=[1])]},
        )
        before = await _diary(client, study, participant)

        response = await client.post(
            _copy_selected(study, participant),
            json={
                "client_uuids": [_uuid_on(before, 0, 100)],
                "target_day_indexes": [1],
            },
        )
        diary = await _diary(client, study, participant)

    payload = response.json()
    assert response.status_code == 201, response.text
    assert payload["results"][0]["replaced"] == 1
    assert [row["activity_code"] for row in payload["replaced"]] == [101]
    on_target = [
        activity
        for activity in diary["activities"]
        if activity["day_label_index"] == 1
    ]
    assert [activity["activity_code"] for activity in on_target] == [100]
    assert on_target[0]["start_minutes"] == 480


@pytest.mark.asyncio
async def test_a_partial_overlap_is_refused_instead_of_trimmed():
    """Replacing the 09:00-11:00 row with an 08:00-10:00 copy would leave
    10:00-11:00 uncovered, so the selection is skipped for that day."""
    participant = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        study = await _create_study(client, max_overlap=1)
        await client.post(
            _url(study, participant, "/activities"),
            json={"items": [_item(code=100, start=480, end=600, days=[0])]},
        )
        await client.post(
            _url(study, participant, "/activities"),
            json={"items": [_item(code=101, start=540, end=660, days=[1])]},
        )
        before = await _diary(client, study, participant)

        response = await client.post(
            _copy_selected(study, participant),
            json={
                "client_uuids": [_uuid_on(before, 0, 100)],
                "target_day_indexes": [1],
            },
        )
        diary = await _diary(client, study, participant)

    payload = response.json()
    assert response.status_code == 201, response.text
    assert payload["results"][0]["status"] == "skipped"
    assert payload["results"][0]["code"] == "overlap.limit_reached"
    assert payload["results"][0]["skips"][0]["client_uuid"] == _uuid_on(before, 0, 100)
    assert payload["activities"] == []
    assert payload["replaced"] == []
    assert [activity["activity_code"] for activity in diary["activities"] if activity["day_label_index"] == 1] == [101]


@pytest.mark.asyncio
async def test_an_activity_already_on_the_target_is_reported_not_duplicated():
    participant = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        study = await _create_study(client, max_overlap=2)
        await client.post(
            _url(study, participant, "/activities"),
            json={"items": [_item(code=100, start=480, end=600, days=[0, 1])]},
        )
        before = await _diary(client, study, participant)

        response = await client.post(
            _copy_selected(study, participant),
            json={
                "client_uuids": [_uuid_on(before, 0, 100)],
                "target_day_indexes": [1],
            },
        )
        diary = await _diary(client, study, participant)

    payload = response.json()
    assert response.status_code == 201, response.text
    assert payload["results"][0]["status"] == "skipped"
    assert payload["results"][0]["skips"][0]["code"] == "activity.duplicate"
    assert len(diary["activities"]) == 2


@pytest.mark.asyncio
async def test_bulk_delete_returns_the_rows_and_removes_them_in_one_request():
    participant = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        study = await _create_study(client)
        await client.post(
            _url(study, participant, "/activities"),
            json={
                "items": [
                    _item(code=100, start=480, end=540, days=[0]),
                    _item(code=101, start=600, end=660, days=[1]),
                    _item(code=102, start=720, end=780, days=[2]),
                ]
            },
        )
        before = await _diary(client, study, participant)
        uuids = [activity["client_uuid"] for activity in before["activities"][:2]]

        response = await client.post(
            _url(study, participant, "/activities/bulk-delete"),
            json={"client_uuids": uuids},
        )
        diary = await _diary(client, study, participant)

    payload = response.json()
    assert response.status_code == 200, response.text
    assert payload["count"] == 2
    assert {row["client_uuid"] for row in payload["deleted"]} == set(uuids)
    assert [activity["client_uuid"] for activity in diary["activities"]] == [
        before["activities"][2]["client_uuid"]
    ]


# --------------------------------------------------------------------------- #
# Moving a selection (copy, then the sources are removed)
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_moving_a_selection_removes_the_sources_and_returns_them():
    participant = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        study = await _create_study(client)
        await client.post(
            _url(study, participant, "/activities"),
            json={"items": [_item(code=100, start=480, end=600, days=[0])]},
        )
        before = await _diary(client, study, participant)
        source = _uuid_on(before, 0, 100)

        response = await client.post(
            _copy_selected(study, participant),
            json={
                "client_uuids": [source],
                "target_day_indexes": [1],
                "move_sources": True,
            },
        )
        diary = await _diary(client, study, participant)

    payload = response.json()
    assert response.status_code == 201, response.text
    assert payload["results"][0]["status"] == "copied"
    assert [row["client_uuid"] for row in payload["moved"]] == [source]
    assert payload["moved"][0]["day_label_index"] == 0
    # The row now exists on Tuesday only; the undo data still names Monday.
    assert [activity["day_label_index"] for activity in diary["activities"]] == [1]


@pytest.mark.asyncio
async def test_moving_keeps_a_source_that_no_target_could_take():
    """A blocked target leaves its row alone: a move must never delete a row it
    could not place, or the selection would silently lose an entry."""
    participant = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        study = await _create_study(client, max_overlap=1)
        await client.post(
            _url(study, participant, "/activities"),
            json={"items": [_item(code=100, start=480, end=600, days=[0])]},
        )
        await client.post(
            _url(study, participant, "/activities"),
            json={"items": [_item(code=101, start=420, end=540, days=[1])]},
        )
        before = await _diary(client, study, participant)
        source = _uuid_on(before, 0, 100)

        response = await client.post(
            _copy_selected(study, participant),
            json={
                "client_uuids": [source],
                "target_day_indexes": [1],
                "move_sources": True,
            },
        )
        diary = await _diary(client, study, participant)

    payload = response.json()
    assert response.status_code == 201, response.text
    assert payload["results"][0]["status"] == "skipped"
    assert payload["moved"] == []
    assert {activity["client_uuid"] for activity in diary["activities"]} == set(
        activity["client_uuid"] for activity in before["activities"]
    )


# --------------------------------------------------------------------------- #
# Bulk activity change (desktop selection)
# --------------------------------------------------------------------------- #
def _bulk_update(study: str, participant: str) -> str:
    return _url(study, participant, "/activities/bulk-update")


def _update(row: dict, code: int, **overrides) -> dict:
    """The per-row body a bulk change and its undo both send."""
    body = {
        "client_uuid": row["client_uuid"],
        "activity_code": code,
        "activity_name": f"Activity {code}",
        "category": "General",
        "color": "#000000",
        "parent_activity_code": None,
        "frequency_key": None,
    }
    body.update(overrides)
    return body


@pytest.mark.asyncio
async def test_bulk_update_changes_the_activity_and_returns_the_previous_rows():
    participant = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        study = await _create_study(client)
        await client.post(
            _url(study, participant, "/activities"),
            json={
                "items": [
                    _item(code=100, start=480, end=540, days=[0]),
                    _item(code=100, start=600, end=660, days=[1]),
                    _item(code=101, start=720, end=780, days=[2]),
                ]
            },
        )
        before = await _diary(client, study, participant)
        chosen = [row for row in before["activities"] if row["activity_code"] == 100]

        response = await client.post(
            _bulk_update(study, participant),
            json={"updates": [_update(row, 102) for row in chosen]},
        )
        diary = await _diary(client, study, participant)

    payload = response.json()
    assert response.status_code == 200, response.text
    assert {row["client_uuid"] for row in payload["updated"]} == {
        row["client_uuid"] for row in chosen
    }
    assert payload["skipped"] == []
    # `previous` is the undo's request body: same rows, their own former code.
    assert {row["client_uuid"]: row["activity_code"] for row in payload["previous"]} == {
        row["client_uuid"]: 100 for row in chosen
    }
    assert sorted(row["activity_code"] for row in diary["activities"]) == [101, 102, 102]
    # Time and day are untouched by a bulk change.
    assert sorted(
        (row["day_label_index"], row["start_minutes"], row["end_minutes"])
        for row in diary["activities"]
    ) == sorted(
        (row["day_label_index"], row["start_minutes"], row["end_minutes"])
        for row in before["activities"]
    )


@pytest.mark.asyncio
async def test_bulk_update_skips_a_row_that_would_duplicate_another():
    """Two parallel rows on the same day and time cannot both become the same
    activity; the second is reported and the first still changes."""
    participant = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        study = await _create_study(client, max_overlap=2)
        await client.post(
            _url(study, participant, "/activities"),
            json={
                "items": [
                    _item(code=100, start=480, end=540, days=[0]),
                    _item(code=101, start=480, end=540, days=[0]),
                ]
            },
        )
        before = await _diary(client, study, participant)

        response = await client.post(
            _bulk_update(study, participant),
            json={"updates": [_update(row, 102) for row in before["activities"]]},
        )
        diary = await _diary(client, study, participant)

    payload = response.json()
    assert response.status_code == 200, response.text
    assert len(payload["updated"]) == 1
    assert payload["skipped"] == [
        {
            "client_uuid": payload["skipped"][0]["client_uuid"],
            "code": "activity.duplicate",
        }
    ]
    assert sorted(row["activity_code"] for row in diary["activities"]) == [101, 102]


@pytest.mark.asyncio
async def test_bulk_update_clears_a_frequency_the_new_activity_does_not_offer():
    participant = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        study = await _create_study(client, config=_frequency_config())
        weekly = _item(code=100, start=480, end=540)
        weekly["frequency_key"] = "every_second_week"
        await client.post(
            _url(study, participant, "/activities"),
            json={"items": [weekly]},
        )
        before = await _diary(client, study, participant)
        assert before["activities"][0]["frequency_key"] == "every_second_week"

        response = await client.post(
            _bulk_update(study, participant),
            json={"updates": [_update(before["activities"][0], 101)]},
        )
        diary = await _diary(client, study, participant)

    assert response.status_code == 200, response.text
    assert response.json()["updated"][0]["frequency_key"] is None
    assert diary["activities"][0]["frequency_key"] is None


@pytest.mark.asyncio
async def test_bulk_update_reports_an_unknown_row_instead_of_failing_the_batch():
    participant = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        study = await _create_study(client)
        await client.post(
            _url(study, participant, "/activities"),
            json={"items": [_item(code=100, start=480, end=540, days=[0])]},
        )
        before = await _diary(client, study, participant)

        response = await client.post(
            _bulk_update(study, participant),
            json={
                "updates": [
                    _update(before["activities"][0], 101),
                    _update({"client_uuid": "gone"}, 102),
                ]
            },
        )

    payload = response.json()
    assert response.status_code == 200, response.text
    assert len(payload["updated"]) == 1
    assert payload["skipped"] == [{"client_uuid": "gone", "code": "activity.not_found"}]


@pytest.mark.asyncio
async def test_a_bulk_update_is_refused_once_the_diary_is_submitted():
    participant = f"p_{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient() as client:
        study = await _create_study(client, min_coverage=60)
        await client.post(
            _url(study, participant, "/activities"),
            json={"items": [_item(code=100, start=480, end=600, days=[0, 1, 2])]},
        )
        before = await _diary(client, study, participant)
        submitted = await client.post(_url(study, participant, "/diary/submit"))
        assert submitted.status_code == 200, submitted.text

        response = await client.post(
            _bulk_update(study, participant),
            json={"updates": [_update(before["activities"][0], 101)]},
        )

    assert response.status_code == 403, response.text
    assert response.json()["detail"]["code"] == "study_already_submitted"
