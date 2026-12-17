"""The stage table from D37, one test per row.

Nothing here touches a database: the rules are a pure function, so a rule change
shows up as one failing row instead of a redirect that only breaks in production.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from trac_timeuse import stages
from trac_timeuse.stages import (
    DONE_COMPLETED,
    DONE_NOCONSENT,
    DONE_SKIPPED,
    STAGE_CONSENT,
    STAGE_DIARY,
    STAGE_DONE,
    STAGE_INSTRUCTIONS,
    STAGE_TASKS,
    STAGE_UNAVAILABLE,
    STAGE_WELCOME,
    resolve_placement,
)


def _place(**overrides):
    """A participant who consented, read the instructions, and has an open diary."""
    values = dict(
        available=True,
        started=True,
        require_consent=True,
        consent_given=True,
        require_instructions=True,
        instructions_completed=True,
        submitted=False,
        pending_external_tasks=0,
    )
    values.update(overrides)
    return resolve_placement(**values)


def test_an_undecided_participant_starts_at_consent():
    assert _place(consent_given=None).stage == STAGE_CONSENT


def test_consent_decided_but_not_yet_read_moves_to_instructions():
    assert _place(instructions_completed=False).stage == STAGE_INSTRUCTIONS


def test_a_fresh_participant_lands_in_the_diary_once_the_way_is_clear():
    assert _place().stage == STAGE_DIARY


def test_a_study_without_consent_or_instructions_starts_in_the_diary():
    placement = _place(
        require_consent=False,
        consent_given=None,
        require_instructions=False,
        instructions_completed=False,
    )
    assert placement.stage == STAGE_DIARY


def test_declining_consent_is_final_and_says_so():
    placement = _place(consent_given=False)
    assert placement.stage == STAGE_DONE
    assert placement.done_reason == DONE_NOCONSENT


def test_declining_beats_unavailability_so_a_paused_study_does_not_invite_a_return():
    placement = _place(consent_given=False, available=False)
    assert placement.stage == STAGE_DONE
    assert placement.done_reason == DONE_NOCONSENT


def test_a_study_that_is_not_collecting_is_unavailable():
    placement = _place(available=False, unavailable_reason="ended")
    assert placement.stage == STAGE_UNAVAILABLE


def test_the_unavailable_stage_says_why():
    for reason in ("paused", "not_started", "ended"):
        placement = _place(available=False, unavailable_reason=reason)
        assert placement.stage == STAGE_UNAVAILABLE
        assert placement.unavailable_reason == reason


def test_a_submitted_diary_outranks_a_closed_window():
    placement = _place(available=False, submitted=True)
    assert placement.stage == STAGE_DONE
    assert placement.done_reason == DONE_COMPLETED


def test_an_outstanding_task_stays_reachable_after_the_window_closed():
    placement = _place(available=False, submitted=True, pending_external_tasks=1)
    assert placement.stage == STAGE_TASKS


def test_a_submitted_diary_with_nothing_outstanding_is_done():
    placement = _place(submitted=True)
    assert placement.stage == STAGE_DONE
    assert placement.done_reason == DONE_COMPLETED


def test_outstanding_external_tasks_keep_the_participant_in_tasks():
    assert _place(submitted=True, pending_external_tasks=2).stage == STAGE_TASKS


def test_tasks_never_precede_the_diary():
    assert _place(submitted=False, pending_external_tasks=2).stage == STAGE_DIARY


def test_instructions_come_before_the_diary_and_are_moot_once_it_is_submitted():
    assert _place(instructions_completed=False).stage == STAGE_INSTRUCTIONS
    assert _place(instructions_completed=False, submitted=True).stage == STAGE_DONE


def test_a_skipped_diary_is_done_with_its_own_reason():
    """The thanks page shows the study's "skipped" text, so the reason matters."""
    placement = _place(submitted=True, skipped=True)
    assert placement.stage == STAGE_DONE
    assert placement.done_reason == DONE_SKIPPED


def test_a_skip_still_lets_the_participant_do_the_tasks():
    """The case `allow_skip_timeuse` exists for: the diary is one part of a study."""
    assert (
        _place(submitted=True, skipped=True, pending_external_tasks=1).stage
        == STAGE_TASKS
    )


def test_a_skip_does_not_satisfy_diary_before_tasks():
    """A study that requires the diary first keeps its tasks closed for a skipper.

    The requirement exists so questionnaires are not answered without a diary;
    skipping is exactly that case, so it must not unlock them.
    """
    placement = _place(
        submitted=True,
        skipped=True,
        pending_external_tasks=1,
        require_diary_before_external_tasks=True,
    )
    assert placement.stage == STAGE_DONE
    assert placement.done_reason == DONE_SKIPPED


