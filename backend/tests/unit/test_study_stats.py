"""Participation statistics aggregation for the study statistics page."""

from __future__ import annotations

from datetime import datetime

from trac_timeuse import study_stats as ss

STUDY_START = datetime(2026, 1, 1)
STUDY_END = datetime(2026, 1, 10)
TODAY = datetime(2026, 1, 5, 23, 59)


def participant(pid: str, **overrides):
    row = {
        "participant_id": pid,
        "consent_given": None,
        "consent_decided_at": None,
        "instructions_completed": False,
        "instructions_completed_at": None,
        "study_submitted_at": None,
        "skipped_at": None,
        "skip_reason_code": None,
        "created_at": datetime(2025, 12, 1),
    }
    row.update(overrides)
    return row


def labels():
    return [
        {"index": 0, "name": "day_1", "display_name": "Day 1"},
        {"index": 1, "name": "day_2", "display_name": "Day 2"},
    ]


def test_summarize_empty_is_none_not_zero():
    summary = ss.summarize([])

    assert summary["n"] == 0
    assert summary["total"] == 0
    assert summary["mean"] is None
    assert summary["median"] is None
    assert summary["p90"] is None


def test_summarize_quantiles_and_mean():
    summary = ss.summarize([1, 2, 3, 4])

    assert summary["n"] == 4
    assert summary["total"] == 10
    assert summary["mean"] == 2.5
    assert summary["min"] == 1
    assert summary["p25"] == 1.8
    assert summary["median"] == 2.5
    assert summary["p75"] == 3.2
    assert summary["max"] == 4


def test_started_at_uses_earliest_signal_and_ignores_row_creation():
    row = participant(
        "a",
        created_at=datetime(2025, 12, 1),
        instructions_completed_at=datetime(2026, 1, 4, 9),
    )
    bounds = {"a": (datetime(2026, 1, 3, 8), datetime(2026, 1, 4, 9))}

    assert ss.participant_started_at(row, bounds) == datetime(2026, 1, 3, 8)


def test_started_at_falls_back_to_skip_so_a_finish_cannot_exceed_a_start():
    row = participant("a", skipped_at=datetime(2026, 1, 2, 12))

    assert ss.participant_started_at(row, {}) == datetime(2026, 1, 2, 12)


def test_progress_keeps_skips_out_of_submitted_and_clamps_the_window():
    participants = [
        participant(
            "a",
            study_submitted_at=datetime(2026, 1, 4, 12),
            instructions_completed_at=datetime(2026, 1, 3, 9),
        ),
        participant("b", skipped_at=datetime(2026, 1, 2, 12)),
        participant("c", created_at=datetime(2026, 1, 1)),
    ]
    bounds = {"a": (datetime(2026, 1, 3, 8), datetime(2026, 1, 4, 11))}

    progress = ss.build_study_progress(
        participants,
        bounds,
        {0: 1, 1: 1},
        labels(),
        participant_count=3,
        study_start=STUDY_START,
        study_end=STUDY_END,
        today=TODAY,
    )

    assert progress["dates"] == [
        "2026-01-01",
        "2026-01-02",
        "2026-01-03",
        "2026-01-04",
        "2026-01-05",
    ]
    assert progress["started"] == [0, 1, 2, 2, 2]
    assert progress["submitted"] == [0, 0, 0, 1, 1]
    assert progress["skipped"] == [0, 1, 1, 1, 1]
    assert progress["total_started"] == 2
    assert progress["total_submitted"] == 1
    assert progress["total_skipped"] == 1
    assert progress["has_skipped"] is True
    # Row "c" never touched the app: its import date is not a start.
    assert progress["total_started"] == 2
    assert progress["day_stats"] == [
        {
            "day_index": 0,
            "name": "day_1",
            "label": "Day 1",
            "participants": 1,
            "pct": 33.3,
        },
        {
            "day_index": 1,
            "name": "day_2",
            "label": "Day 2",
            "participants": 1,
            "pct": 33.3,
        },
    ]


