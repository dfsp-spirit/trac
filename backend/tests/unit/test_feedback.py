"""Unit tests for the participant feedback rules (issue #186)."""

from trac_timeuse.feedback import (
    FEEDBACK_CATEGORY_CODES,
    FEEDBACK_CATEGORY_LABELS,
    FEEDBACK_SOURCES,
    MIN_FEEDBACK_MESSAGE_CHARS,
    clean_message,
    entries_bucket,
)


def test_only_the_closed_category_set_is_accepted():
    assert set(FEEDBACK_CATEGORY_CODES) == {
        "technical_problem",
        "did_not_understand",
        "missing_activity",
        "too_difficult",
        "other",
    }


def test_sources_are_the_ones_the_dialog_can_send():
    assert set(FEEDBACK_SOURCES) == {"menu", "topbar", "prompt"}


def test_message_keeps_line_breaks_and_drops_other_controls():
    assert clean_message("  First line\nSecond\tline  ") == "First line\nSecond\tline"
    assert clean_message("\x00\x07  ") is None
    assert clean_message(None) is None


def test_entries_are_bucketed_so_a_row_cannot_name_a_participant():
    assert entries_bucket(0) == "0"
    assert entries_bucket(1) == "1to5"
    assert entries_bucket(5) == "1to5"
    assert entries_bucket(6) == "6to20"
    assert entries_bucket(20) == "6to20"
    assert entries_bucket(21) == "gt20"


def test_the_shortest_useful_message_is_ten_characters():
    assert clean_message("nine char") == "nine char"
    assert len(clean_message("nine char")) < MIN_FEEDBACK_MESSAGE_CHARS
    # The server compares the cleaned text, so padding cannot reach the minimum.
    assert clean_message("         ok         ") == "ok"


def test_the_effort_category_names_only_effort():
    assert FEEDBACK_CATEGORY_LABELS["too_difficult"] == "Too much effort"
