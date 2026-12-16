"""Inline questionnaire configuration and answer validation.

The parser rules and the runtime validator are tested without a database: they
are the two places that must agree about what a valid inline task is.
"""

from __future__ import annotations

import pytest

from trac_timeuse.inline_tasks import (
    InlineTaskValidationError,
    inline_task_schema_revision,
    question_keys_from_sections,
    validate_inline_answers,
)
from trac_timeuse.parsers.studies_config import (
    CfgFileExternalTask,
    get_external_task_callback_tokens,
    get_external_task_effective_config,
    validate_external_tasks_for_study,
)


def _sections() -> list[dict]:
    return [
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
    ]


def _task(**overrides) -> CfgFileExternalTask:
    payload = {
        "task_key": "short_feedback",
        "task_type": "inline_questionnaire",
        "name": {"en": "Short questions"},
        "description": {"en": "A few questions after the diary."},
        "task_level": 1,
        "sections": _sections(),
    }
    payload.update(overrides)
    return CfgFileExternalTask(**payload)


def _validate(task: CfgFileExternalTask) -> None:
    validate_external_tasks_for_study(
        study_name_short="demo_study",
        allow_unlisted_participants=False,
        study_participant_ids=["p1"],
        external_tasks=[task],
    )


def test_valid_inline_task_and_effective_config():
    task = _task()
    _validate(task)

    effective = get_external_task_effective_config(task)
    assert effective["task_type"] == "inline_questionnaire"
    assert len(effective["sections"]) == 2
    assert effective["sections"][0]["questions"][0]["question_key"] == "age"
    assert get_external_task_callback_tokens(task, ["p1"]) == []


def test_inline_task_rejects_external_only_fields():
    for field, value in (
        ("outbound_url", "https://example.org/s?token={token}"),
        ("outbound_tokens", []),
        ("callback_token_name", "token"),
        ("confirmation_type", "none"),
        ("allow_self_confirmation", False),
        ("self_confirmation_delay_minutes", 5),
    ):
        task = _task(**{field: value})
        with pytest.raises(ValueError, match="does not use"):
            _validate(task)


def test_inline_task_requires_sections():
    task = _task(sections=[])
    with pytest.raises(ValueError, match="at least one section"):
        _validate(task)


def test_inline_question_validation():
    duplicate = _sections()
    duplicate[0]["questions"][1]["question_key"] = "age"
    with pytest.raises(ValueError, match="duplicate question_key"):
        _validate(_task(sections=duplicate))

    bad_key = _sections()
    bad_key[0]["questions"][0]["question_key"] = "Age"
    with pytest.raises(ValueError, match="invalid question_key"):
        _validate(_task(sections=bad_key))

    bad_label = _sections()
    bad_label[1]["questions"][0]["labels"] = {"6": {"en": "Too high"}}
    with pytest.raises(ValueError, match="keys '1' to '5'"):
        _validate(_task(sections=bad_label))

    no_options = _sections()
    no_options[0]["questions"][1]["options"] = []
    # Pydantic accepts an empty list, the study validator rejects it.
    with pytest.raises(ValueError, match="at least one option"):
        _validate(_task(sections=no_options))

    bad_min_max = _sections()
    bad_min_max[0]["questions"][0]["min"] = 100
    bad_min_max[0]["questions"][0]["max"] = 10
    with pytest.raises(ValueError, match="min greater than max"):
        _validate(_task(sections=bad_min_max))

    bad_length = _sections()
    bad_length[1]["questions"][1]["max_length"] = 5001
    with pytest.raises(ValueError, match="max_length must be"):
        _validate(_task(sections=bad_length))


def test_external_link_task_rejects_sections():
    task = CfgFileExternalTask(
        task_key="payment",
        name={"en": "Payment"},
        outbound_url="https://example.org/p?token={token}",
        outbound_tokens=[
            {"name": "token", "by_participant": {"p1": "tok-1"}}
        ],
        sections=_sections(),
    )
    with pytest.raises(ValueError, match="inline_questionnaire"):
        _validate(task)


def test_answer_validation_accepts_and_normalises_valid_answers():
    sections = _sections()
    answers = validate_inline_answers(
        sections,
        {"age": 34, "education": "university", "clarity": 4, "improve": "  More space  "},
    )
    assert answers == {
        "age": 34,
        "education": "university",
        "clarity": 4,
        "improve": "More space",
    }
    # An optional question may be omitted.
    assert validate_inline_answers(
        sections, {"age": 34, "education": "school", "clarity": 1}
    ) == {"age": 34, "education": "school", "clarity": 1}


def test_answer_validation_rejects_invalid_answers():
    sections = _sections()
    with pytest.raises(InlineTaskValidationError, match="Unknown question key"):
        validate_inline_answers(sections, {"age": 34, "nope": "x"})
    with pytest.raises(InlineTaskValidationError, match="required"):
        validate_inline_answers(sections, {"education": "school", "clarity": 3})
    with pytest.raises(InlineTaskValidationError, match="whole number"):
        validate_inline_answers(
            sections, {"age": "34", "education": "school", "clarity": 3}
        )
    with pytest.raises(InlineTaskValidationError, match="at least 18"):
        validate_inline_answers(
            sections, {"age": 12, "education": "school", "clarity": 3}
        )
    with pytest.raises(InlineTaskValidationError, match="1 to 5"):
        validate_inline_answers(
            sections, {"age": 34, "education": "school", "clarity": 6}
        )
    with pytest.raises(InlineTaskValidationError, match="unknown option"):
        validate_inline_answers(
            sections, {"age": 34, "education": "phd", "clarity": 3}
        )
    with pytest.raises(InlineTaskValidationError, match="at most 500"):
        validate_inline_answers(
            sections,
            {"age": 34, "education": "school", "clarity": 3, "improve": "x" * 501},
        )


def test_schema_revision_and_question_order_are_stable():
    sections = _sections()
    assert question_keys_from_sections(sections) == [
        "age",
        "education",
        "clarity",
        "improve",
    ]
    assert inline_task_schema_revision(sections) == inline_task_schema_revision(
        _sections()
    )
    changed = _sections()
    changed[0]["questions"][0]["text"] = {"en": "Your current age"}
    assert inline_task_schema_revision(sections) != inline_task_schema_revision(
        changed
    )