def test_progress_folds_events_before_the_window_into_the_first_day():
    participants = [
        participant("a", instructions_completed_at=datetime(2025, 12, 20, 9)),
    ]

    progress = ss.build_study_progress(
        participants,
        {},
        {},
        labels(),
        participant_count=1,
        study_start=STUDY_START,
        study_end=STUDY_END,
        today=TODAY,
    )

    assert progress["dates"][0] == "2026-01-01"
    assert progress["started"][0] == 1


def test_all_completed_requires_submission_and_takes_the_later_moment():
    participants = [
        participant("a", study_submitted_at=datetime(2026, 1, 4, 12)),
        participant("b", study_submitted_at=datetime(2026, 1, 3, 12)),
    ]

    progress = ss.build_study_progress(
        participants,
        {},
        {},
        labels(),
        participant_count=2,
        study_start=STUDY_START,
        study_end=STUDY_END,
        today=TODAY,
        all_completed_at={
            "a": datetime(2026, 1, 2, 9),
            "b": datetime(2026, 1, 5, 9),
        },
        has_external_tasks=True,
    )

    # "a" confirmed tasks before submitting, so completion is the submission
    # date; "b" confirmed after submitting, so the confirmation wins.
    assert progress["all_completed"] == [0, 0, 0, 1, 2]
    assert progress["has_external_tasks"] is True


def test_participation_report_distribution_funnel_and_hours():
    participants = [
        participant(
            "a",
            consent_given=True,
            consent_decided_at=datetime(2026, 1, 2, 8),
            instructions_completed=True,
            instructions_completed_at=datetime(2026, 1, 2, 9),
            study_submitted_at=datetime(2026, 1, 4, 12),
        ),
        participant(
            "b",
            study_submitted_at=datetime(2026, 1, 4, 12),
            skipped_at=datetime(2026, 1, 4, 12),
            skip_reason_code="no_time",
        ),
        participant("c"),
    ]
    groups = [
        {
            "day_index": 0,
            "day_name": "day_1",
            "day_display_name": "Day 1",
            "participant_id": "a",
            "entries": 4,
            "distinct_codes": 3,
            "minutes": 100,
            "first_at": datetime(2026, 1, 2, 9),
            "last_at": datetime(2026, 1, 2, 20),
        },
        {
            "day_index": 0,
            "day_name": "day_1",
            "day_display_name": "Day 1",
            "participant_id": "b",
            "entries": 6,
            "distinct_codes": 4,
            "minutes": 140,
            "first_at": datetime(2026, 1, 3, 9),
            "last_at": datetime(2026, 1, 3, 20),
        },
        {
            "day_index": 1,
            "day_name": "day_2",
            "day_display_name": "Day 2",
            "participant_id": "a",
            "entries": 5,
            "distinct_codes": 3,
            "minutes": 120,
            "first_at": datetime(2026, 1, 3, 9),
            "last_at": datetime(2026, 1, 3, 20),
        },
    ]

    report = ss.build_participation_report(
        participants,
        groups,
        {0: 6, 1: 3},
        [{"code": 1, "name": "Sleep", "entries": 9, "participants": 2}],
        [(60, 3), (1500, 2)],
        day_labels=labels(),
        configured_codes=10,
        distinct_used_codes=6,
        study_start=STUDY_START,
        study_end=STUDY_END,
        today=TODAY,
    )

    assert report["has_data"] is True
    assert report["kpis"]["participant_rows"] == 3
    assert report["kpis"]["started"] == 2
    assert report["kpis"]["submitted"] == 1
    assert report["kpis"]["skipped"] == 1
    assert report["kpis"]["total_entries"] == 15
    assert report["kpis"]["total_minutes"] == 360
    assert report["kpis"]["days_with_data"] == 2

    funnel = {entry["label"]: entry["count"] for entry in report["funnel"]}
    assert funnel["Participant rows"] == 3
    assert funnel["Started the study"] == 2
    assert funnel["Submitted the diary"] == 1
    assert funnel["Skipped the diary"] == 1

    day_one, day_two = report["days"]
    assert day_one["participants"] == 2
    assert day_one["entries"] == 10
    assert day_one["mean"] == 5.0
    assert day_one["median"] == 5.0
    assert day_one["distinct_codes"] == 6
    assert day_one["values"] == [4, 6]
    assert day_one["entries_pct"] == 100.0
    assert day_two["participants"] == 1
    assert day_two["entries_pct"] == 50.0

    assert report["top_activities"][0]["share"] == 60.0
    # 1500 minutes is 01:00 on the next day, not a 25th hour.
    assert report["hours"][1]["count"] == 5
    assert report["hours"][1]["label"] == "01:00"
    assert report["skip_reasons"] == [{"code": "no_time", "count": 1, "pct": 100.0}]


