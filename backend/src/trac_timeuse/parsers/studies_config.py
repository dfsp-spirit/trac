# config/study_config.py
from typing import Annotated, List, Literal, Optional, Any, Dict, Union, Sequence
from datetime import datetime, timezone
from pydantic import (
    BaseModel,
    model_validator,
    field_validator,
    Field,
    ConfigDict,
    StrictBool,
    StrictInt,
    ValidationError,
)
import yaml
import json
from pathlib import Path
import re
from functools import lru_cache
import logging
from .activities_config import (
    ActivitiesConfig,
    load_activities_config,
    get_activity_codes_set,
    get_all_activity_codes,
)
from ..timing import validate_timing_settings
from ..models import REPORT_MODE_PROXY, REPORT_MODE_SELF, REPORT_MODES
from ..formats import (
    STUDIES_CONFIG_SCHEMA_VERSION,
    UnsupportedSchemaVersionError,
    coerce_schema_version,
)
from ..display_names import validate_participant_display_names
from ..participant_identity import (
    ParticipantIdentityError,
    validate_participant_id_policy as _validate_policy_name,
)
from ..participant_ids import (
    PARTICIPANT_ID_POLICY_ALIAS,
    InvalidParticipantIdError,
    normalize_participant_ids,
)
from ..study_names import validate_study_name_short
from ..contacts import normalize_email_address
from ..study_texts import study_text_values_from_object, validate_study_text_values

# Oldest studies_config schema this reader still parses. Currently only the
# current shape is understood, so the floor equals the version above.
OLDEST_READABLE_STUDIES_CONFIG_SCHEMA_VERSION = 1

logger = logging.getLogger(__name__)


class CfgFileDayLabel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    display_order: int
    display_name: Optional[Union[str, Dict[str, str]]] = None
    display_names: Optional[Dict[str, str]] = None

    def get_display_names(self, default_language: str) -> Dict[str, str]:
        if isinstance(self.display_names, dict):
            return self.display_names
        if isinstance(self.display_name, dict):
            return self.display_name
        if isinstance(self.display_name, str):
            return {default_language: self.display_name}
        return {}


class CfgFileDayGroup(BaseModel):
    """One shortcut group for the copy dialog ("All work days", "Weekend").

    The grouping is study content, not an app concept: a study may run a
    Mon-Fri week, a Sun-Thu week or a school week. The app therefore never
    derives groups from weekday names; the config states them.

    Example:
    {
        "key": "workdays",
        "names": {"en": "All work days", "de": "Alle Werktage"},
        "days": ["monday", "tuesday", "wednesday", "thursday", "friday"]
    }

    `days` references `day_labels.name`. `names` is localized content like a
    day's `display_names`, so it must cover the study default language.
    """

    model_config = ConfigDict(extra="forbid")

    key: str
    names: Dict[str, str]
    days: List[str]

    @field_validator("key")
    @classmethod
    def validate_key(cls, value: str) -> str:
        normalized = value.strip() if isinstance(value, str) else ""
        if not normalized:
            raise ValueError("day_groups entry must define a non-empty key")
        if not re.match(r"^[a-z0-9_]+$", normalized):
            raise ValueError(
                f'day_groups entry key "{value}" is invalid. '
                "Use lowercase letters, numbers, and underscores only."
            )
        return normalized

    @field_validator("names")
    @classmethod
    def validate_names(cls, value: Dict[str, str]) -> Dict[str, str]:
        if not isinstance(value, dict) or not value:
            raise ValueError(
                "day_groups entry must define at least one localized name in 'names'"
            )
        for language, text in value.items():
            if not isinstance(language, str) or not language.strip():
                raise ValueError(
                    "day_groups entry has an empty language code in 'names'"
                )
            if not isinstance(text, str) or not text.strip():
                raise ValueError(
                    f'day_groups entry name for language "{language}" '
                    "must be a non-empty string"
                )
        return value

    @field_validator("days")
    @classmethod
    def validate_days(cls, value: List[str]) -> List[str]:
        if not isinstance(value, list) or not value:
            raise ValueError(
                "day_groups entry must reference at least one day in 'days'"
            )
        normalized: List[str] = []
        for day_name in value:
            if not isinstance(day_name, str) or not day_name.strip():
                raise ValueError(
                    "day_groups entry 'days' must contain non-empty day label names"
                )
            stripped = day_name.strip()
            if stripped in normalized:
                raise ValueError(
                    f'day_groups entry references day "{stripped}" more than once'
                )
            normalized.append(stripped)
        return normalized


def validate_day_group_definitions(
    day_groups: List[CfgFileDayGroup],
    day_label_names: List[str],
    default_language: str,
    study_name_short: str,
) -> None:
    """Validate study day groups against the study's day labels.

    Shared by the config-file parser and the admin import payload so both
    entry points reject the same broken definitions.
    """
    known_days = {name.strip() for name in day_label_names if name and name.strip()}
    seen_keys: set[str] = set()
    for group in day_groups:
        if group.key in seen_keys:
            raise ValueError(
                f"Study '{study_name_short}': "
                f'day_groups contains duplicate key "{group.key}"'
            )
        seen_keys.add(group.key)

        unknown = [day for day in group.days if day not in known_days]
        if unknown:
            raise ValueError(
                f"Study '{study_name_short}': "
                f'day_groups entry "{group.key}" references unknown day(s): '
                f"{', '.join(unknown)}. Valid day labels: "
                f"{', '.join(sorted(known_days))}"
            )

        if default_language not in group.names:
            raise ValueError(
                f"Study '{study_name_short}': "
                f'day_groups entry "{group.key}" must provide a name for the '
                f'study default language "{default_language}"'
            )


class CfgFileLoggedActivity(BaseModel):
    model_config = ConfigDict(extra="forbid")

    timeline: str
    activity_code: int
    start_minutes: int
    end_minutes: int


TASK_TYPE_EXTERNAL_LINK = "external_link"
TASK_TYPE_INLINE_QUESTIONNAIRE = "inline_questionnaire"
EXTERNAL_TASK_TYPES = (TASK_TYPE_EXTERNAL_LINK, TASK_TYPE_INLINE_QUESTIONNAIRE)