def test_a_normal_submission_still_satisfies_diary_before_tasks():
    assert (
        _place(
            submitted=True,
            pending_external_tasks=1,
            require_diary_before_external_tasks=True,
        ).stage
        == STAGE_TASKS
    )


@pytest.mark.parametrize(
    "stage",
    [
        STAGE_UNAVAILABLE,
        STAGE_CONSENT,
        STAGE_INSTRUCTIONS,
        STAGE_DIARY,
        STAGE_TASKS,
        STAGE_DONE,
    ],
)
def test_every_stage_is_a_stable_string(stage):
    """The client routes on these strings, so they are part of the contract."""
    assert isinstance(stage, str) and stage.islower()


def _proxy_family(*children):
    return SimpleNamespace(
        credential_participant_id="parent-1",
        parent=SimpleNamespace(
            consent_given=None,
            instructions_completed=False,
            study_started_at=object(),
        ),
        children=list(children),
    )


def _proxy_child(*, submitted: bool, skipped: bool = False):
    return SimpleNamespace(
        study_submitted_at=object() if submitted else None,
        skipped_at=object() if skipped else None,
    )


def _patch_family_db(monkeypatch, *, pending: int):
    """Make `stage_for_family` testable without a database."""
    monkeypatch.setattr(
        stages,
        "study_availability",
        lambda *_, **__: SimpleNamespace(available=True, reason=None),
    )
    monkeypatch.setattr(stages, "study_has_instructions", lambda *_, **__: False)
    seen: list[str] = []

    def fake_pending(session, study, participant_id):
        seen.append(participant_id)
        return pending

    monkeypatch.setattr(stages, "pending_external_task_count", fake_pending)
    return seen


def test_stage_for_family_waits_for_every_child_before_tasks(monkeypatch):
    seen = _patch_family_db(monkeypatch, pending=1)
    study = SimpleNamespace(
        require_consent=False,
        require_diary_before_external_tasks=False,
    )
    family = _proxy_family(
        _proxy_child(submitted=True),
        _proxy_child(submitted=False),
    )

    placement = stages.stage_for_family(None, study, family, "en")

    assert placement.stage == STAGE_DIARY
    assert seen == ["parent-1"]


def test_stage_for_family_counts_pending_tasks_on_the_parent(monkeypatch):
    seen = _patch_family_db(monkeypatch, pending=1)
    study = SimpleNamespace(
        require_consent=False,
        require_diary_before_external_tasks=False,
    )
    family = _proxy_family(
        _proxy_child(submitted=True),
        _proxy_child(submitted=True),
    )

    placement = stages.stage_for_family(None, study, family, "en")

    assert placement.stage == STAGE_TASKS
    assert seen == ["parent-1"]


def test_stage_for_family_closes_tasks_for_a_fully_skipped_family(monkeypatch):
    _patch_family_db(monkeypatch, pending=1)
    study = SimpleNamespace(
        require_consent=False,
        require_diary_before_external_tasks=True,
    )
    family = _proxy_family(
        _proxy_child(submitted=True, skipped=True),
        _proxy_child(submitted=True, skipped=True),
    )

    placement = stages.stage_for_family(None, study, family, "en")

    assert placement.stage == STAGE_DONE
    assert placement.done_reason == DONE_SKIPPED


def test_a_participant_who_has_not_started_sees_the_welcome_page():
    assert _place(started=False).stage == STAGE_WELCOME


def test_welcome_comes_after_availability_and_the_terminal_states():
    assert _place(started=False, available=False).stage == STAGE_UNAVAILABLE
    assert _place(started=False, submitted=True).stage == STAGE_DONE
    assert _place(started=False, consent_given=False).stage == STAGE_DONE


def test_legacy_progress_counts_as_started_even_without_the_new_timestamp():
    assert stages.participant_has_started(None) is False
    assert stages.participant_has_started(SimpleNamespace(study_started_at=None)) is False
    for field, value in (
        ("consent_decided_at", object()),
        ("consent_given", False),
        ("instructions_completed_at", object()),
        ("instructions_completed", True),
        ("study_submitted_at", object()),
        ("skipped_at", object()),
    ):
        row = SimpleNamespace(
            study_started_at=None,
            consent_decided_at=None,
            consent_given=None,
            instructions_completed_at=None,
            instructions_completed=False,
            study_submitted_at=None,
            skipped_at=None,
        )
        setattr(row, field, value)
        assert stages.participant_has_started(row) is True, field