def test_participation_report_without_data_is_empty():
    report = ss.build_participation_report(
        [],
        [],
        {},
        [],
        [],
        day_labels=labels(),
        configured_codes=0,
        distinct_used_codes=0,
        study_start=STUDY_START,
        study_end=STUDY_END,
        today=TODAY,
    )

    assert report["has_data"] is False
    assert report["has_activity_data"] is False
    assert report["kpis"]["participant_rows"] == 0
    assert report["days"][0]["participants"] == 0
    assert report["days"][0]["mean"] is None
    assert [cohort["participants"] for cohort in report["cohorts"]] == [0, 0, 0, 0]


def test_participation_report_groups_completed_skipped_incomplete_and_not_started():
    participants = [
        participant(
            "a",
            consent_given=True,
            consent_decided_at=datetime(2026, 1, 2, 8),
            instructions_completed=True,
            instructions_completed_at=datetime(2026, 1, 2, 9),
            study_submitted_at=datetime(2026, 1, 4, 12),
        ),
        participant(
            "b",
            study_submitted_at=datetime(2026, 1, 3, 12),
            skipped_at=datetime(2026, 1, 3, 12),
            skip_reason_code="no_time",
        ),
        participant("c", instructions_completed_at=datetime(2026, 1, 2, 9)),
        # A roster row that never touched the app is not "incomplete".
        participant("d", created_at=datetime(2025, 12, 1)),
    ]
    groups = [
        {
            "day_index": 0,
            "day_name": "day_1",
            "day_display_name": "Day 1",
            "participant_id": "a",
            "entries": 4,
            "distinct_codes": 3,
            "minutes": 100,
            "first_at": datetime(2026, 1, 2, 9),
            "last_at": datetime(2026, 1, 2, 20),
        },
        {
            "day_index": 1,
            "day_name": "day_2",
            "day_display_name": "Day 2",
            "participant_id": "a",
            "entries": 5,
            "distinct_codes": 3,
            "minutes": 120,
            "first_at": datetime(2026, 1, 3, 9),
            "last_at": datetime(2026, 1, 4, 12),
        },
        {
            "day_index": 0,
            "day_name": "day_1",
            "day_display_name": "Day 1",
            "participant_id": "b",
            "entries": 6,
            "distinct_codes": 4,
            "minutes": 140,
            "first_at": datetime(2026, 1, 3, 9),
            "last_at": datetime(2026, 1, 3, 20),
        },
        {
            "day_index": 0,
            "day_name": "day_1",
            "day_display_name": "Day 1",
            "participant_id": "c",
            "entries": 2,
            "distinct_codes": 2,
            "minutes": 60,
            "first_at": datetime(2026, 1, 2, 9),
            "last_at": datetime(2026, 1, 3, 20),
        },
    ]

    report = ss.build_participation_report(
        participants,
        groups,
        {0: 4, 1: 3},
        [],
        [],
        day_labels=labels(),
        configured_codes=10,
        distinct_used_codes=4,
        study_start=STUDY_START,
        study_end=STUDY_END,
        today=TODAY,
    )

    completed, skipped, incomplete, not_started = report["cohorts"]
    assert (completed["key"], skipped["key"], incomplete["key"], not_started["key"]) == (
        "completed",
        "skipped",
        "incomplete",
        "not_started",
    )
    assert completed["participants"] == 1
    assert completed["with_data"] == 1
    assert completed["entries"] == 9
    assert completed["median_days_with_data"] == 2
    assert completed["median_entries_per_participant"] == 9
    assert completed["median_days_since_last_activity"] == 1
    assert completed["last_day"][1]["participants"] == 1
    assert completed["share"] == 25.0

    assert skipped["participants"] == 1
    assert skipped["entries"] == 6
    assert skipped["median_days_since_last_activity"] == 2

    assert incomplete["participants"] == 1
    assert incomplete["entries"] == 2
    assert incomplete["last_day"][0]["participants"] == 1
    assert incomplete["last_day"][1]["participants"] == 0

    assert not_started["participants"] == 1
    assert not_started["with_data"] == 0
    assert not_started["never_logged"] == 1
    assert not_started["median_days_with_data"] is None

    retention = report["cohort_retention"]
    assert [(cell["key"], cell["participants"]) for cell in retention[0]["cells"]] == [
        ("completed", 1),
        ("skipped", 1),
        ("incomplete", 1),
    ]
    assert [(cell["key"], cell["participants"]) for cell in retention[1]["cells"]] == [
        ("completed", 1),
        ("skipped", 0),
        ("incomplete", 0),
    ]