class CfgFileExternalTaskOutboundToken(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    by_participant: Optional[Dict[str, str]] = None
    open_pool: Optional[List[str]] = None


DEFAULT_SELF_CONFIRMATION_DELAY_MINUTES = 5
MAX_SELF_CONFIRMATION_DELAY_MINUTES = 1440

INLINE_QUESTION_TYPE_SCALE_5 = "scale_5"
INLINE_QUESTION_TYPE_SINGLE_CHOICE = "single_choice"
INLINE_QUESTION_TYPE_NUMBER = "number"
INLINE_QUESTION_TYPE_TEXT = "text"
INLINE_QUESTION_TYPES = (
    INLINE_QUESTION_TYPE_SCALE_5,
    INLINE_QUESTION_TYPE_SINGLE_CHOICE,
    INLINE_QUESTION_TYPE_NUMBER,
    INLINE_QUESTION_TYPE_TEXT,
)
DEFAULT_INLINE_TEXT_MAX_LENGTH = 2000
MAX_INLINE_TEXT_LENGTH = 5000


class CfgFileInlineQuestionOption(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str
    label: Dict[str, str]


class CfgFileInlineQuestionScale5(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question_key: str
    type: Literal["scale_5"]
    text: Dict[str, str]
    required: StrictBool = False
    # Optional localized labels for individual points, keyed "1".."5".
    labels: Optional[Dict[str, Dict[str, str]]] = None


class CfgFileInlineQuestionSingleChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question_key: str
    type: Literal["single_choice"]
    text: Dict[str, str]
    required: StrictBool = False
    options: List[CfgFileInlineQuestionOption]


class CfgFileInlineQuestionNumber(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question_key: str
    type: Literal["number"]
    text: Dict[str, str]
    required: StrictBool = False
    min: Optional[StrictInt] = None
    max: Optional[StrictInt] = None


class CfgFileInlineQuestionText(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question_key: str
    type: Literal["text"]
    text: Dict[str, str]
    required: StrictBool = False
    max_length: StrictInt = DEFAULT_INLINE_TEXT_MAX_LENGTH


CfgFileInlineQuestion = Annotated[
    Union[
                CfgFileInlineQuestionScale5,
                CfgFileInlineQuestionSingleChoice,
                CfgFileInlineQuestionNumber,
                CfgFileInlineQuestionText,
    ],
    Field(discriminator="type"),
]


class CfgFileInlineQuestionSection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Optional[Dict[str, str]] = None
    questions: List[CfgFileInlineQuestion] = Field(min_length=1)


class CfgFileExternalTask(BaseModel):
    model_config = ConfigDict(extra="forbid")

    """Study-config entry for one follow-up task.

    Example (external link):
    {
        "task_key": "payment",
                "name": {"en": "Payment Survey"},
                "description": {"en": "Complete payment handoff"},
                "outbound_url": "https://example.org/payment?src=trac&pid={participant_id}&study={study_name}&task={task_key}&token={survey_token}",
        "confirmation_type": "none",
                "outbound_tokens": [
                    {
                        "name": "survey_token",
                        "by_participant": {
                            "p1": "tok-user-1",
                            "p2": "tok-user-2"
                        }
                    }
                ],
                "callback_token_name": "survey_token"
    }

    Example (inline questionnaire):
    {
                "task_key": "short_feedback",
                "task_type": "inline_questionnaire",
                "name": {"en": "Short questions"},
                "task_level": 1,
                "sections": [
                    {
                        "title": {"en": "About you"},
                        "questions": [
                            {
                                "question_key": "age",
                                "type": "number",
                                "text": {"en": "Your age"},
                                "required": true
                            }
                        ]
                    }
                ]
    }

    Notes:
        - "outbound_tokens" can define one or more named token groups.
        - Each token group must provide exactly one token per listed participant.
        - "callback_token_name" controls which token group is used for backend callback
            confirmation. If omitted, the first outbound token group is used.
        - Supported outbound_url placeholders are:
            {participant_id}, {study_name}, {task_key}, and all outbound token names.
                - Inline questionnaires are answered inside TRAC. They do not accept
                    outbound_url, outbound_tokens, callback settings or self-confirmation;
                    tokens are generated internally per participant.
    """

    # Stable machine key for this task in API payloads and callbacks.
    task_key: str
    # What the task asks the participant to do; see models.TASK_TYPES.
    task_type: Literal["external_link", "inline_questionnaire"] = "external_link"
    # Human-facing localized task name shown in admin and participant views.
    name: Dict[str, str]
    # Optional long description shown next to the task name.
    description: Optional[Dict[str, str]] = None
    # URL template of the external task target (external links only).
    outbound_url: Optional[str] = None
    # Supported values: "none" (manual completion) or "callback" (backend callback).
    confirmation_type: str = "none"
    # Inline questionnaires only: ordered question sections.
    sections: List[CfgFileInlineQuestionSection] = Field(default_factory=list)
    # Named outbound token groups.
    outbound_tokens: List[CfgFileExternalTaskOutboundToken] = Field(
        default_factory=list
    )
    # Token group used as callback proof token.
    callback_token_name: Optional[str] = None
    # Tasks with higher level are gated until all lower levels are completed.
    task_level: int = 1
    # Optional reference to an HMAC shared secret (configured in .env) used
    # to sign callback return URLs. When set the remote system must include a
    # valid HMAC in the callback query string.
    hmac_secret_reference: Optional[str] = None
    # When true on a callback task, the participant may self-report completion
    # after launching the task and waiting the configured delay. Recorded as
    # confirmation_source="self_reported"; a late provider callback upgrades it.
    allow_self_confirmation: StrictBool = False
    self_confirmation_delay_minutes: StrictInt = (
        DEFAULT_SELF_CONFIRMATION_DELAY_MINUTES
    )


def _extract_template_placeholders(template: str) -> List[str]:
    return re.findall(r"\{([a-zA-Z0-9_]+)\}", template or "")


def get_external_task_callback_token_name(external_task: CfgFileExternalTask) -> str:
    if external_task.task_type == TASK_TYPE_INLINE_QUESTIONNAIRE:
        raise ValueError("Inline questionnaire tasks do not use callback tokens.")
    if external_task.callback_token_name and external_task.callback_token_name.strip():
        return external_task.callback_token_name.strip()
    return external_task.outbound_tokens[0].name


def serialize_inline_sections(
    sections: Sequence[CfgFileInlineQuestionSection],
) -> List[Dict[str, Any]]:
    """Plain-JSON representation stored in the task config."""
    return [section.model_dump(exclude_none=True) for section in sections]


def rewrite_external_task_token_keys(
    external_task: CfgFileExternalTask,
    participant_id_by_supplied: Optional[Dict[str, str]],
) -> None:
    """Rewrite ``by_participant`` keys from supplied ids to app keys in place.

    The stored task config is looked up by the app key at runtime. A
    hand-written config keys it by supplied id; a runtime-config backup already
    keys it by app key, and the map leaves those entries unchanged. Call this
    once before reading the tokens, so the token order matches the app-key
    order passed to :func:`get_external_task_callback_tokens`.
    """
    if external_task.task_type == TASK_TYPE_INLINE_QUESTIONNAIRE:
        return
    mapping = participant_id_by_supplied or {}
    for token_group in external_task.outbound_tokens:
        if token_group.by_participant:
            token_group.by_participant = {
                mapping.get(supplied_id, supplied_id): token
                for supplied_id, token in token_group.by_participant.items()
            }


def get_external_task_callback_tokens(
    external_task: CfgFileExternalTask, study_participant_ids: List[str]
) -> List[str]:
    if external_task.task_type == TASK_TYPE_INLINE_QUESTIONNAIRE:
        return []
    callback_token_name = get_external_task_callback_token_name(external_task)
    callback_token_group = next(
        token_group
        for token_group in external_task.outbound_tokens
        if token_group.name == callback_token_name
    )
    if callback_token_group.open_pool:
        return list(callback_token_group.open_pool)
    if not callback_token_group.by_participant:
        return []
    return [
        callback_token_group.by_participant[participant_id]
        for participant_id in study_participant_ids
    ]


def get_external_task_effective_config(
    external_task: CfgFileExternalTask,
    participant_id_by_supplied: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    if external_task.task_type == TASK_TYPE_INLINE_QUESTIONNAIRE:
        return {
            "task_type": TASK_TYPE_INLINE_QUESTIONNAIRE,
            "name_i18n": dict(external_task.name),
            "description": dict(external_task.description or {}),
            "task_level": external_task.task_level,
            "sections": serialize_inline_sections(external_task.sections),
        }
    result: Dict[str, Any] = {
        "name_i18n": dict(external_task.name),
        "description": dict(external_task.description or {}),
        "outbound_tokens": [
            {
                "name": token_group.name,
                # The stored task config is looked up by app key at runtime, so
                # rewrite the supplied-id keys once, at import time.
                "by_participant": {
                    (participant_id_by_supplied or {}).get(supplied_id, supplied_id): token
                    for supplied_id, token in (token_group.by_participant or {}).items()
                },
                **(
                    {"open_pool": list(token_group.open_pool)}
                    if token_group.open_pool
                    else {}
                ),
            }
            for token_group in external_task.outbound_tokens
        ],
        "callback_token_name": get_external_task_callback_token_name(external_task),
        "task_level": external_task.task_level,
        "allow_self_confirmation": external_task.allow_self_confirmation,
        "self_confirmation_delay_minutes": external_task.self_confirmation_delay_minutes,
    }
    if external_task.hmac_secret_reference:
        result["hmac_secret_reference"] = external_task.hmac_secret_reference
    return result


_ALLOWED_EXTERNAL_TASK_CONFIRMATION_TYPES = {"none", "callback"}

_INLINE_TASK_FORBIDDEN_FIELDS = (
    "outbound_url",
    "outbound_tokens",
    "callback_token_name",
    "hmac_secret_reference",
    "confirmation_type",
    "allow_self_confirmation",
    "self_confirmation_delay_minutes",
)


def _validate_localized_map(value: Any, context: str) -> None:
    if not isinstance(value, dict) or not value:
        raise ValueError(f"{context} must define at least one language entry")
    for language, text in value.items():
        if (
            not isinstance(language, str)
            or not language.strip()
            or not isinstance(text, str)
            or not text.strip()
        ):
            raise ValueError(f"{context} has invalid localized text entries")


def _validate_inline_task_sections(
    *,
    study_name_short: str,
    task_key: str,
    sections: Sequence[CfgFileInlineQuestionSection],
) -> None:
    prefix = f"Study '{study_name_short}': inline task '{task_key}'"
    if not sections:
        raise ValueError(f"{prefix} must define at least one section")

    seen_question_keys: set[str] = set()
    for section_index, section in enumerate(sections, start=1):
        if section.title is not None:
            _validate_localized_map(
                section.title, f"{prefix} section {section_index} title"
            )
        if not section.questions:
            raise ValueError(
                f"{prefix} section {section_index} must define at least one question"
            )
        for question in section.questions:
            if not isinstance(question.question_key, str) or not re.match(
                r"^[a-z0-9_]+$", question.question_key
            ):
                raise ValueError(
                    f"{prefix} has invalid question_key '{question.question_key}'. "
                    "Use lowercase letters, numbers, and underscores only."
                )
            if question.question_key in seen_question_keys:
                raise ValueError(
                    f"{prefix} has duplicate question_key '{question.question_key}'"
                )
            seen_question_keys.add(question.question_key)
            _validate_localized_map(
                question.text,
                f"{prefix} question '{question.question_key}' text",
            )

            if question.type == INLINE_QUESTION_TYPE_SCALE_5:
                if question.labels is not None:
                    if not isinstance(question.labels, dict) or not question.labels:
                        raise ValueError(
                            f"{prefix} question '{question.question_key}' labels must not be empty"
                        )
                    for label_key, label_map in question.labels.items():
                        if label_key not in {"1", "2", "3", "4", "5"}:
                            raise ValueError(
                                f"{prefix} question '{question.question_key}' labels "
                                "must use keys '1' to '5'"
                            )
                        _validate_localized_map(
                            label_map,
                            f"{prefix} question '{question.question_key}' label '{label_key}'",
                        )
            elif question.type == INLINE_QUESTION_TYPE_SINGLE_CHOICE:
                if not question.options:
                    raise ValueError(
                        f"{prefix} question '{question.question_key}' must define at least one option"
                    )
                seen_option_keys: set[str] = set()
                for option in question.options:
                    if not isinstance(option.key, str) or not re.match(
                        r"^[a-z0-9_]+$", option.key
                    ):
                        raise ValueError(
                            f"{prefix} question '{question.question_key}' has invalid option key "
                            f"'{option.key}'. Use lowercase letters, numbers, and underscores only."
                        )
                    if option.key in seen_option_keys:
                        raise ValueError(
                            f"{prefix} question '{question.question_key}' has duplicate option key "
                            f"'{option.key}'"
                        )
                    seen_option_keys.add(option.key)
                    _validate_localized_map(
                        option.label,
                        f"{prefix} question '{question.question_key}' option '{option.key}' label",
                    )
            elif question.type == INLINE_QUESTION_TYPE_NUMBER:
                if (
                    question.min is not None
                    and question.max is not None
                    and question.min > question.max
                ):
                    raise ValueError(
                        f"{prefix} question '{question.question_key}' has min greater than max"
                    )
            elif question.type == INLINE_QUESTION_TYPE_TEXT:
                if (
                    question.max_length < 1
                    or question.max_length > MAX_INLINE_TEXT_LENGTH
                ):
                    raise ValueError(
                        f"{prefix} question '{question.question_key}' max_length must be "
                        f"between 1 and {MAX_INLINE_TEXT_LENGTH}"
                    )


def _validate_hmac_secret_reference(
    *,
    study_name_short: str,
    task_key: str,
    hmac_secret_reference: str,
) -> None:
    """Validate that a task's hmac_secret_reference exists in the configured secrets."""
    if not isinstance(hmac_secret_reference, str) or not hmac_secret_reference.strip():
        raise ValueError(
            f"Study '{study_name_short}': external task '{task_key}' "
            "hmac_secret_reference must be a non-empty string"
        )
    # Defer import of settings to avoid circular dependency at module level.
    from ..settings import settings  # noqa: PLC0415

    available_secrets = settings.external_task_hmac_secrets
    if hmac_secret_reference not in available_secrets:
        raise ValueError(
            f"Study '{study_name_short}': external task '{task_key}' "
            f"hmac_secret_reference '{hmac_secret_reference}' not found in "
            "TUD_EXTERNAL_TASK_HMAC_SECRETS. Configure this secret in your .env file."
        )


def validate_public_listing(
    *,
    study_name_short: str,
    is_listed_publicly: bool,
    allow_unlisted_participants: bool,
) -> None:
    """Refuse a public listing for a study nobody can join without an invitation.

    An invitation-only study has no way in from the public list, so honouring the
    flag would produce a listing whose links all fail. Saying so is cheaper for
    the study author than silently ignoring the flag, and it keeps "listed" a
    statement about the study rather than a wish.
    """
    if not is_listed_publicly:
        return
    if allow_unlisted_participants:
        return
    raise ValueError(
        f"Study '{study_name_short}': is_listed_publicly requires an open study "
        "(allow_unlisted_participants: true). An invitation-only study cannot be "
        "joined from the public study list, so it must not be listed there."
    )


def validate_report_mode(
    *,
    study_name_short: str,
    report_mode: str,
    allow_unlisted_participants: bool,
    study_participant_ids: Sequence[str] = (),
) -> None:
    """Refuse a configuration that cannot be a proxy study.

    A proxy study is filled in by a parent, one questionnaire per child, for a
    fixed roster the KI uploads before the study starts
    (``dev_tools/plans/proxy_studies.md`` §0). Two consequences are checked here,
    because each would produce participants that no roster knows:

    * it cannot be open - an unlisted id would become a stand-in participant
      that is neither a parent nor a child. Public listing needs no separate
      check: ``validate_public_listing`` already refuses a listed, closed study,
      and a proxy study is always closed.
    * it cannot declare participants in the configuration file - the roster
      upload is the only writer of the parent/child links, so a config-file id
      would sit in neither position.
    """
    if report_mode not in REPORT_MODES:
        raise ValueError(
            f"Study '{study_name_short}': report_mode must be one of "
            f"{list(REPORT_MODES)}, got '{report_mode}'."
        )
    if report_mode != REPORT_MODE_PROXY:
        return
    if allow_unlisted_participants:
        raise ValueError(
            f"Study '{study_name_short}': a proxy study is always invitation-only "
            "and must set allow_unlisted_participants: false. Its parents come "
            "from the KI's roster, so nobody may join without an invitation."
        )
    if study_participant_ids:
        raise ValueError(
            f"Study '{study_name_short}': a proxy study gets its participants "
            "from the roster upload, not from study_participant_ids. Remove the "
            "list from the configuration file."
        )


def validate_external_tasks_for_study(
    *,
    study_name_short: str,
    allow_unlisted_participants: bool,
    study_participant_ids: List[str],
    external_tasks: List[CfgFileExternalTask],
) -> None:
    if not external_tasks:
        return

    participant_ids_set = set(study_participant_ids)
    seen_task_keys: set[str] = set()

    for external_task in external_tasks:
        if not isinstance(external_task.task_key, str) or not re.match(
            r"^[a-z0-9_]+$", external_task.task_key
        ):
            raise ValueError(
                f"Study '{study_name_short}': external_tasks.task_key '{external_task.task_key}' is invalid. "
                "Use lowercase letters, numbers, and underscores only."
            )

        if external_task.task_key in seen_task_keys:
            raise ValueError(
                f"Study '{study_name_short}' has duplicate external task key '{external_task.task_key}'"
            )
        seen_task_keys.add(external_task.task_key)

        if not isinstance(external_task.name, dict) or not external_task.name:
            raise ValueError(
                f"Study '{study_name_short}': external task '{external_task.task_key}' must define a non-empty name"
            )

        if any(
            not isinstance(language, str)
            or not language.strip()
            or not isinstance(text, str)
            or not text.strip()
            for language, text in external_task.name.items()
        ):
            raise ValueError(
                f"Study '{study_name_short}': external task '{external_task.task_key}' has invalid localized name entries"
            )

        if external_task.description is not None and any(
            not isinstance(language, str)
            or not language.strip()
            or not isinstance(text, str)
            or not text.strip()
            for language, text in external_task.description.items()
        ):
            raise ValueError(
                f"Study '{study_name_short}': external task '{external_task.task_key}' has invalid localized description entries"
            )

        if external_task.task_type not in EXTERNAL_TASK_TYPES:
            raise ValueError(
                f"Study '{study_name_short}': external task '{external_task.task_key}' "
                f"has unsupported task_type '{external_task.task_type}'. "
                f"Allowed values: {list(EXTERNAL_TASK_TYPES)}"
            )

        if (
            not isinstance(external_task.task_level, int)
            or isinstance(external_task.task_level, bool)
            or external_task.task_level < 1
        ):
            raise ValueError(
                f"Study '{study_name_short}': external task '{external_task.task_key}' task_level must be an integer >= 1"
            )

        supplied_fields = set(getattr(external_task, "model_fields_set", set()))
        if external_task.task_type == TASK_TYPE_INLINE_QUESTIONNAIRE:
            forbidden = sorted(
                field
                for field in _INLINE_TASK_FORBIDDEN_FIELDS
                if field in supplied_fields
            )
            if forbidden:
                raise ValueError(
                    f"Study '{study_name_short}': inline questionnaire '{external_task.task_key}' "
                    f"does not use {', '.join(forbidden)}; participants answer it inside TRAC. "
                    "Remove those fields. If you intended to link to an external survey, "
                    'use task_type "external_link".'
                )
            _validate_inline_task_sections(
                study_name_short=study_name_short,
                task_key=external_task.task_key,
                sections=external_task.sections,
            )
            continue

        if "sections" in supplied_fields:
            raise ValueError(
                f"Study '{study_name_short}': external task '{external_task.task_key}' "
                "defines 'sections', which is only supported for "
                'task_type "inline_questionnaire".'
            )

        if (
            not isinstance(external_task.outbound_url, str)
            or not external_task.outbound_url.strip()
        ):
            raise ValueError(
                f"Study '{study_name_short}': external task '{external_task.task_key}' must define a non-empty outbound_url"
            )

        if (
            external_task.confirmation_type
            not in _ALLOWED_EXTERNAL_TASK_CONFIRMATION_TYPES
        ):
            raise ValueError(
                f"Study '{study_name_short}': external task '{external_task.task_key}' has unsupported confirmation_type "
                f"'{external_task.confirmation_type}'. Allowed values: {sorted(_ALLOWED_EXTERNAL_TASK_CONFIRMATION_TYPES)}"
            )

        if not isinstance(external_task.allow_self_confirmation, bool):
            raise ValueError(
                f"Study '{study_name_short}': external task '{external_task.task_key}' allow_self_confirmation must be a boolean"
            )

        if (
            not isinstance(external_task.self_confirmation_delay_minutes, int)
            or isinstance(external_task.self_confirmation_delay_minutes, bool)
            or not 0
            <= external_task.self_confirmation_delay_minutes
            <= MAX_SELF_CONFIRMATION_DELAY_MINUTES
        ):
            raise ValueError(
                f"Study '{study_name_short}': external task '{external_task.task_key}' "
                f"self_confirmation_delay_minutes must be an integer between 0 and {MAX_SELF_CONFIRMATION_DELAY_MINUTES}"
            )

        if external_task.allow_self_confirmation and external_task.confirmation_type != "callback":
            raise ValueError(
                f"Study '{study_name_short}': external task '{external_task.task_key}' "
                "allow_self_confirmation requires confirmation_type 'callback'"
            )

        if not external_task.outbound_tokens:
            raise ValueError(
                f"Study '{study_name_short}': external task '{external_task.task_key}' must define at least one outbound token group"
            )

        seen_token_group_names: set[str] = set()
        outbound_token_names: set[str] = set()
        for token_group in external_task.outbound_tokens:
            if not isinstance(token_group.name, str) or not re.match(
                r"^[a-z0-9_]+$", token_group.name
            ):
                raise ValueError(
                    f"Study '{study_name_short}': external task '{external_task.task_key}' has invalid outbound token name '{token_group.name}'"
                )

            if token_group.name in seen_token_group_names:
                raise ValueError(
                    f"Study '{study_name_short}': external task '{external_task.task_key}' has duplicate outbound token group '{token_group.name}'"
                )
            seen_token_group_names.add(token_group.name)
            outbound_token_names.add(token_group.name)

            has_by_participant = token_group.by_participant is not None
            has_open_pool = token_group.open_pool is not None

            if has_by_participant and has_open_pool:
                raise ValueError(
                    f"Study '{study_name_short}': external task '{external_task.task_key}' token group '{token_group.name}' must use either 'by_participant' or 'open_pool', not both"
                )

            if not has_by_participant and not has_open_pool:
                raise ValueError(
                    f"Study '{study_name_short}': external task '{external_task.task_key}' token group '{token_group.name}' must define either 'by_participant' or 'open_pool'"
                )

            if allow_unlisted_participants:
                if has_by_participant:
                    raise ValueError(
                        f"Study '{study_name_short}': external task '{external_task.task_key}' token group '{token_group.name}' uses 'by_participant', but open studies require 'open_pool'"
                    )
                # Validate open_pool tokens
                token_values = list(token_group.open_pool)
                if any(
                    not isinstance(token, str) or not token.strip()
                    for token in token_values
                ):
                    raise ValueError(
                        f"Study '{study_name_short}': external task '{external_task.task_key}' token group '{token_group.name}' open_pool contains empty token values"
                    )
                if len(set(token_values)) != len(token_values):
                    raise ValueError(
                        f"Study '{study_name_short}': external task '{external_task.task_key}' token group '{token_group.name}' open_pool contains duplicate tokens"
                    )
            else:
                if has_open_pool:
                    raise ValueError(
                        f"Study '{study_name_short}': external task '{external_task.task_key}' token group '{token_group.name}' uses 'open_pool', but closed studies require 'by_participant'"
                    )
                # Validate by_participant tokens (existing logic)
                participant_keys = set(token_group.by_participant.keys())
                # An empty map means "no tokens yet": a runtime-config export
                # deliberately carries no credentials, and a newly created task
                # has none. A *partial* map is still refused - that is a broken
                # config, not a pristine task.
                if participant_keys and participant_keys != participant_ids_set:
                    raise ValueError(
                        f"Study '{study_name_short}': external task '{external_task.task_key}' token group '{token_group.name}' must define tokens for exactly the study participants"
                    )
                token_values = list(token_group.by_participant.values())
                if any(
                    not isinstance(token, str) or not token.strip()
                    for token in token_values
                ):
                    raise ValueError(
                        f"Study '{study_name_short}': external task '{external_task.task_key}' token group '{token_group.name}' contains empty token values"
                    )
                if len(set(token_values)) != len(token_values):
                    raise ValueError(
                        f"Study '{study_name_short}': external task '{external_task.task_key}' token group '{token_group.name}' contains duplicate tokens"
                    )

        callback_token_name = get_external_task_callback_token_name(external_task)
        if callback_token_name not in outbound_token_names:
            raise ValueError(
                f"Study '{study_name_short}': external task '{external_task.task_key}' callback_token_name '{callback_token_name}' is not defined in outbound_tokens"
            )

        placeholders = set(_extract_template_placeholders(external_task.outbound_url))
        allowed_placeholders = {"participant_id", "study_name", "task_key"}.union(
            outbound_token_names
        )
        unknown_placeholders = sorted(placeholders - allowed_placeholders)
        if unknown_placeholders:
            raise ValueError(
                f"Study '{study_name_short}': external task '{external_task.task_key}' outbound_url contains unsupported placeholders: {unknown_placeholders}"
            )

        if callback_token_name not in placeholders:
            raise ValueError(
                f"Study '{study_name_short}': external task '{external_task.task_key}' outbound_url must include callback token placeholder '{{{callback_token_name}}}'"
            )

        if external_task.hmac_secret_reference:
            _validate_hmac_secret_reference(
                study_name_short=study_name_short,
                task_key=external_task.task_key,
                hmac_secret_reference=external_task.hmac_secret_reference,
            )


class CfgFileFooterLink(BaseModel):
    """A study-specific footer link with localized title.

    There is no "new tab" flag: the footer decides by origin. A link to our own
    server opens in a dialog (the study keeps the participant on the page they
    are working on), anything external opens in a new tab.
    """

    model_config = ConfigDict(extra="forbid")

    title: Dict[str, str]
    target_url: str


class CfgFileStudy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    name_short: str
    # Accept either a single-string description (legacy) or a localized map.
    description: Optional[Union[str, Dict[str, str]]] = None
    day_labels: List[CfgFileDayLabel] = Field(min_length=1)
    # Optional one-click target groups for the copy dialog. Empty means the
    # dialog shows no shortcut buttons.
    day_groups: List[CfgFileDayGroup] = Field(default_factory=list)
    study_participant_ids: List[str] = []
    # Optional id -> display name map ("Tim"). A seed for fixtures and demo
    # studies; production names belong in the roster upload, not in a file that
    # lives in the repository. The id list above stays the identity.
    participant_display_names: Dict[str, str] = Field(default_factory=dict)
    # The data-source axis (see models.REPORT_MODES): `self` - the participant
    # fills in their own diary - or `proxy` - a parent fills in one
    # questionnaire per child for a roster the KI uploads. A proxy study is
    # always closed; see validate_report_mode.
    report_mode: str = REPORT_MODE_SELF
    # Whether the supplied ids are replaced by a random alias in URLs
    # (`alias`, the default for a new study) or used as the app key
    # (`as_supplied`). Omitted on an existing study means "keep the stored
    # policy"; an open study must use `alias`.
    participant_id_policy: Optional[str] = None
    allow_unlisted_participants: bool = True
    # Opt-in: show the study on the entry page's public list, which is what a
    # visitor without an invitation link sees. Only an open study can be joined
    # there, so listing an invitation-only study is refused (see
    # validate_public_listing).
    is_listed_publicly: bool = False
    default_language: str = "en"  # default to English if not given
    supported_languages: Optional[List[str]] = None
    activities_json_file: Optional[Union[str, Dict[str, str]]] = None
    activities_json_files: Optional[Dict[str, str]] = None
    activities_json_data: Optional[Dict[str, Dict[str, Any]]] = None
    require_consent: bool = False
    # Opt-in (see the model): a study that wants the participant to be able to
    # abandon the diary has to say so.
    allow_skip_timeuse: bool = False
    # UI-only companion to allow_skip_timeuse: show the skip route in the review
    # screen's incomplete-submit notice. Default true; has no effect when
    # allow_skip_timeuse is false.
    show_skip_option_in_review_screen: bool = True
    # Opt-in (issue #186): offer the participant feedback entry on the diary page.
    allow_diary_feedback: bool = False
    # Proxy studies: offer the previous child's diary as a starting point.
    allow_template_copy: bool = True
    is_paused: bool = False
    require_diary_before_external_tasks: bool = False
    external_tasks: List[CfgFileExternalTask] = Field(default_factory=list)
    study_text_intro: Optional[Dict[str, str]] = None
    study_text_end_completed: Optional[Dict[str, str]] = None
    study_text_end_skipped: Optional[Dict[str, str]] = None
    study_text_end_noconsent: Optional[Dict[str, str]] = None
    study_text_consent: Optional[Dict[str, str]] = None
    study_text_instructions: Optional[Dict[str, str]] = None
    study_text_instructions_title: Optional[Dict[str, str]] = None
    study_text_proxy_handoff: Optional[Dict[str, str]] = None
    data_collection_start: datetime  # UTC-aware datetime, parsed from ISO 8601 string
    data_collection_end: datetime  # UTC-aware datetime, parsed from ISO 8601 string
    activities_logged_by_userid: Dict[str, Dict[str, List[CfgFileLoggedActivity]]] = (
        Field(default_factory=dict)
    )
    # Inactivity timeout configuration
    day_start_minutes: int = Field(
        default=0,
        description=(
            "Where the reporting day starts, in minutes after midnight. 0 = midnight, "
            "240 = the 04:00 convention of the legacy frontend."
        ),
    )
    num_recent_activities_shown: int = Field(
        default=5,
        ge=0,
        description=(
            "How many 'Used recently' shortcuts the participant's activity panel "
            "shows above the catalogue. 0 hides the section entirely."
        ),
    )
    time_step_minutes: int = Field(
        default=10,
        description=(
            "Smallest editable time step, in minutes: one of 5, 10, 15, 20, 30, "
            "60. The step must divide 1440 so midnight stays on the grid. 5 "
            "matches the quarter hours people actually type; 10 is the "
            "historical default."
        ),
    )
    min_duration_minutes: int = Field(
        default=10,
        description=(
            "Shortest activity, in minutes. Must be a multiple of "
            "time_step_minutes; it keeps blocks large enough to see and tap "
            "when the step is fine."
        ),
    )
    inactivity_timeout_minutes: int = Field(
        default=0,
        ge=0,
        description=(
            "Minutes of user inactivity before the server-side participant "
            "session ends. 0 (the default) disables the timeout. A value > 0 "
            "requires browser cookies; participants with cookies disabled "
            "cannot use the study."
        ),
    )
    inactivity_page_custom_text: Optional[Dict[str, str]] = Field(
        default=None,
        description="Localized plain text shown on the timeout page.",
    )
    # Study-specific footer links
    footer_links: Optional[List["CfgFileFooterLink"]] = Field(
        default=None,
        description="Optional list of study-specific footer links to display alongside server-wide legal links.",
    )
    hide_server_wide_links: bool = Field(
        default=False,
        description="When true, hide the server-wide legal links (imprint/privacy) from the footer.",
    )
    # Participant-facing contact (issue #193): one email address for the study
    # team, shown on the in-app contact page, plus an optional localized note
    # (validated with the other study texts; see `study_texts.py`).
    study_contact_email: Optional[str] = Field(
        default=None,
        description=(
            "Email address of the study team, shown on the in-app contact page. "
            "Leave unset to show only the deployment's technical support contact."
        ),
    )
    study_contact_note: Optional[Dict[str, str]] = Field(
        default=None,
        description=(
            "Optional localized note shown under the study contact address, "
            "e.g. office hours or 'mention your participant code'."
        ),
    )
    save_browser_identification: bool = Field(
        default=False,
        description=(
            "Opt-in. When true, capture browser/device identification data "
            "(raw user agent, parsed ua-parser-js result, and a few environment "
            "signals) once per participant and export it with the research data. "
            "Off by default because this is personal data that studies have to "
            "choose to collect deliberately; mention it in the consent text."
        ),
    )
    save_ux_events: bool = Field(
        default=False,
        description=(
            "Opt-in. When true, the participant client reports a small, fixed "
            "set of usability signals (refused saves with their validation code, "
            "searches that found nothing, API and client errors) so the study "
            "team can see where participants get stuck. The rows carry no "
            "participant id and are only read as aggregates, but this is still "
            "observation of participants: mention it in the consent text. Off "
            "by default."
        ),
    )

    def get_activities_json_files(self) -> Dict[str, str]:
        if isinstance(self.activities_json_files, dict) and self.activities_json_files:
            return self.activities_json_files

        if isinstance(self.activities_json_file, dict) and self.activities_json_file:
            return self.activities_json_file

        if (
            isinstance(self.activities_json_file, str)
            and self.activities_json_file.strip()
        ):
            return {self.default_language: self.activities_json_file}

        return {}

    def get_activities_json_data(self) -> Dict[str, Dict[str, Any]]:
        if isinstance(self.activities_json_data, dict) and self.activities_json_data:
            return self.activities_json_data
        return {}

    def get_supported_languages(self) -> List[str]:
        if self.supported_languages:
            deduplicated_languages: List[str] = []
            for language in self.supported_languages:
                if language not in deduplicated_languages:
                    deduplicated_languages.append(language)
            return deduplicated_languages
        available_languages = set(self.get_activities_json_files().keys()) | set(
            self.get_activities_json_data().keys()
        )
        return sorted(available_languages)

    def get_supported_activities_json_files(self) -> Dict[str, str]:
        files_by_lang = self.get_activities_json_files()
        supported_languages = self.get_supported_languages()
        return {
            language: files_by_lang[language]
            for language in supported_languages
            if language in files_by_lang
        }

    def get_supported_activities_json_data(self) -> Dict[str, Dict[str, Any]]:
        data_by_lang = self.get_activities_json_data()
        supported_languages = self.get_supported_languages()
        return {
            language: data_by_lang[language]
            for language in supported_languages
            if language in data_by_lang
        }

    def get_activities_json_file_for_language(
        self, language: Optional[str] = None
    ) -> Optional[str]:
        files_by_lang = self.get_supported_activities_json_files()
        if not files_by_lang:
            return None

        target_language = language or self.default_language
        return (
            files_by_lang.get(target_language)
            or files_by_lang.get(self.default_language)
            or files_by_lang.get("en")
        )

    def get_day_label_display_name(
        self, day_label_name: str, language: Optional[str] = None
    ) -> Optional[str]:
        target_language = language or self.default_language
        for day_label in self.day_labels:
            if day_label.name != day_label_name:
                continue
            display_names = day_label.get_display_names(self.default_language)
            return (
                display_names.get(target_language)
                or display_names.get(self.default_language)
                or display_names.get("en")
            )
        return None

    def get_study_text(
        self, field_name: str, language: Optional[str] = None
    ) -> Optional[str]:
        target_language = language or self.default_language
        text_map = getattr(self, field_name, None)
        if not isinstance(text_map, dict) or not text_map:
            return None
        return (
            text_map.get(target_language)
            or text_map.get(self.default_language)
            or text_map.get("en")
        )

    def get_description_map(self) -> Dict[str, str]:
        """Return description as a language->text map.

        If `description` is a string (legacy), return a single-entry map
        keyed by the study default language.
        """
        if isinstance(self.description, dict):
            return dict(self.description)
        if isinstance(self.description, str) and self.description.strip():
            return {self.default_language: self.description}
        return {}

    def get_logged_activities_by_participant(
        self,
    ) -> Dict[str, Dict[str, List[CfgFileLoggedActivity]]]:
        return self.activities_logged_by_userid

    @model_validator(mode="after")
    def validate_timing(self) -> "CfgFileStudy":
        try:
            validate_timing_settings(
                self.time_step_minutes, self.min_duration_minutes
            )
        except ValueError as exc:
            raise ValueError(f"Study '{self.name_short}': {exc}") from exc
        return self

    @model_validator(mode="after")
    def validate_name_short(self) -> "CfgFileStudy":
        self.name_short = validate_study_name_short(
            self.name_short, source=f"name_short of study '{self.name}'"
        )
        return self

    @model_validator(mode="after")
    def validate_day_labels(self) -> "CfgFileStudy":
        if not self.day_labels:
            raise ValueError(
                f"Study '{self.name_short}': day_labels must contain at least one day definition"
            )

        seen_names: set[str] = set()
        seen_display_orders: set[int] = set()

        for day_label in self.day_labels:
            normalized_name = day_label.name.strip() if day_label.name else ""
            if not normalized_name:
                raise ValueError(
                    f"Study '{self.name_short}': day_labels entries must define a non-empty name"
                )

            if not re.match(r"^[a-z0-9_]+$", normalized_name):
                raise ValueError(
                    f"Study '{self.name_short}': "
                    f'day_labels entry name "{day_label.name}" is invalid. '
                    "Use lowercase letters, numbers, and underscores only."
                )

            if day_label.display_order < 0:
                raise ValueError(
                    f"Study '{self.name_short}': "
                    f'day_labels entry "{normalized_name}" has invalid display_order '
                    f"{day_label.display_order}. display_order must be >= 0."
                )

            if normalized_name in seen_names:
                raise ValueError(
                    f"Study '{self.name_short}': "
                    f'day_labels contains duplicate name "{normalized_name}"'
                )
            seen_names.add(normalized_name)

            if day_label.display_order in seen_display_orders:
                raise ValueError(
                    f"Study '{self.name_short}': "
                    "day_labels contains duplicate display_order "
                    f"{day_label.display_order}"
                )
            seen_display_orders.add(day_label.display_order)

        return self

    @model_validator(mode="after")
    def validate_day_groups(self) -> "CfgFileStudy":
        validate_day_group_definitions(
            self.day_groups,
            day_label_names=[day_label.name for day_label in self.day_labels],
            default_language=self.default_language,
            study_name_short=self.name_short,
        )
        return self

    @model_validator(mode="after")
    def validate_iso8601_dates(self) -> "CfgFileStudy":
        # Ensure both datetimes are UTC-aware.
        # Pydantic v2 on Python 3.11+ parses ISO 8601 strings with 'Z' suffix
        # (e.g. "2024-01-01T00:00:00Z") into timezone-aware datetimes automatically.
        # If somehow a naive datetime slips through, treat it as UTC.
        if (
            self.data_collection_start is not None
            and self.data_collection_start.tzinfo is None
        ):
            self.data_collection_start = self.data_collection_start.replace(
                tzinfo=timezone.utc
            )
        if (
            self.data_collection_end is not None
            and self.data_collection_end.tzinfo is None
        ):
            self.data_collection_end = self.data_collection_end.replace(
                tzinfo=timezone.utc
            )
        return self

    @model_validator(mode="after")
    def validate_default_language(self) -> "CfgFileStudy":
        """Validate that default_language is a 2-letter lowercase ASCII string."""
        import re

        if not isinstance(self.default_language, str):
            raise ValueError(
                f"Study '{self.name_short}': default_language must be a string"
            )

        if not re.match(r"^[a-z]{2}$", self.default_language):
            raise ValueError(
                f"Study '{self.name_short}': "
                f'default_language "{self.default_language}" is invalid. '
                f"Must be a 2-letter lowercase ASCII string (a-z)."
            )

        return self

    @model_validator(mode="after")
    def validate_multilingual_activity_and_daylabel_config(self) -> "CfgFileStudy":
        files_by_lang = self.get_activities_json_files()
        data_by_lang = self.get_activities_json_data()
        if not files_by_lang and not data_by_lang:
            raise ValueError(
                f"Study '{self.name_short}': "
                "One of activities_json_files / activities_json_file or activities_json_data must be configured and non-empty"
            )

        for language, file_path in files_by_lang.items():
            if not isinstance(language, str) or not re.match(r"^[a-z]{2}$", language):
                raise ValueError(
                    f"Study '{self.name_short}': "
                    f'activities language key "{language}" is invalid. '
                    f"Must be a 2-letter lowercase ASCII string (a-z)."
                )
            if not isinstance(file_path, str) or file_path.strip() == "":
                raise ValueError(
                    f"Study '{self.name_short}': "
                    f'activities_json file for language "{language}" must be a non-empty string'
                )

        for language, json_payload in data_by_lang.items():
            if not isinstance(language, str) or not re.match(r"^[a-z]{2}$", language):
                raise ValueError(
                    f"Study '{self.name_short}': "
                    f'activities data language key "{language}" is invalid. '
                    f"Must be a 2-letter lowercase ASCII string (a-z)."
                )
            if not isinstance(json_payload, dict) or not json_payload:
                raise ValueError(
                    f"Study '{self.name_short}': "
                    f'activities_json_data for language "{language}" must be a non-empty object'
                )

        available_activity_languages = set(files_by_lang.keys()) | set(
            data_by_lang.keys()
        )

        if self.default_language not in available_activity_languages:
            raise ValueError(
                f"Study '{self.name_short}': "
                f'default_language "{self.default_language}" must be present in activities configuration languages: '
                f"{sorted(available_activity_languages)}"
            )

        if self.supported_languages is not None:
            if (
                not isinstance(self.supported_languages, list)
                or len(self.supported_languages) == 0
            ):
                raise ValueError(
                    f"Study '{self.name_short}': "
                    "supported_languages must be a non-empty array of language codes"
                )

            for language in self.supported_languages:
                if not isinstance(language, str) or not re.match(
                    r"^[a-z]{2}$", language
                ):
                    raise ValueError(
                        f"Study '{self.name_short}': "
                        f'supported_languages entry "{language}" is invalid. '
                        f"Must be a 2-letter lowercase ASCII string (a-z)."
                    )

            if len(set(self.supported_languages)) != len(self.supported_languages):
                raise ValueError(
                    f"Study '{self.name_short}': supported_languages must not contain duplicates"
                )

            if self.default_language not in self.supported_languages:
                raise ValueError(
                    f"Study '{self.name_short}': "
                    f'default_language "{self.default_language}" must be included in supported_languages: '
                    f"{self.supported_languages}"
                )

            missing_activity_configs = sorted(
                set(self.supported_languages) - available_activity_languages
            )
            if missing_activity_configs:
                raise ValueError(
                    f"Study '{self.name_short}': "
                    f"supported_languages contains languages without activities configuration (file or embedded data): "
                    f"{missing_activity_configs}"
                )

        required_languages = set(self.get_supported_languages())
        for day_label in self.day_labels:
            display_names = day_label.get_display_names(self.default_language)
            missing_languages = sorted(required_languages - set(display_names.keys()))
            if missing_languages:
                raise ValueError(
                    f"Study '{self.name_short}': "
                    f'day_labels entry "{day_label.name}" is missing translated display names for languages '
                    f"{missing_languages}. If an activities file exists for a language, day_labels must also define that language."
                )

            extra_languages = sorted(set(display_names.keys()) - required_languages)
            if extra_languages:
                logger.warning(
                    "Study '%s': day label '%s' defines extra translation languages %s without corresponding activities_json_files entries. "
                    "These languages will not be available in the app.",
                    self.name_short,
                    day_label.name,
                    extra_languages,
                )

        validate_study_text_values(
            values=study_text_values_from_object(self),
            supported_languages=sorted(required_languages),
            default_language=self.default_language,
            study_name_short=self.name_short,
        )

        return self

    @model_validator(mode="after")
    def validate_public_listing_config(self) -> "CfgFileStudy":
        validate_public_listing(
            study_name_short=self.name_short,
            is_listed_publicly=self.is_listed_publicly,
            allow_unlisted_participants=self.allow_unlisted_participants,
        )
        return self

    @model_validator(mode="after")
    def validate_report_mode_config(self) -> "CfgFileStudy":
        validate_report_mode(
            study_name_short=self.name_short,
            report_mode=self.report_mode,
            allow_unlisted_participants=self.allow_unlisted_participants,
            study_participant_ids=self.study_participant_ids,
        )
        return self

    @model_validator(mode="after")
    def validate_participant_id_policy_config(self) -> "CfgFileStudy":
        if self.participant_id_policy is None:
            return self
        try:
            policy = _validate_policy_name(
                self.participant_id_policy,
                study_name_short=self.name_short,
            )
        except ParticipantIdentityError as error:
            raise ValueError(str(error)) from error
        if self.allow_unlisted_participants and policy != PARTICIPANT_ID_POLICY_ALIAS:
            raise ValueError(
                f"Study '{self.name_short}': an open study must use "
                "participant_id_policy 'alias'; an open study has no supplied "
                "id to use instead."
            )
        return self

    @model_validator(mode="after")
    def validate_external_tasks_config(self) -> "CfgFileStudy":
        validate_external_tasks_for_study(
            study_name_short=self.name_short,
            allow_unlisted_participants=self.allow_unlisted_participants,
            study_participant_ids=self.study_participant_ids,
            external_tasks=self.external_tasks,
        )
        return self

    @model_validator(mode="after")
    def validate_participant_display_names(self) -> "CfgFileStudy":
        """The name map may only name participants the study defines.

        Runs after the id list was normalized, so a name keyed by a
        whitespace-padded id is caught here rather than silently ignored.
        """
        self.participant_display_names = validate_participant_display_names(
            self.participant_display_names,
            study_name_short=self.name_short,
            study_participant_ids=self.study_participant_ids,
            allow_unlisted_participants=self.allow_unlisted_participants,
        )
        return self

    @field_validator("study_participant_ids")
    @classmethod
    def validate_study_participant_ids(cls, value: List[str]) -> List[str]:
        """Apply the shared participant-id rule at config-read time.

        A blank entry is an error here: a config is authored input, so a stray
        comma should fail the import instead of silently dropping a participant.
        """
        try:
            return normalize_participant_ids(
                value,
                source="participant ids in study_participant_ids",
                reject_blank=True,
            )
        except InvalidParticipantIdError as error:
            raise ValueError(str(error)) from error

    @model_validator(mode="after")
    def validate_study_contact(self) -> "CfgFileStudy":
        try:
            self.study_contact_email = normalize_email_address(
                self.study_contact_email
            )
        except ValueError as error:
            raise ValueError(
                f"Study '{self.name_short}': study_contact_email {error}"
            ) from error
        return self

    @model_validator(mode="after")
    def validate_footer_links(self) -> "CfgFileStudy":
        if self.footer_links is None:
            return self
        for idx, link in enumerate(self.footer_links):
            if not isinstance(link.title, dict) or not link.title:
                raise ValueError(
                    f"Study '{self.name_short}': footer_links[{idx}] title must be a non-empty localized map"
                )
            for lang, text in link.title.items():
                if not isinstance(text, str) or not text.strip():
                    raise ValueError(
                        f"Study '{self.name_short}': footer_links[{idx}] title['{lang}'] must be a non-empty string"
                    )
            if not isinstance(link.target_url, str) or not link.target_url.strip():
                raise ValueError(
                    f"Study '{self.name_short}': footer_links[{idx}] target_url must be a non-empty string"
                )
        return self


class CfgFileStudies(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Absent in files written before the key existed; see formats.py for the
    # reading policy (absent means version 1).
    schema_version: int = Field(
        default=STUDIES_CONFIG_SCHEMA_VERSION,
        description=(
            "Version of the studies_config schema this file was written against. "
            "Omit only for files predating schema versioning (treated as 1)."
        ),
    )
    studies: List[CfgFileStudy]

    @field_validator("schema_version", mode="before")
    @classmethod
    def validate_schema_version(cls, value: Any) -> int:
        version = coerce_schema_version(value)
        if (
            version > STUDIES_CONFIG_SCHEMA_VERSION
            or version < OLDEST_READABLE_STUDIES_CONFIG_SCHEMA_VERSION
        ):
            raise UnsupportedSchemaVersionError(
                "studies_config", version, STUDIES_CONFIG_SCHEMA_VERSION
            )
        return version


def _format_validation_error(error: ValidationError) -> str:
    formatted_items: List[str] = []

    for item in error.errors():
        location = item.get("loc", [])
        path = ".".join(str(part) for part in location) if location else "<root>"
        message = item.get("msg", "Validation error")
        error_type = item.get("type", "validation_error")

        if error_type == "extra_forbidden":
            unknown_field = str(location[-1]) if location else "<unknown>"
            message = f"Unknown field '{unknown_field}' is not allowed"
            if unknown_field == "schema_version":
                message += (
                    " - the file declares a format version this server does not "
                    "know. It was most likely written by a newer TRAC."
                )

        formatted_items.append(f"- {path}: {message}")

    if not formatted_items:
        return str(error)

    return "Invalid studies_config schema:\n" + "\n".join(formatted_items)


def _resolve_activities_path(raw_path: str, base_dir: Path) -> Path:
    candidate = Path(raw_path)
    if candidate.is_absolute():
        return candidate
    return (base_dir / candidate).resolve()


def _validate_multilingual_activity_code_sets(
    cfg_studies: CfgFileStudies, config_dir: Path
) -> None:
    def _frequency_keys_by_code(
        activities_cfg: ActivitiesConfig,
    ) -> Dict[int, Optional[tuple[str, ...]]]:
        all_activity_info = get_all_activity_codes(activities_cfg)
        frequency_map: Dict[int, Optional[tuple[str, ...]]] = {}
        for code, metadata in all_activity_info.items():
            options = metadata.get("frequency_options")
            if not options:
                frequency_map[code] = None
                continue
            frequency_map[code] = tuple(option["key"] for option in options)
        return frequency_map

    for study in cfg_studies.studies:
        files_by_lang = study.get_supported_activities_json_files()
        data_by_lang = study.get_supported_activities_json_data()
        supported_languages = study.get_supported_languages()
        if len(supported_languages) <= 1:
            continue

        codes_by_lang: Dict[str, set[int]] = {}
        frequency_by_lang: Dict[str, Dict[int, Optional[tuple[str, ...]]]] = {}

        for language in sorted(supported_languages):
            if language in data_by_lang:
                activities_cfg = ActivitiesConfig(**data_by_lang[language])
            elif language in files_by_lang:
                activity_file = files_by_lang[language]
                resolved_path = _resolve_activities_path(activity_file, config_dir)
                activities_cfg = load_activities_config(str(resolved_path))
            else:
                raise ValueError(
                    f"Study '{study.name_short}' has supported language '{language}' without activities configuration"
                )
            codes_by_lang[language] = get_activity_codes_set(activities_cfg)
            frequency_by_lang[language] = _frequency_keys_by_code(activities_cfg)

        reference_language = (
            study.default_language
            if study.default_language in codes_by_lang
            else sorted(codes_by_lang.keys())[0]
        )
        reference_codes = codes_by_lang[reference_language]

        mismatch_details: List[str] = []
        for language, code_set in sorted(codes_by_lang.items()):
            if language == reference_language:
                continue
            if code_set == reference_codes:
                continue

            missing_vs_reference = sorted(reference_codes - code_set)
            extra_vs_reference = sorted(code_set - reference_codes)
            mismatch_details.append(
                f"language '{language}' differs from '{reference_language}': "
                f"missing={missing_vs_reference[:20]} extra={extra_vs_reference[:20]}"
            )

        if mismatch_details:
            raise ValueError(
                f"Study '{study.name_short}' has inconsistent activity code sets across languages. "
                f"All language activity files must define the same set of codes. "
                + " | ".join(mismatch_details)
            )

        reference_frequency = frequency_by_lang[reference_language]
        frequency_mismatch_details: List[str] = []

        for language, frequency_map in sorted(frequency_by_lang.items()):
            if language == reference_language:
                continue

            per_code_mismatches: List[str] = []
            for code in sorted(reference_codes):
                reference_keys = reference_frequency.get(code)
                language_keys = frequency_map.get(code)
                if reference_keys != language_keys:
                    per_code_mismatches.append(
                        f"code={code} ref={reference_keys} lang={language_keys}"
                    )

            if per_code_mismatches:
                frequency_mismatch_details.append(
                    f"language '{language}' differs from '{reference_language}' for frequency_options: "
                    + "; ".join(per_code_mismatches[:20])
                )

        if frequency_mismatch_details:
            raise ValueError(
                f"Study '{study.name_short}' has inconsistent activity frequency_options across languages. "
                "Activities with frequency_options must define matching frequency key lists in all supported languages. "
                + " | ".join(frequency_mismatch_details)
            )


def load_studies_config(config_path: str) -> CfgFileStudies:
    """Load studies configuration from YAML or JSON file.

    @param config_path Path to a YAML/YML/JSON studies config file.
    @return Parsed and validated studies configuration.
    """

    config_path = Path(config_path)

    if not config_path.exists():
        raise FileNotFoundError(
            f"Studies configuration file not found at '{config_path}'"
        )

    if config_path.suffix in [".yaml", ".yml"]:
        with open(config_path, "r") as f:
            data = yaml.safe_load(f)
    elif config_path.suffix == ".json":
        with open(config_path, "r") as f:
            data = json.load(f)
    else:
        raise ValueError(f"Unsupported config file format: {config_path.suffix}")

    try:
        cfg_studies = CfgFileStudies(**data)
    except ValidationError as error:
        raise ValueError(_format_validation_error(error)) from error

    _validate_multilingual_activity_code_sets(cfg_studies, config_path.parent)
    return cfg_studies


@lru_cache(maxsize=1)
def get_cached_studies_config(config_path: str) -> CfgFileStudies:
    """Load and cache studies configuration."""
    return load_studies_config(config_path)


def get_cfg_study_by_name_short(
    study_name_short: str, config_path: str
) -> Optional[CfgFileStudy]:
    """Get a single study definition from the studies config by short name."""
    studies_config = get_cached_studies_config(config_path)
    for study in studies_config.studies:
        if study.name_short == study_name_short:
            return study
    return None
