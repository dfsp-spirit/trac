"""Cumulative finished-participant chart aggregation."""

from __future__ import annotations

import os
from datetime import datetime

os.environ.setdefault("TUD_DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("TUD_ALLOWED_ORIGINS", '["http://localhost:3000"]')

from o_timeusediary_backend.api import _build_completion_progress


def test_no_completions_produces_an_empty_series():
    progress = _build_completion_progress([], today=datetime(2026, 1, 5))

    assert progress == {
        "has_data": False,
        "dates": [],
        "cumulative": [],
        "total_finished": 0,
        "total_submitted": 0,
        "total_skipped": 0,
        "studies": [],
    }


def test_cumulative_counts_submitted_and_skipped_diaries():
    progress = _build_completion_progress(
        [
            ("study_a", "Study A", datetime(2026, 1, 1, 10, 0), None),
            (
                "study_a",
                "Study A",
                datetime(2026, 1, 1, 11, 0),
                datetime(2026, 1, 1, 11, 0),
            ),
            ("study_b", "Study B", datetime(2026, 1, 3, 9, 0), None),
        ],
        today=datetime(2026, 1, 5, 12, 0),
    )

    assert progress["has_data"] is True
    assert progress["dates"] == [
        "2025-12-31",
        "2026-01-01",
        "2026-01-02",
        "2026-01-03",
        "2026-01-04",
        "2026-01-05",
    ]
    assert progress["cumulative"] == [0, 2, 2, 3, 3, 3]
    assert progress["total_finished"] == 3
    assert progress["total_submitted"] == 2
    assert progress["total_skipped"] == 1

    by_short = {study["name_short"]: study for study in progress["studies"]}
    assert by_short["study_a"]["cumulative"] == [0, 2, 2, 2, 2, 2]
    assert by_short["study_a"]["total_finished"] == 2
    assert by_short["study_b"]["cumulative"] == [0, 0, 0, 1, 1, 1]
    assert by_short["study_b"]["total_finished"] == 1
    # Busiest study first, so the legend and the lines agree.
    assert [study["name_short"] for study in progress["studies"]] == [
        "study_a",
        "study_b",
    ]


def test_a_single_completion_day_still_has_a_zero_baseline():
    progress = _build_completion_progress(
        [("study_a", "Study A", datetime(2026, 1, 5, 9, 0), None)],
        today=datetime(2026, 1, 5, 12, 0),
    )

    assert progress["dates"] == ["2026-01-04", "2026-01-05"]
    assert progress["cumulative"] == [0, 1]
    assert progress["studies"][0]["cumulative"] == [0, 1]


def _study(name_short: str, *, paused: bool = False) -> object:
    from types import SimpleNamespace

    return SimpleNamespace(
        name=name_short.upper(),
        name_short=name_short,
        is_paused=paused,
        allow_unlisted_participants=False,
        inactivity_timeout_minutes=0,
    )


def test_attention_prefers_paused_and_reports_the_actionable_reasons():
    from o_timeusediary_backend.api import _build_study_attention

    rows = [
        {
            "study": _study("paused_in_window", paused=True),
            "is_actively_collecting": False,
            "is_open": True,
            "is_ended": False,
            "days_until_end": 3,
        },
        {
            "study": _study("ending"),
            "is_actively_collecting": True,
            "is_open": True,
            "is_ended": False,
            "days_until_end": 2,
        },
        {
            "study": _study("ended_but_open"),
            "is_actively_collecting": False,
            "is_open": True,
            "is_ended": True,
            "days_until_end": -10,
        },
        {
            "study": _study("healthy"),
            "is_actively_collecting": True,
            "is_open": True,
            "is_ended": False,
            "days_until_end": 40,
        },
    ]

    items = _build_study_attention(rows)

    assert [(item["study"].name_short, item["kind"]) for item in items] == [
        ("paused_in_window", "paused"),
        ("ending", "ending"),
        ("ended_but_open", "ended"),
    ]
    assert items[1]["label"] == "Ends in 2 days"