def test_skip_wins_over_submission_when_classifying_a_cohort():
    row = participant(
        "a",
        study_submitted_at=datetime(2026, 1, 3, 12),
        skipped_at=datetime(2026, 1, 3, 12),
    )

    assert ss.participant_cohort(row, {}) == "skipped"


def test_timing_rows_measure_elapsed_time_between_stage_anchors():
    participants = [
        participant(
            "a",
            study_first_seen_at=datetime(2026, 1, 2, 9, 0, 0),
            study_started_at=datetime(2026, 1, 2, 9, 0, 10),
            consent_entered_at=datetime(2026, 1, 2, 9, 0, 10),
            consent_decided_at=datetime(2026, 1, 2, 9, 1, 10),
            instructions_entered_at=datetime(2026, 1, 2, 9, 1, 10),
            instructions_completed_at=datetime(2026, 1, 2, 9, 2, 10),
            diary_entered_at=datetime(2026, 1, 2, 9, 2, 10),
            study_submitted_at=datetime(2026, 1, 2, 9, 10, 0),
        )
    ]
    groups = [
        {
            "day_index": 0,
            "day_name": "day_1",
            "day_display_name": "Day 1",
            "participant_id": "a",
            "entries": 1,
            "distinct_codes": 1,
            "minutes": 30,
            "first_at": datetime(2026, 1, 2, 9, 2, 40),
            "last_at": datetime(2026, 1, 2, 9, 2, 40),
        }
    ]

    report = ss.build_participation_report(
        participants,
        groups,
        {0: 1},
        [],
        [],
        day_labels=labels(),
        configured_codes=1,
        distinct_used_codes=1,
        study_start=STUDY_START,
        study_end=STUDY_END,
        today=TODAY,
    )

    timing = {row["key"]: row for row in report["timing"]}
    assert report["has_timing"] is True
    assert timing["welcome"]["median"] == 10
    assert timing["welcome"]["median_label"] == "10 s"
    assert timing["start_to_diary"]["median"] == 120
    assert timing["start_to_diary"]["late_count"] == 0
    assert timing["start_to_diary"]["spread"]["single"] is True
    assert timing["consent"]["median"] == 60
    assert timing["consent"]["median_label"] == "1 min 0 s"
    assert timing["instructions"]["median"] == 60
    assert timing["diary_first_activity"]["median"] == 30
    assert timing["diary_total"]["median"] == 470
    assert timing["total"]["median"] == 590
    assert report["kpis"]["study_first_seen"] == 1


