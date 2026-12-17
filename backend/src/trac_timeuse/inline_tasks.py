"""Helpers shared by inline questionnaire tasks.

The task definition lives in ``StudyExternalTask.config["sections"]``. This
module keeps the two things that must agree between submission, export and the
participant payload in one place: validating answers against the definition and
hashing the definition so old answers can always be read with the questions
they were given.
"""

from __future__ import annotations

import hashlib
import json
import secrets
from typing import Any, Dict, List

QUESTION_TYPE_SCALE_5 = "scale_5"
QUESTION_TYPE_SINGLE_CHOICE = "single_choice"
QUESTION_TYPE_NUMBER = "number"
QUESTION_TYPE_TEXT = "text"
INLINE_QUESTION_TYPES = (
    QUESTION_TYPE_SCALE_5,
    QUESTION_TYPE_SINGLE_CHOICE,
    QUESTION_TYPE_NUMBER,
    QUESTION_TYPE_TEXT,
)

DEFAULT_INLINE_TEXT_MAX_LENGTH = 2000
MAX_INLINE_TEXT_LENGTH = 5000


class InlineTaskValidationError(ValueError):
    """Submitted answers do not satisfy the task's question definition."""


def generate_assignment_token() -> str:
    """Opaque internal token for an inline-task assignment.

    The token is never shown to participants or admins and is not used for
    authorization; it exists because the assignment table keeps a unique,
    non-null token column for every task kind.
    """
    return secrets.token_urlsafe(24)


def sections_from_config(config: Any) -> List[Dict[str, Any]]:
    """Return the stored question sections from a task's config blob."""
    if not isinstance(config, dict):
        return []
    sections = config.get("sections")
    if not isinstance(sections, list):
        return []
    return [section for section in sections if isinstance(section, dict)]


def question_keys_from_sections(sections: List[Dict[str, Any]]) -> List[str]:
    """All question keys in display order."""
    keys: List[str] = []
    for section in sections:
        for question in section.get("questions") or []:
            if not isinstance(question, dict):
                continue
            key = question.get("question_key")
            if isinstance(key, str) and key:
                keys.append(key)
    return keys


def inline_task_schema_revision(sections: List[Dict[str, Any]]) -> str:
    """Stable hash of a question definition, stored with every response."""
    canonical = json.dumps(
        sections, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def validate_inline_answers(
    sections: List[Dict[str, Any]], answers: Any
) -> Dict[str, Any]:
    """Validate and normalise submitted answers against the question definition.

    Unknown keys are rejected rather than ignored: a client bug or a renamed
    question must not silently drop a participant's answer.

    @param sections Stored sections list from the task config.
    @param answers Submitted mapping of question_key -> value.
    @returns The normalised answers map (unanswered optional questions omitted).
    @raises InlineTaskValidationError When any rule is violated.
    """
    if not isinstance(answers, dict):
        raise InlineTaskValidationError("Answers must be an object keyed by question_key.")

    questions: Dict[str, Dict[str, Any]] = {}
    for section in sections:
        for question in section.get("questions") or []:
            if not isinstance(question, dict):
                continue
            key = question.get("question_key")
            if isinstance(key, str):
                questions[key] = question

    unknown = sorted(set(answers) - set(questions))
    if unknown:
        raise InlineTaskValidationError(
            f"Unknown question key(s): {', '.join(unknown)}"
        )

    normalized: Dict[str, Any] = {}
    for key, question in questions.items():
        value = answers.get(key)
        question_type = question.get("type")
        required = bool(question.get("required", False))

        if value is None or (isinstance(value, str) and not value.strip()):
            if required:
                raise InlineTaskValidationError(
                    f"Question '{key}' is required."
                )
            continue

        if question_type == QUESTION_TYPE_SCALE_5:
            if isinstance(value, bool) or not isinstance(value, int):
                raise InlineTaskValidationError(
                    f"Question '{key}' must be answered with an integer from 1 to 5."
                )
            if not 1 <= value <= 5:
                raise InlineTaskValidationError(
                    f"Question '{key}' must be answered with an integer from 1 to 5."
                )
            normalized[key] = value
        elif question_type == QUESTION_TYPE_NUMBER:
            if isinstance(value, bool) or not isinstance(value, int):
                raise InlineTaskValidationError(
                    f"Question '{key}' must be answered with a whole number."
                )
            minimum = question.get("min")
            maximum = question.get("max")
            if isinstance(minimum, int) and value < minimum:
                raise InlineTaskValidationError(
                    f"Question '{key}' must be at least {minimum}."
                )
            if isinstance(maximum, int) and value > maximum:
                raise InlineTaskValidationError(
                    f"Question '{key}' must be at most {maximum}."
                )
            normalized[key] = value
        elif question_type == QUESTION_TYPE_TEXT:
            if not isinstance(value, str):
                raise InlineTaskValidationError(
                    f"Question '{key}' must be answered with text."
                )
            text = value.strip()
            max_length = question.get("max_length", DEFAULT_INLINE_TEXT_MAX_LENGTH)
            if isinstance(max_length, int) and len(text) > max_length:
                raise InlineTaskValidationError(
                    f"Question '{key}' must be at most {max_length} characters."
                )
            normalized[key] = text
        elif question_type == QUESTION_TYPE_SINGLE_CHOICE:
            if not isinstance(value, str):
                raise InlineTaskValidationError(
                    f"Question '{key}' must be answered with one option key."
                )
            option_keys = {
                option.get("key")
                for option in question.get("options") or []
                if isinstance(option, dict)
            }
            if value not in option_keys:
                raise InlineTaskValidationError(
                    f"Question '{key}' has an unknown option '{value}'."
                )
            normalized[key] = value
        else:  # pragma: no cover - rejected by config validation earlier
            raise InlineTaskValidationError(
                f"Question '{key}' has unsupported type '{question_type}'."
            )

    return normalized