def test_timing_splits_later_returns_and_builds_an_inline_spread():
    start = datetime(2026, 1, 2, 9, 0, 0)
    participants = [
        participant("a", study_started_at=start, diary_entered_at=datetime(2026, 1, 2, 9, 5, 0)),
        participant("b", study_started_at=start, diary_entered_at=datetime(2026, 1, 2, 9, 10, 0)),
        participant("c", study_started_at=start, diary_entered_at=datetime(2026, 1, 2, 11, 0, 0)),
    ]
    report = ss.build_participation_report(
        participants,
        [],
        {},
        [],
        [],
        day_labels=labels(),
        configured_codes=0,
        distinct_used_codes=0,
        study_start=STUDY_START,
        study_end=STUDY_END,
        today=TODAY,
    )

    timing = {row["key"]: row for row in report["timing"]}
    row = timing["start_to_diary"]
    assert row["participants"] == 2
    assert row["late_count"] == 1
    assert row["late_limit_minutes"] == 30
    assert row["median"] == 450
    assert row["spread"]["single"] is False
    assert row["spread"]["median_pct"] == 50.0
    assert 18.0 < row["spread"]["box_left_pct"] < 19.0
    assert 62.0 < row["spread"]["box_width_pct"] < 63.0
    assert "median 7 min 30 s" in row["spread"]["title"]
    assert report["timing_late_limit_minutes"] == 30
    # Whole-diary rows are intentionally allowed to span days and are not cut.
    assert timing["total"]["late_limit_minutes"] is None


def test_timing_with_only_later_returns_still_shows_the_row():
    participants = [
        participant(
            "a",
            study_started_at=datetime(2026, 1, 2, 9, 0, 0),
            diary_entered_at=datetime(2026, 1, 2, 11, 0, 0),
        )
    ]
    report = ss.build_participation_report(
        participants,
        [],
        {},
        [],
        [],
        day_labels=labels(),
        configured_codes=0,
        distinct_used_codes=0,
        study_start=STUDY_START,
        study_end=STUDY_END,
        today=TODAY,
    )

    row = {entry["key"]: entry for entry in report["timing"]}["start_to_diary"]
    assert report["has_timing"] is True
    assert row["participants"] == 0
    assert row["late_count"] == 1
    assert row["median"] is None
    assert row["spread"] is None


def test_timing_without_page_anchors_reports_no_samples():
    participants = [participant("legacy", study_submitted_at=datetime(2026, 1, 4, 12))]
    report = ss.build_participation_report(
        participants,
        [],
        {},
        [],
        [],
        day_labels=labels(),
        configured_codes=0,
        distinct_used_codes=0,
        study_start=STUDY_START,
        study_end=STUDY_END,
        today=TODAY,
    )

    timing = {row["key"]: row for row in report["timing"]}
    assert report["has_timing"] is False
    assert timing["welcome"]["participants"] == 0
    assert timing["welcome"]["median"] is None


def test_explicit_start_signal_wins_over_the_older_fallbacks():
    row = participant(
        "a",
        study_started_at=datetime(2026, 1, 2, 8),
        instructions_completed_at=datetime(2026, 1, 2, 9),
    )
    bounds = {"a": (datetime(2026, 1, 3, 8), datetime(2026, 1, 4, 9))}

    assert ss.participant_started_at(row, bounds) == datetime(2026, 1, 2, 8)


IPHONE = {
    "browser": "Safari",
    "version": "18",
    "os": "iOS",
    "device": "Phone",
    "model": "Apple iPhone",
}
ANDROID_PHONE = {
    "browser": "Chrome",
    "version": "131",
    "os": "Android",
    "device": "Phone",
    "model": "Android phone",
}
WINDOWS_PC = {
    "browser": "Chrome",
    "version": "131",
    "os": "Windows",
    "device": "Desktop",
    "model": "Windows PC",
}


def _group(participant_id: str, day_index: int = 0, entries: int = 1):
    return {
        "day_index": day_index,
        "day_name": f"day_{day_index + 1}",
        "day_display_name": f"Day {day_index + 1}",
        "participant_id": participant_id,
        "entries": entries,
        "distinct_codes": 1,
        "minutes": 30,
        "first_at": datetime(2026, 1, 2, 9),
        "last_at": datetime(2026, 1, 2, 10),
    }


def test_device_report_splits_outcomes_classes_models_and_never_logged_stages():
    started = datetime(2026, 1, 2, 8)
    participants = [
        participant(
            "done_all",
            study_started_at=started,
            study_submitted_at=datetime(2026, 1, 4, 12),
            device=IPHONE,
            all_tasks_confirmed=True,
        ),
        participant(
            "done_pending",
            study_started_at=started,
            study_submitted_at=datetime(2026, 1, 4, 12),
            device=ANDROID_PHONE,
            all_tasks_confirmed=False,
        ),
        participant(
            "skip_logged",
            study_started_at=started,
            skipped_at=datetime(2026, 1, 3, 12),
            device=IPHONE,
        ),
        participant(
            "skip_none",
            study_started_at=started,
            skipped_at=datetime(2026, 1, 3, 12),
            diary_entered_at=datetime(2026, 1, 3, 11),
            device=ANDROID_PHONE,
        ),
        participant("inc_logged", study_started_at=started, device=WINDOWS_PC),
        participant(
            "inc_none_diary",
            study_started_at=started,
            diary_entered_at=datetime(2026, 1, 3, 11),
            device=IPHONE,
        ),
        participant(
            "inc_none_consent",
            study_started_at=started,
            consent_entered_at=datetime(2026, 1, 3, 10),
            device=ANDROID_PHONE,
        ),
        participant(
            "inc_none_no_snapshot",
            study_started_at=started,
            instructions_entered_at=datetime(2026, 1, 3, 10),
        ),
        participant("never_started", device=WINDOWS_PC),
    ]
    groups = [
        _group("done_all", entries=4),
        _group("done_pending", entries=4),
        _group("skip_logged", entries=2),
        _group("inc_logged", entries=2),
    ]
    configured = [
        {"code": 1, "name": "Sleep", "category": "Personal", "timeline": "Main"},
        {"code": 2, "name": "Work", "category": "Office", "timeline": "Main"},
        {"code": 3, "name": "Gardening", "category": "Leisure", "timeline": "Main"},
    ]

    report = ss.build_participation_report(
        participants,
        groups,
        {0: 4},
        [],
        [],
        day_labels=labels(),
        configured_codes=3,
        distinct_used_codes=2,
        study_start=STUDY_START,
        study_end=STUDY_END,
        today=TODAY,
        configured_activities=configured,
        used_codes=[1, 2, 9],
        has_external_tasks=True,
    )

    devices = report["devices"]
    assert devices["has_external_tasks"] is True
    assert devices["snapshots"] == 8
    assert [row["key"] for row in devices["outcomes"]] == [
        "completed_all",
        "completed_tasks_pending",
        "skipped_logged",
        "skipped_never_logged",
        "incomplete_logged",
        "incomplete_never_logged",
        "not_started",
    ]
    outcomes = {row["key"]: row for row in devices["outcomes"]}
    assert outcomes["completed_all"]["participants"] == 1
    assert outcomes["completed_all"]["with_snapshot"] == 1
    assert outcomes["completed_all"]["label"] == "Completed (diary and tasks)"
    assert outcomes["completed_tasks_pending"]["participants"] == 1
    assert outcomes["skipped_logged"]["participants"] == 1
    assert outcomes["skipped_never_logged"]["participants"] == 1
    assert outcomes["incomplete_logged"]["participants"] == 1

    never = outcomes["incomplete_never_logged"]
    assert never["participants"] == 3
    assert never["with_snapshot"] == 2
    assert never["no_snapshot"] == 1
    classes = {entry["device"]: entry for entry in never["classes"]}
    assert classes["Phone"]["count"] == 2
    assert classes["Phone"]["share"] == 100.0
    assert classes["Desktop"]["count"] == 0
    # A roster row that opened the link without starting still has a snapshot.
    assert outcomes["not_started"]["with_snapshot"] == 1

    models = {row["model"]: row for row in devices["models"]}
    assert models["Apple iPhone"]["total"] == 3
    assert models["Apple iPhone"]["counts"]["incomplete_never_logged"] == 1
    assert models["Android phone"]["total"] == 3
    assert models["Windows PC"]["total"] == 2

    assert devices["never_logged"]["participants"] == 4
    never_rows = {row["model"]: row for row in devices["never_logged"]["rows"]}
    assert [
        stage["count"] for stage in never_rows["Apple iPhone"]["stages"]
    ] == [0, 0, 0, 1]
    android_stages = {
        stage["key"]: stage["count"] for stage in never_rows["Android phone"]["stages"]
    }
    assert android_stages["diary"] == 1
    assert android_stages["consent"] == 1
    assert never_rows["No snapshot"]["participants"] == 1
    assert {
        stage["key"]: stage["count"]
        for stage in never_rows["No snapshot"]["stages"]
    }["instructions"] == 1

    assert report["unused_activities"] == [
        {
            "code": 3,
            "name": "Gardening",
            "category": "Leisure",
            "timeline": "Main",
            "is_custom_input": False,
        }
    ]
    assert report["unknown_used_codes"] == [9]


def test_device_report_without_external_tasks_keeps_one_completed_outcome():
    participants = [
        participant(
            "a",
            study_started_at=datetime(2026, 1, 2, 8),
            study_submitted_at=datetime(2026, 1, 4, 12),
            device=IPHONE,
            all_tasks_confirmed=False,
        )
    ]
    report = ss.build_participation_report(
        participants,
        [],
        {},
        [],
        [],
        day_labels=labels(),
        configured_codes=0,
        distinct_used_codes=0,
        study_start=STUDY_START,
        study_end=STUDY_END,
        today=TODAY,
    )

    devices = report["devices"]
    assert devices["has_external_tasks"] is False
    assert [row["key"] for row in devices["outcomes"]] == [
        "completed_all",
        "skipped_logged",
        "skipped_never_logged",
        "incomplete_logged",
        "incomplete_never_logged",
        "not_started",
    ]
    outcomes = {row["key"]: row for row in devices["outcomes"]}
    assert outcomes["completed_all"]["participants"] == 1
    assert outcomes["completed_all"]["label"] == "Completed"
    assert report["unused_activities"] == []
    assert report["unknown_used_codes"] == []


def test_device_models_beyond_the_limit_are_combined():
    participants = [
        participant(
            f"p{index}",
            device={"device": "Phone", "model": f"Model {index}"},
        )
        for index in range(4)
    ]
    devices = ss.build_device_breakdown(
        participants,
        {f"p{index}": "not_started" for index in range(4)},
        ["not_started"],
        {},
        {},
        has_external_tasks=False,
        model_limit=2,
    )

    assert [row["model"] for row in devices["models"]] == [
        "Model 0",
        "Model 1",
        "Other models",
    ]
    assert devices["models"][-1]["total"] == 2
    assert devices["models_limited"] is True


def test_unused_activities_keep_catalogue_order_and_ignore_unknown_codes():
    participants = [participant("a", study_started_at=datetime(2026, 1, 2, 8))]
    catalogue = [
        {"code": 5, "name": "Alpha", "category": "C1", "timeline": "T1"},
        {"code": 2, "name": "Beta", "category": "C1", "timeline": "T1"},
        {"code": 9, "name": "Gamma", "category": "C2", "timeline": "T2"},
    ]
    report = ss.build_participation_report(
        participants,
        [_group("a")],
        {0: 1},
        [],
        [],
        day_labels=labels(),
        configured_codes=3,
        distinct_used_codes=2,
        study_start=STUDY_START,
        study_end=STUDY_END,
        today=TODAY,
        configured_activities=catalogue,
        used_codes=[5, 99],
    )

    assert [entry["code"] for entry in report["unused_activities"]] == [2, 9]
    assert report["unknown_used_codes"] == [99]
