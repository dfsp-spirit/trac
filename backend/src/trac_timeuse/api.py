from fastapi import (
    FastAPI,
    HTTPException,
    Request,
    status,
    Response,
    Depends,
    Query,
    UploadFile,
    File,
    Form,
)
from fastapi.encoders import jsonable_encoder
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import ValidationError
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
import logging
import string
import uuid
from typing import (
    Any,
    Dict,
    Iterable,
    List,
    Literal,
    Mapping,
    NoReturn,
    Optional,
    Sequence,
    Tuple,
    Union,
)
from datetime import date, datetime, timedelta, timezone
import csv
import io
import json
import re
import zipfile
from sqlmodel import Session, delete, select
from urllib.parse import urlencode, quote, urlparse, parse_qsl, urlunparse
from fastapi.templating import Jinja2Templates
from .parsers.activities_config import (
    ActivitiesConfig,
    get_all_activity_codes,
)
from .parsers.studies_config import (
    CfgFileDayGroup,
    CfgFileExternalTask,
    CfgFileExternalTaskOutboundToken,
    CfgFileInlineQuestionSection,
    DEFAULT_SELF_CONFIRMATION_DELAY_MINUTES,
    MAX_SELF_CONFIRMATION_DELAY_MINUTES,
    OLDEST_READABLE_STUDIES_CONFIG_SCHEMA_VERSION,
    get_external_task_callback_tokens,
    rewrite_external_task_token_keys,
    serialize_inline_sections,
    get_external_task_effective_config,
    validate_day_group_definitions,
    validate_external_tasks_for_study,
    validate_public_listing,
    validate_report_mode,
)
from .formats import (
    ACTIVITIES_SCHEMA_VERSION,
    EXPORT_SCHEMA_VERSION,
    EXPORT_SCHEMA_VERSION_HEADER,
    STUDIES_CONFIG_SCHEMA_VERSION,
    UnsupportedSchemaVersionError,
    coerce_schema_version,
    ensure_supported_schema_version,
)
import secrets
from .logging_config import (
    APP_LOG_TAIL_LINES,
    get_admin_audit_log_path,
    get_admin_audit_logger,
    get_app_log_path,
    read_log_tail,
    setup_logging,
)
from .admin_auth_events import (
    failed_login_summary,
    purge_expired_admin_auth_failures,
)
from . import browser_insights, study_stats, ux_signals
from .feedback import FEEDBACK_CATEGORY_LABELS
from .frontend_health import get_frontend_check, peek_frontend_check
from .ux_events import (
    LoadRateLimiter,
    MAX_BODY_BYTES as UX_EVENTS_MAX_BODY_BYTES,
    clean_batch as ux_clean_batch,
    clean_event as ux_clean_event,
)
from .utils import coerce_utc_aware as _coerce_utc_aware, to_utc_naive as _to_utc_naive


from .settings import settings
from .models import (
    Activity,
    Study,
    Timeline,
    DayLabel,
    ParticipantSession,
    StudyParticipant,
    StudyActivityConfigBlob,
    StudyExternalTask,
    StudyExternalTaskAssignment,
    StudyFeedback,
    StudyInlineTaskResponse,
    UxEvent,
    REPORT_MODE_PROXY,
    REPORT_MODE_SELF,
    TASK_TYPE_EXTERNAL_LINK,
    TASK_TYPE_INLINE_QUESTIONNAIRE,
)
from .models import (
    StudyAvailableTimeline,
    StudyAvailableCategory,
    StudyAvailableActivity,
    StudyAvailableActivityI18n,
)
from .database import (
    alembic_head_revision,
    database_schema_revision,
    get_session,
    ensure_external_task_assignments,
    ensure_inline_task_assignments,
)
from .inline_tasks import (
    InlineTaskValidationError,
    generate_assignment_token,
    inline_task_schema_revision,
    question_keys_from_sections,
    sections_from_config,
    validate_inline_answers,
)
from .data_retention import AUXILIARY_DATASETS, purge_auxiliary_data
from .study_cleanup import delete_study_data
from .participant_sessions import (
    delete_participant_sessions,
    delete_study_sessions,
    session_is_expired,
)
from pathlib import Path
import hashlib
import html
import hmac as hmac_lib
from .api_deps.diary_access import (
    ensure_study_is_currently_available,
    ensure_study_participant_row,
    family_deadline,
)
from .api_deps.participant_session import (
    ParticipantSessionContext,
    require_participant_session,
)
from .api_diary import router as diary_router
from .api_messages import router as messages_router
from .api_session import router as session_router
from .server_settings import (
    ServerSettingsValidationError,
    effective_legal_links,
    effective_support_contact,
    save_legal_links,
)
from .messages import (
    get_server_message,
    get_study_message,
    server_message_languages as list_server_message_languages,
)
from .contacts import normalize_email_address
from .coverage import (
    TimedActivity,
    coverage_by_day_and_timeline,
    day_meets_requirements,
    required_coverage_by_timeline,
    to_study_relative_minutes,
)
from .api_deps.available_activities import (
    get_activities_cfg_text_for_config,
    get_num_activities_in_cfg_per_timeline,
    get_num_categories_in_cfg_per_timeline,
    get_study_activities_config_model,
)
from fastapi.responses import HTMLResponse
from sqlalchemy import distinct, false, func, not_ as sa_not_, text, true, update, exc as sa_exc
from sqlalchemy import and_ as sa_and_, or_ as sa_or_
from io import StringIO, BytesIO
from pydantic import BaseModel, Field, field_validator, model_validator, ConfigDict
import trac_timeuse

from .api_deps.admin_auth import (
    AdminIdentity,
    ensure_can_access_study,
    require_admin_identity,
    require_extraction_identity,
    require_super_admin,
    verify_admin,
)
from .utils import (
    localized_study_text,
    study_has_instructions,
    substitute_study_text_placeholders,
    utc_now,
)
from . import stages
from .timing import TIME_STEP_CHOICES, validate_timing_settings
from .api_deps.diary_access import study_availability
from .api_deps.participant_identity import (
    require_valid_display_name,
    require_valid_participant_id,
)
from .api_deps.study_identity import require_valid_study_name_short
from .encrypted_fields import (
    DecryptionError,
    EncryptionConfigError,
    configured_keys,
    probe as probe_encrypted_values,
)
from .display_names import (
    DISPLAY_NAME_RULE_TEXT,
    participant_display_name as resolve_display_name,
    validate_participant_display_names,
)
from .proxy_families import (
    ProxyFamily,
    ProxyResolutionError,
    children_by_parent,
    family_state_owner,
    family_submitted_at,
    is_proxy_study,
    resolve_family,
    role_for,
    roles_for,
)
from .proxy_roster import (
    DEADLINE_COLUMN,
    NAME_COLUMN,
    PARENT_COLUMN,
    SUBJECT_COLUMN,
    TWINS_COLUMNS,
    ProxyRosterError,
    apply_proxy_roster,
    parse_proxy_roster,
    parse_twins_roster,
)
from .api_deps.participant_context import (
    CredentialDenied,
    ParticipantContext,
    get_participant_context,
    proxy_denied,
    require_credential_link,
)
from .participant_identity import (
    ParticipantIdentityError,
    ParticipantIdentityMap,
    validate_participant_id_policy,
)
from .participant_ids import (
    PARTICIPANT_ID_PATTERN,
    PARTICIPANT_ID_POLICY_ALIAS,
    PARTICIPANT_ID_POLICY_AS_SUPPLIED,
    PARTICIPANT_ID_POLICY_DEFAULT,
    PARTICIPANT_ID_RULE_TEXT,
    InvalidSuppliedParticipantIdError,
    is_valid_participant_id,
    normalize_supplied_participant_id,
    normalize_supplied_participant_ids,
    validate_supplied_participant_id,
)
from .study_names import (
    STUDY_NAME_SHORT_MAX_LENGTH,
    STUDY_NAME_SHORT_PATTERN,
    STUDY_NAME_SHORT_RULE_TEXT,
    validate_study_name_short,
)
from .study_texts import (
    STUDY_TEXT_FIELD_NAMES,
    canonical_study_text_values,
    consent_text_revision,
    missing_consent_languages,
    study_text_revision,
    study_text_specs_payload,
    study_text_values_from_object,
    validate_study_text_values,
)
from .tabular_files import (
    DelimitedUploadError,
    find_header,
    find_optional_header,
    parse_delimited_upload,
)
from .admin_directory import build_admin_directory


setup_logging()
logger = logging.getLogger(__name__)
admin_audit_logger = get_admin_audit_logger()

# Delimited-text flavours an admin download may be requested in. Both are
# tabular, so both carry the export schema version in a header rather than
# in-band.
ExportFormat = Literal["csv", "tsv"]

# format -> (delimiter, media type, filename extension)
EXPORT_DIALECTS: Dict[str, Tuple[str, str, str]] = {
    "csv": (",", "text/csv", "csv"),
    "tsv": ("\t", "text/tab-separated-values", "tsv"),
}

# The byte order mark as a character: UTF-8 encoding turns it into EF BB BF.
# Excel looks for those three leading bytes to pick UTF-8 instead of the system
# code page, which is what makes umlauts survive a double-click on Windows.
UTF8_BOM = "\ufeff"


def audit_admin_action(admin_username: str, action_text: str) -> None:
    """Write a high-level admin action entry to the dedicated audit log."""
    admin_audit_logger.info("Admin '%s' %s", admin_username, action_text)


def _normalize_language_code(language: Optional[str]) -> Optional[str]:
    if not isinstance(language, str):
        return None
    normalized = language.strip().lower()
    if not normalized:
        return None
    primary_subtag = normalized.split("-")[0]
    return primary_subtag or None


# Resolving a per-language study text lives in utils, because the stage machine
# (stages.py) needs the same rule and cannot import this module.
_get_localized_study_text = localized_study_text


def _resolve_description(study: Study) -> Optional[str]:
    """Resolve a study's description to a plain string for display.

    Handles three forms stored in the ``description`` JSON column:
    1. A dict (i18n map)        → resolve via default_language
    2. A plain string           → return as-is
    3. A JSON-looking string    → try to parse it (defence against
       incomplete migration from VARCHAR→JSON on legacy databases)
    """
    desc = study.description
    if desc is None:
        return None
    if isinstance(desc, dict):
        return (
            desc.get(study.default_language)
            or desc.get("en")
            or next(iter(desc.values()), "")
        )
    if isinstance(desc, str):
        stripped = desc.strip()
        if stripped.startswith("{") and stripped.endswith("}"):
            import json

            try:
                parsed = json.loads(stripped)
                if isinstance(parsed, dict):
                    return (
                        parsed.get(study.default_language)
                        or parsed.get("en")
                        or next(iter(parsed.values()), "")
                    )
            except (json.JSONDecodeError, TypeError, StopIteration):
                pass
        return desc
    return str(desc)


def _build_external_task_continuation_url(
    external_task: StudyExternalTask,
    assigned_token: str,
    study_name_short: str,
    participant_id: Optional[str] = None,
) -> str:
    template = external_task.url or ""
    config = external_task.config if isinstance(external_task.config, dict) else {}
    token_groups = config.get("outbound_tokens")
    token_groups = token_groups if isinstance(token_groups, list) else []

    token_values: Dict[str, str] = {}
    callback_token_name = config.get("callback_token_name")
    callback_token_name = (
        callback_token_name.strip()
        if isinstance(callback_token_name, str) and callback_token_name.strip()
        else "token"
    )

    for token_group in token_groups:
        if not isinstance(token_group, dict):
            continue
        token_name = token_group.get("name")
        if not isinstance(token_name, str) or not token_name.strip():
            continue
        by_participant = token_group.get("by_participant")
        if (
            participant_id
            and isinstance(by_participant, dict)
            and participant_id in by_participant
        ):
            token_value = by_participant.get(participant_id)
            if isinstance(token_value, str):
                token_values[token_name] = token_value

    if callback_token_name:
        token_values[callback_token_name] = assigned_token

    replacements: Dict[str, str] = {
        "participant_id": participant_id or "",
        "study_name": study_name_short,
        "task_key": external_task.task_key,
    }
    replacements.update(token_values)

    placeholders_in_template = set(re.findall(r"\{([a-zA-Z0-9_]+)\}", template or ""))

    def replace_placeholder(match: re.Match[str]) -> str:
        placeholder = match.group(1)
        value = replacements.get(placeholder, "")
        return quote(str(value), safe="")

    rendered_url = re.sub(r"\{([a-zA-Z0-9_]+)\}", replace_placeholder, template)

    # Fallback for previously persisted tasks that used base URLs without
    # placeholders: ensure callback token and core context still get forwarded.
    parsed_url = urlparse(rendered_url)
    query_items = parse_qsl(parsed_url.query, keep_blank_values=True)
    existing_query_keys = {key for key, _ in query_items}

    if not placeholders_in_template:
        if callback_token_name and callback_token_name not in existing_query_keys:
            query_items.append((callback_token_name, assigned_token))

        if participant_id and "participant_id" not in existing_query_keys:
            query_items.append(("participant_id", participant_id))

        if "study_name" not in existing_query_keys:
            query_items.append(("study_name", study_name_short))

        if "task" not in existing_query_keys and "task_key" not in existing_query_keys:
            query_items.append(("task", external_task.task_key))

    return urlunparse(parsed_url._replace(query=urlencode(query_items, doseq=True)))


def _get_localized_external_task_text(
    localized_map: Optional[Dict[str, str]],
    target_language: Optional[str],
    default_language: str,
) -> Optional[str]:
    if not isinstance(localized_map, dict) or not localized_map:
        return None

    return (
        localized_map.get(target_language or default_language)
        or localized_map.get(default_language)
        or localized_map.get("en")
    )


def _get_external_task_level(external_task: StudyExternalTask) -> int:
    if isinstance(external_task.task_level, int) and external_task.task_level >= 1:
        return external_task.task_level

    config = external_task.config if isinstance(external_task.config, dict) else {}
    level_from_config = config.get("task_level")
    if isinstance(level_from_config, int) and level_from_config >= 1:
        return level_from_config
    return 1


def _external_task_is_inline(external_task: StudyExternalTask) -> bool:
    return external_task.task_type == TASK_TYPE_INLINE_QUESTIONNAIRE


def _require_external_link_task(external_task: StudyExternalTask) -> None:
    """Refuse provider-only token/callback operations on inline tasks."""
    if _external_task_is_inline(external_task):
        raise HTTPException(
            status_code=400,
            detail=(
                f"Task '{external_task.task_key}' is an inline questionnaire answered "
                "inside TRAC. It has no provider tokens, launch URL, or callback."
            ),
        )


def _build_participant_inline_sections(
    external_task: StudyExternalTask,
    selected_language: Optional[str],
    study: Study,
) -> List["ParticipantInlineSectionResponse"]:
    """Resolve an inline task's stored question definition for one language."""
    sections: List[ParticipantInlineSectionResponse] = []
    for raw_section in sections_from_config(external_task.config):
        title = _get_localized_external_task_text(
            raw_section.get("title"),
            selected_language,
            study.default_language,
        )
        questions: List[ParticipantInlineQuestionResponse] = []
        for raw_question in raw_section.get("questions") or []:
            if not isinstance(raw_question, dict):
                continue
            question_key = raw_question.get("question_key")
            question_type = raw_question.get("type")
            if not isinstance(question_key, str) or not isinstance(question_type, str):
                continue
            question = ParticipantInlineQuestionResponse(
                question_key=question_key,
                type=question_type,
                text=_get_localized_external_task_text(
                    raw_question.get("text"),
                    selected_language,
                    study.default_language,
                )
                or "",
                required=bool(raw_question.get("required", False)),
            )
            if question_type == "scale_5":
                raw_labels = raw_question.get("labels")
                if isinstance(raw_labels, dict):
                    resolved_labels = {}
                    for value_key, label_map in raw_labels.items():
                        resolved = _get_localized_external_task_text(
                            label_map, selected_language, study.default_language
                        )
                        if resolved:
                            resolved_labels[str(value_key)] = resolved
                    if resolved_labels:
                        question.labels = resolved_labels
            elif question_type == "single_choice":
                raw_options = raw_question.get("options")
                if isinstance(raw_options, list):
                    question.options = [
                        ParticipantInlineQuestionOptionResponse(
                            key=str(option.get("key")),
                            label=_get_localized_external_task_text(
                                option.get("label"),
                                selected_language,
                                study.default_language,
                            )
                            or str(option.get("key")),
                        )
                        for option in raw_options
                        if isinstance(option, dict) and option.get("key")
                    ]
            elif question_type == "number":
                if isinstance(raw_question.get("min"), int):
                    question.min = raw_question["min"]
                if isinstance(raw_question.get("max"), int):
                    question.max = raw_question["max"]
            elif question_type == "text":
                if isinstance(raw_question.get("max_length"), int):
                    question.max_length = raw_question["max_length"]
            questions.append(question)
        sections.append(
            ParticipantInlineSectionResponse(title=title or None, questions=questions)
        )
    return sections


def _external_task_locked_reason(
    *,
    is_confirmed: bool,
    can_launch: bool,
    locked_by_diary_requirement: bool,
) -> Optional[str]:
    """Why a participant cannot open this task right now, or ``None``.

    The client renders the reason rather than deriving it (D37): the rule that
    all tasks of level ``n`` must be confirmed before level ``n + 1`` opens lives
    here, in ``_build_participant_external_task_unlock_map``, and nowhere else.
    A confirmed task is never "locked" - it is finished.
    """
    if is_confirmed or can_launch:
        return None
    return "diary" if locked_by_diary_requirement else "task_level"


def _external_task_allow_self_confirmation(
    external_task: StudyExternalTask,
) -> bool:
    """Whether a callback task allows participant self-reported completion."""
    if _external_task_is_inline(external_task):
        return False
    if external_task.confirmation_type != "callback":
        return False
    config = external_task.config if isinstance(external_task.config, dict) else {}
    return bool(config.get("allow_self_confirmation", False))


def _external_task_self_confirmation_delay_minutes(
    external_task: StudyExternalTask,
) -> int:
    config = external_task.config if isinstance(external_task.config, dict) else {}
    value = config.get("self_confirmation_delay_minutes")
    if (
        isinstance(value, int)
        and not isinstance(value, bool)
        and 0 <= value <= MAX_SELF_CONFIRMATION_DELAY_MINUTES
    ):
        return value
    return DEFAULT_SELF_CONFIRMATION_DELAY_MINUTES


def _external_task_self_confirmation_available_at(
    external_task: StudyExternalTask,
    assignment: StudyExternalTaskAssignment,
) -> Optional[datetime]:
    if not _external_task_allow_self_confirmation(external_task):
        return None
    if assignment.is_confirmed or assignment.launched_at is None:
        return None
    return _coerce_utc_aware(assignment.launched_at) + timedelta(
        minutes=_external_task_self_confirmation_delay_minutes(external_task)
    )


def _get_hmac_secret_reference_from_task(
    external_task: StudyExternalTask,
) -> Optional[str]:
    """Extract hmac_secret_reference from a persisted external task config."""
    config = external_task.config if isinstance(external_task.config, dict) else {}
    ref = config.get("hmac_secret_reference")
    if isinstance(ref, str) and ref.strip():
        return ref.strip()
    return None


def _validate_callback_hmac(
    *,
    external_task: StudyExternalTask,
    hmac_from_client: Optional[str],
    study_name_short: str,
    participant_id: str,
    task_key: str,
    assigned_token: str,
) -> None:
    """Validate the HMAC signature on an external-task callback when required.

    If the task has no ``hmac_secret_reference`` configured this function is a
    no-op (backward-compatible token-only behaviour).

    When a reference *is* configured the HMAC is mandatory.  The expected
    signature is computed from the canonical message::

        HMAC-SHA256(secret, "study_name|participant_id|task_key|assigned_token")

    The comparison uses constant-time digest comparison to prevent timing leaks.
    """
    config = external_task.config if isinstance(external_task.config, dict) else {}
    hmac_secret_reference = config.get("hmac_secret_reference")
    if not isinstance(hmac_secret_reference, str) or not hmac_secret_reference.strip():
        return  # no HMAC configured for this task → skip

    available_secrets = settings.external_task_hmac_secrets
    shared_secret = available_secrets.get(hmac_secret_reference)
    if not shared_secret:
        raise HTTPException(
            status_code=500,
            detail=(
                f"HMAC secret reference '{hmac_secret_reference}' not found "
                "in TUD_EXTERNAL_TASK_HMAC_SECRETS."
            ),
        )

    if not hmac_from_client or not hmac_from_client.strip():
        raise HTTPException(
            status_code=400,
            detail="HMAC signature is required for this external task callback.",
        )

    message = f"{study_name_short}|{participant_id}|{task_key}|{assigned_token}"
    expected_hmac = hmac_lib.new(
        shared_secret.encode("utf-8"),
        message.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()

    if not secrets.compare_digest(expected_hmac, hmac_from_client):
        raise HTTPException(
            status_code=403,
            detail="HMAC signature verification failed.",
        )


def _build_participant_external_task_unlock_map(
    assigned_rows: List[Tuple[StudyExternalTaskAssignment, StudyExternalTask]],
) -> Dict[int, bool]:
    rows_with_level: List[
        Tuple[StudyExternalTaskAssignment, StudyExternalTask, int]
    ] = [
        (assignment, external_task, _get_external_task_level(external_task))
        for assignment, external_task in assigned_rows
    ]

    unlock_by_task_id: Dict[int, bool] = {}
    for assignment, external_task, task_level in rows_with_level:
        has_incomplete_lower_level = any(
            lower_level < task_level and not lower_assignment.is_confirmed
            for lower_assignment, _, lower_level in rows_with_level
        )
        unlock_by_task_id[external_task.id] = not has_incomplete_lower_level

    return unlock_by_task_id


def _build_external_task_launch_url(
    study_name_short: str,
    participant_id: str,
    task_key: str,
    assigned_token: str,
) -> str:
    root_path = (settings.rootpath or "").strip()
    if root_path in {"", "/"}:
        root_prefix = ""
    else:
        root_prefix = root_path if root_path.startswith("/") else f"/{root_path}"

    encoded_study = quote(study_name_short, safe="")
    encoded_participant = quote(participant_id, safe="")
    encoded_task = quote(task_key, safe="")
    base_url = (
        f"{root_prefix}/api/studies/{encoded_study}/participants/{encoded_participant}"
        f"/external-tasks/{encoded_task}/launch"
    )
    if assigned_token:
        query = urlencode({"assigned_token": assigned_token})
        return f"{base_url}?{query}"
    return base_url


def _export_proxy_roster(participants: List[StudyParticipant]) -> List[Dict[str, Any]]:
    """The parent/child structure of one study, as it is stored.

    Sealed names *and* the sealed deadline travel as ciphertext on purpose
    (decision 21): the backup is only complete together with the key, and a
    plaintext copy here would undo the reason for encrypting at rest. Both tokens
    are bound to a participant id that the same payload carries, so a restore
    keeps them readable without re-encrypting anything.
    """
    grouped = children_by_parent(participants)
    families: List[Dict[str, Any]] = []
    for participant in sorted(participants, key=lambda row: row.id or 0):
        if participant.proxy_participant_id is not None:
            continue
        children = sorted(
            grouped.get(participant.participant_id) or [], key=lambda row: row.id or 0
        )
        if not children:
            continue
        child_exports: List[Dict[str, Any]] = []
        for child in children:
            child_export: Dict[str, Any] = {
                "participant_id": child.participant_id,
                "subject_name_encrypted": child.subject_name_encrypted,
            }
            if child.supplied_participant_id:
                child_export["supplied_participant_id"] = (
                    child.supplied_participant_id
                )
            child_exports.append(child_export)
        family: Dict[str, Any] = {
            # The app key is what a restore has to keep: every link and every
            # AAD-bound token depends on it.
            "parent_id": participant.participant_id,
            "deadline_at_encrypted": participant.proxy_deadline_at_encrypted,
            "children": child_exports,
        }
        if participant.supplied_participant_id:
            family["supplied_parent_id"] = participant.supplied_participant_id
        families.append(family)
    return families


def _build_external_task_expected_return_url_template(
    study_name_short: str,
    task_key: str,
    *,
    hmac_secret_reference: Optional[str] = None,
) -> str:
    """Return URL template the provider sends the participant back with.

    Identity travels as `study`/`pid`, which is what the participant frontend
    reads. The `#/tasks` fragment is a courtesy, not a requirement: the client
    asks the server for the stage and settles on the tasks page anyway, so a
    provider that drops everything after `#` still returns the participant to
    the right place.
    """
    encoded_study = quote(study_name_short, safe="")
    encoded_task = quote(task_key, safe="")
    url = (
        f"{settings.frontend_url}/index.html"
        f"?study={encoded_study}"
        "&pid={participant_id}"
        f"&callback_task_key={encoded_task}"
        "&callback_token={assigned_token}"
    )
    if hmac_secret_reference:
        url += "&hmac={hmac_signature}"
    return f"{url}#/tasks"


def _build_frontend_study_join_url(
    study_name_short: str, participant_id: Optional[str] = None
) -> str:
    """Build a link into the participant frontend for a study.

    The app reads `study` and `pid` from the query string. Without a `pid` the
    participant is joining an open study, and the app generates an id on load,
    so a plain `?study=...` link can be shared.
    """
    query_values = {"study": study_name_short}
    if participant_id:
        query_values["pid"] = participant_id
    return f"{settings.frontend_url}/index.html?{urlencode(query_values)}"


def _get_study_blob_languages(session: Session, study_id: int) -> List[str]:
    blob_languages = session.exec(
        select(StudyActivityConfigBlob.language)
        .where(StudyActivityConfigBlob.study_id == study_id)
        .order_by(StudyActivityConfigBlob.language)
    ).all()
    supported_languages = [
        _normalize_language_code(language) or language
        for language in blob_languages
        if (_normalize_language_code(language) or language)
    ]
    return list(dict.fromkeys(supported_languages))


def _get_participant_external_tasks(
    session: Session,
    study: Study,
    participant_id: Optional[str],
    selected_language: Optional[str],
    study_days_count: int,
    family: Optional[ProxyFamily] = None,
) -> List["ParticipantExternalTaskResponse"]:
    if not participant_id:
        return []

    assigned_rows = session.exec(
        select(StudyExternalTaskAssignment, StudyExternalTask)
        .join(
            StudyExternalTask,
            StudyExternalTask.id == StudyExternalTaskAssignment.external_task_id,
        )
        .where(
            StudyExternalTask.study_id == study.id,
            StudyExternalTaskAssignment.participant_id == participant_id,
        )
        .order_by(
            StudyExternalTask.task_level,
            StudyExternalTaskAssignment.assignment_order,
            StudyExternalTask.task_key,
        )
    ).all()

    unlock_by_task_id = _build_participant_external_task_unlock_map(assigned_rows)
    locked_by_diary_requirement = _external_tasks_are_locked(
        session=session,
        study=study,
        participant_id=participant_id,
        study_days_count=study_days_count,
        family=family,
    )

    # For open studies with token pools, also include tasks the participant
    # has not yet claimed (so the frontend can offer them for claiming).
    if study.allow_unlisted_participants:
        all_external_tasks = session.exec(
            select(StudyExternalTask)
            .where(StudyExternalTask.study_id == study.id)
            .order_by(StudyExternalTask.task_level, StudyExternalTask.task_key)
        ).all()

        # Build unlock map for all tasks (unassigned tasks are locked if any
        # lower-level task is not confirmed).
        for task in all_external_tasks:
            if task.id not in unlock_by_task_id:
                # Unassigned tasks: locked if any lower-level task is unconfirmed
                # or not assigned. For simplicity, unlocked if the task is level 1.
                unlock_by_task_id[task.id] = task.task_level == 1

        # For previously assigned tasks, preserve the existing unlock state.
        for task_id, unlocked in _build_participant_external_task_unlock_map(
            assigned_rows
        ).items():
            unlock_by_task_id[task_id] = unlocked

        tasks: List[ParticipantExternalTaskResponse] = []
        for external_task in all_external_tasks:
            config = (
                external_task.config if isinstance(external_task.config, dict) else {}
            )
            localized_name = _get_localized_external_task_text(
                config.get("name_i18n"), selected_language, study.default_language
            )
            localized_description = _get_localized_external_task_text(
                config.get("description"), selected_language, study.default_language
            )

            # Find existing assignment for this task, if any.
            existing_assignment = None
            for assignment, et in assigned_rows:
                if et.id == external_task.id:
                    existing_assignment = assignment
                    break

            is_unlocked = unlock_by_task_id.get(external_task.id, True)
            can_launch = is_unlocked and not locked_by_diary_requirement
            is_confirmed = (
                existing_assignment.is_confirmed if existing_assignment else False
            )
            is_inline = _external_task_is_inline(external_task)
            allow_self_confirmation = (
                False
                if is_inline
                else _external_task_allow_self_confirmation(external_task)
            )
            self_confirmation_delay_minutes = (
                DEFAULT_SELF_CONFIRMATION_DELAY_MINUTES
                if is_inline
                else _external_task_self_confirmation_delay_minutes(external_task)
            )

            tasks.append(
                ParticipantExternalTaskResponse(
                    task_key=external_task.task_key,
                    task_type=external_task.task_type,
                    name=localized_name or external_task.name,
                    description=localized_description
                    if localized_description is not None
                    else external_task.description,
                    confirmation_type=external_task.confirmation_type,
                    assigned_token=(
                        None
                        if is_inline
                        else (
                            existing_assignment.assigned_token
                            if existing_assignment
                            else None
                        )
                    ),
                    continuation_url=(
                        ""
                        if is_inline
                        else (
                            _build_external_task_launch_url(
                                study.name_short,
                                participant_id,
                                external_task.task_key,
                                existing_assignment.assigned_token
                                if existing_assignment
                                else "",
                            )
                            if can_launch
                            else ""
                        )
                    ),
                    sections=(
                        _build_participant_inline_sections(
                            external_task, selected_language, study
                        )
                        if is_inline
                        else []
                    ),
                    is_confirmed=is_confirmed,
                    task_level=_get_external_task_level(external_task),
                    locked_reason=_external_task_locked_reason(
                        is_confirmed=is_confirmed,
                        can_launch=can_launch,
                        locked_by_diary_requirement=locked_by_diary_requirement,
                    ),
                    confirmed_at=(
                        existing_assignment.confirmed_at
                        if existing_assignment
                        else None
                    ),
                    launched_at=(
                        existing_assignment.launched_at
                        if existing_assignment
                        else None
                    ),
                    allow_self_confirmation=allow_self_confirmation,
                    self_confirmation_delay_minutes=self_confirmation_delay_minutes,
                    self_confirmation_available_at=(
                        None
                        if is_inline
                        else (
                            _external_task_self_confirmation_available_at(
                                external_task, existing_assignment
                            )
                            if existing_assignment
                            else None
                        )
                    ),
                )
            )
        return tasks

    # Closed-study path: only return tasks with pre-existing assignments.
    tasks: List[ParticipantExternalTaskResponse] = []
    for assignment, external_task in assigned_rows:
        config = external_task.config if isinstance(external_task.config, dict) else {}
        localized_name = _get_localized_external_task_text(
            config.get("name_i18n"), selected_language, study.default_language
        )
        localized_description = _get_localized_external_task_text(
            config.get("description"), selected_language, study.default_language
        )
        can_launch = (
            unlock_by_task_id.get(external_task.id, True)
            and not locked_by_diary_requirement
        )
        is_inline = _external_task_is_inline(external_task)
        tasks.append(
            ParticipantExternalTaskResponse(
                task_key=external_task.task_key,
                task_type=external_task.task_type,
                name=localized_name or external_task.name,
                description=localized_description
                if localized_description is not None
                else external_task.description,
                confirmation_type=external_task.confirmation_type,
                assigned_token=None if is_inline else assignment.assigned_token,
                continuation_url=(
                    ""
                    if is_inline
                    else (
                        _build_external_task_launch_url(
                            study.name_short,
                            participant_id,
                            external_task.task_key,
                            assignment.assigned_token,
                        )
                        if can_launch
                        else ""
                    )
                ),
                sections=(
                    _build_participant_inline_sections(
                        external_task, selected_language, study
                    )
                    if is_inline
                    else []
                ),
                is_confirmed=assignment.is_confirmed,
                confirmed_at=assignment.confirmed_at,
                launched_at=None if is_inline else assignment.launched_at,
                task_level=_get_external_task_level(external_task),
                locked_reason=_external_task_locked_reason(
                    is_confirmed=assignment.is_confirmed,
                    can_launch=can_launch,
                    locked_by_diary_requirement=locked_by_diary_requirement,
                ),
                allow_self_confirmation=(
                    False
                    if is_inline
                    else _external_task_allow_self_confirmation(external_task)
                ),
                self_confirmation_delay_minutes=(
                    DEFAULT_SELF_CONFIRMATION_DELAY_MINUTES
                    if is_inline
                    else _external_task_self_confirmation_delay_minutes(external_task)
                ),
                self_confirmation_available_at=(
                    None
                    if is_inline
                    else _external_task_self_confirmation_available_at(
                        external_task, assignment
                    )
                ),
            )
        )
    return tasks


def _state_participant(
    context: ParticipantContext,
    session: Session,
    study: Study,
    participant_id: str,
) -> Optional[StudyParticipant]:
    """The row that owns family-level state.

    Consent, instructions and the browser snapshot belong to the parent in a
    proxy study (decision 14): the child rows hold the diaries, and the parent is
    the one person giving consent and sitting at the browser.
    """
    if context.is_proxy:
        return context.family_participant
    return _get_study_participant_association(session, study, participant_id)


def _next_stage_after_flow_change(
    context: ParticipantContext, session: Session, study: Study
) -> str:
    """The stage after a family-level flow change (start, consent, instructions).

    A proxy study's stage is decided by the whole family, so asking only the
    parent row would report a diary stage even after the last child finished.
    """
    if context.is_proxy:
        return stages.stage_for_family(session, study, context.family).stage
    return stages.stage_for_participant(
        session, study, context.participant_id
    ).stage


def _get_study_participant_association(
    session: Session, study: Study, participant_id: str
) -> Optional[StudyParticipant]:
    return session.exec(
        select(StudyParticipant).where(
            StudyParticipant.study_id == study.id,
            StudyParticipant.participant_id == participant_id,
        )
    ).first()


def _get_completed_day_indices(
    session: Session, study: Study, participant_id: Optional[str]
) -> set[int]:
    """Return the set of display_order indices for days where the participant
    has submitted activities.

    This is the single source of truth for determining which days a participant
    has completed.  Reused by _is_participant_study_complete and the GET
    activities endpoint to avoid duplication and inconsistent results.
    """
    if not participant_id:
        return set()

    day_indices_rows = session.exec(
        select(DayLabel.display_order)
        .join(Activity, Activity.day_label_id == DayLabel.id)
        .where(
            Activity.study_id == study.id,
            Activity.participant_id == participant_id,
            DayLabel.study_id == study.id,
        )
    ).all()

    return {int(idx) for idx in day_indices_rows}


def _get_days_meeting_min_coverage(
    session: Session, study: Study, participant_id: Optional[str]
) -> set[int]:
    """Return display_order indices for days that are complete *according to
    min coverage*.

    A day is complete when, for every timeline that sets ``min_coverage > 0``,
    the *union* of activity minutes on that day reaches the requirement (D20).
    Parallel activities therefore count once, and the tail of a cross-midnight
    activity counts towards the day it runs into (D6).

    The arithmetic lives in ``coverage.py``, which the admin progress view uses
    as well, so the submit gate and the progress bar cannot drift apart.
    """
    if not participant_id:
        return set()

    return _get_days_meeting_min_coverage_bulk(
        session=session,
        study=study,
        participant_ids=[participant_id],
    ).get(participant_id, set())


def _get_days_meeting_min_coverage_bulk(
    session: Session,
    study: Study,
    participant_ids: Sequence[str],
    timelines: Optional[Sequence[Timeline]] = None,
    day_labels: Optional[Sequence[DayLabel]] = None,
) -> Dict[str, set[int]]:
    """Batched :func:`_get_days_meeting_min_coverage` for a list of participants.

    Admin tables want this number for a whole page of participants. Doing it per
    row costs a query per input *and* per participant, so the work is batched
    here: one query for the activities of all requested participants (plus the
    timelines and day labels, which the caller usually already has).

    @param session Database session.
    @param study Study owning the participants.
    @param participant_ids Participants to evaluate.
    @param timelines Optional pre-loaded timelines of the study.
    @param day_labels Optional pre-loaded day labels of the study.
    @returns ``{participant_id: {display_order, ...}}``, one entry per input.
    """
    requested = [pid for pid in participant_ids if pid]
    result: Dict[str, set[int]] = {pid: set() for pid in requested}
    if not requested:
        return result

    if timelines is None:
        timelines = session.exec(
            select(Timeline).where(Timeline.study_id == study.id)
        ).all()
    if day_labels is None:
        day_labels = session.exec(
            select(DayLabel).where(DayLabel.study_id == study.id)
        ).all()

    display_order_by_id = {
        day_label.id: day_label.display_order for day_label in day_labels
    }

    activities_by_participant: Dict[str, List[TimedActivity]] = {
        participant_id: [] for participant_id in requested
    }
    activity_rows = session.exec(
        select(
            Activity.participant_id,
            Activity.day_label_id,
            Activity.timeline_id,
            Activity.start_minutes,
            Activity.end_minutes,
        ).where(
            Activity.study_id == study.id,
            Activity.participant_id.in_(requested),
        )
    ).all()
    for (
        participant_id,
        day_label_id,
        timeline_id,
        start_minutes,
        end_minutes,
    ) in activity_rows:
        activities_by_participant.setdefault(participant_id, []).append(
            TimedActivity(
                day_label_id=day_label_id,
                timeline_id=timeline_id,
                start_minutes=start_minutes,
                end_minutes=end_minutes,
            )
        )

    required_by_timeline_id = required_coverage_by_timeline(timelines)
    if not required_by_timeline_id:
        # No timeline imposes a min-coverage requirement: every day with any
        # data is trivially complete, consistent with the historical behavior.
        for participant_id, activities in activities_by_participant.items():
            result[participant_id] = {
                display_order_by_id[activity.day_label_id]
                for activity in activities
                if activity.day_label_id in display_order_by_id
            }
        return result

    day_labels_in_order = [
        day_label.id
        for day_label in sorted(day_labels, key=lambda item: item.display_order)
    ]
    for participant_id, activities in activities_by_participant.items():
        covered = coverage_by_day_and_timeline(
            activities,
            day_labels_in_order=day_labels_in_order,
            day_start_minutes=study.day_start_minutes,
        )
        result[participant_id] = {
            display_order_by_id[day_label_id]
            for day_label_id, per_timeline in covered.items()
            if day_label_id in display_order_by_id
            and day_meets_requirements(per_timeline, required_by_timeline_id)
        }

    return result


def _is_participant_study_complete(
    session: Session, study: Study, participant_id: Optional[str], study_days_count: int
) -> bool:
    """Return True when the participant has explicitly submitted the study.

    After the Copy Days feature, completion is determined by the
    ``study_submitted_at`` timestamp on ``StudyParticipant``, not by
    counting days with data.  This allows participants to freely
    navigate, edit, and copy between days before submitting.
    """
    if not participant_id:
        return False

    sp = session.exec(
        select(StudyParticipant).where(
            StudyParticipant.study_id == study.id,
            StudyParticipant.participant_id == participant_id,
        )
    ).first()

    return sp is not None and sp.study_submitted_at is not None


def _is_external_tasks_locked_by_diary_requirement(
    session: Session,
    study: Study,
    participant_id: Optional[str],
    study_days_count: int,
) -> bool:
    """Is the diary still missing for a study that requires it before its tasks?

    A *skipped* diary counts as missing: skipping closes the diary without
    filling it, and the requirement exists precisely so questionnaires are not
    answered without the diary (D41). This is the same rule the stage machine
    applies in ``stages.resolve_placement``; both have to agree, or a task link
    would bypass what the tasks page shows.
    """
    if not study.require_diary_before_external_tasks:
        return False

    if _is_participant_diary_skipped(session, study, participant_id):
        return True

    return not _is_participant_study_complete(
        session=session,
        study=study,
        participant_id=participant_id,
        study_days_count=study_days_count,
    )


def _is_external_tasks_locked_for_family(
    study: Study,
    family: ProxyFamily,
) -> bool:
    """The family-level "diary before tasks" rule of a proxy study.

    The parent has no diary of their own: the requirement is about the children
    whose questionnaires the parent fills in. Tasks stay locked until every child
    is finished, and a family that finished by skipping everything stays locked.
    These are the same two facts ``stages.stage_for_family`` passes to
    ``resolve_placement``, so the stage and the task links cannot disagree.
    """
    if not study.require_diary_before_external_tasks:
        return False
    if not all(child.study_submitted_at is not None for child in family.children):
        return True
    return stages.family_skipped(family)


def _external_tasks_are_locked(
    session: Session,
    study: Study,
    participant_id: Optional[str],
    study_days_count: int,
    family: Optional[ProxyFamily] = None,
) -> bool:
    """The gate used by study-config, task launch and task confirmation.

    A proxy study is gated on the family; a self-report study on the one
    participant row that owns the diary.
    """
    if family is not None:
        return _is_external_tasks_locked_for_family(study, family)
    return _is_external_tasks_locked_by_diary_requirement(
        session=session,
        study=study,
        participant_id=participant_id,
        study_days_count=study_days_count,
    )


def _is_participant_diary_skipped(
    session: Session, study: Study, participant_id: Optional[str]
) -> bool:
    """Has this participant skipped the diary (closed it without filling it)?

    Used only by the "diary before tasks" gate: a skip is a closed diary, but not
    a filled one, so it must not satisfy a study that requires the diary first.
    """
    link = _get_study_participant_association(session, study, participant_id)
    return bool(link and link.skipped_at is not None)


def _build_participant_completion_map(
    session: Session,
    study: Study,
    participant_ids: Optional[List[str]] = None,
) -> Dict[str, Dict[str, Any]]:
    """Compute per-participant diary and everything-completion timestamps.

    ``participant_ids`` restricts the computation to those participants. The
    function loads every activity row of the study to derive the per-day
    coverage, so without the restriction its cost grows with the whole study
    rather than with the participants actually needed - pass the participants of
    the current page/filter whenever the caller only needs those.

    Returns a dict mapping participant_id to:
      {"diary_completed_at": datetime|None,
       "everything_completed_at": datetime|None,
       "task_confirmed_at": {task_key: datetime|None, ...},
       "task_confirmation_source": {task_key: str|None, ...},
       "task_confirmed_by": {task_key: str|None, ...},
       "study_submitted_at": datetime|None,
       "all_days_meet_min_coverage": bool,
       "days_with_data": int,
       "days_meeting_min_coverage": int,
       "total_days": int,
       "day_status": {day_index: "complete"|"partial"|"empty", ...}}

    New Copy Days fields:

    diary_completed_at
        The UTC timestamp when the participant first submitted activities for the
        last remaining required day-label, i.e. the moment all distinct day-labels
        were covered.  Uses MIN(created_at) per day-label; the diary-completion
        instant is MAX of those per-day earliest submissions.  None when the diary
        is not yet complete.

    everything_completed_at
        * No external tasks configured: identical to diary_completed_at.
        * External tasks exist, diary complete, AND every external-task assignment
          for this participant is confirmed: max(diary_completed_at,
          max(confirmed_at times)).
        * Otherwise: None.

    task_confirmed_at
        Dict keyed by external-task task_key.  Value is the confirmed_at timestamp
        from the participant's StudyExternalTaskAssignment for that task, or None
        when no confirmed assignment exists.  Present only when the study has
        external tasks configured, otherwise an empty dict.

    task_confirmation_source
        Dict keyed by task_key.  ``"callback"`` for a provider confirmation,
        ``"admin"`` for a manual recovery, or None while unconfirmed.  Rows
        confirmed before the provenance columns existed read as ``"callback"``.

    task_confirmed_by
        Dict keyed by task_key.  The admin username for a manual confirmation,
        retained as an audit trace when a late provider callback upgrades the
        source; None otherwise.

    This function is self-contained (loads its own data) so it can be reused
    from the admin export, study overview, or anywhere participant completion
    timestamps are needed.

    @param session Database session.
    @param study Study whose participants are described.
    @param participant_ids When given, only these participants are computed.
    @returns participant_id -> completion fields.
    """
    day_labels = session.exec(
        select(DayLabel).where(DayLabel.study_id == study.id)
    ).all()
    study_days_count = len(day_labels)

    if study_days_count == 0:
        return {}

    activities_query = select(Activity).where(Activity.study_id == study.id)
    if participant_ids is not None:
        activities_query = activities_query.where(
            Activity.participant_id.in_(participant_ids)
        )
    activities = session.exec(activities_query).all()

    external_tasks = session.exec(
        select(StudyExternalTask).where(StudyExternalTask.study_id == study.id)
    ).all()
    has_external_tasks = len(external_tasks) > 0

    pid_days: Dict[str, set] = {}
    pid_day_earliest: Dict[str, Dict[int, datetime]] = {}

    for a in activities:
        pid = a.participant_id
        dlid = a.day_label_id
        cat = a.created_at

        if pid not in pid_days:
            pid_days[pid] = set()
            pid_day_earliest[pid] = {}

        pid_days[pid].add(dlid)

        prev = pid_day_earliest[pid].get(dlid)
        if prev is None or cat < prev:
            pid_day_earliest[pid][dlid] = cat

    assignments_by_pid: Dict[str, List[StudyExternalTaskAssignment]] = {}
    task_key_by_id: Dict[int, str] = {}
    task_confirmed_by_pid: Dict[str, Dict[str, Optional[datetime]]] = {}
    task_confirmation_source_by_pid: Dict[str, Dict[str, Optional[str]]] = {}
    task_confirmed_by_admin_by_pid: Dict[str, Dict[str, Optional[str]]] = {}
    if has_external_tasks:
        task_key_by_id = {t.id: t.task_key for t in external_tasks}
        ext_task_ids = [t.id for t in external_tasks]
        assignments_query = select(StudyExternalTaskAssignment).where(
            StudyExternalTaskAssignment.external_task_id.in_(ext_task_ids)
        )
        if participant_ids is not None:
            assignments_query = assignments_query.where(
                StudyExternalTaskAssignment.participant_id.in_(participant_ids)
            )
        all_assignments = session.exec(assignments_query).all()
        for a in all_assignments:
            assignments_by_pid.setdefault(a.participant_id, []).append(a)
            tk = task_key_by_id.get(a.external_task_id)
            if tk:
                task_confirmed_by_pid.setdefault(a.participant_id, {})[tk] = (
                    a.confirmed_at if a.is_confirmed else None
                )
                # Rows confirmed before the provenance columns existed were all
                # provider confirmations.
                source = a.confirmation_source
                if a.is_confirmed and source is None:
                    source = "callback"
                task_confirmation_source_by_pid.setdefault(a.participant_id, {})[
                    tk
                ] = source if a.is_confirmed else None
                task_confirmed_by_admin_by_pid.setdefault(a.participant_id, {})[
                    tk
                ] = a.confirmed_by if a.is_confirmed else None

    result: Dict[str, Dict[str, Any]] = {}
    all_pids = set(pid_days.keys()) | set(assignments_by_pid.keys())

    for pid in all_pids:
        distinct_days = len(pid_days.get(pid, set()))
        diary_complete = distinct_days >= study_days_count

        diary_completed_at: Optional[datetime] = None
        if diary_complete:
            earliest_by_day = pid_day_earliest[pid]
            diary_completed_at = max(earliest_by_day.values())

        everything_completed_at: Optional[datetime] = None

        if not has_external_tasks:
            everything_completed_at = diary_completed_at
        elif diary_complete:
            pid_assignments = assignments_by_pid.get(pid, [])
            all_confirmed = bool(pid_assignments) and all(
                a.is_confirmed for a in pid_assignments
            )
            if all_confirmed:
                confirmed_dates = [
                    a.confirmed_at for a in pid_assignments if a.confirmed_at
                ]
                if confirmed_dates:
                    everything_completed_at = max(
                        diary_completed_at,  # is not None when diary_complete
                        max(confirmed_dates),
                    )

        pid_task_times: Dict[str, Optional[datetime]] = {}
        pid_task_sources: Dict[str, Optional[str]] = {}
        pid_task_confirmed_by: Dict[str, Optional[str]] = {}
        if has_external_tasks:
            pid_task_times = dict(task_confirmed_by_pid.get(pid, {}))
            pid_task_sources = dict(task_confirmation_source_by_pid.get(pid, {}))
            pid_task_confirmed_by = dict(
                task_confirmed_by_admin_by_pid.get(pid, {})
            )
            for tk in task_key_by_id.values():
                if tk not in pid_task_times:
                    pid_task_times[tk] = None
                if tk not in pid_task_sources:
                    pid_task_sources[tk] = None
                if tk not in pid_task_confirmed_by:
                    pid_task_confirmed_by[tk] = None

        result[pid] = {
            "diary_completed_at": diary_completed_at,
            "everything_completed_at": everything_completed_at,
            "task_confirmed_at": pid_task_times,
            "task_confirmation_source": pid_task_sources,
            "task_confirmed_by": pid_task_confirmed_by,
            # Placeholders — populated below in a second pass.
            "study_submitted_at": None,
            "all_days_meet_min_coverage": False,
            "days_with_data": 0,
            "days_meeting_min_coverage": 0,
            "total_days": study_days_count,
            "day_status": {},
        }

    # ── Copy Days: enrich with submission timestamp and per-day status ────
    if result:
        # Batch-load StudyParticipant rows for all participants at once.
        sp_rows = session.exec(
            select(StudyParticipant).where(
                StudyParticipant.study_id == study.id,
                StudyParticipant.participant_id.in_(list(result.keys())),
            )
        ).all()
        sp_by_pid = {sp.participant_id: sp for sp in sp_rows}

        # Per-day status: "complete" / "partial" / "empty"
        timelines = session.exec(
            select(Timeline).where(Timeline.study_id == study.id)
        ).all()
        required_by_timeline_id = required_coverage_by_timeline(timelines)

        # Covered minutes per day and timeline, from the one coverage helper
        # (D20). Summation used to live here and in the submit gate, which is
        # how the progress view and the gate could disagree.
        day_label_order = {dl.id: dl.display_order for dl in day_labels}
        day_label_ids_in_order = [
            dl.id for dl in sorted(day_labels, key=lambda item: item.display_order)
        ]
        activities_by_pid: Dict[str, List[Activity]] = {}
        for activity in activities:
            activities_by_pid.setdefault(activity.participant_id, []).append(activity)

        pid_day_covered: Dict[str, Dict[int, Dict[int, int]]] = {}
        for pid, pid_activities in activities_by_pid.items():
            pid_day_covered[pid] = coverage_by_day_and_timeline(
                (
                    TimedActivity(
                        day_label_id=activity.day_label_id,
                        timeline_id=activity.timeline_id,
                        start_minutes=activity.start_minutes,
                        end_minutes=activity.end_minutes,
                    )
                    for activity in pid_activities
                ),
                day_labels_in_order=day_label_ids_in_order,
                day_start_minutes=study.day_start_minutes,
            )

        for pid in result:
            sp = sp_by_pid.get(pid)
            if sp and sp.study_submitted_at is not None:
                result[pid]["study_submitted_at"] = sp.study_submitted_at

            covered_by_day = pid_day_covered.get(pid, {})
            days_with_data = len(covered_by_day)
            result[pid]["days_with_data"] = days_with_data

            days_meeting = 0
            day_status: Dict[int, str] = {}
            for dl_id, dl_order in day_label_order.items():
                if dl_id not in covered_by_day:
                    day_status[dl_order] = "empty"
                else:
                    coverage = covered_by_day[dl_id]
                    meets_all = day_meets_requirements(
                        coverage, required_by_timeline_id
                    )
                    day_status[dl_order] = "complete" if meets_all else "partial"
                    if meets_all:
                        days_meeting += 1

            result[pid]["all_days_meet_min_coverage"] = days_meeting >= study_days_count
            result[pid]["days_meeting_min_coverage"] = days_meeting
            result[pid]["day_status"] = day_status

    return result


# Initialize templates with absolute path
current_dir = Path(__file__).parent
templates = Jinja2Templates(directory=str(current_dir / "templates"))
static_dir = Path(__file__).parent / "static"

tud_version = trac_timeuse.__version__
# Every admin page extends admin_base.html, so a global keeps the footer version
# in one place instead of repeating it in each render context.
templates.env.globals["trac_version"] = tud_version


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    # Fail fast when the admin/scientist configuration is inconsistent, e.g. a
    # username configured both as super admin and as scientist.
    settings.validate_auth_configuration()
    # Same idea for the field-encryption key: a malformed value must not
    # surface as a 500 on the first roster import or on a parent's first page.
    settings.validate_field_encryption_keys()

    logger.info(
        f"TUD Backend version {tud_version} starting with allowed origins: {settings.allowed_origins}"
    )
    if settings.debug:
        print("Debug mode enabled.")

    logger.info(
        "Startup does not perform schema/data bootstrap. "
        "Run 'tud db upgrade' and optional 'tud studies import' explicitly."
    )
    logger.info(
        f"Running with rootpath '{settings.rootpath}' and allowed origins: '{settings.allowed_origins}'."
    )
    logger.info(f"TUD Backend version {tud_version} startup tasks completed. Ready.")

    yield


app = FastAPI(
    title="Timeusediary (TUD) API",
    version=tud_version,
    lifespan=lifespan,
)

app.include_router(diary_router)
app.include_router(messages_router)
app.include_router(session_router)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=[
        "X-Operation"
    ],  # custom header to tell frontend on submit if the entry was created or updated.
)


# Scripts on an admin page are the app's own static files plus the page's
# inline block, which authenticates itself with the per-response nonce. Inline
# event handlers and inline styles are not allowed at all; the templates carry
# neither (see backend/tests/integration/test_admin_ui_shell.py).
ADMIN_CSP = (
    "default-src 'self'; "
    "script-src 'self' 'nonce-{nonce}'; "
    "style-src 'self'; "
    "img-src 'self' data:; "
    "connect-src 'self'; "
    "base-uri 'none'; "
    "form-action 'self'; "
    "frame-ancestors 'self'; "
    "object-src 'none'"
)


def _request_is_admin_page(request: Request) -> bool:
    """True for an admin HTML page (``<root path>/admin...`` and not the docs)."""
    root = (settings.rootpath or "").rstrip("/")
    path = request.url.path
    if root and path.startswith(root):
        path = path[len(root):]
    return path == "/admin" or path.startswith("/admin/")


@app.middleware("http")
async def add_csp_nonce(request: Request, call_next):
    """Give every response a fresh nonce for its inline admin scripts.

    The participant frontend needs no inline script at all, so it can be served
    under `script-src 'self'`. The admin templates do carry page-specific
    `<script>` blocks (chart data, form wiring), and a Content-Security-Policy
    without `'unsafe-inline'` only allows those with a per-response nonce. The
    value is random per request, so markup injected by a reflected value cannot
    reuse it.

    Templates read it as `{{ request.state.csp_nonce }}`. Inline event-handler
    attributes (`onclick=`) are never allowed by a nonce - that is why the
    templates carry no `on*=` attributes; the wiring lives in `/static/admin.js`
    and in the nonced blocks.
    """
    nonce = secrets.token_urlsafe(16)
    request.state.csp_nonce = nonce

    response = await call_next(request)
    # The admin pages get their policy from the app, because the nonce is only
    # known here. nginx deliberately sets none for /admin (see the template):
    # two policies would intersect, and the intersection has no nonce.
    if response.headers.get("content-type", "").startswith("text/html") and (
        _request_is_admin_page(request)
    ):
        response.headers.setdefault(
            "Content-Security-Policy", ADMIN_CSP.format(nonce=nonce)
        )
    return response


@app.get("/favicon.ico", include_in_schema=False)
async def favicon():
    """Serve the favicon.ico file.

    @returns The `favicon.ico` file when present, otherwise a 204 No Content response.
    """
    favicon_path = static_dir / "favicon.ico"
    if favicon_path.exists():
        return FileResponse(favicon_path)
    return Response(status_code=204)


# Shared CSS/JS for the admin templates (templates/admin_*.html). Mounted on the
# app root so the pages can link `{{ request.scope.root_path }}/static/...`; the
# files contain no instance data and need no authentication.
app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")


def _ensure_study_is_currently_available(study: Study) -> None:
    """Raise 403 when a study cannot currently be filled in by participants.

    Delegates to api_deps/diary_access.py so the old and the new write paths
    answer this identically.
    """
    ensure_study_is_currently_available(study)


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """
    Global exception handler that ensures CORS headers are always set,
    even in case of exceptions.
    Otherwise, an internal server error may appear as a CORS error in the
    browser, which is misleading during development.
    This also creates a unique error ID for tracking and systematic logging.
    """
    error_id = str(uuid.uuid4())

    # Log the actual error
    logger.error(f"Unhandled exception ID {error_id}: {str(exc)}", exc_info=True)

    # Determine status code based on exception type.
    # Some framework-level errors (e.g., HTTPBasic auth failures) are raised as
    # Starlette HTTP exceptions, so we honor any exception carrying a status_code.
    status_code = 500
    if hasattr(exc, "status_code") and isinstance(getattr(exc, "status_code"), int):
        status_code = getattr(exc, "status_code")
    elif isinstance(exc, HTTPException):
        status_code = exc.status_code

    # Create response with CORS headers
    response = JSONResponse(
        status_code=status_code,
        content={
            "detail": "Internal server error",
            "error_id": error_id,
            "message": "Something went wrong on our end",
        },
    )

    # Get the origin from the request
    origin = request.headers.get("origin")

    def is_localhost(origin: str) -> bool:
        """Check if the origin corresponds to localhost."""
        if not origin:
            return False
        try:
            parsed = urlparse(origin)
            return parsed.hostname in ["localhost", "127.0.0.1", "::1"]
        except Exception as ex:
            logger.debug(
                f"Error parsing origin '{origin}', assuming not localhost. Error details: {ex}"
            )
            return False

    # Check if the origin is in our configured allowed origins
    if origin in settings.allowed_origins or is_localhost(origin):
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Allow-Credentials"] = "true"
        response.headers["Access-Control-Allow-Methods"] = "*"
        response.headers["Access-Control-Allow-Headers"] = "*"
        response.headers["Access-Control-Expose-Headers"] = "X-Operation"

    return response


@app.exception_handler(EncryptionConfigError)
async def encryption_config_exception_handler(
    request: Request, exc: EncryptionConfigError
):
    """Answer a missing or unusable key as 503 with the fix, not as a 500.

    A roster upload, or a parent's study-config request, raises this error when
    ``TUD_FIELD_ENCRYPTION_KEYS`` is absent or malformed. The global handler
    would answer "Internal server error", which hides the one thing the operator
    has to do. Nothing encrypted and no plaintext is in the message; the class
    and its callers guarantee that.
    """
    logger.error("Field encryption is misconfigured: %s", exc)
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={
            "detail": (
                "Field encryption is not configured correctly on this server, so "
                "encrypted values (such as a proxy roster's child names) cannot "
                "be read or written. Set TUD_FIELD_ENCRYPTION_KEYS to the "
                "deployment's key and restart the backend. "
                f"Reason: {exc}"
            )
        },
    )


@app.exception_handler(DecryptionError)
async def decryption_failure_handler(request: Request, exc: DecryptionError):
    """Answer an unreadable value as 503, never as a degraded page.

    Decision 25: a parent cannot tell twins apart without the name, and no write
    may be judged against an unknown deadline. The alternative - serving the page
    without the name, or letting the request through - hides the one problem the
    operator has to fix. Nothing from the token or the plaintext is in the
    message; ``decryption_error`` itself guarantees that.
    """
    logger.error("Field decryption failed: %s", type(exc).__name__)
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={
            "detail": (
                "An encrypted value on this server could not be read, so the "
                "request was not answered. The configured key is probably not "
                "the one this data was written with. Run the encryption "
                "diagnostics in the admin tools, and check "
                "TUD_FIELD_ENCRYPTION_KEYS."
            )
        },
    )


# Add this exception handler for request validation errors
@app.exception_handler(RequestValidationError)
async def request_validation_exception_handler(
    request: Request, exc: RequestValidationError
):
    error_id = str(uuid.uuid4())

    # Log detailed error information server-side
    error_details = []
    for error in exc.errors():
        error_details.append(
            {
                "field": " -> ".join(str(loc) for loc in error["loc"]),
                "message": error["msg"],
                "type": error["type"],
            }
        )

    logger.error(
        f"Request Validation error ID {error_id}: "
        f"Path: {request.url.path}, "
        f"Errors: {error_details}, "
        f"Client: {request.client.host if request.client else 'unknown'}"
    )

    # Send generic error to client
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "detail": "Invalid request data",
            "error_id": error_id,
            "message": "Please check your request data format and values",
        },
    )


@app.exception_handler(ValidationError)
async def validation_exception_handler(request: Request, exc: ValidationError):
    # Generate a unique error ID for tracking
    error_id = str(uuid.uuid4())

    # Log detailed error information server-side
    error_details = []
    for error in exc.errors():
        error_details.append(
            {
                "field": " -> ".join(str(loc) for loc in error["loc"]),
                "message": error["msg"],
                "type": error["type"],
            }
        )

    logger.error(
        f"Validation error ID {error_id}: "
        f"Path: {request.url.path}, "
        f"Errors: {error_details}, "
        f"Client: {request.client.host if request.client else 'unknown'}"
    )

    # Send generic error to client
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "detail": "Invalid request data",
            "error_id": error_id,  # Client can reference this if needed
            "message": "Please check your request data format and values",
        },
    )


@app.get("/api")
def root():
    """Root endpoint of the API.

    @returns A JSON object with a backend status/version message.
    """
    return {"message": f"TUD API version {tud_version} is running"}


@app.get("/api/health")
def health_check():
    """Liveness probe: the process is up and serving requests.

    Deliberately touches nothing else. A monitor calls this frequently, so it
    must stay cheap and must not fail because a dependency is unwell; use
    `/api/ready` for that. It is unauthenticated and therefore reports no
    counts, names or configuration.

    @returns A JSON object containing the health status and backend version.
    """
    return {"status": "healthy", "tud_version": tud_version}


@app.get(
    "/api/ready",
    responses={
        503: {
            "description": (
                "The API cannot serve: the database is unreachable or its schema "
                "does not match this release"
            )
        }
    },
)
def readiness_check(session: Session = Depends(get_session)):
    """Readiness probe: the API can actually serve, database and schema included.

    Answers 503 while the database is unreachable so a load balancer or uptime
    monitor sees the failure instead of a cheerful 200. It also compares the
    database's Alembic revision with the one this checkout ships: new code
    against an un-upgraded database is a deployment accident that would
    otherwise stay invisible until the first request that touches a new column.

    @param session Database session dependency.
    @returns A JSON object with the readiness status, database reachability,
        schema compatibility and backend version; 503 when either check fails.
    """
    try:
        session.exec(text("SELECT 1")).one()
        schema_revision = database_schema_revision(session)
    except sa_exc.SQLAlchemyError as error:
        # Type only, never the message: driver errors can echo connect strings.
        logger.warning("Readiness probe failed: %s", type(error).__name__)
        return JSONResponse(
            status_code=503,
            content={
                "status": "not_ready",
                "database": "unreachable",
                "tud_version": tud_version,
            },
        )

    try:
        schema_head = alembic_head_revision()
    except Exception as error:  # noqa: BLE001 - a probe must never raise a 500
        logger.error(
            "Readiness probe could not read the expected schema revision: %s",
            type(error).__name__,
        )
        return JSONResponse(
            status_code=503,
            content={
                "status": "not_ready",
                "database": "reachable",
                "schema": "unknown",
                "tud_version": tud_version,
            },
        )

    if schema_revision != schema_head:
        logger.error(
            "Readiness probe failed: database schema is at %r but this release "
            "needs %r. Run 'tud db upgrade'.",
            schema_revision,
            schema_head,
        )
        return JSONResponse(
            status_code=503,
            content={
                "status": "not_ready",
                "database": "reachable",
                "schema": "mismatch",
                "schema_revision": schema_revision,
                "schema_head": schema_head,
                "tud_version": tud_version,
            },
        )

    return {
        "status": "ready",
        "database": "reachable",
        "schema": "current",
        "tud_version": tud_version,
    }


@app.get("/api/docs")
async def redirect_to_docs(request: Request):
    """Redirect the root API endpoint to the automatically generated API documentation at /docs.

    @param request Incoming request used to resolve `root_path`.
    @returns A redirect response to the `/docs` endpoint with root-path awareness.
    """
    root_path = request.scope.get("root_path", "")
    # Ensure no double slashes
    redirect_url = f"{root_path}/docs".replace("//", "/")
    return RedirectResponse(url=redirect_url)


@app.get("/api/studies/{study_name_short}/activities-config")
def get_study_activities_config(
    study_name_short: str,
    lang: Optional[str] = Query(
        None,
        description="Optional language code for activities config (e.g., 'en', 'sv'). Defaults to study default language.",
    ),
    participant_id: Optional[str] = Query(
        None,
        description="Participant ID for authorization check. Required unless study is open for everyone.",
    ),
    session: Session = Depends(get_session),
):
    """
    Get the activities configuration (activities.json) for a study.
    This returns the exact configuration that was used when the study was created, as it is in the file on the server.

    Access is restricted to:
    1. Study is open for everyone (allow_unlisted_participants=True), OR
    2. The provided participant_id is listed as a study participant.

    Example requests:
    - For open study (no auth required):
      GET /api/studies/default/activities-config

    - For restricted study:
      GET /api/studies/restricted-study/activities-config?participant_id=user123

    @param study_name_short The short name of the study to retrieve the activities config for.
    @param participant_id (Optional) Participant ID for authorization checks on restricted studies.
    @param session Database session dependency.
    @returns The activities configuration object for the requested study.
    """
    # Find the study
    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()

    if not study:
        raise HTTPException(
            status_code=404, detail=f"Study '{study_name_short}' not found"
        )

    _ensure_study_is_currently_available(study)

    # Check if participant_id is required
    if not study.allow_unlisted_participants or is_proxy_study(study):
        # Study restricts participants - participant_id parameter is required
        if participant_id is None:
            raise HTTPException(
                status_code=400,
                detail="Participant ID is required for this study. "
                "Please provide 'participant_id' query parameter.",
            )

        # Same two rules as study-config: the id must be known, and a child's id
        # must not act as a credential (proxy_studies.md §8.1).
        try:
            require_credential_link(session, study, participant_id)
        except CredentialDenied as error:
            if error.reason == CredentialDenied.IS_CHILD:
                raise proxy_denied(error.message) from error
            logger.info(
                f"Unauthorized participant '{participant_id}' attempted to access activities config for '{study_name_short}'"
            )
            raise HTTPException(
                status_code=403,
                detail=f"Participant '{participant_id}' not authorized for this study",
            ) from error
    try:
        activities_config, _source, _selected_language = (
            get_study_activities_config_model(
                session=session,
                study=study,
                lang=lang,
            )
        )
        return activities_config.dict()
    except FileNotFoundError:
        raise HTTPException(
            status_code=500,
            detail=f"Activities configuration not found for study '{study_name_short}'",
        )
    except Exception as e:
        logger.error(
            f"Error loading activities config for study {study_name_short}: {e}"
        )
        raise HTTPException(
            status_code=500, detail=f"Error loading activities configuration: {str(e)}"
        )


def _build_completion_progress(
    completion_rows: Sequence[Tuple[str, str, datetime, Optional[datetime]]],
    *,
    today: datetime,
) -> Dict[str, Any]:
    """Build cumulative finished-participant series, overall and per study.

    ``completion_rows`` are ``(name_short, name, study_submitted_at, skipped_at)``.
    A skipped diary also sets ``study_submitted_at`` (that is what closes the
    study for that participant), so the cumulative lines count both submitted
    and skipped diaries and report the split separately.

    The per-study series share one date axis, so the caller can draw the total
    and one line per study without a second query. This is deliberately
    participant-row work, not activity-row work: the overview chart must not scan
    the activities table.
    """
    counts_by_day: Dict[date, int] = {}
    counts_by_study: Dict[Tuple[str, str], Dict[date, int]] = {}
    totals_by_study: Dict[Tuple[str, str], int] = {}
    skipped_total = 0

    for name_short, name, submitted_at, skipped_at in completion_rows:
        if submitted_at is None:
            continue
        day = _to_utc_naive(submitted_at).date()
        counts_by_day[day] = counts_by_day.get(day, 0) + 1
        key = (name_short, name)
        per_study = counts_by_study.setdefault(key, {})
        per_study[day] = per_study.get(day, 0) + 1
        totals_by_study[key] = totals_by_study.get(key, 0) + 1
        if skipped_at is not None:
            skipped_total += 1

    if not counts_by_day:
        return {
            "has_data": False,
            "dates": [],
            "cumulative": [],
            "total_finished": 0,
            "total_submitted": 0,
            "total_skipped": 0,
            "studies": [],
        }

    end_date = max(max(counts_by_day), _to_utc_naive(today).date())
    # One zero point before the first completion gives the line a baseline and
    # keeps a single-day series drawable (the canvas needs at least two points).
    start_date = min(counts_by_day) - timedelta(days=1)
    days = [
        start_date + timedelta(days=offset)
        for offset in range((end_date - start_date).days + 1)
    ]

    dates: List[str] = [day.isoformat() for day in days]
    cumulative: List[int] = []
    running_total = 0
    for day in days:
        running_total += counts_by_day.get(day, 0)
        cumulative.append(running_total)

    # Busiest studies first: with many studies the legend stays useful, and a
    # study with no finished participants is not drawn at all.
    study_series: List[Dict[str, Any]] = []
    for (name_short, name), total in sorted(
        totals_by_study.items(), key=lambda item: (-item[1], item[0][0])
    ):
        per_study = counts_by_study[(name_short, name)]
        running_study = 0
        series: List[int] = []
        for day in days:
            running_study += per_study.get(day, 0)
            series.append(running_study)
        study_series.append(
            {
                "name_short": name_short,
                "name": name,
                "cumulative": series,
                "total_finished": total,
            }
        )

    return {
        "has_data": True,
        "dates": dates,
        "cumulative": cumulative,
        "total_finished": running_total,
        "total_submitted": running_total - skipped_total,
        "total_skipped": skipped_total,
        "studies": study_series,
    }


def _build_study_statistics(session: Session, study: Study) -> Dict[str, Any]:
    """Aggregate participation statistics for the study statistics page.

    The activity queries group by day label and participant, never by activity
    row, so the result is bounded by participants x study days. That is what
    keeps a 20,000-participant study affordable on a page load and lets the
    numbers come from SQL instead of loading millions of ORM objects.
    """
    now_utc = _coerce_utc_aware(utc_now())
    study_start = _to_utc_naive(study.data_collection_start).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    study_end = _to_utc_naive(study.data_collection_end).replace(
        hour=23, minute=59, second=59, microsecond=0
    )
    today = _to_utc_naive(now_utc).replace(hour=23, minute=59, second=59, microsecond=0)

    def _naive(value):
        return _to_utc_naive(value) if value is not None else None

    participant_rows = session.exec(
        select(
            StudyParticipant.participant_id,
            StudyParticipant.consent_given,
            StudyParticipant.consent_decided_at,
            StudyParticipant.instructions_completed,
            StudyParticipant.instructions_completed_at,
            StudyParticipant.study_first_seen_at,
            StudyParticipant.study_started_at,
            StudyParticipant.consent_entered_at,
            StudyParticipant.instructions_entered_at,
            StudyParticipant.diary_entered_at,
            StudyParticipant.study_submitted_at,
            StudyParticipant.skipped_at,
            StudyParticipant.skip_reason_code,
            StudyParticipant.created_at,
        ).where(StudyParticipant.study_id == study.id)
    ).all()
    # Device snapshot per participant, resolved to the family owner in a proxy
    # study (the snapshot is stored on the parent row). Only the parsed device
    # leaves this function; the raw user agent never enters the report.
    client_info_rows = session.exec(
        select(
            StudyParticipant.participant_id,
            StudyParticipant.client_info,
            StudyParticipant.proxy_participant_id,
        ).where(StudyParticipant.study_id == study.id)
    ).all()
    snapshot_by_pid = {
        str(pid): blob
        for pid, blob, _proxy_pid in client_info_rows
        if isinstance(blob, dict) and blob
    }
    family_owner_by_pid = {
        str(pid): str(proxy_pid)
        for pid, _blob, proxy_pid in client_info_rows
        if proxy_pid
    }

    # External tasks are the second "finished" definition: the diary is done and
    # every external-task assignment of the owner is confirmed. In a proxy study
    # assignments belong to the parent, so a child reads the parent's state.
    external_task_ids = list(
        session.exec(
            select(StudyExternalTask.id).where(StudyExternalTask.study_id == study.id)
        ).all()
    )
    has_external_tasks = bool(external_task_ids)
    tasks_total_by_pid: Dict[str, int] = {}
    tasks_confirmed_by_pid: Dict[str, int] = {}
    if has_external_tasks:
        for assignment_pid, is_confirmed in session.exec(
            select(
                StudyExternalTaskAssignment.participant_id,
                StudyExternalTaskAssignment.is_confirmed,
            ).where(
                StudyExternalTaskAssignment.external_task_id.in_(external_task_ids)
            )
        ).all():
            key = str(assignment_pid)
            tasks_total_by_pid[key] = tasks_total_by_pid.get(key, 0) + 1
            if is_confirmed:
                tasks_confirmed_by_pid[key] = tasks_confirmed_by_pid.get(key, 0) + 1

    participants = []
    for (
        pid,
        consent_given,
        consent_at,
        instructions_completed,
        instructions_at,
        first_seen_at,
        started_at,
        consent_entered_at,
        instructions_entered_at,
        diary_entered_at,
        submitted_at,
        skipped_at,
        skip_reason_code,
        created_at,
    ) in participant_rows:
        pid = str(pid)
        owner_pid = family_owner_by_pid.get(pid, pid)
        blob = snapshot_by_pid.get(pid) or snapshot_by_pid.get(owner_pid)
        device = (
            browser_insights.parse_device_detail(
                blob.get("user_agent") if isinstance(blob, dict) else None,
                blob,
            )
            if blob
            else None
        )
        total_tasks = tasks_total_by_pid.get(owner_pid, 0)
        confirmed_tasks = tasks_confirmed_by_pid.get(owner_pid, 0)
        participants.append(
            {
                "participant_id": pid,
                "consent_given": consent_given,
                "consent_decided_at": _naive(consent_at),
                "instructions_completed": bool(instructions_completed),
                "instructions_completed_at": _naive(instructions_at),
                "study_first_seen_at": _naive(first_seen_at),
                "study_started_at": _naive(started_at),
                "consent_entered_at": _naive(consent_entered_at),
                "instructions_entered_at": _naive(instructions_entered_at),
                "diary_entered_at": _naive(diary_entered_at),
                "study_submitted_at": _naive(submitted_at),
                "skipped_at": _naive(skipped_at),
                "skip_reason_code": skip_reason_code,
                "created_at": _naive(created_at),
                "device": device,
                "all_tasks_confirmed": bool(
                    has_external_tasks
                    and total_tasks
                    and confirmed_tasks == total_tasks
                ),
            }
        )

    activity_rows = session.exec(
        select(
            DayLabel.display_order,
            DayLabel.name,
            DayLabel.display_name,
            Activity.participant_id,
            func.count(Activity.id),
            func.count(distinct(Activity.activity_code)),
            func.sum(Activity.end_minutes - Activity.start_minutes),
            func.min(Activity.created_at),
            func.max(Activity.created_at),
        )
        .join(DayLabel, DayLabel.id == Activity.day_label_id)
        .where(Activity.study_id == study.id, DayLabel.study_id == study.id)
        .group_by(
            DayLabel.display_order,
            DayLabel.name,
            DayLabel.display_name,
            Activity.participant_id,
        )
    ).all()
    activity_groups = [
        {
            "day_index": int(display_order),
            "day_name": name,
            "day_display_name": display_name,
            "participant_id": pid,
            "entries": int(entries or 0),
            "distinct_codes": int(distinct_codes or 0),
            "minutes": int(minutes or 0),
            "first_at": _naive(first_at),
            "last_at": _naive(last_at),
        }
        for (
            display_order,
            name,
            display_name,
            pid,
            entries,
            distinct_codes,
            minutes,
            first_at,
            last_at,
        ) in activity_rows
    ]

    day_code_rows = session.exec(
        select(
            DayLabel.display_order,
            func.count(distinct(Activity.activity_code)),
        )
        .join(DayLabel, DayLabel.id == Activity.day_label_id)
        .where(Activity.study_id == study.id, DayLabel.study_id == study.id)
        .group_by(DayLabel.display_order)
    ).all()
    day_codes = {
        int(display_order): int(distinct_codes or 0)
        for display_order, distinct_codes in day_code_rows
    }

    code_rows = session.exec(
        select(
            Activity.activity_code,
            Activity.activity_name,
            func.count(Activity.id),
            func.count(distinct(Activity.participant_id)),
        )
        .where(Activity.study_id == study.id)
        .group_by(Activity.activity_code, Activity.activity_name)
        .order_by(func.count(Activity.id).desc())
        .limit(20)
    ).all()
    top_code_rows = [
        {
            "code": int(code),
            "name": name,
            "entries": int(entries or 0),
            "participants": int(participant_total or 0),
        }
        for code, name, entries, participant_total in code_rows
    ]

    used_codes = [
        int(code)
        for code in session.exec(
            select(Activity.activity_code)
            .where(Activity.study_id == study.id)
            .distinct()
        ).all()
        if code is not None
    ]
    distinct_used_codes = len(set(used_codes))

    start_minute_rows = session.exec(
        select(Activity.start_minutes, func.count(Activity.id))
        .where(Activity.study_id == study.id)
        .group_by(Activity.start_minutes)
    ).all()
    minute_rows = [
        (int(start_minutes), int(entry_count or 0))
        for start_minutes, entry_count in start_minute_rows
    ]

    day_labels = session.exec(
        select(DayLabel)
        .where(DayLabel.study_id == study.id)
        .order_by(DayLabel.display_order)
    ).all()

    # The configured catalogue with names in the study's default language, in
    # catalogue order, so the statistics page can list the activities nobody
    # logged. Collapsing by activity_code tolerates a missing translation.
    catalogue_rows = session.exec(
        select(
            StudyAvailableActivity.activity_code,
            StudyAvailableActivity.is_custom_input,
            StudyAvailableCategory.category_name,
            StudyAvailableTimeline.display_name,
            StudyAvailableActivityI18n.language,
            StudyAvailableActivityI18n.name,
        )
        .join(
            StudyAvailableCategory,
            StudyAvailableCategory.id == StudyAvailableActivity.category_id,
        )
        .join(
            StudyAvailableTimeline,
            StudyAvailableTimeline.id == StudyAvailableActivity.timeline_id,
        )
        .outerjoin(
            StudyAvailableActivityI18n,
            StudyAvailableActivityI18n.activity_id == StudyAvailableActivity.id,
        )
        .where(StudyAvailableActivity.study_id == study.id)
        .order_by(
            StudyAvailableTimeline.sort_order,
            StudyAvailableCategory.sort_order,
            StudyAvailableActivity.sort_order,
            StudyAvailableActivity.activity_code,
            StudyAvailableActivityI18n.language,
        )
    ).all()
    catalogue_order: List[int] = []
    catalogue_entries: Dict[int, Dict[str, Any]] = {}
    names_by_code: Dict[int, Dict[str, str]] = {}
    for (
        code,
        is_custom_input,
        category_name,
        timeline_name,
        language,
        name,
    ) in catalogue_rows:
        code = int(code)
        if code not in catalogue_entries:
            catalogue_order.append(code)
            catalogue_entries[code] = {
                "code": code,
                "name": "",
                "category": category_name or "",
                "timeline": timeline_name or "",
                "is_custom_input": bool(is_custom_input),
            }
            names_by_code[code] = {}
        if language and name:
            names_by_code[code][str(language)] = str(name)
    for code in catalogue_order:
        names = names_by_code[code]
        catalogue_entries[code]["name"] = (
            names.get(study.default_language)
            or next(iter(names.values()), "")
            or f"Activity {code}"
        )
    configured_activities = [catalogue_entries[code] for code in catalogue_order]
    configured_codes = len(configured_activities)

    return study_stats.build_participation_report(
        participants,
        activity_groups,
        day_codes,
        top_code_rows,
        minute_rows,
        day_labels=[
            {
                "index": day_label.display_order,
                "name": day_label.name,
                "display_name": day_label.display_name,
            }
            for day_label in day_labels
        ],
        configured_codes=configured_codes,
        distinct_used_codes=distinct_used_codes,
        study_start=study_start,
        study_end=study_end,
        today=today,
        configured_activities=configured_activities,
        used_codes=used_codes,
        has_external_tasks=has_external_tasks,
    )


def _build_studies_data(
    session: Session,
    studies: Sequence[Study],
    *,
    now_utc_naive: Optional[datetime],
    include_counts: bool = True,
) -> List[Dict[str, Any]]:
    """Per-study counters and status flags shared by both admin pages.

    The overview uses this for its statistics and "needs attention" block, and
    the Studies page renders the same rows, so the two pages cannot disagree.
    The overview passes ``include_counts=False``: it shows aggregate totals, not
    per-study counts, and the four count queries per study are not free.
    """
    studies_data: List[Dict[str, Any]] = []
    for study in studies:
        if include_counts:
            participant_count = (
                session.exec(
                    select(func.count(StudyParticipant.id)).where(
                        StudyParticipant.study_id == study.id
                    )
                ).first()
                or 0
            )
            activity_count = (
                session.exec(
                    select(func.count(Activity.id)).where(Activity.study_id == study.id)
                ).first()
                or 0
            )
            external_task_count = (
                session.exec(
                    select(func.count(StudyExternalTask.id)).where(
                        StudyExternalTask.study_id == study.id
                    )
                ).first()
                or 0
            )
            external_task_assignment_count = (
                session.exec(
                    select(func.count(StudyExternalTaskAssignment.id))
                    .join(
                        StudyExternalTask,
                        StudyExternalTask.id
                        == StudyExternalTaskAssignment.external_task_id,
                    )
                    .where(StudyExternalTask.study_id == study.id)
                ).first()
                or 0
            )
        else:
            participant_count = 0
            activity_count = 0
            external_task_count = 0
            external_task_assignment_count = 0

        is_ended = False
        is_not_started = False
        days_until_end: Optional[int] = None
        try:
            start_naive = _to_utc_naive(study.data_collection_start)
            end_naive = _to_utc_naive(study.data_collection_end)
            study_is_collecting = (
                now_utc_naive is not None
                and start_naive <= now_utc_naive <= end_naive
                and not study.is_paused
            )
            if now_utc_naive is not None:
                is_ended = now_utc_naive > end_naive
                is_not_started = now_utc_naive < start_naive
                days_until_end = (end_naive.date() - now_utc_naive.date()).days
        except TypeError:
            study_is_collecting = False

        status_tokens = []
        if study.is_paused:
            status_tokens.append("paused")
        if study_is_collecting:
            status_tokens.append("active")
        status_tokens.append(
            "open" if study.allow_unlisted_participants else "closed"
        )
        if is_ended:
            status_tokens.append("ended")
        if is_not_started:
            status_tokens.append("not_started")

        studies_data.append(
            {
                "study": study,
                "description_text": _resolve_description(study),
                "participant_count": participant_count,
                "activity_count": activity_count,
                "external_task_count": external_task_count,
                "external_task_assignment_count": external_task_assignment_count,
                "is_actively_collecting": study_is_collecting,
                "is_open": bool(study.allow_unlisted_participants),
                "is_ended": is_ended,
                "is_not_started": is_not_started,
                "days_until_end": days_until_end,
                "status_tokens": " ".join(status_tokens),
            }
        )
    return studies_data


def _build_study_attention(
    studies_data: Sequence[Dict[str, Any]],
    session: Optional[Session] = None,
) -> List[Dict[str, Any]]:
    """The few studies that may need a decision on the dashboard.

    The collection-state reasons are exclusive: a paused study whose window also
    ended is listed once. A study with no participants is not an alert: newly
    created studies are expected to be empty for a while.

    The inactivity-timeout warning is independent and may accompany a state
    reason: a paused study that also mixes a timeout with open participation
    still needs that setting fixed before it reopens.
    """
    items: List[Dict[str, Any]] = []
    for row in studies_data:
        study = row["study"]
        if study.allow_unlisted_participants and study.inactivity_timeout_minutes > 0:
            # An open study has no personal invitation link to reopen: the
            # participant gets a throwaway id on arrival. After a timeout they
            # cannot resume, so they start over and the abandoned diary stays.
            items.append(
                {
                    "study": study,
                    "kind": "timeout",
                    "label": "Timeout on open study",
                    "detail": (
                        "Participants of an open study have no invitation link to "
                        "reopen, so a timeout makes them start over and leaves the "
                        "unfinished diary in the data. Set the inactivity timeout to 0."
                    ),
                }
            )
        if (
            session is not None
            and not study.allow_unlisted_participants
            and study.participant_id_policy == PARTICIPANT_ID_POLICY_AS_SUPPLIED
        ):
            supplied_ids = session.exec(
                select(StudyParticipant.supplied_participant_id).where(
                    StudyParticipant.study_id == study.id
                )
            ).all()
            weak = [
                value
                for value in supplied_ids
                if value and (len(value) < 16 or value.isdigit())
            ]
            if weak:
                items.append(
                    {
                        "study": study,
                        "kind": "identity",
                        "label": "Guessable participant IDs",
                        "detail": (
                            "This study uses as_supplied, so its supplied ids are "
                            "in the invitation links. Short or numeric ids are "
                            "easy to guess; set participant_id_policy to alias or "
                            "use unpredictable ids."
                        ),
                    }
                )
        if study.is_paused:
            items.append(
                {
                    "study": study,
                    "kind": "paused",
                    "label": "Paused",
                    "detail": "Collection is paused.",
                }
            )
        elif row.get("is_ended") and row.get("is_open"):
            items.append(
                {
                    "study": study,
                    "kind": "ended",
                    "label": "Window ended",
                    "detail": "Still open after its collection window ended.",
                }
            )
        elif (
            row.get("is_actively_collecting")
            and row.get("days_until_end") is not None
            and 0 <= row["days_until_end"] <= 7
        ):
            days = row["days_until_end"]
            label = "Ends today" if days == 0 else (
                f"Ends in {days} day" if days == 1 else f"Ends in {days} days"
            )
            items.append(
                {
                    "study": study,
                    "kind": "ending",
                    "label": label,
                    "detail": "Collection window closes soon.",
                }
            )
    return items


def _encryption_attention_detail(studies: Sequence["Study"]) -> Optional[str]:
    """The dashboard warning for a missing field-encryption key, or None.

    Only proxy studies need the key, so a deployment without one is not warned
    about a setting it never uses. An *absent* key is allowed by
    ``settings.validate_field_encryption_keys``; a value that is present but
    unusable is normally caught at startup, and this also covers a process that
    was started with a different environment.
    """
    if not any(is_proxy_study(study) for study in studies):
        return None
    try:
        if configured_keys():
            return None
    except EncryptionConfigError as error:
        return f"{error} Encrypted child names cannot be stored or read."
    return (
        "No field-encryption key is set (TUD_FIELD_ENCRYPTION_KEYS). Proxy "
        "rosters cannot be imported and encrypted child names cannot be read."
    )


def _auth_failure_attention(
    session: Session, now: datetime
) -> Optional[Dict[str, Any]]:
    """The dashboard's failed-login row, or None below the alert thresholds.

    Super-admin only: the totals describe the whole server, not a study. Two
    numbers per window keep the row small - attempts that named a configured
    account and attempts that did not. No address is shown: the app cannot see
    the real client address behind a reverse proxy, and blocking is the
    operator's job at the edge.
    """
    summary = failed_login_summary(session, now)
    known_threshold = settings.admin_auth_failure_known_threshold
    unknown_threshold = settings.admin_auth_failure_unknown_threshold
    if (
        summary["known_24h"] < known_threshold
        and summary["known_7d"] < known_threshold
        and summary["unknown_24h"] < unknown_threshold
        and summary["unknown_7d"] < unknown_threshold
    ):
        return None
    return summary


@app.get("/admin", name="Admin Overview Page", response_class=HTMLResponse)
async def admin_overview(
    request: Request,
    identity: AdminIdentity = Depends(require_admin_identity),
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """
    Admin dashboard: statistics, server message, cumulative completion chart,
    studies that need attention, recent activities and the super-admin tools.
    The full study list lives on ``/admin/studies``. Scientists only see the
    studies they have access to, which also scopes the statistics, chart and
    recent-activity list on the page.
    @param request FastAPI request object for template rendering.
    @param identity Authenticated admin identity (role + study scope).
    @param current_admin Authenticated admin username from Basic Auth dependency.
    @param session Database session dependency.
    @returns An HTML dashboard for this admin's studies.
    """

    logger.info(f"Admin '{current_admin}' accessed the admin overview page.")
    audit_admin_action(current_admin, "opened admin overview page")

    # Get all studies with their relationships, restricted to the caller's scope.
    all_studies = session.exec(select(Study).order_by(Study.created_at.desc())).all()
    studies = [study for study in all_studies if identity.can_access_study(study)]

    accessible_study_ids = [study.id for study in studies]

    now_utc = _coerce_utc_aware(utc_now())
    try:
        now_utc_naive = _to_utc_naive(now_utc)
    except TypeError:
        now_utc_naive = None

    # Cumulative completion chart: one row per finished participant, joined to
    # the study it belongs to. Scientists see only the studies they manage.
    completion_progress = None
    completion_statement = (
        select(
            Study.name_short,
            Study.name,
            StudyParticipant.study_submitted_at,
            StudyParticipant.skipped_at,
        )
        .join(Study, Study.id == StudyParticipant.study_id)
        .where(StudyParticipant.study_submitted_at.is_not(None))
    )
    if not identity.is_super_admin:
        completion_statement = completion_statement.where(
            StudyParticipant.study_id.in_(accessible_study_ids)
        )
    if identity.is_super_admin or accessible_study_ids:
        try:
            completion_rows = session.exec(completion_statement).all()
        except TypeError as exc:
            logger.warning(
                "Skipping completion chart due to datetime mismatch: %s", exc
            )
            completion_rows = []
        completion_progress = _build_completion_progress(
            completion_rows, today=now_utc
        )

    studies_data = _build_studies_data(
        session, studies, now_utc_naive=now_utc_naive, include_counts=False
    )
    attention_items = _build_study_attention(studies_data, session)
    encryption_attention = _encryption_attention_detail(studies)
    # Server-wide security signal; the two totals are meaningless to a scientist
    # and must not be visible to one.
    auth_failure_attention = None
    if identity.is_super_admin:
        purge_expired_admin_auth_failures(session, now_utc)
        auth_failure_attention = _auth_failure_attention(session, now_utc)

    # The frontend is not checked by anything else: a stale js/config.js blanks
    # every participant page while this dashboard stays green. Cached, short
    # timeout, and only the two states an admin can act on are shown.
    frontend_attention = None
    if identity.is_super_admin:
        frontend_check = await get_frontend_check(settings.frontend_url, timeout=1.5)
        if frontend_check.status in {"broken", "warning"}:
            frontend_attention = frontend_check

    # Get statistics, scoped to the studies the caller may access.
    # Participant counts are per study: a participant belongs to a study, and the
    # same id in two studies is two enrolments, not one person.
    total_studies = len(studies)
    if identity.is_super_admin:
        total_participants = (
            session.exec(select(func.count(StudyParticipant.id))).first() or 0
        )
        total_activities_all = (
            session.exec(select(func.count(Activity.id))).first() or 0
        )
    else:
        total_participants = (
            (
                session.exec(
                    select(func.count(StudyParticipant.id)).where(
                        StudyParticipant.study_id.in_(accessible_study_ids)
                    )
                ).first()
                or 0
            )
            if accessible_study_ids
            else 0
        )
        total_activities_all = (
            (
                session.exec(
                    select(func.count(Activity.id)).where(
                        Activity.study_id.in_(accessible_study_ids)
                    )
                ).first()
                or 0
            )
            if accessible_study_ids
            else 0
        )

    # Recent activities (last 10 within scope)
    try:
        recent_activities_query = select(Activity).order_by(Activity.created_at.desc())
        if not identity.is_super_admin:
            recent_activities_query = recent_activities_query.where(
                Activity.study_id.in_(accessible_study_ids)
            )
        recent_activities = session.exec(recent_activities_query.limit(10)).all()
    except TypeError as exc:
        logger.warning(
            "Skipping recent activities query due to datetime mismatch: %s",
            exc,
        )
        recent_activities = []

    enriched_recent_activities = []
    for activity in recent_activities:
        try:
            study = session.get(Study, activity.study_id)
            day_label = session.get(DayLabel, activity.day_label_id)
            timeline = session.get(Timeline, activity.timeline_id)

            enriched_recent_activities.append(
                {
                    "id": activity.id,
                    "study_name_short": study.name_short if study else "Unknown",
                    "participant_id": activity.participant_id,
                    "participant_name": activity.participant_id,
                    "day_label": day_label.name if day_label else "Unknown",
                    "day_display_name": day_label.display_name
                    if day_label
                    else "Unknown",
                    "day_display_order": day_label.display_order if day_label else 0,
                    "category": activity.category if activity else "Unknown",
                    "timeline": timeline.name if timeline else "Unknown",
                    "activity_name": activity.activity_name,
                    "activity_code": activity.activity_code,
                    "time_range": f"{(activity.start_minutes % (24 * 60)) // 60:02d}:{activity.start_minutes % 60:02d} - {(activity.end_minutes % (24 * 60)) // 60:02d}:{activity.end_minutes % 60:02d}",
                    "created_at": activity.created_at,
                }
            )
        except TypeError as exc:
            logger.warning(
                "Skipping recent activity row due to datetime mismatch: %s",
                exc,
            )
            continue

    # The account directory names every administrator on the server, so it is
    # built for super admins only and stays absent (not merely hidden) otherwise.
    admin_directory = None
    if identity.is_super_admin:
        admin_directory = build_admin_directory(
            super_admin_usernames=settings.admin_usernames,
            scientist_accounts=settings.scientists,
            backup_usernames=settings.backup_names,
            study_owners={
                study.name_short: list(study.owner_usernames or [])
                for study in all_studies
            },
            current_username=current_admin,
        )

    # The one server-wide banner message. Super admins own it and get the form;
    # scientists still see the message itself through the banner that admin.js
    # injects on every page.
    server_message_row = None
    server_message_langs: List[str] = []
    if identity.is_super_admin:
        server_message_row = get_server_message(session)
        server_message_langs = list_server_message_languages(session)

    # DB-backed values that a super admin may change without a restart; the
    # environment variables are only the initial defaults.
    imprint_url, privacy_url = effective_legal_links(session)
    support_contact = effective_support_contact(session)

    # Render template manually to avoid Starlette TemplateResponse caching issues with wheel-installed packages.
    # When templates are installed from a wheel, Starlette's TemplateResponse cache fails with "unhashable type: dict".
    context_dict = {
        "request": request,
        "current_admin": current_admin,
        "total_studies": total_studies,
        "active_studies_count": sum(
            1 for s in studies_data if s["is_actively_collecting"]
        ),
        "total_participants": total_participants,
        "total_activities_all": total_activities_all,
        "recent_activities": enriched_recent_activities,
        "completion_progress": completion_progress,
        "attention_items": attention_items,
        "encryption_attention": encryption_attention,
        "auth_failure_attention": auth_failure_attention,
        "frontend_attention": frontend_attention,
        # Server-wide legal pages; a study can only hide them, not override them.
        "legal_links": {
            "imprint_url": imprint_url,
            "privacy_url": privacy_url,
            "support_contact": support_contact,
        },
        "admin_directory": admin_directory,
        "is_super_admin": identity.is_super_admin,
        "current_admin_role": identity.role,
        "server_message": server_message_row,
        "server_message_languages": server_message_langs,
        "current_time": utc_now(),
    }
    template = templates.get_template("admin_overview.html")
    html_content = template.render(context_dict)
    return HTMLResponse(content=html_content)


class LegalLinksState(BaseModel):
    """The deployment's effective legal pages and support contact."""

    imprint_url: Optional[str] = None
    privacy_url: Optional[str] = None
    support_contact: Optional[str] = None


class LegalLinksUpdate(BaseModel):
    """An update of the deployment's legal pages and support contact.

    ``None`` or an empty string clears a value; validation happens in
    ``server_settings`` so the rules live in one place.
    """

    model_config = ConfigDict(extra="forbid")

    imprint_url: Optional[str] = None
    privacy_url: Optional[str] = None
    support_contact: Optional[str] = None


@app.get(
    "/api/admin/settings/legal-links",
    response_model=LegalLinksState,
    name="Get legal links",
)
def get_legal_links(
    identity: AdminIdentity = Depends(require_super_admin),
    session: Session = Depends(get_session),
):
    """Return the links participants currently see, including env defaults."""
    imprint_url, privacy_url = effective_legal_links(session)
    return LegalLinksState(
        imprint_url=imprint_url,
        privacy_url=privacy_url,
        support_contact=effective_support_contact(session),
    )


@app.put(
    "/api/admin/settings/legal-links",
    response_model=LegalLinksState,
    name="Update legal links",
)
def update_legal_links(
    payload: LegalLinksUpdate,
    identity: AdminIdentity = Depends(require_super_admin),
    session: Session = Depends(get_session),
):
    """Replace the deployment-wide imprint and data-protection links.

    Last write wins: there is exactly one row and the form shows the current
    values, so a revision conflict would only add a dialog.
    """
    try:
        row = save_legal_links(
            session,
            imprint_url=payload.imprint_url,
            privacy_url=payload.privacy_url,
            support_contact=payload.support_contact,
            updated_by=identity.username,
        )
    except ServerSettingsValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    session.commit()
    session.refresh(row)
    logger.info(
        "Admin '%s' updated the legal links (imprint=%s, privacy=%s, support=%s).",
        identity.username,
        row.imprint_url,
        row.privacy_url,
        row.support_contact,
    )
    audit_admin_action(
        identity.username, "updated the server-wide legal links and support contact"
    )
    return LegalLinksState(
        imprint_url=row.imprint_url,
        privacy_url=row.privacy_url,
        support_contact=row.support_contact,
    )


#: Values accepted by the Studies page's status filter. Unknown values fall
#: back to "all" instead of erroring: the filter is a convenience, not a rule.
STUDY_STATUS_FILTERS = (
    "all",
    "active",
    "paused",
    "open",
    "closed",
    "ended",
    "not_started",
)


@app.get("/admin/studies", name="Admin Studies Page", response_class=HTMLResponse)
async def admin_studies(
    request: Request,
    identity: AdminIdentity = Depends(require_admin_identity),
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Browse and manage studies.

    The overview is a dashboard; this page is the canonical study list, scoped to
    the caller's studies like every other admin page.
    """
    logger.info(f"Admin '{current_admin}' accessed the admin studies page.")
    audit_admin_action(current_admin, "opened admin studies page")

    all_studies = session.exec(select(Study).order_by(Study.created_at.desc())).all()
    studies = [study for study in all_studies if identity.can_access_study(study)]

    now_utc = _coerce_utc_aware(utc_now())
    try:
        now_utc_naive = _to_utc_naive(now_utc)
    except TypeError:
        now_utc_naive = None

    studies_data = _build_studies_data(
        session, studies, now_utc_naive=now_utc_naive
    )

    status_filter = (request.query_params.get("status") or "all").strip().lower()
    if status_filter not in STUDY_STATUS_FILTERS:
        status_filter = "all"
    search_term = (request.query_params.get("q") or "").strip()

    context_dict = {
        "request": request,
        "current_admin": current_admin,
        "current_admin_role": identity.role,
        "is_super_admin": identity.is_super_admin,
        "studies_data": studies_data,
        "total_studies": len(studies_data),
        "active_studies_count": sum(
            1 for s in studies_data if s["is_actively_collecting"]
        ),
        "status_filter": status_filter,
        "search_term": search_term,
        "current_time": utc_now(),
    }
    template = templates.get_template("admin_studies.html")
    return HTMLResponse(content=template.render(context_dict))


def _render_admin_study_config_error(
    request: Request,
    study: Study,
    problems: List[Dict[str, str]],
    current_admin: str,
    *,
    error: Optional[str] = None,
    status_code: int = 200,
) -> HTMLResponse:
    """Explain that a study's stored activities config cannot be read.

    The detail page validates that payload before rendering, so a payload
    written by an older release (e.g. one that still carries the removed
    activity ``label`` key) makes the page unavailable. Deleting the study is
    offered here because that is what an admin may want for a study they no
    longer need, but it sits behind the same typed-name confirmation as the
    danger zone: a data-format error must never turn into a one-click deletion.
    """
    template = templates.get_template("admin_study_config_error.html")
    return HTMLResponse(
        content=template.render(
            request=request,
            study=study,
            current_admin=current_admin,
            problems=problems,
            error=error,
            root_path=str(request.scope.get("root_path", "")),
        ),
        status_code=status_code,
    )


# How many token assignments the study detail page shows per external task.
# The tab is a configuration overview; the full token list belongs to
# Participant Management, and a study with hundreds of participants would
# otherwise render (and load) one row per participant per task.
EXTERNAL_TASK_ASSIGNMENT_PREVIEW_LIMIT = 10


@app.get(
    "/admin/study/{name_short}",
    name="Admin Study Detail Page",
    response_class=HTMLResponse,
)
async def admin_study_detail(
    request: Request,
    name_short: str,
    identity: AdminIdentity = Depends(require_admin_identity),
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """
    Admin study detail page showing all information for a single study.
    Shows timelines, participants, external tasks, activities, day labels, and cfg activities.
    Access for scientists is enforced by the shared admin auth dependency.
    """
    study = session.exec(select(Study).where(Study.name_short == name_short)).first()

    if not study:
        # Never interpolate request-controlled values into HTML without
        # escaping: the admin opens such links while being authenticated, so
        # /admin/study/<img src=x onerror=...> would otherwise execute script in
        # the administrator's browser session.
        safe_name = html.escape(name_short)
        safe_root_path = html.escape(str(request.scope.get("root_path", "")))
        return HTMLResponse(
            content=(
                f"<html><body><h1>Study '{safe_name}' not found</h1>"
                f"<a href='{safe_root_path}/admin/studies'>Back to studies</a>"
                "</body></html>"
            ),
            status_code=404,
        )

    logger.info(
        "Admin '%s' accessed study detail page for '%s'.",
        current_admin,
        study.name_short,
    )
    audit_admin_action(
        current_admin, f"opened study detail page for '{study.name_short}'"
    )

    # --- Query lightweight study data ---
    supported_cfg_languages = _get_study_blob_languages(session, study.id) or [
        study.default_language
    ]
    selected_cfg_language = (
        request.query_params.get("cfg_lang") or study.default_language
    )
    if selected_cfg_language not in supported_cfg_languages:
        selected_cfg_language = study.default_language

    try:
        activities_config, activities_config_source, selected_cfg_language_effective = (
            get_study_activities_config_model(
                session=session,
                study=study,
                lang=selected_cfg_language,
            )
        )
    except ValidationError as exc:
        # The stored payload predates a schema change (or was written by hand).
        # Show what is wrong and how to fix it instead of the generic 422.
        return _render_admin_study_config_error(
            request,
            study,
            [
                {
                    "field": (
                        " -> ".join(str(part) for part in entry.get("loc", ()))
                        or "(configuration)"
                    ),
                    "message": entry.get("msg", "invalid value"),
                }
                for entry in exc.errors()
            ],
            current_admin,
            error=(
                "The typed name_short did not match. Nothing was deleted."
                if request.query_params.get("delete_error") == "name_mismatch"
                else None
            ),
        )
    except HTTPException as exc:
        # No activities blob at all: same page, same delete confirmation.
        return _render_admin_study_config_error(
            request,
            study,
            [{"field": "(configuration)", "message": str(exc.detail)}],
            current_admin,
        )
    selected_cfg_language = selected_cfg_language_effective

    day_labels = session.exec(
        select(DayLabel)
        .where(DayLabel.study_id == study.id)
        .order_by(DayLabel.display_order)
    ).all()

    now_utc = _coerce_utc_aware(utc_now())
    try:
        now_utc_naive = _to_utc_naive(now_utc)
        study_is_currently_collecting = (
            _to_utc_naive(study.data_collection_start)
            <= now_utc_naive
            <= _to_utc_naive(study.data_collection_end)
            and not study.is_paused
        )
    except TypeError as exc:
        logger.warning(
            "Falling back to non-collecting state for study '%s': %s",
            study.name_short,
            exc,
        )
        study_is_currently_collecting = False

    timelines = session.exec(
        select(Timeline).where(Timeline.study_id == study.id)
    ).all()

    external_task_rows = session.exec(
        select(StudyExternalTask)
        .where(StudyExternalTask.study_id == study.id)
        .order_by(StudyExternalTask.task_key)
    ).all()
    study_has_external_tasks = bool(external_task_rows)

    # --- Participants: counters only ---
    # The roster with per-participant progress and join links lives in
    # participant management, which paginates in the database. Rendering a
    # preview here duplicated that page and cost several queries per row.
    participant_progress_row = session.exec(
        select(
            func.count(StudyParticipant.id),
            func.count(StudyParticipant.study_submitted_at),
            func.count(StudyParticipant.skipped_at),
        ).where(StudyParticipant.study_id == study.id)
    ).first()
    (
        participant_count,
        participant_submitted_count,
        participant_skipped_count,
    ) = participant_progress_row or (0, 0, 0)
    participant_in_progress_count = max(
        0,
        participant_count - participant_submitted_count - participant_skipped_count,
    )
    participant_consent_denied_count = 0
    if study.require_consent:
        participant_consent_denied_count = (
            session.exec(
                select(func.count(StudyParticipant.id)).where(
                    StudyParticipant.study_id == study.id,
                    # ``.is_(False)`` renders ``IS 0`` on backends without a
                    # native boolean type (e.g. SQL Server), which is a syntax
                    # error there. ``== false()`` stays ``= 0``/``= false``
                    # everywhere and keeps the same NULL semantics.
                    StudyParticipant.consent_given == false(),
                )
            ).first()
            or 0
        )

    # --- Activities (last 10) ---
    # One join instead of a lookup per row: the preview is only a glance at the
    # newest rows, but it must not cost two queries per activity.
    try:
        activity_rows = session.exec(
            select(Activity, DayLabel, Timeline)
            .join(DayLabel, DayLabel.id == Activity.day_label_id, isouter=True)
            .join(Timeline, Timeline.id == Activity.timeline_id, isouter=True)
            .where(Activity.study_id == study.id)
            .order_by(Activity.created_at.desc())
            .limit(10)
        ).all()
    except TypeError as exc:
        logger.warning(
            "Skipping activity preview for study '%s': %s",
            study.name_short,
            exc,
        )
        activity_rows = []

    enriched_activities = []
    for activity, day_label, timeline in activity_rows:
        enriched_activities.append(
            {
                "id": activity.id,
                "participant_id": activity.participant_id,
                "participant_name": activity.participant_id,
                "day_label": day_label.name if day_label else "Unknown",
                "day_display_order": day_label.display_order if day_label else 0,
                "day_display_name": day_label.display_name if day_label else "Unknown",
                "timeline": timeline.name if timeline else "Unknown",
                "timeline_display_name": timeline.display_name
                if timeline
                else "Unknown",
                "activity_code": activity.activity_code,
                "activity_name": activity.activity_name,
                "activity_path_frontend": activity.activity_path_frontend,
                "category": activity.category,
                "start_minutes": activity.start_minutes,
                "end_minutes": activity.end_minutes,
                "time_range": f"{(activity.start_minutes % (24 * 60)) // 60:02d}:{activity.start_minutes % 60:02d} - {(activity.end_minutes % (24 * 60)) // 60:02d}:{activity.end_minutes % 60:02d}",
                "duration": activity.end_minutes - activity.start_minutes,
                "parent_activity_code": activity.parent_activity_code,
                "created_at": activity.created_at,
            }
        )

    try:
        last_study_activity = session.exec(
            select(Activity)
            .where(Activity.study_id == study.id)
            .order_by(Activity.created_at.desc())
            .limit(1)
        ).first()
    except TypeError as exc:
        logger.warning(
            "Skipping last activity query for study '%s': %s",
            study.name_short,
            exc,
        )
        last_study_activity = None

    last_study_activity_time = (
        last_study_activity.created_at if last_study_activity else None
    )
    last_activity_time_str_ago = None
    if last_study_activity_time:
        try:
            elapsed_seconds = max(
                0,
                int(
                    (
                        _to_utc_naive(now_utc) - _to_utc_naive(last_study_activity_time)
                    ).total_seconds()
                ),
            )
            hours, remainder = divmod(elapsed_seconds, 3600)
            minutes, _ = divmod(remainder, 60)
            last_activity_time_str_ago = f"{hours}h {minutes}m ago"
        except TypeError as exc:
            logger.warning(
                "Skipping relative activity time for study '%s': %s",
                study.name_short,
                exc,
            )

    total_activities_logged = (
        session.exec(
            select(func.count(Activity.id)).where(Activity.study_id == study.id)
        ).first()
        or 0
    )

    # --- External tasks ---
    external_tasks = []
    external_task_assignment_count = 0
    for external_task in external_task_rows:
        # A study with hundreds of participants has one assignment row per
        # participant and task, and the same tokens are listed on Participant
        # Management. This tab is a configuration overview, so it renders a
        # preview and reads the exact totals as two aggregates - the full rows
        # never reach this process.
        assignment_filter = (
            StudyExternalTaskAssignment.external_task_id == external_task.id
        )
        assignment_count = session.exec(
            select(func.count()).where(assignment_filter)
        ).one()
        confirmed_count = session.exec(
            select(func.count()).where(
                assignment_filter,
                StudyExternalTaskAssignment.is_confirmed,
            )
        ).one()
        assignment_rows = session.exec(
            select(StudyExternalTaskAssignment)
            .where(assignment_filter)
            .order_by(
                StudyExternalTaskAssignment.assignment_order,
                StudyExternalTaskAssignment.participant_id,
            )
            .limit(EXTERNAL_TASK_ASSIGNMENT_PREVIEW_LIMIT)
        ).all()
        external_task_assignment_count += assignment_count

        # Determine if this task uses an open pool (for open studies)
        task_config = external_task.config or {}
        is_inline = _external_task_is_inline(external_task)
        outbound_tokens = task_config.get("outbound_tokens", [])
        has_open_pool = bool(
            not is_inline and outbound_tokens and outbound_tokens[0].get("open_pool")
        )
        inline_sections = sections_from_config(task_config) if is_inline else []

        pool_total = len(external_task.tokens or [])
        pool_claimed = assignment_count
        pool_confirmed = confirmed_count

        external_tasks.append(
            {
                "task_key": external_task.task_key,
                "task_type": external_task.task_type,
                "is_inline": is_inline,
                "sections": inline_sections,
                "question_count": len(question_keys_from_sections(inline_sections)),
                "name": external_task.name,
                "description": external_task.description,
                "url": external_task.url,
                "expected_return_url": (
                    ""
                    if is_inline
                    else _build_external_task_expected_return_url_template(
                        study.name_short,
                        external_task.task_key,
                        hmac_secret_reference=_get_hmac_secret_reference_from_task(
                            external_task
                        ),
                    )
                ),
                "confirmation_type": external_task.confirmation_type,
                "task_level": external_task.task_level,
                "allow_self_confirmation": _external_task_allow_self_confirmation(
                    external_task
                ),
                "self_confirmation_delay_minutes": (
                    _external_task_self_confirmation_delay_minutes(external_task)
                ),
                "token_group_name": (
                    None
                    if is_inline
                    else (
                        outbound_tokens[0].get("name")
                        if outbound_tokens and isinstance(outbound_tokens[0], dict)
                        else "token"
                    )
                ),
                "assignment_count": assignment_count,
                "confirmed_count": confirmed_count,
                "has_open_pool": has_open_pool,
                "has_by_participant": not has_open_pool,
                "pool_total": pool_total,
                "pool_claimed": pool_claimed,
                "pool_confirmed": pool_confirmed,
                "pool_available": pool_total - pool_claimed,
                "study_is_open": study.allow_unlisted_participants,
                "assignments": [
                    {
                        "participant_id": assignment.participant_id,
                        "assigned_token": (
                            None if is_inline else assignment.assigned_token
                        ),
                        "is_confirmed": assignment.is_confirmed,
                        "confirmed_at": assignment.confirmed_at,
                        "confirmation_source": assignment.confirmation_source,
                        "confirmed_by": assignment.confirmed_by,
                    }
                    for assignment in assignment_rows
                ],
                # The preview above is a sample, the count is the truth.
                "assignments_truncated": assignment_count > len(assignment_rows),
            }
        )

    # Definition editor payload: only the fields the add/edit dialog needs.
    external_tasks_client = [
        {
            "task_key": task["task_key"],
            "task_type": task["task_type"],
            "sections": task["sections"],
            "name": task["name"],
            "description": task["description"] or "",
            "outbound_url": "" if task["is_inline"] else task["url"],
            "confirmation_type": task["confirmation_type"],
            "task_level": task["task_level"],
            "allow_self_confirmation": task["allow_self_confirmation"],
            "self_confirmation_delay_minutes": task[
                "self_confirmation_delay_minutes"
            ],
            "token_group_name": task["token_group_name"],
            "has_open_pool": task["has_open_pool"],
            "assignment_count": task["assignment_count"],
            "confirmed_count": task["confirmed_count"],
            "pool_total": task["pool_total"],
        }
        for task in external_tasks
    ]

    # --- Timeline stats ---
    num_activities_in_cfgfile_by_timeline = get_num_activities_in_cfg_per_timeline(
        activities_config
    )
    num_categories_in_cfgfile_per_timeline = get_num_categories_in_cfg_per_timeline(
        activities_config
    )
    activities_cfg_text = get_activities_cfg_text_for_config(
        activities_config, short=True, no_duplicate_parts=True
    )

    num_activities_in_cfgfile_total = sum(
        num_activities_in_cfgfile_by_timeline.values()
    )
    num_categories_in_cfgfile_total = sum(
        num_categories_in_cfgfile_per_timeline.values()
    )

    timeline_stats = []
    for timeline in timelines:
        timeline_activity_count = (
            session.exec(
                select(func.count(Activity.id)).where(
                    Activity.study_id == study.id,
                    Activity.timeline_id == timeline.id,
                )
            ).first()
            or 0
        )
        timeline_stats.append(
            {
                "name": timeline.name,
                "display_name": timeline.display_name,
                "mode": timeline.mode,
                "activity_count": timeline_activity_count,
                "activity_count_cfg_file": num_activities_in_cfgfile_by_timeline.get(
                    timeline.name, 0
                ),
                "category_count_cfg_file": num_categories_in_cfgfile_per_timeline.get(
                    timeline.name, 0
                ),
                "description": timeline.description,
                "min_coverage": timeline.min_coverage,
            }
        )

    # --- Description text ---
    description_text = _resolve_description(study)

    # --- Open join URL ---
    frontend_open_join_url = (
        _build_frontend_study_join_url(study.name_short)
        if study.allow_unlisted_participants
        else None
    )

    # --- Cumulative participation progress data ---
    # Two cumulative lines share one date axis: participants who started (first
    # saved activity, instructions completed or consent decided - whichever is
    # earliest) and participants who finished (submitted, or skipped). For ET
    # studies a third line marks submitted participants whose external tasks are
    # all confirmed.
    study_start = _to_utc_naive(study.data_collection_start).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    study_end = _to_utc_naive(study.data_collection_end).replace(
        hour=23, minute=59, second=59, microsecond=0
    )
    today = _to_utc_naive(now_utc).replace(hour=23, minute=59, second=59, microsecond=0)

    def _naive(value):
        return _to_utc_naive(value) if value is not None else None

    activity_bounds: dict[str, tuple] = {}
    try:
        rows = session.exec(
            select(
                Activity.participant_id,
                func.min(Activity.created_at),
                func.max(Activity.created_at),
            )
            .where(Activity.study_id == study.id)
            .group_by(Activity.participant_id)
        ).all()
        for pid, first_created, last_created in rows:
            if first_created is None and last_created is None:
                continue
            activity_bounds[str(pid)] = (
                _naive(first_created),
                _naive(last_created),
            )
    except TypeError as exc:
        logger.warning(
            "Skipping progress chart data for study '%s': %s",
            study.name_short,
            exc,
        )

    participants_for_chart: list[dict] = []
    try:
        rows = session.exec(
            select(
                StudyParticipant.participant_id,
                StudyParticipant.created_at,
                StudyParticipant.consent_decided_at,
                StudyParticipant.instructions_completed_at,
                StudyParticipant.study_submitted_at,
                StudyParticipant.skipped_at,
            ).where(StudyParticipant.study_id == study.id)
        ).all()
        participants_for_chart = [
            {
                "participant_id": pid,
                "created_at": _naive(created_at),
                "consent_decided_at": _naive(consent_at),
                "instructions_completed_at": _naive(instructions_at),
                "study_submitted_at": _naive(submitted_at),
                "skipped_at": _naive(skipped_at),
            }
            for pid, created_at, consent_at, instructions_at, submitted_at, skipped_at in rows
        ]
    except TypeError as exc:
        logger.warning(
            "Skipping participant progress rows for study '%s': %s",
            study.name_short,
            exc,
        )

    day_participants: dict[int, int] = {}
    try:
        rows = session.exec(
            select(
                DayLabel.display_order,
                func.count(distinct(Activity.participant_id)),
            )
            .join(Activity, Activity.day_label_id == DayLabel.id)
            .where(Activity.study_id == study.id, DayLabel.study_id == study.id)
            .group_by(DayLabel.display_order)
        ).all()
        day_participants = {
            int(display_order): int(participant_total)
            for display_order, participant_total in rows
        }
    except TypeError as exc:
        logger.warning(
            "Skipping per-day participant data for study '%s': %s",
            study.name_short,
            exc,
        )

    # For ET studies, find the moment each participant completed ALL external
    # tasks. The chart only counts them once the diary is submitted as well.
    last_all_completed_per_participant: dict[str, datetime] = {}
    study_has_external_tasks = len(external_task_rows) > 0
    if study_has_external_tasks:
        try:
            et_task_ids = [et.id for et in external_task_rows]
            if et_task_ids:
                rows = session.exec(
                    select(
                        StudyExternalTaskAssignment.participant_id,
                        func.max(StudyExternalTaskAssignment.confirmed_at),
                    )
                    .where(
                        StudyExternalTaskAssignment.external_task_id.in_(et_task_ids),
                        StudyExternalTaskAssignment.is_confirmed,
                    )
                    .group_by(StudyExternalTaskAssignment.participant_id)
                ).all()
                confirmed_dates: dict[str, datetime] = {}
                for pid, confirmed_at in rows:
                    if confirmed_at is not None:
                        confirmed_dates[str(pid)] = _naive(confirmed_at)

                # Participants without a single unconfirmed task are done.
                # One query instead of a count per participant.
                participants_with_open_tasks = set(
                    session.exec(
                        select(StudyExternalTaskAssignment.participant_id)
                        .where(
                            StudyExternalTaskAssignment.external_task_id.in_(
                                et_task_ids
                            ),
                            ~StudyExternalTaskAssignment.is_confirmed,
                        )
                        .distinct()
                    ).all()
                )
                for pid, confirmed_at in confirmed_dates.items():
                    if pid not in participants_with_open_tasks:
                        last_all_completed_per_participant[pid] = confirmed_at
        except TypeError as exc:
            logger.warning(
                "Skipping ET progress chart data for study '%s': %s",
                study.name_short,
                exc,
            )

    completion_progress = study_stats.build_study_progress(
        participants_for_chart,
        activity_bounds,
        day_participants,
        [
            {
                "index": day_label.display_order,
                "name": day_label.name,
                "display_name": day_label.display_name,
            }
            for day_label in day_labels
        ],
        participant_count=participant_count,
        study_start=study_start,
        study_end=study_end,
        today=today,
        all_completed_at=last_all_completed_per_participant,
        has_external_tasks=study_has_external_tasks,
    )

    supported_languages = _get_study_blob_languages(session, study.id) or [
        study.default_language
    ]
    missing_consent_language_codes = missing_consent_languages(
        canonical_study_text_values(study), supported_languages
    )
    runtime_settings = {
        field: getattr(study, field) for field in STUDY_RUNTIME_SETTING_FIELDS
    }

    context_dict = {
        "request": request,
        "current_admin": current_admin,
        "study": study,
        "description_text": description_text,
        "participant_count": participant_count,
        "participant_submitted_count": participant_submitted_count,
        "participant_in_progress_count": participant_in_progress_count,
        "participant_skipped_count": participant_skipped_count,
        "participant_consent_denied_count": participant_consent_denied_count,
        "participant_management_url": (
            f"{request.scope.get('root_path', '')}/admin/participant-management"
            f"?study_name_short={quote(study.name_short, safe='')}"
        ),
        "day_labels": day_labels,
        "timeline_stats": timeline_stats,
        "external_tasks": external_tasks,
        "external_tasks_client": external_tasks_client,
        "external_task_count": len(external_tasks),
        "external_task_assignment_count": external_task_assignment_count,
        "study_is_open": bool(study.allow_unlisted_participants),
        "activities_preview": enriched_activities,
        "total_activities_logged": total_activities_logged,
        "total_activities_cfg": num_activities_in_cfgfile_total,
        "total_categories_cfg": num_categories_in_cfgfile_total,
        "activities_cfg_text": activities_cfg_text,
        "activities_cfg_source": activities_config_source,
        "supported_cfg_languages": supported_cfg_languages,
        "selected_cfg_language": selected_cfg_language,
        "last_activity_time": last_study_activity_time,
        "last_activity_time_str_ago": last_activity_time_str_ago,
        "is_actively_collecting": study_is_currently_collecting,
        "require_consent": bool(study.require_consent),
        "frontend_open_join_url": frontend_open_join_url,
        "completion_progress": completion_progress,
        "study_owner_usernames": list(study.owner_usernames or []),
        "scientist_names": sorted(settings.scientist_names),
        "is_super_admin": identity.is_super_admin,
        "current_admin_role": identity.role,
        "current_time": utc_now(),
        # Rename form hint, taken from the same rule the server enforces.
        "study_name_short_rule_text": STUDY_NAME_SHORT_RULE_TEXT,
        "study_name_short_pattern": STUDY_NAME_SHORT_PATTERN,
        "study_name_short_max_length": STUDY_NAME_SHORT_MAX_LENGTH,
        "missing_consent_languages": missing_consent_language_codes,
        "runtime_settings": runtime_settings,
        "time_step_choices": list(TIME_STEP_CHOICES),
    }
    template = templates.get_template("admin_study_detail.html")
    html_content = template.render(context_dict)
    return HTMLResponse(content=html_content)


@app.get(
    "/admin/study/{name_short}/statistics",
    name="Admin Study Statistics Page",
    response_class=HTMLResponse,
)
async def admin_study_statistics(
    request: Request,
    name_short: str,
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Participation statistics for one study.

    Counts participants, starts, submissions and the activity distribution per
    study day. Everything is an aggregate; no participant id reaches the page.
    """
    study = session.exec(select(Study).where(Study.name_short == name_short)).first()
    if study is None:
        raise HTTPException(status_code=404, detail="Study not found")

    logger.info(
        "Admin '%s' accessed study statistics page for '%s'.",
        current_admin,
        study.name_short,
    )
    audit_admin_action(
        current_admin, f"opened study statistics page for '{study.name_short}'"
    )

    report = _build_study_statistics(session, study)

    context_dict = {
        "request": request,
        "current_admin": current_admin,
        "current_time": utc_now(),
        "study": study,
        "report": report,
        "participant_management_url": (
            f"{request.scope.get('root_path', '')}/admin/participant-management"
            f"?study_name_short={quote(study.name_short, safe='')}"
        ),
    }
    template = templates.get_template("admin_study_statistics.html")
    return HTMLResponse(content=template.render(context_dict))


@app.post(
    "/admin/study/{name_short}/delete",
    name="Admin Delete Study From Configuration Error Page",
    response_class=HTMLResponse,
)
async def admin_study_delete_from_config_error(
    request: Request,
    name_short: str,
    confirm_name_short: str = Form(""),
    identity: AdminIdentity = Depends(require_admin_identity),
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Delete a study from the configuration-error page.

    The typed name is compared here, not only in the browser: the page exists
    because the study's stored activities config cannot be read, and deleting
    the study must never be a single accidental click on a warning. A mismatch
    redirects back to the explanation without touching anything.
    """
    study = session.exec(select(Study).where(Study.name_short == name_short)).first()
    if study is None:
        raise HTTPException(status_code=404, detail=f"Study '{name_short}' not found")

    root_path = str(request.scope.get("root_path", ""))
    if confirm_name_short != study.name_short:
        return RedirectResponse(
            url=f"{root_path}/admin/study/{quote(study.name_short)}?delete_error=name_mismatch",
            status_code=303,
        )

    if not delete_study_data(session, study.name_short):
        raise HTTPException(status_code=404, detail=f"Study '{name_short}' not found")
    session.commit()

    logger.info(
        "Admin '%s' deleted study '%s' from the configuration error page",
        current_admin,
        study.name_short,
    )
    audit_admin_action(
        current_admin,
        f"deleted study '{study.name_short}' from the configuration error page",
    )

    return RedirectResponse(url=f"{root_path}/admin/studies", status_code=303)


@app.get(
    "/admin/study/{name_short}/texts",
    name="Admin Study Texts Page",
    response_class=HTMLResponse,
)
async def admin_study_texts(
    request: Request,
    name_short: str,
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Render the multi-language editor for the study's localized texts."""
    study = session.exec(select(Study).where(Study.name_short == name_short)).first()
    if not study:
        safe_name = html.escape(name_short)
        safe_root_path = html.escape(str(request.scope.get("root_path", "")))
        return HTMLResponse(
            content=(
                f"<html><body><h1>Study '{safe_name}' not found</h1>"
                f"<a href='{safe_root_path}/admin/studies'>Back to studies</a>"
                "</body></html>"
            ),
            status_code=404,
        )

    logger.info(
        "Admin '%s' opened the study text editor for '%s'.",
        current_admin,
        study.name_short,
    )
    audit_admin_action(
        current_admin, f"opened study text editor for '{study.name_short}'"
    )

    supported_languages = _get_study_blob_languages(session, study.id) or [
        study.default_language
    ]
    context_dict = {
        "request": request,
        "current_admin": current_admin,
        "current_time": utc_now(),
        "study": study,
        "supported_languages": supported_languages,
    }
    template = templates.get_template("admin_study_texts.html")
    return HTMLResponse(content=template.render(context_dict))


@app.get(
    "/admin/study/{name_short}/message",
    name="Admin Study Message Page",
    response_class=HTMLResponse,
)
async def admin_study_message(
    request: Request,
    name_short: str,
    identity: AdminIdentity = Depends(require_admin_identity),
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Edit the one banner message this study shows to its participants.

    The shell is rendered here; saving goes through
    ``PUT /api/admin/studies/{name}/message`` (see ``api_messages.py``). Access
    for scientists is enforced by the shared admin auth dependency, which scopes
    every ``/admin/study/<name>`` path to the caller's studies.
    """
    study = session.exec(select(Study).where(Study.name_short == name_short)).first()
    if not study:
        safe_name = html.escape(name_short)
        safe_root_path = html.escape(str(request.scope.get("root_path", "")))
        return HTMLResponse(
            content=(
                f"<html><body><h1>Study '{safe_name}' not found</h1>"
                f"<a href='{safe_root_path}/admin/studies'>Back to studies</a>"
                "</body></html>"
            ),
            status_code=404,
        )

    logger.info(
        "Admin '%s' opened the message editor for '%s'.",
        current_admin,
        study.name_short,
    )

    message = get_study_message(session, study.id)
    # The study's own languages plus any language already stored in the message:
    # dropping a language from the study must not make old text uneditable.
    languages = _get_study_blob_languages(session, study.id) or [
        study.default_language
    ]
    stored_languages = list((message.text or {}).keys()) if message else []
    languages = sorted(set(languages) | set(stored_languages))

    context_dict = {
        "request": request,
        "current_admin": current_admin,
        "current_time": utc_now(),
        "study": study,
        "message": message,
        "languages": languages,
    }
    template = templates.get_template("admin_message.html")
    return HTMLResponse(content=template.render(context_dict))


class StudyTextsPatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Content hash returned by GET. Rejecting a stale value prevents one admin
    # from silently overwriting another admin's text changes.
    revision: str
    values: Dict[str, Optional[Dict[str, str]]]

    @field_validator("revision")
    @classmethod
    def validate_revision(cls, value: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("revision must be a non-empty string")
        return value.strip()


def _study_texts_payload(
    study: Study, supported_languages: Sequence[str]
) -> Dict[str, Any]:
    values = canonical_study_text_values(study)
    return {
        "study_name_short": study.name_short,
        "default_language": study.default_language,
        "supported_languages": list(supported_languages),
        "values": values,
        "revision": study_text_revision(values),
        "fields": study_text_specs_payload(),
    }


@app.get(
    "/api/admin/studies/{study_name_short}/texts",
    name="Get study texts",
)
async def get_study_texts(
    study_name_short: str,
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Return the editable localized study texts and their editor metadata."""
    study = _get_study_or_404(session, study_name_short)
    supported_languages = _get_study_blob_languages(session, study.id) or [
        study.default_language
    ]
    return _study_texts_payload(study, supported_languages)


@app.patch(
    "/api/admin/studies/{study_name_short}/texts",
    name="Update study texts",
)
async def update_study_texts(
    study_name_short: str,
    payload: StudyTextsPatchRequest,
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Update one or more localized study texts.

    The request carries only the fields the admin changed. Each field value is a
    complete map for the supported languages; a missing language is filled from
    the stored map, so a partial update cannot accidentally drop a translation.
    Send ``null`` (or an empty object) to clear an optional field.
    """
    study = _get_study_or_404(session, study_name_short)
    supported_languages = _get_study_blob_languages(session, study.id) or [
        study.default_language
    ]
    supported_set = set(supported_languages)

    current_values = canonical_study_text_values(study)
    current_revision = study_text_revision(current_values)
    if payload.revision != current_revision:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "The study texts changed since this page was loaded. "
                "Reload the page and try again."
            ),
        )

    unknown_fields = sorted(set(payload.values) - set(STUDY_TEXT_FIELD_NAMES))
    if unknown_fields:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown study text field(s): {unknown_fields}",
        )

    new_values: Dict[str, Any] = dict(current_values)
    changed_fields: List[str] = []

    for field_name, incoming in payload.values.items():
        current = current_values.get(field_name)
        if incoming is None or incoming == {}:
            merged: Optional[Dict[str, str]] = None
        else:
            unknown_languages = sorted(set(incoming) - supported_set)
            if unknown_languages:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"{field_name} contains unsupported language(s): "
                        f"{unknown_languages}. Supported: {supported_languages}"
                    ),
                )
            # Preserve any extra language keys that already existed on the row;
            # they are not rendered by the app but should not be lost because an
            # admin edited one of the supported translations.
            merged = dict(current) if isinstance(current, dict) else {}
            merged.update(incoming)

        if merged != current:
            new_values[field_name] = merged
            changed_fields.append(field_name)

    if not changed_fields:
        result = _study_texts_payload(study, supported_languages)
        result["changed"] = False
        result["changed_fields"] = []
        return result

    try:
        # Validate what this PATCH writes, not unrelated legacy fields: a study
        # may still have a single-string description while another text is
        # being edited. The shared rules still apply to every changed field.
        validate_study_text_values(
            values={field: new_values[field] for field in changed_fields},
            supported_languages=supported_languages,
            default_language=study.default_language,
            study_name_short=study.name_short,
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    if study.require_consent and "study_text_consent" in changed_fields:
        missing = missing_consent_languages(new_values, supported_languages)
        if missing:
            # The text editor displays string details directly; keep the
            # structured payload for the runtime-settings endpoint only.
            raise HTTPException(
                status_code=400,
                detail=(
                    "This study requires consent, so the consent text must "
                    "exist for every supported language. Missing: "
                    f"{missing}. Disable consent on the study detail page "
                    "before removing the text."
                ),
            )

    for field_name in changed_fields:
        setattr(study, field_name, new_values[field_name])

    session.add(study)
    session.commit()
    session.refresh(study)

    audit_admin_action(
        current_admin,
        (
            f"edited study texts for '{study.name_short}' "
            f"(fields: {', '.join(sorted(changed_fields))})"
        ),
    )

    result = _study_texts_payload(study, supported_languages)
    result["changed"] = True
    result["changed_fields"] = sorted(changed_fields)
    return result


class AssignParticipantsRequest(BaseModel):
    participant_ids: List[str]
    must_be_new: bool = False


class DeleteTokensByPidRequest(BaseModel):
    task_key: str
    participant_ids: List[str]


class DeleteTokensByTokenRequest(BaseModel):
    task_key: str
    tokens: List[str]


class DeletePreviewItem(BaseModel):
    input_value: str
    found: bool
    participant_id: Optional[str] = None
    assigned_token: Optional[str] = None


class DeleteParticipantsRequest(BaseModel):
    participant_ids: List[str]


class DeletePreviewResponse(BaseModel):
    total_input: int
    matched: int
    not_found: int
    items: List[DeletePreviewItem]


class UpdateStudyCollectionWindowRequest(BaseModel):
    data_collection_start: Optional[datetime] = None
    data_collection_end: Optional[datetime] = None


class AuxiliaryDataPurgeRequest(BaseModel):
    """Delete the opt-in auxiliary datasets older than a retention window."""

    model_config = ConfigDict(extra="forbid")

    datasets: List[str] = Field(default_factory=lambda: list(AUXILIARY_DATASETS))
    older_than_days: int = Field(..., ge=1)
    # Preview is the safe default; the UI sends false only after showing counts.
    dry_run: bool = True


STUDY_RUNTIME_SETTING_FIELDS = (
    "require_consent",
    "allow_skip_timeuse",
    "show_skip_option_in_review_screen",
    "allow_diary_feedback",
    "allow_template_copy",
    "save_ux_events",
    "save_browser_identification",
    "num_recent_activities_shown",
    "time_step_minutes",
    "min_duration_minutes",
    "inactivity_timeout_minutes",
    "hide_server_wide_links",
    "study_contact_email",
)


class UpdateStudyRuntimeSettingsRequest(BaseModel):
    """Partial update of participant-facing study behaviour.

    Omitted fields stay unchanged. ``time_step_minutes`` and
    ``min_duration_minutes`` are validated together against the study's current
    values, so a request may send only one of them.
    """

    model_config = ConfigDict(extra="forbid")

    require_consent: Optional[bool] = None
    allow_skip_timeuse: Optional[bool] = None
    show_skip_option_in_review_screen: Optional[bool] = None
    allow_diary_feedback: Optional[bool] = None
    allow_template_copy: Optional[bool] = None
    save_ux_events: Optional[bool] = None
    save_browser_identification: Optional[bool] = None
    num_recent_activities_shown: Optional[int] = Field(default=None, ge=0)
    time_step_minutes: Optional[int] = Field(default=None, ge=1)
    min_duration_minutes: Optional[int] = Field(default=None, ge=1)
    inactivity_timeout_minutes: Optional[int] = Field(default=None, ge=0)
    hide_server_wide_links: Optional[bool] = None
    study_contact_email: Optional[str] = None


class CreateStudyExternalTaskRequest(BaseModel):
    """Definition of a new external task, entered in the admin study page.

    Only the definition is created here; tokens stay unassigned and are added
    through the existing token tools on participant management.
    """

    model_config = ConfigDict(extra="forbid")

    task_key: str
    task_type: Literal["external_link", "inline_questionnaire"] = "external_link"
    name: str
    description: Optional[str] = None
    # External links only; inline questionnaires reject it.
    outbound_url: Optional[str] = None
    confirmation_type: Literal["none", "callback"] = "none"
    task_level: int = Field(default=1, ge=1)
    token_group_name: str = "token"
    callback_token_name: Optional[str] = None
    hmac_secret_reference: Optional[str] = None
    allow_self_confirmation: bool = False
    self_confirmation_delay_minutes: int = Field(
        default=DEFAULT_SELF_CONFIRMATION_DELAY_MINUTES,
        ge=0,
        le=MAX_SELF_CONFIRMATION_DELAY_MINUTES,
    )
    # Inline questionnaires only: ordered question sections.
    sections: List[CfgFileInlineQuestionSection] = Field(default_factory=list)


class UpdateStudyExternalTaskRequest(BaseModel):
    """Partial update of an external task definition.

    The task key and token group names are immutable: callback URLs and token
    assignments reference them.
    """

    model_config = ConfigDict(extra="forbid")

    name: Optional[str] = None
    description: Optional[str] = None
    outbound_url: Optional[str] = None
    confirmation_type: Optional[Literal["none", "callback"]] = None
    task_level: Optional[int] = Field(default=None, ge=1)
    allow_self_confirmation: Optional[bool] = None
    self_confirmation_delay_minutes: Optional[int] = Field(
        default=None,
        ge=0,
        le=MAX_SELF_CONFIRMATION_DELAY_MINUTES,
    )
    sections: Optional[List[CfgFileInlineQuestionSection]] = None


class RenameStudyRequest(BaseModel):
    name: Optional[str] = None
    name_short: Optional[str] = None


class UpdateStudyOwnersRequest(BaseModel):
    """Replacement list of scientist owners for a study."""

    owner_usernames: List[str]


class CfgFileProxyChild(BaseModel):
    """One child in a restored proxy roster."""

    model_config = ConfigDict(extra="forbid")

    #: The app key. In a runtime-config backup this is the alias; when
    #: ``supplied_participant_id`` is absent (a hand-written config) it is the
    #: supplied id and an alias is generated on import.
    participant_id: str
    #: The id from study setup, present only in runtime-config backups.
    supplied_participant_id: Optional[str] = None
    #: Ciphertext, written back as it is; never decrypted on this path.
    subject_name_encrypted: Optional[str] = None


class CfgFileProxyFamily(BaseModel):
    """One parent with the children whose questionnaires they fill in."""

    model_config = ConfigDict(extra="forbid")

    #: The parent's app key; see ``CfgFileProxyChild.participant_id``.
    parent_id: str
    #: The parent's supplied id, present only in runtime-config backups.
    supplied_parent_id: Optional[str] = None
    #: Ciphertext, written back as it is. A plaintext deadline here would put a
    #: birth-derived date into a file that is copied around (decision 27).
    deadline_at_encrypted: Optional[str] = None
    children: List[CfgFileProxyChild] = Field(default_factory=list)


class ImportStudiesConfigStudy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    name_short: str
    # Accept old string or new localized map
    description: Optional[Union[str, Dict[str, str]]] = None
    day_labels: List[Dict]
    # Optional one-click target groups, validated against day_labels. Same
    # shape and rules as in the config file so a runtime-config export can be
    # imported back unchanged.
    day_groups: List[CfgFileDayGroup] = Field(default_factory=list)
    study_participant_ids: List[str] = []
    # Optional id -> display name map, same rule as in the config file. Present
    # so a runtime-config export can be imported back without losing names.
    participant_display_names: Dict[str, str] = Field(default_factory=dict)
    # Same value and rules as in the config file: `self` or `proxy`, and a proxy
    # study is always closed (validate_report_mode).
    report_mode: str = REPORT_MODE_SELF
    # Same value and rules as in the config file. New studies default to
    # `alias`; an open study must use it.
    participant_id_policy: str = PARTICIPANT_ID_POLICY_DEFAULT
    # Runtime-config backups carry the app key for every supplied id, so a
    # restore keeps links and AAD-bound ciphertext valid. Hand-written configs
    # omit it and get aliases generated.
    participant_identities: Dict[str, str] = Field(default_factory=dict)
    # Present so a runtime-config backup of a proxy study restores its families.
    proxy_roster: List[CfgFileProxyFamily] = Field(default_factory=list)
    allow_unlisted_participants: bool = True
    # Opt-in: show the study on the entry page's public list. Same rule as in the
    # config file - only an open study can be joined from that list.
    is_listed_publicly: bool = False
    default_language: str = "en"
    supported_languages: List[str]
    activities_json_data: Optional[Dict[str, Dict]] = None
    activities_json_files: Optional[Dict[str, str]] = None
    require_consent: bool = False
    allow_skip_timeuse: bool = True
    show_skip_option_in_review_screen: bool = True
    allow_diary_feedback: bool = False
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
    data_collection_start: datetime
    data_collection_end: datetime
    # Where the reporting day starts (D26). 0 = midnight; 240 keeps the legacy
    # 04:00 convention for a study that was designed around it.
    day_start_minutes: int = 0
    # "Used recently" shortcuts above the catalogue (D28). 0 hides the section.
    num_recent_activities_shown: int = Field(default=5, ge=0)
    # The study's time grid (see timing.py). Same rules as in the config file,
    # so a runtime-config export imports back unchanged.
    time_step_minutes: int = 10
    min_duration_minutes: int = 10
    inactivity_timeout_minutes: int = Field(
        default=0,
        ge=0,
        description=(
            "Minutes of user inactivity before the server-side session ends. "
            "0 (the default) means off. Values > 0 require cookies."
        ),
    )
    inactivity_page_custom_text: Optional[Dict[str, str]] = None
    footer_links: Optional[List[Dict[str, Any]]] = None
    hide_server_wide_links: bool = False
    study_contact_email: Optional[str] = None
    study_contact_note: Optional[Dict[str, str]] = None
    save_browser_identification: bool = False
    save_ux_events: bool = False

    @field_validator("study_contact_email")
    @classmethod
    def validate_study_contact_email(cls, v: Optional[str]) -> Optional[str]:
        try:
            return normalize_email_address(v)
        except ValueError as error:
            raise ValueError(f"study_contact_email {error}") from error

    @field_validator("day_start_minutes")
    @classmethod
    def validate_day_start_minutes(cls, v: int) -> int:
        if v < 0 or v > 1439:
            raise ValueError(f"day_start_minutes must be between 0 and 1439, got {v}")
        return v

    @model_validator(mode="after")
    def validate_participant_id_policy(self) -> "ImportStudiesConfigStudy":
        try:
            policy = validate_participant_id_policy(
                self.participant_id_policy,
                study_name_short=self.name_short,
            )
        except ParticipantIdentityError as exc:
            raise ValueError(str(exc)) from exc
        if self.allow_unlisted_participants and policy != PARTICIPANT_ID_POLICY_ALIAS:
            raise ValueError(
                f"Study '{self.name_short}': an open study must use "
                "participant_id_policy 'alias'; an open study has no supplied "
                "id to use instead."
            )
        return self

    @model_validator(mode="after")
    def validate_timing(self) -> "ImportStudiesConfigStudy":
        try:
            validate_timing_settings(
                self.time_step_minutes, self.min_duration_minutes
            )
        except ValueError as exc:
            raise ValueError(f"Study '{self.name_short}': {exc}") from exc
        return self

    @model_validator(mode="after")
    def validate_day_groups(self) -> "ImportStudiesConfigStudy":
        validate_day_group_definitions(
            self.day_groups,
            day_label_names=[
                str(label.get("name") or "")
                for label in self.day_labels
                if isinstance(label, dict)
            ],
            default_language=self.default_language,
            study_name_short=self.name_short,
        )
        return self


class UpdateConsentRequest(BaseModel):
    consent_given: bool


class ImportStudiesConfigRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Present when a runtime-config export is posted back unchanged; absent in
    # hand-written payloads, which are read as version 1.
    schema_version: int = STUDIES_CONFIG_SCHEMA_VERSION
    mode: str = "create_only"
    transaction_mode: str = "all_or_nothing"
    studies: List[ImportStudiesConfigStudy]

    @field_validator("schema_version", mode="before")
    @classmethod
    def validate_schema_version(cls, value: Any) -> int:
        # Same policy as the file parser: a newer payload is refused rather than
        # interpreted with the wrong field meanings.
        version = coerce_schema_version(value)
        if version > STUDIES_CONFIG_SCHEMA_VERSION:
            raise UnsupportedSchemaVersionError(
                "studies_config", version, STUDIES_CONFIG_SCHEMA_VERSION
            )
        return version


def _normalize_languages(languages: List[str]) -> List[str]:
    normalized: List[str] = []
    seen = set()
    for language in languages:
        normalized_lang = _normalize_language_code(language)
        if not normalized_lang:
            continue
        if normalized_lang not in seen:
            seen.add(normalized_lang)
            normalized.append(normalized_lang)
    return normalized


def _collect_codes_from_activities(activities: List) -> List[int]:
    codes: List[int] = []
    for activity in activities:
        codes.append(activity.code)
        if activity.childItems:
            codes.extend(_collect_codes_from_activities(activity.childItems))
    return codes


def _build_activity_structure_signature(activities_cfg: ActivitiesConfig) -> Dict:
    activity_info_by_code = get_all_activity_codes(activities_cfg)
    timeline_signature: Dict[str, Dict] = {}
    for timeline_name, timeline_cfg in sorted(activities_cfg.timeline.items()):
        codes: List[int] = []
        for category in timeline_cfg.categories:
            codes.extend(_collect_codes_from_activities(category.activities))

        unique_codes = sorted(set(codes))
        frequency_keys_by_code = {
            str(code): [
                option["key"]
                for option in (
                    activity_info_by_code.get(code, {}).get("frequency_options") or []
                )
            ]
            for code in unique_codes
        }

        timeline_signature[timeline_name] = {
            "mode": timeline_cfg.mode,
            "min_coverage": timeline_cfg.min_coverage,
            "codes": unique_codes,
            "frequency_keys_by_code": frequency_keys_by_code,
        }

    return timeline_signature


def _describe_activity_structure_difference(
    reference_signature: Dict[str, Dict],
    candidate_signature: Dict[str, Dict],
    reference_language: str,
    candidate_language: str,
) -> str:
    reference_timelines = set(reference_signature.keys())
    candidate_timelines = set(candidate_signature.keys())

    missing_timelines = sorted(reference_timelines - candidate_timelines)
    if missing_timelines:
        return (
            f"language '{candidate_language}' is missing timelines {missing_timelines} "
            f"present in language '{reference_language}'"
        )

    extra_timelines = sorted(candidate_timelines - reference_timelines)
    if extra_timelines:
        return (
            f"language '{candidate_language}' has extra timelines {extra_timelines} "
            f"that are not present in language '{reference_language}'"
        )

    for timeline_key in sorted(reference_timelines):
        reference_timeline = reference_signature[timeline_key]
        candidate_timeline = candidate_signature[timeline_key]

        if candidate_timeline.get("mode") != reference_timeline.get("mode"):
            return (
                f"timeline '{timeline_key}' mode mismatch between language "
                f"'{reference_language}' and '{candidate_language}': "
                f"expected '{reference_timeline.get('mode')}', "
                f"got '{candidate_timeline.get('mode')}'"
            )

        if candidate_timeline.get("min_coverage") != reference_timeline.get(
            "min_coverage"
        ):
            return (
                f"timeline '{timeline_key}' min_coverage mismatch between language "
                f"'{reference_language}' and '{candidate_language}': "
                f"expected {reference_timeline.get('min_coverage')}, "
                f"got {candidate_timeline.get('min_coverage')}"
            )

        reference_codes = set(reference_timeline.get("codes", []))
        candidate_codes = set(candidate_timeline.get("codes", []))

        missing_codes = sorted(reference_codes - candidate_codes)
        if missing_codes:
            return (
                f"timeline '{timeline_key}': language '{candidate_language}' is missing activity codes "
                f"{missing_codes} that are present in language '{reference_language}'"
            )

        extra_codes = sorted(candidate_codes - reference_codes)
        if extra_codes:
            return (
                f"timeline '{timeline_key}': language '{candidate_language}' has extra activity codes "
                f"{extra_codes}; these codes are missing in language '{reference_language}'"
            )

        reference_frequency_keys = reference_timeline.get("frequency_keys_by_code", {})
        candidate_frequency_keys = candidate_timeline.get("frequency_keys_by_code", {})

        for code in sorted(reference_codes):
            code_key = str(code)
            expected_keys = reference_frequency_keys.get(code_key, [])
            candidate_keys = candidate_frequency_keys.get(code_key, [])
            if candidate_keys != expected_keys:
                return (
                    f"timeline '{timeline_key}', activity code {code} frequency options mismatch "
                    f"between language '{reference_language}' and '{candidate_language}': "
                    f"expected {expected_keys}, got {candidate_keys}"
                )

    return "unknown structure difference"


def _compute_blob_hash(payload: Dict) -> str:
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()


def _create_available_catalog_from_validated_activities(
    session: Session,
    study: Study,
    parsed_activities_by_lang: Dict[str, ActivitiesConfig],
    default_language: str,
) -> None:
    default_cfg = parsed_activities_by_lang[default_language]
    activity_info_by_language = {
        language: get_all_activity_codes(activities_cfg)
        for language, activities_cfg in parsed_activities_by_lang.items()
    }

    timeline_id_by_key: Dict[str, int] = {}
    category_id_by_key: Dict[Tuple[str, str], int] = {}

    for timeline_order, (timeline_key, timeline_cfg) in enumerate(
        default_cfg.timeline.items()
    ):
        timeline_row = StudyAvailableTimeline(
            study_id=study.id,
            timeline_key=timeline_key,
            display_name=timeline_cfg.name,
            description=timeline_cfg.description,
            mode=timeline_cfg.mode,
            min_coverage=int(timeline_cfg.min_coverage)
            if timeline_cfg.min_coverage is not None
            else None,
            sort_order=timeline_order,
        )
        session.add(timeline_row)
        session.flush()
        timeline_id_by_key[timeline_key] = timeline_row.id

        for category_order, category_cfg in enumerate(timeline_cfg.categories):
            category_row = StudyAvailableCategory(
                study_id=study.id,
                timeline_id=timeline_row.id,
                category_name=category_cfg.name,
                sort_order=category_order,
            )
            session.add(category_row)
            session.flush()
            category_id_by_key[(timeline_key, category_cfg.name)] = category_row.id

    def _insert_recursive(
        timeline_key: str,
        category_name: str,
        activity_items: List,
        parent_code: Optional[int] = None,
    ) -> None:
        for activity_order, activity_item in enumerate(activity_items):
            activity_row = StudyAvailableActivity(
                study_id=study.id,
                timeline_id=timeline_id_by_key[timeline_key],
                category_id=category_id_by_key[(timeline_key, category_name)],
                activity_code=activity_item.code,
                parent_activity_code=parent_code,
                is_custom_input=bool(activity_item.is_custom_input),
                sort_order=activity_order,
            )
            session.add(activity_row)
            session.flush()

            for language, info_by_code in activity_info_by_language.items():
                language_info = info_by_code.get(activity_item.code, {})
                session.add(
                    StudyAvailableActivityI18n(
                        activity_id=activity_row.id,
                        language=language,
                        name=language_info.get("name") or activity_item.name,
                        examples=language_info.get("examples"),
                        color=language_info.get("color"),
                        frequency_options=language_info.get("frequency_options"),
                    )
                )

            if activity_item.childItems:
                _insert_recursive(
                    timeline_key=timeline_key,
                    category_name=category_name,
                    activity_items=activity_item.childItems,
                    parent_code=activity_item.code,
                )

    for timeline_key, timeline_cfg in default_cfg.timeline.items():
        for category_cfg in timeline_cfg.categories:
            _insert_recursive(
                timeline_key=timeline_key,
                category_name=category_cfg.name,
                activity_items=category_cfg.activities,
                parent_code=None,
            )


def _supplied_family_id(
    study_payload: ImportStudiesConfigStudy,
    supplied_id: Optional[str],
    fallback_id: str,
    *,
    source: str,
) -> str:
    """The supplied id of a proxy family row.

    A hand-written config has only ``parent_id``/``participant_id`` and those
    are the supplied ids. A runtime-config backup adds the explicit supplied
    field and keeps the other field as the app key.
    """
    raw = supplied_id if supplied_id is not None else fallback_id
    try:
        return validate_supplied_participant_id(
            raw,
            policy=study_payload.participant_id_policy,
            source=source,
        )
    except InvalidSuppliedParticipantIdError as error:
        raise ValueError(str(error)) from error


def _validate_proxy_roster(study_payload: ImportStudiesConfigStudy) -> None:
    """Check a restored proxy roster: proxy only, ids valid, no duplicates.

    The link structure comes from the backup, so it has to satisfy the same
    rules the roster upload enforces - otherwise a restore could create the
    half-linked state the importer exists to prevent.
    """
    families = study_payload.proxy_roster
    if not families:
        return
    if study_payload.report_mode != REPORT_MODE_PROXY:
        raise ValueError(
            f"Study '{study_payload.name_short}': proxy_roster is only valid for "
            "a proxy study (report_mode: proxy)."
        )

    parents: set[str] = set()
    children: set[str] = set()
    for family in families:
        supplied_parent_id = _supplied_family_id(
            study_payload,
            family.supplied_parent_id,
            family.parent_id,
            source="proxy_roster parent id",
        )
        if family.supplied_parent_id:
            # A backup carries the app key explicitly; it must still be a valid
            # URL token even though it never came from the supplied-id rule.
            require_valid_participant_id(
                family.parent_id, source="proxy_roster parent app key"
            )
        if supplied_parent_id in parents:
            raise ValueError(
                f"Study '{study_payload.name_short}': parent "
                f"'{supplied_parent_id}' appears twice in proxy_roster."
            )
        parents.add(supplied_parent_id)
        if not family.children:
            raise ValueError(
                f"Study '{study_payload.name_short}': parent "
                f"'{supplied_parent_id}' has no children in proxy_roster."
            )
        for child in family.children:
            supplied_child_id = _supplied_family_id(
                study_payload,
                child.supplied_participant_id,
                child.participant_id,
                source="proxy_roster child id",
            )
            if child.supplied_participant_id:
                require_valid_participant_id(
                    child.participant_id, source="proxy_roster child app key"
                )
            if supplied_child_id == supplied_parent_id:
                raise ValueError(
                    f"Study '{study_payload.name_short}': '{supplied_child_id}' "
                    "cannot be its own parent."
                )
            if supplied_child_id in children:
                raise ValueError(
                    f"Study '{study_payload.name_short}': child "
                    f"'{supplied_child_id}' appears twice in proxy_roster."
                )
            children.add(supplied_child_id)

    both = sorted(parents & children)
    if both:
        raise ValueError(
            f"Study '{study_payload.name_short}': these ids are a parent in one "
            f"family and a child in another: {both}."
        )


def _validate_import_study_payload(
    study_payload: ImportStudiesConfigStudy,
    *,
    require_complete_translations: bool = True,
) -> Dict:
    # Normalized in place: the creation path reads name_short from this payload,
    # so a value like " demo " must not survive as-is.
    study_payload.name_short = validate_study_name_short(
        study_payload.name_short,
        source=f"name_short of study '{study_payload.name}'",
    )

    if study_payload.data_collection_start >= study_payload.data_collection_end:
        raise ValueError(
            "data_collection_start must be earlier than data_collection_end"
        )

    study_payload.study_participant_ids = normalize_supplied_participant_ids(
        study_payload.study_participant_ids,
        policy=study_payload.participant_id_policy,
        source=f"participant ids of study '{study_payload.name_short}'",
        reject_blank=True,
    )
    study_payload.participant_display_names = validate_participant_display_names(
        study_payload.participant_display_names,
        study_name_short=study_payload.name_short,
        study_participant_ids=study_payload.study_participant_ids,
        allow_unlisted_participants=study_payload.allow_unlisted_participants,
    )
    if study_payload.participant_identities:
        supplied = set(study_payload.participant_identities)
        unknown = sorted(supplied - set(study_payload.study_participant_ids))
        if unknown:
            raise ValueError(
                f"Study '{study_payload.name_short}': participant_identities "
                f"names supplied ids that are not in study_participant_ids: "
                f"{unknown}."
            )
        for supplied_id, participant_id in study_payload.participant_identities.items():
            if not is_valid_participant_id(participant_id):
                raise ValueError(
                    f"Study '{study_payload.name_short}': participant_identities "
                    f"maps '{supplied_id}' to an invalid app key "
                    f"'{participant_id}'."
                )

    supported_languages = _normalize_languages(study_payload.supported_languages)
    if not supported_languages:
        raise ValueError(
            "supported_languages must contain at least one valid language code"
        )

    default_language = _normalize_language_code(study_payload.default_language)
    if default_language not in supported_languages:
        raise ValueError("default_language must be included in supported_languages")

    # The CLI/config parser and the admin upload/import path must agree on what
    # a valid set of study texts is. Keep the rules in study_texts.py so the
    # admin editor uses the same policy instead of becoming a third variant.
    text_warnings = validate_study_text_values(
        values=study_text_values_from_object(study_payload),
        supported_languages=supported_languages,
        default_language=default_language,
        study_name_short=study_payload.name_short,
        require_complete_translations=require_complete_translations,
    )

    instructions_text = localized_study_text(
        study_payload, "study_text_instructions", default_language
    )
    if not (isinstance(instructions_text, str) and instructions_text.strip()):
        if study_has_instructions(study_payload, default_language):
            missing_instructions_warning = (
                f"Study '{study_payload.name_short}': study_text_instructions is "
                "not set; the instructions page will show only its title or "
                "introduction, without the main instructions text."
            )
        else:
            missing_instructions_warning = (
                f"Study '{study_payload.name_short}': no instructions page texts "
                "are set (study_text_instructions, study_text_intro, "
                "study_text_instructions_title); participants will skip the "
                "instructions page."
            )
        logger.warning(missing_instructions_warning)
        text_warnings.append(missing_instructions_warning)

    validate_external_tasks_for_study(
        study_name_short=study_payload.name_short,
        allow_unlisted_participants=study_payload.allow_unlisted_participants,
        study_participant_ids=study_payload.study_participant_ids,
        external_tasks=study_payload.external_tasks,
    )

    validate_public_listing(
        study_name_short=study_payload.name_short,
        is_listed_publicly=study_payload.is_listed_publicly,
        allow_unlisted_participants=study_payload.allow_unlisted_participants,
    )

    validate_report_mode(
        study_name_short=study_payload.name_short,
        report_mode=study_payload.report_mode,
        allow_unlisted_participants=study_payload.allow_unlisted_participants,
        study_participant_ids=study_payload.study_participant_ids,
    )
    _validate_proxy_roster(study_payload)

    has_embedded_data = bool(study_payload.activities_json_data)
    has_file_refs = bool(study_payload.activities_json_files)
    if has_embedded_data and has_file_refs:
        raise ValueError(
            "Provide exactly one of activities_json_data or activities_json_files, not both"
        )
    if not has_embedded_data and not has_file_refs:
        raise ValueError(
            "Missing activities configuration: provide exactly one of activities_json_data or activities_json_files"
        )

    raw_activities_by_lang: Dict[str, Dict] = {}
    if has_embedded_data:
        normalized_data_by_lang: Dict[str, Dict] = {}
        for language, raw_activities in study_payload.activities_json_data.items():
            normalized_lang = _normalize_language_code(language)
            if not normalized_lang:
                continue
            normalized_data_by_lang[normalized_lang] = raw_activities

        missing_activity_languages = sorted(
            set(supported_languages) - set(normalized_data_by_lang.keys())
        )
        if missing_activity_languages:
            raise ValueError(
                f"activities_json_data is missing required languages: {missing_activity_languages}"
            )
        raw_activities_by_lang = {
            language: normalized_data_by_lang[language]
            for language in supported_languages
        }
    else:
        normalized_files_by_lang: Dict[str, str] = {}
        for language, file_path in study_payload.activities_json_files.items():
            normalized_lang = _normalize_language_code(language)
            if not normalized_lang:
                continue
            normalized_files_by_lang[normalized_lang] = file_path

        missing_activity_languages = sorted(
            set(supported_languages) - set(normalized_files_by_lang.keys())
        )
        if missing_activity_languages:
            raise ValueError(
                f"activities_json_files is missing required languages: {missing_activity_languages}"
            )

        for language in supported_languages:
            file_path = normalized_files_by_lang[language]
            if not isinstance(file_path, str) or not file_path.strip():
                raise ValueError(
                    f"activities_json_files has invalid path for language '{language}'"
                )
            try:
                raw_activities_by_lang[language] = (
                    _load_json_file_with_studies_config_base(file_path)
                )
            except Exception as error:
                raise ValueError(
                    f"Could not load activities_json_files for language '{language}' from '{file_path}': {error}"
                ) from error

    for day_label in study_payload.day_labels:
        day_label_name = day_label.get("name", "")
        display_names = day_label.get("display_names")
        if not isinstance(display_names, dict):
            raise ValueError(
                f"day_label '{day_label_name}' is missing display_names object"
            )
        missing_day_label_languages = sorted(
            set(supported_languages) - set(display_names.keys())
        )
        if missing_day_label_languages:
            raise ValueError(
                f"day_label '{day_label_name}' is missing display_names for languages: {missing_day_label_languages}"
            )

    parsed_activities_by_lang: Dict[str, ActivitiesConfig] = {}
    signature_by_lang: Dict[str, Dict] = {}
    declared_internal_languages: Dict[str, str] = {}

    for language in supported_languages:
        raw_activities = raw_activities_by_lang[language]
        parsed_activities = ActivitiesConfig(**raw_activities)
        parsed_activities_by_lang[language] = parsed_activities

        declared_language = _normalize_language_code(parsed_activities.general.language)
        if not declared_language:
            raise ValueError(
                "activities_json_data language mismatch: "
                f"activities file mapped to language '{language}' is missing a valid general.language value"
            )
        declared_internal_languages[language] = declared_language

        signature_by_lang[language] = _build_activity_structure_signature(
            parsed_activities
        )

    duplicate_internal_languages = sorted(
        {
            declared_language
            for declared_language in declared_internal_languages.values()
            if list(declared_internal_languages.values()).count(declared_language) > 1
        }
    )
    if duplicate_internal_languages:
        raise ValueError(
            "activities_json_data language mismatch: "
            "uploaded activities files must declare distinct general.language values. "
            f"Duplicate(s): {duplicate_internal_languages}. "
            f"Declared mapping: {declared_internal_languages}"
        )

    for mapped_language, declared_language in declared_internal_languages.items():
        if declared_language != mapped_language:
            raise ValueError(
                "activities_json_data language mismatch: "
                f"activities file mapped to language '{mapped_language}' declares general.language='{declared_language}'"
            )

    reference_signature = signature_by_lang[default_language]
    for language, signature in signature_by_lang.items():
        if signature != reference_signature:
            details = _describe_activity_structure_difference(
                reference_signature,
                signature,
                reference_language=default_language,
                candidate_language=language,
            )
            raise ValueError(
                f"activities_json_data structure mismatch between language '{default_language}' and '{language}': {details}"
            )

    return {
        "supported_languages": supported_languages,
        "default_language": default_language,
        "parsed_activities_by_lang": parsed_activities_by_lang,
        "raw_activities_by_lang": raw_activities_by_lang,
        "text_warnings": text_warnings,
    }


def _basename_from_config_file_reference(file_path: str) -> str:
    """Return basename from file references that may use POSIX or Windows separators."""
    normalized = str(file_path).strip().replace("\\", "/")
    return Path(normalized).name


def _sanitize_export_filename_part(value: str) -> str:
    normalized = re.sub(r"[^a-zA-Z0-9_-]+", "-", (value or "").strip())
    normalized = normalized.strip("-")
    return normalized or "value"


def _build_split_export_activities_relative_path(
    study_name_short: str, language: str
) -> str:
    safe_study = _sanitize_export_filename_part(study_name_short)
    safe_language = _sanitize_export_filename_part(language)
    return f"activities/{safe_study}/activities_{safe_study}_{safe_language}.json"


def _export_outbound_token_groups(
    external_task: StudyExternalTask, *, open_study: bool
) -> list:
    """The task's token groups, with the tokens removed.

    This export restores a study *configuration* on another deployment; a token
    is a credential handed to a participant and to an external system, so it is
    not part of the file. Every group is still written, with an empty value, so
    the task keeps its group structure and imports back unchanged:

    * a closed study gets ``"by_participant": {}``,
    * an open study gets ``"open_pool": []``.

    Tokens are generated or imported again on the target (Generate tokens /
    Import tokens on the participant page). Exporting the stored assignments
    instead would leak credentials and would still not be the runtime truth for
    tokens generated after study creation.
    """
    config = external_task.config if isinstance(external_task.config, dict) else {}
    raw_groups = config.get("outbound_tokens")
    names = [
        str(group.get("name"))
        for group in (raw_groups if isinstance(raw_groups, list) else [])
        if isinstance(group, dict) and group.get("name")
    ]
    if not names:
        # Configs written by this app always have a group; fall back to the
        # callback name so a damaged row still yields an importable task.
        names = [str(config.get("callback_token_name") or "callback")]
    return [
        {
            "name": name,
            ("open_pool" if open_study else "by_participant"): (
                [] if open_study else {}
            ),
        }
        for name in names
    ]


def _load_json_file_with_studies_config_base(file_path: str) -> dict:
    """Load a JSON file and resolve relative paths against the studies config directory."""
    normalized_path = str(file_path).strip().replace("\\", "/")
    candidate = Path(normalized_path)
    if not candidate.is_absolute():
        studies_config_parent = Path(settings.studies_config_path).resolve().parent
        candidate = (studies_config_parent / candidate).resolve()

    with candidate.open("r", encoding="utf-8") as file_handle:
        return json.load(file_handle)


def _guess_language_from_filename(filename: str) -> Optional[str]:
    if not isinstance(filename, str):
        return None
    filename_clean = filename.strip().lower()
    if not filename_clean:
        return None

    patterns = [
        r"[_\-.]([a-z]{2})\.json$",
        r"([a-z]{2})\.json$",
    ]
    for pattern in patterns:
        match = re.search(pattern, filename_clean)
        if match:
            return match.group(1)
    return None


def _format_exception_for_client(error: Exception) -> List[Dict[str, Any]]:
    if isinstance(error, ValidationError):
        formatted_errors: List[Dict[str, Any]] = []
        for item in error.errors():
            location = item.get("loc", [])
            error_type = item.get("type", "validation_error")
            message = item.get("msg", "Validation error")

            if error_type == "extra_forbidden":
                unknown_field = str(location[-1]) if location else "<unknown>"
                message = f"Unknown field '{unknown_field}' is not allowed"
                if unknown_field == "schema_version":
                    message += (
                        " - the file declares a format version this server does not "
                        "know. It was most likely written by a newer TRAC."
                    )

            formatted_errors.append(
                {
                    "message": message,
                    "path": " -> ".join(str(part) for part in location),
                    "type": error_type,
                }
            )
        return formatted_errors

    return [
        {
            "message": str(error),
            "path": None,
            "type": "error",
        }
    ]


def _study_name_short_conflict_message(value: str, existing_study: "Study") -> str:
    """Explain why a study cannot be created/renamed onto an existing name_short.

    ``name_short`` is the technical study identifier (API paths, participant URLs,
    admin selectors, import matching), so it has to be unique. The message names
    the existing study by ``name_short`` and ``name`` so the admin can actually
    find it: the overview lists name_short, and it may be hidden from a scoped
    (scientist) admin, while this check is global.

    @param value The conflicting name_short from the uploaded study config.
    @param existing_study The study that already uses that name_short.
    @returns A single-sentence message for the admin UI.
    """
    return (
        f"Study creation blocked: the name_short '{value}' already exists "
        f"(existing study: name_short '{existing_study.name_short}', "
        f"name '{existing_study.name}'). Choose a different name_short."
    )


def _study_name_duplicate_notice(value: str, existing_study: "Study") -> str:
    """Warn that another study already uses the same long ``name``.

    The long name is a display label, not an identifier, so a duplicate is allowed
    (studies are copied on purpose, e.g. for a new wave). The notice exists only to
    prevent picking the wrong one in the admin overview.

    @param value The duplicated long study name from the uploaded config.
    @param existing_study The other study that already uses that name.
    @returns A single-sentence notice for the admin UI.
    """
    return (
        f"Note: another study already uses the name '{value}' "
        f"(existing study: name_short '{existing_study.name_short}'). Long study "
        "names do not have to be unique - the name_short identifies a study, so "
        "double-check which one you are editing."
    )


async def _parse_json_upload(upload: UploadFile, label: str) -> Dict[str, Any]:
    raw_bytes = await upload.read()
    try:
        decoded = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ValueError(
            f"{label} ('{upload.filename}') must be valid UTF-8 text"
        ) from error

    try:
        parsed = json.loads(decoded)
    except json.JSONDecodeError as error:
        raise ValueError(
            f"Invalid JSON in {label} ('{upload.filename}') at line {error.lineno}, column {error.colno}: {error.msg}"
        ) from error

    if not isinstance(parsed, dict):
        raise ValueError(f"{label} ('{upload.filename}') must contain a JSON object")

    return parsed


async def _parse_activities_uploads_by_language(
    activities_files: List[UploadFile],
    explicit_map_json: Optional[str] = None,
    expected_filenames_by_language: Optional[Dict[str, str]] = None,
) -> Dict[str, Dict[str, Any]]:
    if not activities_files:
        raise ValueError("At least one activities JSON file is required")

    file_by_name: Dict[str, UploadFile] = {}
    for upload in activities_files:
        filename = (upload.filename or "").strip()
        if not filename:
            raise ValueError("One uploaded activities file is missing a filename")
        file_by_name[filename] = upload

    explicit_map: Dict[str, str] = {}
    if explicit_map_json and explicit_map_json.strip():
        try:
            parsed_map = json.loads(explicit_map_json)
        except json.JSONDecodeError as error:
            raise ValueError(
                f"Invalid JSON in activities language map at line {error.lineno}, column {error.colno}: {error.msg}"
            ) from error
        if not isinstance(parsed_map, dict):
            raise ValueError("Activities language map must be a JSON object")
        for language, filename in parsed_map.items():
            normalized_lang = _normalize_language_code(language)
            if not normalized_lang:
                raise ValueError(
                    f"Invalid language key '{language}' in activities language map"
                )
            if not isinstance(filename, str) or not filename.strip():
                raise ValueError(
                    f"Language map entry for '{language}' must be a non-empty filename"
                )
            explicit_map[normalized_lang] = filename.strip()

    result: Dict[str, Dict[str, Any]] = {}

    if expected_filenames_by_language:
        for language, expected_filename in expected_filenames_by_language.items():
            normalized_lang = _normalize_language_code(language)
            if not normalized_lang:
                continue
            basename = _basename_from_config_file_reference(expected_filename)
            upload = file_by_name.get(basename)
            if not upload:
                raise ValueError(
                    f"Missing uploaded activities file for language '{normalized_lang}': expected filename '{basename}'"
                )
            result[normalized_lang] = await _parse_json_upload(
                upload, f"activities file ({normalized_lang})"
            )
        return result

    if explicit_map:
        for language, filename in explicit_map.items():
            upload = file_by_name.get(filename)
            if not upload:
                raise ValueError(
                    f"Activities language map references missing uploaded file '{filename}' for language '{language}'"
                )
            result[language] = await _parse_json_upload(
                upload, f"activities file ({language})"
            )
        return result

    if len(activities_files) == 1:
        guessed_lang = _guess_language_from_filename(activities_files[0].filename or "")
        language = guessed_lang or "en"
        result[language] = await _parse_json_upload(
            activities_files[0], f"activities file ({language})"
        )
        return result

    ambiguous_files: List[str] = []
    for upload in activities_files:
        guessed_lang = _guess_language_from_filename(upload.filename or "")
        if not guessed_lang:
            ambiguous_files.append(upload.filename or "<unnamed>")
            continue
        if guessed_lang in result:
            raise ValueError(
                f"Duplicate language '{guessed_lang}' detected from filenames. Provide an explicit language map."
            )
        result[guessed_lang] = await _parse_json_upload(
            upload, f"activities file ({guessed_lang})"
        )

    if ambiguous_files:
        raise ValueError(
            "Could not infer language for these files from filename suffixes (_en.json, _de.json, ...): "
            + ", ".join(ambiguous_files)
        )

    return result


def _validate_activities_multilang_in_memory(
    activities_by_lang: Dict[str, Dict[str, Any]],
    supported_languages: List[str],
    default_language: str,
) -> Dict[str, Any]:
    day_label_display_names = {
        language: language.upper() for language in supported_languages
    }

    payload = ImportStudiesConfigStudy(
        name="Validation-only study",
        name_short="validation_only_study",
        description="In-memory validation",
        day_labels=[
            {
                "name": "day1",
                "display_order": 0,
                "display_names": day_label_display_names,
            }
        ],
        study_participant_ids=[],
        allow_unlisted_participants=True,
        default_language=default_language,
        supported_languages=supported_languages,
        activities_json_data=activities_by_lang,
        data_collection_start=datetime.fromisoformat("2024-01-01T00:00:00+00:00"),
        data_collection_end=datetime.fromisoformat("2030-01-01T00:00:00+00:00"),
    )
    validated = _validate_import_study_payload(payload)

    parsed_activities_by_lang: Dict[str, ActivitiesConfig] = validated[
        "parsed_activities_by_lang"
    ]
    per_language_stats: Dict[str, Dict[str, Any]] = {}
    for language, parsed_activities in parsed_activities_by_lang.items():
        timeline_count = len(parsed_activities.timeline)
        category_count = sum(
            len(timeline_cfg.categories)
            for timeline_cfg in parsed_activities.timeline.values()
        )
        activity_count = len(get_all_activity_codes(parsed_activities))
        per_language_stats[language] = {
            "timeline_count": timeline_count,
            "category_count": category_count,
            "activity_count": activity_count,
        }

    default_language_stats = per_language_stats.get(default_language, {})
    return {
        "supported_languages": validated["supported_languages"],
        "default_language": validated["default_language"],
        "timeline_count": default_language_stats.get("timeline_count", 0),
        "category_count": default_language_stats.get("category_count", 0),
        "activity_count": default_language_stats.get("activity_count", 0),
        "per_language_stats": per_language_stats,
    }


def _unwrap_studies_config_payload(
    studies_config_json: Dict[str, Any],
) -> Dict[str, Any]:
    """Accept both a bare studies_config and the admin runtime-export bundle.

    The export endpoint writes ``{"studies_config": {"studies": [...]}, ...}``
    so the file also carries the redundant ``activities`` helper. The admin
    validation/create flow should accept that download directly instead of
    asking the admin to extract the inner object by hand.
    """
    nested = studies_config_json.get("studies_config")
    if isinstance(nested, dict) and isinstance(nested.get("studies"), list):
        return nested
    return studies_config_json


def _extract_single_study_from_studies_config(
    studies_config_json: Dict[str, Any],
) -> Dict[str, Any]:
    studies_config_json = _unwrap_studies_config_payload(studies_config_json)
    studies = studies_config_json.get("studies")
    if not isinstance(studies, list) or not studies:
        raise ValueError("studies_config must contain a non-empty 'studies' array")
    if len(studies) != 1:
        raise ValueError(
            "Full-study validation mode currently supports exactly one study in studies_config"
        )
    study = studies[0]
    if not isinstance(study, dict):
        raise ValueError("The single entry in 'studies' must be a JSON object")
    return study


def _extract_study_from_studies_config_for_validation(
    studies_config_json: Dict[str, Any],
    selected_study_name_short: Optional[str] = None,
) -> Tuple[Dict[str, Any], List[str], bool]:
    studies_config_json = _unwrap_studies_config_payload(studies_config_json)

    # Checked before anything else: a file from a newer TRAC may mean something
    # else entirely, so its per-study fields must not be interpreted.
    ensure_supported_schema_version(
        studies_config_json,
        "studies_config",
        STUDIES_CONFIG_SCHEMA_VERSION,
        oldest_readable=OLDEST_READABLE_STUDIES_CONFIG_SCHEMA_VERSION,
    )

    studies = studies_config_json.get("studies")
    if not isinstance(studies, list) or not studies:
        raise ValueError("studies_config must contain a non-empty 'studies' array")

    normalized_selected_name = (selected_study_name_short or "").strip()
    available_studies: List[str] = []

    for index, study in enumerate(studies):
        if not isinstance(study, dict):
            raise ValueError(f"Entry #{index} in 'studies' must be a JSON object")
        study_name_short = study.get("name_short")
        if not isinstance(study_name_short, str) or not study_name_short.strip():
            raise ValueError(
                f"Entry #{index} in 'studies' is missing a non-empty 'name_short'"
            )
        available_studies.append(study_name_short.strip())

    duplicate_name_shorts = sorted(
        {
            name_short
            for name_short in available_studies
            if available_studies.count(name_short) > 1
        }
    )
    if duplicate_name_shorts:
        raise ValueError(
            "studies_config contains duplicate name_short values: "
            f"{duplicate_name_shorts}"
        )

    if len(studies) == 1:
        return studies[0], available_studies, False

    if not normalized_selected_name:
        return {}, available_studies, True

    for study in studies:
        if str(study.get("name_short", "")).strip() == normalized_selected_name:
            return study, available_studies, False

    raise ValueError(
        "Selected study_name_short "
        f"'{normalized_selected_name}' was not found in studies_config. "
        f"Available: {sorted(available_studies)}"
    )


async def _prepare_full_study_import_from_uploads(
    *,
    studies_config_file: UploadFile,
    activities_files: List[UploadFile],
    activities_language_map: Optional[str],
    full_study_name_short: Optional[str],
    study_name_short_override: Optional[str] = None,
) -> Tuple[ImportStudiesConfigStudy, Dict[str, Any], List[str]]:
    studies_config_json = await _parse_json_upload(
        studies_config_file,
        "studies_config file",
    )
    (
        study,
        available_studies,
        selection_required,
    ) = _extract_study_from_studies_config_for_validation(
        studies_config_json,
        selected_study_name_short=full_study_name_short,
    )

    if selection_required:
        raise ValueError(
            "Uploaded studies_config contains multiple studies. "
            "Select one study_name_short and validate again."
        )

    expected_files_by_language: Dict[str, str] = {}
    if isinstance(study.get("activities_json_files"), dict):
        expected_files_by_language = {
            str(language): str(path)
            for language, path in study["activities_json_files"].items()
        }
    elif isinstance(study.get("activities_json_file"), dict):
        expected_files_by_language = {
            str(language): str(path)
            for language, path in study["activities_json_file"].items()
        }
    elif isinstance(study.get("activities_json_file"), str):
        default_lang = study.get("default_language") or "en"
        expected_files_by_language = {
            str(default_lang): str(study["activities_json_file"])
        }

    activities_by_lang = await _parse_activities_uploads_by_language(
        activities_files=activities_files,
        explicit_map_json=activities_language_map,
        expected_filenames_by_language=expected_files_by_language
        if expected_files_by_language
        else None,
    )

    study_payload_dict = dict(study)
    study_payload_dict.pop("activities_json_file", None)
    study_payload_dict.pop("activities_json_files", None)
    study_payload_dict["activities_json_data"] = activities_by_lang
    study_payload_dict["participant_id_policy"] = (
        study_payload_dict.get("participant_id_policy")
        or PARTICIPANT_ID_POLICY_ALIAS
    )
    if study_name_short_override is not None:
        # Only the identifier is overridden. Everything else still comes from
        # the uploaded file, so iterative name clashes do not force a re-upload.
        study_payload_dict["name_short"] = study_name_short_override

    import_study_payload = ImportStudiesConfigStudy(**study_payload_dict)
    try:
        validated = _validate_import_study_payload(
            import_study_payload,
            require_complete_translations=False,
        )
    except ValueError as error:
        message = str(error)
        if "activities_json_data structure mismatch between language" in message:
            file_mapping = {
                language: Path(path).name
                for language, path in expected_files_by_language.items()
            }
            raise ValueError(
                f"{message}. Uploaded language-to-file mapping: {file_mapping}"
            ) from error
        raise

    return import_study_payload, validated, available_studies


async def _prepare_embedded_full_study_import_from_upload(
    *,
    studies_config_file: UploadFile,
    full_study_name_short: Optional[str],
    study_name_short_override: Optional[str] = None,
) -> Tuple[ImportStudiesConfigStudy, Dict[str, Any], List[str]]:
    studies_config_json = await _parse_json_upload(
        studies_config_file,
        "studies_config file",
    )
    (
        study,
        available_studies,
        selection_required,
    ) = _extract_study_from_studies_config_for_validation(
        studies_config_json,
        selected_study_name_short=full_study_name_short,
    )

    if selection_required:
        raise ValueError(
            "Uploaded studies_config contains multiple studies. "
            "Select one study_name_short and validate again."
        )

    embedded_activities = study.get("activities_json_data")
    if not isinstance(embedded_activities, dict) or not embedded_activities:
        raise ValueError(
            "Selected study in studies_config must include non-empty activities_json_data"
        )

    study_payload_dict = dict(study)
    study_payload_dict.pop("activities_json_file", None)
    study_payload_dict.pop("activities_json_files", None)
    study_payload_dict["activities_json_data"] = embedded_activities
    study_payload_dict["participant_id_policy"] = (
        study_payload_dict.get("participant_id_policy")
        or PARTICIPANT_ID_POLICY_ALIAS
    )
    if study_name_short_override is not None:
        study_payload_dict["name_short"] = study_name_short_override

    import_study_payload = ImportStudiesConfigStudy(**study_payload_dict)
    validated = _validate_import_study_payload(
        import_study_payload,
        require_complete_translations=False,
    )
    return import_study_payload, validated, available_studies


def _add_external_task_row(
    session: Session,
    study_id: int,
    external_task_payload: CfgFileExternalTask,
    default_language: str,
    participant_ids_in_order: List[str],
    participant_id_by_supplied: Optional[Dict[str, str]] = None,
) -> StudyExternalTask:
    """Persist one external task definition and return the new row.

    Shared by study import and the runtime admin editor so both write the same
    ``config`` shape and token list. ``participant_ids_in_order`` are app keys.
    """
    rewrite_external_task_token_keys(external_task_payload, participant_id_by_supplied)
    row = StudyExternalTask(
        study_id=study_id,
        task_key=external_task_payload.task_key,
        task_type=external_task_payload.task_type,
        name=external_task_payload.name.get(default_language)
        or next(iter(external_task_payload.name.values())),
        description=(external_task_payload.description or {}).get(default_language)
        or next(iter((external_task_payload.description or {}).values()), None),
        url=external_task_payload.outbound_url or "",
        confirmation_type=external_task_payload.confirmation_type,
        task_level=external_task_payload.task_level,
        tokens=get_external_task_callback_tokens(
            external_task_payload, participant_ids_in_order
        ),
        config=get_external_task_effective_config(
            external_task_payload, participant_id_by_supplied
        ),
    )
    session.add(row)
    return row


def _external_task_payload_for_validation(
    external_task: StudyExternalTask, study: Study
) -> CfgFileExternalTask:
    """Rebuild a validator payload from a stored row, without credentials.

    Token maps are intentionally empty: editing a definition must not fail
    because participants were added after the tokens were imported. The
    validator only uses the token maps to check the participant set, so empty
    maps keep every other rule (task key, placeholders, callback token, HMAC)
    in force.
    """
    config = external_task.config if isinstance(external_task.config, dict) else {}

    name_i18n = config.get("name_i18n")
    if not isinstance(name_i18n, dict) or not name_i18n:
        name_i18n = {study.default_language: external_task.name}

    description_i18n = config.get("description")
    if not isinstance(description_i18n, dict) or not description_i18n:
        description_i18n = (
            {study.default_language: external_task.description}
            if external_task.description
            else None
        )

    if external_task.task_type == TASK_TYPE_INLINE_QUESTIONNAIRE:
        raw_sections = config.get("sections")
        sections = [
            CfgFileInlineQuestionSection.model_validate(section)
            for section in (raw_sections if isinstance(raw_sections, list) else [])
            if isinstance(section, dict)
        ]
        return CfgFileExternalTask(
            task_key=external_task.task_key,
            task_type=TASK_TYPE_INLINE_QUESTIONNAIRE,
            name=dict(name_i18n),
            description=dict(description_i18n) if description_i18n else None,
            task_level=external_task.task_level,
            sections=sections,
        )

    empty_token_group = (
        CfgFileExternalTaskOutboundToken(name="token", open_pool=[])
        if study.allow_unlisted_participants
        else CfgFileExternalTaskOutboundToken(name="token", by_participant={})
    )
    token_groups: List[CfgFileExternalTaskOutboundToken] = []
    for raw_group in config.get("outbound_tokens") or []:
        if not isinstance(raw_group, dict):
            continue
        group_name = raw_group.get("name")
        if not isinstance(group_name, str) or not group_name:
            continue
        token_groups.append(
            CfgFileExternalTaskOutboundToken(name=group_name, open_pool=[])
            if study.allow_unlisted_participants
            else CfgFileExternalTaskOutboundToken(name=group_name, by_participant={})
        )
    if not token_groups:
        token_groups.append(empty_token_group)

    callback_token_name = config.get("callback_token_name")
    if not isinstance(callback_token_name, str) or not callback_token_name:
        callback_token_name = token_groups[0].name

    level_from_config = config.get("task_level")
    task_level = (
        level_from_config
        if isinstance(level_from_config, int) and level_from_config >= 1
        else external_task.task_level
    )

    hmac_secret_reference = config.get("hmac_secret_reference")
    if not isinstance(hmac_secret_reference, str) or not hmac_secret_reference:
        hmac_secret_reference = None

    allow_self_confirmation = bool(config.get("allow_self_confirmation", False))
    delay_from_config = config.get(
        "self_confirmation_delay_minutes",
        DEFAULT_SELF_CONFIRMATION_DELAY_MINUTES,
    )
    self_confirmation_delay_minutes = (
        delay_from_config
        if isinstance(delay_from_config, int)
        and not isinstance(delay_from_config, bool)
        and 0 <= delay_from_config <= MAX_SELF_CONFIRMATION_DELAY_MINUTES
        else DEFAULT_SELF_CONFIRMATION_DELAY_MINUTES
    )

    return CfgFileExternalTask(
        task_key=external_task.task_key,
        name=dict(name_i18n),
        description=dict(description_i18n) if description_i18n else None,
        outbound_url=external_task.url,
        confirmation_type=external_task.confirmation_type,
        outbound_tokens=token_groups,
        callback_token_name=callback_token_name,
        task_level=task_level,
        hmac_secret_reference=hmac_secret_reference,
        allow_self_confirmation=allow_self_confirmation,
        self_confirmation_delay_minutes=self_confirmation_delay_minutes,
    )


def _require_valid_external_task(
    study: Study,
    external_task_payload: CfgFileExternalTask,
    participant_ids_in_order: List[str],
) -> None:
    """Run the config-file validator and report problems as HTTP 400."""
    try:
        validate_external_tasks_for_study(
            study_name_short=study.name_short,
            allow_unlisted_participants=bool(study.allow_unlisted_participants),
            study_participant_ids=participant_ids_in_order,
            external_tasks=[external_task_payload],
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


def _ordered_study_participant_ids(session: Session, study: Study) -> List[str]:
    """App keys of the study's participants in their stable assignment order."""
    return list(
        session.exec(
            select(StudyParticipant.participant_id)
            .where(StudyParticipant.study_id == study.id)
            .order_by(StudyParticipant.id)
        ).all()
    )


def _ordered_external_task_owner_ids(session: Session, study: Study) -> List[str]:
    """Participants that hold task assignments (parents in a proxy study)."""
    query = (
        select(StudyParticipant.participant_id)
        .where(StudyParticipant.study_id == study.id)
        .order_by(StudyParticipant.id)
    )
    if is_proxy_study(study):
        query = query.where(StudyParticipant.proxy_participant_id.is_(None))
    return list(session.exec(query).all())


def _create_study_from_import_payload(
    session: Session,
    study_payload: ImportStudiesConfigStudy,
    validated_data: Dict,
    owner_usernames: Optional[List[str]] = None,
) -> Study:
    """Create a study (and its related rows) from a validated import payload.

    @param session Database session.
    @param study_payload Validated study import payload.
    @param validated_data Pre-validated activities/config data for this study.
    @param owner_usernames Scientist usernames that own the new study, or None for
        an unowned study that only super admins can manage.
    @return: The newly created Study row.
    """
    default_language = validated_data["default_language"]
    parsed_default_activities: ActivitiesConfig = validated_data[
        "parsed_activities_by_lang"
    ][default_language]

    # Normalize description payload into i18n map + fallback
    description_map: Dict[str, str] = {}
    if isinstance(study_payload.description, dict):
        description_map = dict(study_payload.description)
    elif (
        isinstance(study_payload.description, str) and study_payload.description.strip()
    ):
        description_map = {
            validated_data["default_language"]: study_payload.description
        }

    fallback_description = description_map.get(
        validated_data["default_language"]
    ) or next(iter(description_map.values()), "")

    # Store either the i18n map (preferred) or a single-string fallback
    # into the unified `description` field on import.
    study = Study(
        name=study_payload.name,
        name_short=study_payload.name_short,
        description=(description_map or fallback_description),
        report_mode=study_payload.report_mode,
        participant_id_policy=study_payload.participant_id_policy,
        allow_unlisted_participants=study_payload.allow_unlisted_participants,
        is_listed_publicly=study_payload.is_listed_publicly,
        require_consent=study_payload.require_consent,
        allow_skip_timeuse=study_payload.allow_skip_timeuse,
        show_skip_option_in_review_screen=study_payload.show_skip_option_in_review_screen,
        allow_diary_feedback=study_payload.allow_diary_feedback,
        allow_template_copy=study_payload.allow_template_copy,
        is_paused=study_payload.is_paused,
        require_diary_before_external_tasks=study_payload.require_diary_before_external_tasks,
        default_language=default_language,
        day_groups=(
            [group.model_dump() for group in study_payload.day_groups] or None
        ),
        study_text_intro=study_payload.study_text_intro,
        study_text_end_completed=study_payload.study_text_end_completed,
        study_text_end_skipped=study_payload.study_text_end_skipped,
        study_text_end_noconsent=study_payload.study_text_end_noconsent,
        study_text_consent=study_payload.study_text_consent,
        study_text_instructions=study_payload.study_text_instructions,
        study_text_instructions_title=study_payload.study_text_instructions_title,
        study_text_proxy_handoff=study_payload.study_text_proxy_handoff,
        activities_json_url=f"db_blob://{study_payload.name_short}/{default_language}",
        data_collection_start=study_payload.data_collection_start,
        data_collection_end=study_payload.data_collection_end,
        day_start_minutes=study_payload.day_start_minutes,
        num_recent_activities_shown=study_payload.num_recent_activities_shown,
        time_step_minutes=study_payload.time_step_minutes,
        min_duration_minutes=study_payload.min_duration_minutes,
        inactivity_timeout_minutes=study_payload.inactivity_timeout_minutes,
        inactivity_page_custom_text=study_payload.inactivity_page_custom_text,
        footer_links=study_payload.footer_links,
        hide_server_wide_links=study_payload.hide_server_wide_links,
        study_contact_email=study_payload.study_contact_email,
        study_contact_note=study_payload.study_contact_note,
        save_browser_identification=study_payload.save_browser_identification,
        save_ux_events=study_payload.save_ux_events,
        owner_usernames=(list(owner_usernames) if owner_usernames else None),
    )
    session.add(study)
    session.flush()

    identity_map = ParticipantIdentityMap(session, study)
    participant_id_by_supplied: Dict[str, str] = {}

    # Resolve every identity before writing rows: the external-task config
    # stores tokens keyed by app key, and the proxy parent link needs the
    # parent's app key before its children are written.
    if study_payload.proxy_roster:
        for family in study_payload.proxy_roster:
            supplied_parent_id = family.supplied_parent_id or family.parent_id
            if family.supplied_parent_id:
                parent_participant_id = identity_map.reserve_participant_id(
                    supplied_parent_id, family.parent_id
                )
            else:
                parent_participant_id = identity_map.participant_id_for(
                    supplied_parent_id
                )
            participant_id_by_supplied[supplied_parent_id] = parent_participant_id
            for child in family.children:
                supplied_child_id = (
                    child.supplied_participant_id or child.participant_id
                )
                if child.supplied_participant_id:
                    child_participant_id = identity_map.reserve_participant_id(
                        supplied_child_id, child.participant_id
                    )
                else:
                    child_participant_id = identity_map.participant_id_for(
                        supplied_child_id
                    )
                participant_id_by_supplied[supplied_child_id] = child_participant_id
    else:
        supplied_participant_ids_order = normalize_supplied_participant_ids(
            study_payload.study_participant_ids,
            policy=study_payload.participant_id_policy,
            source=f"participant ids of study '{study_payload.name_short}'",
            reject_blank=True,
        )
        for supplied_id in supplied_participant_ids_order:
            mapped = study_payload.participant_identities.get(supplied_id)
            if mapped:
                participant_id = identity_map.reserve_participant_id(
                    supplied_id, mapped
                )
            else:
                participant_id = identity_map.participant_id_for(supplied_id)
            participant_id_by_supplied[supplied_id] = participant_id

    if study_payload.proxy_roster:
        # Parents first: the composite foreign key on (study_id,
        # proxy_participant_id) needs the parent row to exist before a child
        # points at it.
        for family in study_payload.proxy_roster:
            supplied_parent_id = family.supplied_parent_id or family.parent_id
            parent_participant_id = participant_id_by_supplied[supplied_parent_id]
            parent_row = StudyParticipant(
                study_id=study.id,
                participant_id=parent_participant_id,
                supplied_participant_id=supplied_parent_id,
                proxy_deadline_at_encrypted=family.deadline_at_encrypted,
            )
            identity_map.register_row(parent_row)
            session.add(parent_row)
        session.flush()
        for family in study_payload.proxy_roster:
            supplied_parent_id = family.supplied_parent_id or family.parent_id
            parent_participant_id = participant_id_by_supplied[supplied_parent_id]
            for child in family.children:
                supplied_child_id = (
                    child.supplied_participant_id or child.participant_id
                )
                child_participant_id = participant_id_by_supplied[supplied_child_id]
                child_row = StudyParticipant(
                    study_id=study.id,
                    participant_id=child_participant_id,
                    supplied_participant_id=supplied_child_id,
                    proxy_participant_id=parent_participant_id,
                    subject_name_encrypted=child.subject_name_encrypted,
                )
                identity_map.register_row(child_row)
                session.add(child_row)

    participant_ids_in_order = [
        participant_id_by_supplied.get(supplied_id, supplied_id)
        for supplied_id in study_payload.study_participant_ids
    ]
    for external_task_payload in study_payload.external_tasks:
        _add_external_task_row(
            session,
            study.id,
            external_task_payload,
            default_language,
            participant_ids_in_order,
            participant_id_by_supplied,
        )

    for day_label_data in sorted(
        study_payload.day_labels, key=lambda row: row.get("display_order", 0)
    ):
        display_names = day_label_data.get("display_names", {}) or {}
        display_name = (
            display_names.get(default_language)
            or display_names.get("en")
            or day_label_data.get("name")
        )
        day_label = DayLabel(
            study_id=study.id,
            name=day_label_data["name"],
            display_order=day_label_data.get("display_order", 0),
            display_name=display_name,
            display_names=display_names or None,
        )
        session.add(day_label)

    for timeline_name, timeline_cfg in parsed_default_activities.timeline.items():
        session.add(
            Timeline(
                study_id=study.id,
                name=timeline_name,
                display_name=timeline_cfg.name,
                description=timeline_cfg.description,
                mode=timeline_cfg.mode,
                min_coverage=int(timeline_cfg.min_coverage)
                if timeline_cfg.min_coverage is not None
                else None,
                max_overlap=int(timeline_cfg.max_overlap)
                if timeline_cfg.max_overlap is not None
                else 2,
            )
        )

    if not study_payload.proxy_roster:
        for supplied_id in supplied_participant_ids_order:
            participant_id = participant_id_by_supplied[supplied_id]
            row = StudyParticipant(
                study_id=study.id,
                participant_id=participant_id,
                # An open study's browser-generated id is the app key, not a
                # supplied id; a backup round-trips it via participant_identities
                # without inventing a supplied column value.
                supplied_participant_id=(
                    None
                    if study_payload.allow_unlisted_participants
                    and supplied_id == participant_id
                    else supplied_id
                ),
                display_name=study_payload.participant_display_names.get(
                    supplied_id
                ),
            )
            identity_map.register_row(row)
            session.add(row)

        ensure_external_task_assignments(
            session,
            study,
            [
                participant_id_by_supplied[supplied_id]
                for supplied_id in supplied_participant_ids_order
            ],
        )

    for language in validated_data["supported_languages"]:
        raw_blob = validated_data["raw_activities_by_lang"][language]
        session.add(
            StudyActivityConfigBlob(
                study_id=study.id,
                language=language,
                activities_json_data=raw_blob,
                content_hash=_compute_blob_hash(raw_blob),
            )
        )

    _create_available_catalog_from_validated_activities(
        session=session,
        study=study,
        parsed_activities_by_lang=validated_data["parsed_activities_by_lang"],
        default_language=default_language,
    )

    return study


@app.get("/api/admin/studies/{study_name_short}/available-activities-summary")
async def get_available_activities_summary(
    study_name_short: str,
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Return counts for normalized available activities catalog tables for a study."""
    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()
    if not study:
        raise HTTPException(
            status_code=404, detail=f"Study '{study_name_short}' not found"
        )

    audit_admin_action(
        current_admin,
        f"requested available activities summary for study '{study_name_short}'",
    )

    timeline_count = (
        session.exec(
            select(func.count(StudyAvailableTimeline.id)).where(
                StudyAvailableTimeline.study_id == study.id
            )
        ).first()
        or 0
    )
    category_count = (
        session.exec(
            select(func.count(StudyAvailableCategory.id)).where(
                StudyAvailableCategory.study_id == study.id
            )
        ).first()
        or 0
    )
    activity_count = (
        session.exec(
            select(func.count(StudyAvailableActivity.id)).where(
                StudyAvailableActivity.study_id == study.id
            )
        ).first()
        or 0
    )
    i18n_count = (
        session.exec(
            select(func.count(StudyAvailableActivityI18n.id))
            .join(
                StudyAvailableActivity,
                StudyAvailableActivityI18n.activity_id == StudyAvailableActivity.id,
            )
            .where(StudyAvailableActivity.study_id == study.id)
        ).first()
        or 0
    )

    return {
        "study_name_short": study_name_short,
        "available_timeline_count": timeline_count,
        "available_category_count": category_count,
        "available_activity_count": activity_count,
        "available_activity_i18n_count": i18n_count,
    }


@app.post("/api/admin/studies/import-config")
async def import_studies_config(
    payload: ImportStudiesConfigRequest,
    dry_run: bool = Query(False, description="Validate only, no database writes"),
    identity: AdminIdentity = Depends(require_super_admin),
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Import one or multiple studies using exactly one activities source per study.

    Each study payload must provide exactly one of:
    - activities_json_data (embedded multilingual activity payloads), or
    - activities_json_files (language -> file path references)

    Restricted to super admins: this bulk path creates several studies at once,
    so it has no meaningful per-study ownership scope. Scientists create studies
    through the Study Setup upload flow instead.
    """
    allowed_modes = {"create_only"}
    allowed_transaction_modes = {"all_or_nothing", "per_study"}

    if payload.mode not in allowed_modes:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported mode '{payload.mode}'. Allowed: {sorted(allowed_modes)}",
        )

    if payload.transaction_mode not in allowed_transaction_modes:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported transaction_mode '{payload.transaction_mode}'. Allowed: {sorted(allowed_transaction_modes)}",
        )

    summary = {
        "received": len(payload.studies),
        "created": 0,
        "updated": 0,
        "skipped": 0,
        "failed": 0,
    }
    results: List[Dict] = []

    validation_cache: Dict[str, Dict] = {}

    def _handle_single_study(study_payload: ImportStudiesConfigStudy) -> None:
        existing_study = session.exec(
            select(Study).where(Study.name_short == study_payload.name_short)
        ).first()
        if existing_study:
            raise ValueError(f"Study '{study_payload.name_short}' already exists")

        validated_data = _validate_import_study_payload(study_payload)
        validation_cache[study_payload.name_short] = validated_data

    if payload.transaction_mode == "all_or_nothing":
        for study_payload in payload.studies:
            try:
                _handle_single_study(study_payload)
            except Exception as error:
                summary["failed"] += 1
                results.append(
                    {
                        "study_name_short": study_payload.name_short,
                        "status": "failed",
                        "errors": [str(error)],
                    }
                )

        if summary["failed"] > 0:
            summary["skipped"] = max(0, summary["received"] - summary["failed"])
            for study_payload in payload.studies:
                if study_payload.name_short in {
                    result["study_name_short"] for result in results
                }:
                    continue
                results.append(
                    {
                        "study_name_short": study_payload.name_short,
                        "status": "skipped",
                        "errors": [
                            "Skipped because transaction_mode=all_or_nothing and at least one study failed validation"
                        ],
                    }
                )
            return {
                "dry_run": dry_run,
                "mode": payload.mode,
                "transaction_mode": payload.transaction_mode,
                "summary": summary,
                "results": results,
            }

        if not dry_run:
            for study_payload in payload.studies:
                validated_data = validation_cache[study_payload.name_short]
                _create_study_from_import_payload(
                    session, study_payload, validated_data
                )
                summary["created"] += 1
                results.append(
                    {
                        "study_name_short": study_payload.name_short,
                        "status": "created",
                        "errors": [],
                    }
                )
            session.commit()
        else:
            summary["created"] = len(payload.studies)
            for study_payload in payload.studies:
                results.append(
                    {
                        "study_name_short": study_payload.name_short,
                        "status": "validated",
                        "errors": [],
                    }
                )
    else:
        for study_payload in payload.studies:
            try:
                _handle_single_study(study_payload)
                if dry_run:
                    summary["created"] += 1
                    results.append(
                        {
                            "study_name_short": study_payload.name_short,
                            "status": "validated",
                            "errors": [],
                        }
                    )
                    continue

                validated_data = validation_cache[study_payload.name_short]
                _create_study_from_import_payload(
                    session, study_payload, validated_data
                )
                session.commit()
                summary["created"] += 1
                results.append(
                    {
                        "study_name_short": study_payload.name_short,
                        "status": "created",
                        "errors": [],
                    }
                )
            except Exception as error:
                session.rollback()
                summary["failed"] += 1
                results.append(
                    {
                        "study_name_short": study_payload.name_short,
                        "status": "failed",
                        "errors": [str(error)],
                    }
                )

    logger.info(
        "Admin '%s' imported studies config: received=%s created=%s failed=%s dry_run=%s transaction_mode=%s",
        current_admin,
        summary["received"],
        summary["created"],
        summary["failed"],
        dry_run,
        payload.transaction_mode,
    )
    audit_admin_action(
        current_admin,
        (
            f"imported studies config (received={summary['received']}, created={summary['created']}, "
            f"failed={summary['failed']}, dry_run={dry_run}, transaction_mode={payload.transaction_mode})"
        ),
    )

    return {
        "dry_run": dry_run,
        "mode": payload.mode,
        "transaction_mode": payload.transaction_mode,
        "summary": summary,
        "results": results,
    }


@app.patch("/api/admin/studies/{study_name_short}/collection-window")
async def update_study_collection_window(
    study_name_short: str,
    payload: UpdateStudyCollectionWindowRequest,
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Update the data-collection time window of an existing study.

    This endpoint enables admins to close a study early or reopen/extend it
    by changing one or both of `data_collection_start` and `data_collection_end`.
    """
    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()
    if not study:
        raise HTTPException(
            status_code=404, detail=f"Study '{study_name_short}' not found"
        )

    if payload.data_collection_start is None and payload.data_collection_end is None:
        raise HTTPException(
            status_code=400,
            detail="At least one of data_collection_start or data_collection_end must be provided",
        )

    previous_start = study.data_collection_start
    previous_end = study.data_collection_end

    requested_start = payload.data_collection_start or previous_start
    requested_end = payload.data_collection_end or previous_end

    new_start = _coerce_utc_aware(requested_start)
    new_end = _coerce_utc_aware(requested_end)

    if _to_utc_naive(new_start) >= _to_utc_naive(new_end):
        raise HTTPException(
            status_code=400,
            detail="data_collection_start must be earlier than data_collection_end",
        )

    session.exec(
        update(Study)
        .where(Study.id == study.id)
        .values(
            data_collection_start=new_start,
            data_collection_end=new_end,
        )
    )
    session.commit()

    study = session.exec(select(Study).where(Study.id == study.id)).first()
    if not study:
        raise HTTPException(
            status_code=404,
            detail=f"Study '{study_name_short}' not found after update",
        )

    logger.info(
        "Admin '%s' updated study collection window for '%s': %s -> %s, %s -> %s",
        current_admin,
        study_name_short,
        previous_start.isoformat(),
        study.data_collection_start.isoformat(),
        previous_end.isoformat(),
        study.data_collection_end.isoformat(),
    )
    audit_admin_action(
        current_admin,
        (
            f"updated collection window for study '{study_name_short}' "
            f"(start {previous_start.isoformat()} -> {study.data_collection_start.isoformat()}, "
            f"end {previous_end.isoformat()} -> {study.data_collection_end.isoformat()})"
        ),
    )

    try:
        is_currently_collecting = (
            _to_utc_naive(study.data_collection_start)
            <= _to_utc_naive(datetime.now(timezone.utc))
            <= _to_utc_naive(study.data_collection_end)
        ) and not study.is_paused
    except TypeError as exc:
        logger.warning(
            "Falling back to non-collecting state in collection-window response for study '%s' due to datetime mismatch: %s",
            study_name_short,
            exc,
        )
        is_currently_collecting = False

    return {
        "is_currently_collecting": is_currently_collecting,
        "study_name_short": study_name_short,
        "previous": {
            "data_collection_start": previous_start,
            "data_collection_end": previous_end,
        },
        "updated": {
            "data_collection_start": study.data_collection_start,
            "data_collection_end": study.data_collection_end,
        },
    }


@app.patch("/api/admin/studies/{study_name_short}/runtime-settings")
async def update_study_runtime_settings(
    study_name_short: str,
    payload: UpdateStudyRuntimeSettingsRequest,
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Update participant-facing study behaviour without re-importing the study.

    The request is a partial update: omitted fields keep their current value.
    Timing is validated as one pair, and enabling consent requires the consent
    text to be complete for every supported language. Existing consent flags are
    deliberately not reset (see README_CREATE_STUDY.md).

    ``save_ux_events`` and ``save_browser_identification`` toggle the two
    opt-in auxiliary collections. Disabling one stops new rows immediately and
    leaves already collected data in place; use the auxiliary-data purge to
    delete old data.
    """
    study = _get_study_or_404(session, study_name_short)

    field_names = STUDY_RUNTIME_SETTING_FIELDS
    changes = payload.model_dump(exclude_unset=True, exclude_none=True)
    if not changes:
        raise HTTPException(
            status_code=400,
            detail="At least one runtime setting must be provided",
        )
    if "study_contact_email" in changes:
        # Validated here rather than in the request model so that an empty
        # string can clear the address (it normalizes to None).
        try:
            changes["study_contact_email"] = normalize_email_address(
                changes["study_contact_email"]
            )
        except ValueError as error:
            raise HTTPException(
                status_code=400,
                detail=f"study_contact_email {error}",
            ) from error

    previous = {field: getattr(study, field) for field in field_names}
    effective = {**previous, **changes}

    try:
        validate_timing_settings(
            effective["time_step_minutes"], effective["min_duration_minutes"]
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    if effective["require_consent"] and not study.require_consent:
        supported_languages = _get_study_blob_languages(session, study.id) or [
            study.default_language
        ]
        missing = missing_consent_languages(
            canonical_study_text_values(study), supported_languages
        )
        if missing:
            raise HTTPException(
                status_code=400,
                detail={
                    "code": "consent_text_incomplete",
                    "message": (
                        "Consent cannot be enabled until study_text_consent "
                        "exists for every supported language. Missing: "
                        f"{missing}."
                    ),
                    "missing_languages": missing,
                },
            )

    for field, value in changes.items():
        setattr(study, field, value)

    session.add(study)
    session.commit()
    session.refresh(study)

    changed_fields = [
        field for field in field_names if previous[field] != getattr(study, field)
    ]
    if changed_fields:
        details = ", ".join(
            f"{field}: {previous[field]!r} -> {getattr(study, field)!r}"
            for field in changed_fields
        )
        logger.info(
            "Admin '%s' updated runtime settings for study '%s': %s",
            current_admin,
            study_name_short,
            details,
        )
        audit_admin_action(
            current_admin,
            f"updated runtime settings for study '{study_name_short}' ({details})",
        )

    return {
        "study_name_short": study_name_short,
        "changed": changed_fields,
        "settings": {field: getattr(study, field) for field in field_names},
    }


@app.patch("/api/admin/studies/{study_name_short}/pause")
async def pause_study(
    study_name_short: str,
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Pause a study. Participants will not be able to submit data while the study is paused."""
    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()
    if not study:
        raise HTTPException(
            status_code=404, detail=f"Study '{study_name_short}' not found"
        )
    if study.is_paused:
        raise HTTPException(
            status_code=400, detail=f"Study '{study_name_short}' is already paused"
        )
    study.is_paused = True
    session.add(study)
    session.commit()
    logger.info("Admin '%s' paused study '%s'", current_admin, study_name_short)
    audit_admin_action(current_admin, f"paused study '{study_name_short}'")
    return {"study_name_short": study_name_short, "is_paused": True}


@app.patch("/api/admin/studies/{study_name_short}/unpause")
async def unpause_study(
    study_name_short: str,
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Unpause a study, allowing participants to submit data again."""
    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()
    if not study:
        raise HTTPException(
            status_code=404, detail=f"Study '{study_name_short}' not found"
        )
    if not study.is_paused:
        raise HTTPException(
            status_code=400, detail=f"Study '{study_name_short}' is not paused"
        )
    study.is_paused = False
    session.add(study)
    session.commit()
    logger.info("Admin '%s' unpaused study '%s'", current_admin, study_name_short)
    audit_admin_action(current_admin, f"unpaused study '{study_name_short}'")
    return {"study_name_short": study_name_short, "is_paused": False}


@app.patch("/api/admin/studies/{study_name_short}/rename")
async def rename_study(
    study_name_short: str,
    payload: RenameStudyRequest,
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Rename a study's display name and/or short name.

    This is intended for archiving/versioning workflows — e.g. renaming an
    old study so a new version can be created with the original names.
    """
    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()
    if not study:
        raise HTTPException(
            status_code=404, detail=f"Study '{study_name_short}' not found"
        )

    new_name = payload.name
    new_name_short = payload.name_short

    if new_name_short is not None:
        new_name_short = require_valid_study_name_short(new_name_short)

    if new_name is None and new_name_short is None:
        raise HTTPException(
            status_code=400,
            detail="At least one of name or name_short must be provided",
        )

    if new_name == study.name and new_name_short == study.name_short:
        raise HTTPException(status_code=400, detail="No changes detected")

    # Only name_short has to be unique: the long name is a display label (see
    # migration 0010), so renaming a study onto another study's name is allowed.
    if new_name_short is not None and new_name_short != study.name_short:
        existing = session.exec(
            select(Study).where(
                Study.name_short == new_name_short, Study.id != study.id
            )
        ).first()
        if existing:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Study already exists with short name '{new_name_short}' "
                    f"(study name: '{existing.name}')"
                ),
            )

    previous_name = study.name
    previous_name_short = study.name_short

    if new_name is not None:
        study.name = new_name
    if new_name_short is not None:
        study.name_short = new_name_short

    session.add(study)
    session.commit()

    logger.info(
        "Admin '%s' renamed study '%s' (%s -> %s, %s -> %s)",
        current_admin,
        previous_name_short,
        previous_name,
        study.name,
        previous_name_short,
        study.name_short,
    )
    audit_admin_action(
        current_admin,
        (
            f"renamed study '{previous_name_short}': "
            f"name '{previous_name}' -> '{study.name}', "
            f"name_short '{previous_name_short}' -> '{study.name_short}'"
        ),
    )

    return {
        "name": study.name,
        "name_short": study.name_short,
    }


def _get_study_or_404(session: Session, study_name_short: str) -> Study:
    """Load a study by short name, raising HTTP 404 when it does not exist."""
    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()
    if not study:
        raise HTTPException(
            status_code=404, detail=f"Study '{study_name_short}' not found"
        )
    return study


@app.patch(
    "/api/admin/studies/{study_name_short}/owners",
    name="Update study owners",
)
async def update_study_owners(
    study_name_short: str,
    payload: UpdateStudyOwnersRequest,
    identity: AdminIdentity = Depends(require_admin_identity),
    session: Session = Depends(get_session),
):
    """Replace the list of scientist owners of a study.

    Study access is already enforced centrally by the admin auth dependency, so
    reaching this handler implies access (super admin, owner or env-granted
    scientist).

    Rules:
    - Only usernames configured as scientists (`TUD_API_SCIENTISTS`) can be owners.
    - Scientists cannot remove themselves, so they cannot lock themselves out of
      a study they administer. A super admin can.
    - An empty owner list (super admins only, in practice) means the study is
      unowned and therefore only manageable by super admins.

    This is the batch path; adding or removing a single owner is also possible
    with `POST`/`DELETE /api/admin/studies/{study_name_short}/owners/{username}`.
    """
    study = _get_study_or_404(session, study_name_short)

    normalized_owners: List[str] = []
    for raw_username in payload.owner_usernames:
        username = (raw_username or "").strip()
        if username and username not in normalized_owners:
            normalized_owners.append(username)

    known_scientists = set(settings.scientist_names)
    unknown_usernames = sorted(
        username for username in normalized_owners if username not in known_scientists
    )
    if unknown_usernames:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "unknown_scientist",
                "message": (
                    f"Not configured as scientist(s): {unknown_usernames}. "
                    "Add them to TUD_API_SCIENTISTS first."
                ),
            },
        )

    if not identity.is_super_admin and identity.username not in normalized_owners:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "cannot_remove_self",
                "message": (
                    "You cannot remove yourself as an owner of this study. "
                    "Ask a super admin to change the owners."
                ),
            },
        )

    previous_owners = list(study.owner_usernames or [])
    study.owner_usernames = normalized_owners or None
    session.add(study)
    session.commit()

    logger.info(
        "Admin '%s' changed owners of study '%s': %s -> %s",
        identity.username,
        study_name_short,
        previous_owners,
        normalized_owners,
    )
    audit_admin_action(
        identity.username,
        (
            f"changed owners of study '{study_name_short}' "
            f"from {previous_owners} to {normalized_owners}"
        ),
    )

    return {
        "study_name_short": study_name_short,
        "owner_usernames": normalized_owners,
    }


@app.post(
    "/api/admin/studies/{study_name_short}/owners/{username}",
    name="Add study owner",
)
async def add_study_owner(
    study_name_short: str,
    username: str,
    identity: AdminIdentity = Depends(require_admin_identity),
    session: Session = Depends(get_session),
):
    """Add a single scientist as owner of a study.

    Per-owner instead of list-replacing, so two administrators editing owner
    lists at the same time cannot undo each other's change, and so that the audit
    log records who added whom.

    The operation is idempotent: adding an existing owner succeeds without
    changing anything (`changed: false`).
    """
    study = _get_study_or_404(session, study_name_short)
    normalized_username = (username or "").strip()

    if normalized_username not in set(settings.scientist_names):
        raise HTTPException(
            status_code=400,
            detail={
                "code": "unknown_scientist",
                "message": (
                    f"'{normalized_username}' is not configured as a scientist. "
                    "Add the account to TUD_API_SCIENTISTS first."
                ),
            },
        )

    owners = list(study.owner_usernames or [])
    if normalized_username in owners:
        logger.info(
            "Admin '%s' added owner '%s' to study '%s' (already an owner, no change).",
            identity.username,
            normalized_username,
            study_name_short,
        )
        return {
            "study_name_short": study_name_short,
            "owner_usernames": owners,
            "changed": False,
        }

    owners.append(normalized_username)
    study.owner_usernames = owners
    session.add(study)
    session.commit()

    logger.info(
        "Admin '%s' added owner '%s' to study '%s'.",
        identity.username,
        normalized_username,
        study_name_short,
    )
    audit_admin_action(
        identity.username,
        f"added owner '{normalized_username}' to study '{study_name_short}'",
    )

    return {
        "study_name_short": study_name_short,
        "owner_usernames": owners,
        "changed": True,
    }


@app.delete(
    "/api/admin/studies/{study_name_short}/owners/{username}",
    name="Remove study owner",
)
async def remove_study_owner(
    study_name_short: str,
    username: str,
    identity: AdminIdentity = Depends(require_admin_identity),
    session: Session = Depends(get_session),
):
    """Remove a single owner from a study.

    Unlike adding, this deliberately does *not* require the username to be a
    currently configured scientist: when an account is removed from
    `TUD_API_SCIENTISTS`, its owner entries stay behind and a super admin must
    still be able to clean them up.

    Scientists cannot remove themselves (HTTP 403), so they cannot lock
    themselves out of a study they administer. The operation is idempotent:
    removing somebody who is not an owner succeeds with `changed: false`.
    """
    study = _get_study_or_404(session, study_name_short)
    normalized_username = (username or "").strip()

    if not identity.is_super_admin and normalized_username == identity.username:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "cannot_remove_self",
                "message": (
                    "You cannot remove yourself as an owner of this study. "
                    "Ask a super admin to change the owners."
                ),
            },
        )

    owners = list(study.owner_usernames or [])
    if normalized_username not in owners:
        logger.info(
            "Admin '%s' removed owner '%s' from study '%s' (was not an owner, no change).",
            identity.username,
            normalized_username,
            study_name_short,
        )
        return {
            "study_name_short": study_name_short,
            "owner_usernames": owners,
            "changed": False,
        }

    owners.remove(normalized_username)
    study.owner_usernames = owners or None
    session.add(study)
    session.commit()

    logger.info(
        "Admin '%s' removed owner '%s' from study '%s'.",
        identity.username,
        normalized_username,
        study_name_short,
    )
    audit_admin_action(
        identity.username,
        f"removed owner '{normalized_username}' from study '{study_name_short}'",
    )

    return {
        "study_name_short": study_name_short,
        "owner_usernames": list(study.owner_usernames or []),
        "changed": True,
    }


def _export_day_label_display_names(
    day_label: DayLabel, supported_languages: Sequence[str]
) -> Dict[str, str]:
    """Return the localized day-label names for the runtime-config export.

    ``display_names`` is the authoritative map; ``display_name`` is only the
    default-language convenience column. Fall back to it per language for legacy
    rows whose map is missing, so the export remains importable.
    """
    stored = (
        day_label.display_names if isinstance(day_label.display_names, dict) else {}
    )
    return {
        language: stored.get(language) or day_label.display_name
        for language in supported_languages
    }


def _with_activities_schema_version(payload: Any) -> Any:
    """Return an exported activities payload that declares its schema version.

    The stored blob is the file as it was imported, so files written before
    schema versioning have no key. Adding it on export keeps every generated
    activities file self-describing without rewriting stored configuration.
    """
    if not isinstance(payload, dict):
        return payload
    activities = dict(payload)
    general = activities.get("general")
    general = dict(general) if isinstance(general, dict) else {}
    general.setdefault("schema_version", ACTIVITIES_SCHEMA_VERSION)
    activities["general"] = general
    return activities


@app.get("/api/admin/export/studies-runtime-config")
async def export_runtime_studies_config(
    study_name: Optional[str] = Query(
        None, description="Optional study short name to export only one study"
    ),
    mode: str = Query(
        "embedded_json",
        description=(
            "Export mode: 'embedded_json' keeps activities embedded in a single JSON file; "
            "'split_zip' returns a ZIP containing studies_config.json plus separate activities files"
        ),
    ),
    identity: AdminIdentity = Depends(require_admin_identity),
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Export the study *configuration* for a restore on another deployment.

    What it is: a studies_config-like structure plus the activities definitions,
    so the same studies can be set up elsewhere or a copy of the setup can be
    kept. What it is not: a data export. Recorded activities, participant
    progress (consent, instructions, submitted/skipped diaries), browser
    identification, UX events, sessions and messages are excluded - each study
    has dedicated activity/participant exports for those.

    Participant *enrolment* does travel for closed self-report studies (their
    supplied ids, so a restore can hand out the same invitation links) and for
    proxy studies (the parent/child roster with sealed names and the family
    deadline). Open studies export no enrolment: their ids are browser-generated,
    are never mailed, and exporting them would grow the backup without
    preserving anything. External-task tokens do not travel: every
    token group is exported empty because a token is a credential, and the
    runtime assignments are not the config-time ones anyway. Generate or import
    tokens again on the target.

    The payload has two top-level keys:
    - studies_config: the importable studies list
    - activities: map keyed by study_name_short with the activities.json content per language
    """
    study_query = select(Study).order_by(Study.name_short)
    if study_name:
        study_query = study_query.where(Study.name_short == study_name)

    studies = session.exec(study_query).all()
    if study_name and not studies:
        raise HTTPException(status_code=404, detail=f"Study '{study_name}' not found")

    if not identity.is_super_admin:
        if not study_name:
            raise HTTPException(
                status_code=403,
                detail={
                    "code": "super_admin_required",
                    "message": (
                        "Only super admins may export all studies at once. "
                        "Pass study_name=<study> to export a single study."
                    ),
                },
            )
        ensure_can_access_study(identity, studies[0])

    exported_studies = []
    activities_by_study: Dict = {}

    for study in studies:
        day_labels = session.exec(
            select(DayLabel)
            .where(DayLabel.study_id == study.id)
            .order_by(DayLabel.display_order)
        ).all()

        blob_rows = session.exec(
            select(StudyActivityConfigBlob)
            .where(StudyActivityConfigBlob.study_id == study.id)
            .order_by(StudyActivityConfigBlob.language)
        ).all()
        blob_by_lang = {
            blob.language: _with_activities_schema_version(blob.activities_json_data)
            for blob in blob_rows
        }

        if blob_by_lang:
            supported_languages = sorted(blob_by_lang.keys())
        else:
            supported_languages = [study.default_language]

        day_labels_export = []
        for day_label in day_labels:
            day_labels_export.append(
                {
                    "name": day_label.name,
                    "display_order": day_label.display_order,
                    # The map is the authoritative translation. `display_name`
                    # only holds the default-language value for legacy rows, so
                    # using it for every language would silently erase the
                    # other translations on a restore.
                    "display_names": _export_day_label_display_names(
                        day_label, supported_languages
                    ),
                }
            )

        study_participants = session.exec(
            select(StudyParticipant)
            .where(StudyParticipant.study_id == study.id)
            .order_by(StudyParticipant.participant_id)
        ).all()
        # Enrolment travels only for closed, self-report studies: their ids are
        # handed out (and mailed) by the institute, so a restore must keep them.
        # A proxy study carries its roster instead. An open study's ids are
        # browser-generated, never mailed, and can be thousands, so exporting
        # them would grow the backup without preserving anything.
        export_participant_enrolment = (
            not is_proxy_study(study) and not study.allow_unlisted_participants
        )
        activity_configs_for_study: Dict = {}
        if blob_by_lang:
            activity_configs_for_study.update(blob_by_lang)
        else:
            activity_configs_for_study[study.default_language] = {
                "error": (
                    "No DB-backed activities config blob available for this study. "
                    "Import the study configuration first."
                )
            }

        activities_by_study[study.name_short] = activity_configs_for_study

        external_tasks = session.exec(
            select(StudyExternalTask)
            .where(StudyExternalTask.study_id == study.id)
            .order_by(StudyExternalTask.task_key)
        ).all()

        exported_studies.append(
            {
                "name": study.name,
                "name_short": study.name_short,
                "description": study.description,
                "day_labels": day_labels_export,
                # Part of the technical backup: losing the groups would remove
                # the copy-dialog shortcuts on restore.
                "day_groups": list(study.day_groups or []),
                # A proxy study's structure is the roster below, not a plain id
                # list: an id list would be refused on import, because a
                # config-file participant is neither a parent nor a child. An
                # open study has no ids worth restoring (see above).
                "study_participant_ids": (
                    [
                        association.supplied_participant_id
                        or association.participant_id
                        for association in study_participants
                    ]
                    if export_participant_enrolment
                    else []
                ),
                # The app key of every supplied id. A restore that regenerated
                # aliases would invalidate every mailed link and orphan the
                # AAD-bound ciphertext, so the backup carries the mapping.
                "participant_identities": (
                    {
                        (
                            association.supplied_participant_id
                            or association.participant_id
                        ): association.participant_id
                        for association in study_participants
                    }
                    if export_participant_enrolment
                    else {}
                ),
                # Part of the technical backup: a restore that lost the labels
                # would show the wrong child's name in a chain. Never part of a
                # data export - see the participant/activity exports.
                "participant_display_names": (
                    {
                        (association.supplied_participant_id or association.participant_id): association.display_name
                        for association in study_participants
                        if association.display_name
                    }
                    if export_participant_enrolment
                    else {}
                ),
                # Part of the technical backup: a restore that flipped this
                # would turn a proxy study into a self-report study.
                "report_mode": study.report_mode,
                # Part of the technical backup: the policy decides whether the
                # restored ids stay in URLs or are aliased.
                "participant_id_policy": study.participant_id_policy,
                # Families, links, sealed names and the deadline. Names stay
                # ciphertext (§7.5): a restore needs the same key set.
                **(
                    {
                        "proxy_roster": _export_proxy_roster(study_participants),
                    }
                    if is_proxy_study(study)
                    else {}
                ),
                "allow_unlisted_participants": study.allow_unlisted_participants,
                # Part of the technical backup: a restore that dropped the flag
                # would silently remove the study from the public list.
                "is_listed_publicly": study.is_listed_publicly,
                "require_consent": study.require_consent,
                "allow_skip_timeuse": study.allow_skip_timeuse,
                "show_skip_option_in_review_screen": study.show_skip_option_in_review_screen,
                "allow_diary_feedback": study.allow_diary_feedback,
                "allow_template_copy": study.allow_template_copy,
                "is_paused": study.is_paused,
                "require_diary_before_external_tasks": study.require_diary_before_external_tasks,
                "save_browser_identification": study.save_browser_identification,
                "save_ux_events": study.save_ux_events,
                # Backup-relevant presentation/runtime settings. These are not
                # derived from the activities payload, so an export that omits
                # them silently changes the restored study.
                "day_start_minutes": study.day_start_minutes,
                "num_recent_activities_shown": study.num_recent_activities_shown,
                "time_step_minutes": study.time_step_minutes,
                "min_duration_minutes": study.min_duration_minutes,
                "inactivity_timeout_minutes": study.inactivity_timeout_minutes,
                "inactivity_page_custom_text": study.inactivity_page_custom_text,
                "footer_links": study.footer_links,
                "hide_server_wide_links": study.hide_server_wide_links,
                "study_contact_email": study.study_contact_email,
                "study_contact_note": study.study_contact_note,
                "external_tasks": [
                    (
                        {
                            "task_key": external_task.task_key,
                            "task_type": TASK_TYPE_INLINE_QUESTIONNAIRE,
                            "name": (
                                external_task.config.get("name_i18n")
                                if isinstance(external_task.config, dict)
                                and isinstance(
                                    external_task.config.get("name_i18n"), dict
                                )
                                else {study.default_language: external_task.name}
                            ),
                            "description": (
                                external_task.config.get("description")
                                if isinstance(external_task.config, dict)
                                and isinstance(
                                    external_task.config.get("description"), dict
                                )
                                else (
                                    {
                                        study.default_language: external_task.description
                                    }
                                    if external_task.description
                                    else None
                                )
                            ),
                            "task_level": external_task.task_level,
                            "sections": sections_from_config(external_task.config),
                        }
                        if _external_task_is_inline(external_task)
                        else {
                            "task_key": external_task.task_key,
                            "task_type": TASK_TYPE_EXTERNAL_LINK,
                            "name": (
                                external_task.config.get("name_i18n")
                                if isinstance(external_task.config, dict)
                                and isinstance(
                                    external_task.config.get("name_i18n"), dict
                                )
                                else {study.default_language: external_task.name}
                            ),
                            "description": (
                                external_task.config.get("description")
                                if isinstance(external_task.config, dict)
                                and isinstance(
                                    external_task.config.get("description"), dict
                                )
                                else (
                                    {
                                        study.default_language: external_task.description
                                    }
                                    if external_task.description
                                    else None
                                )
                            ),
                            "outbound_url": external_task.url,
                            "confirmation_type": external_task.confirmation_type,
                            "task_level": external_task.task_level,
                            "allow_self_confirmation": (
                                _external_task_allow_self_confirmation(external_task)
                            ),
                            "self_confirmation_delay_minutes": (
                                _external_task_self_confirmation_delay_minutes(
                                    external_task
                                )
                            ),
                            "outbound_tokens": _export_outbound_token_groups(
                                external_task,
                                open_study=study.allow_unlisted_participants,
                            ),
                            "callback_token_name": (
                                external_task.config.get("callback_token_name")
                                if isinstance(external_task.config, dict)
                                else None
                            ),
                            **(
                                {
                                    "hmac_secret_reference": external_task.config.get(
                                        "hmac_secret_reference"
                                    )
                                }
                                if isinstance(external_task.config, dict)
                                and external_task.config.get("hmac_secret_reference")
                                else {}
                            ),
                        }
                    )
                    for external_task in external_tasks
                ],
                "default_language": study.default_language,
                "supported_languages": supported_languages,
                "activities_json_data": activity_configs_for_study,
                "study_text_intro": study.study_text_intro,
                "study_text_end_completed": study.study_text_end_completed,
                "study_text_end_skipped": study.study_text_end_skipped,
                "study_text_end_noconsent": study.study_text_end_noconsent,
                "study_text_consent": study.study_text_consent,
                "study_text_instructions": study.study_text_instructions,
                "study_text_instructions_title": study.study_text_instructions_title,
                "study_text_proxy_handoff": study.study_text_proxy_handoff,
                "data_collection_start": study.data_collection_start,
                "data_collection_end": study.data_collection_end,
            }
        )

    logger.info(
        "Admin '%s' exported runtime studies config%s",
        current_admin,
        f" for study '{study_name}'" if study_name else " for all studies",
    )
    if study_name:
        audit_admin_action(
            current_admin, f"exported runtime studies config for study '{study_name}'"
        )
    else:
        audit_admin_action(
            current_admin, "exported runtime studies config for all studies"
        )

    response_payload = {
        "studies_config": {
            # The version sits with the part that gets parsed back, not only in
            # the envelope, so a bare studies_config.json is self-describing.
            "schema_version": STUDIES_CONFIG_SCHEMA_VERSION,
            "studies": exported_studies,
        },
        "activities": activities_by_study,
        "schema_version": STUDIES_CONFIG_SCHEMA_VERSION,
        "tud_backend_version": tud_version,  # Export app version for traceability of exported data (not all versions will be able to import all exports due to potential format changes, so this is important metadata to include in the export)
    }

    export_date = utc_now().strftime("%Y-%m-%d")
    if study_name:
        filename = f"studies_config_{study_name}_{export_date}.json"
    else:
        filename = f"studies_config_{export_date}.json"

    if mode == "split_zip":
        split_studies: List[Dict[str, Any]] = []
        archive_buffer = BytesIO()

        with zipfile.ZipFile(
            archive_buffer,
            mode="w",
            compression=zipfile.ZIP_DEFLATED,
        ) as archive:
            for exported_study in exported_studies:
                study_name_short = str(exported_study.get("name_short", "")).strip()
                supported_languages = list(
                    exported_study.get("supported_languages") or []
                )
                activities_json_data = dict(
                    exported_study.get("activities_json_data") or {}
                )

                activities_json_files: Dict[str, str] = {}
                for language in supported_languages:
                    activity_payload = activities_json_data.get(language)
                    if not isinstance(activity_payload, dict):
                        raise HTTPException(
                            status_code=409,
                            detail=(
                                "Split ZIP export requires DB-backed activities payloads for all "
                                f"supported languages. Missing payload for study '{study_name_short}', language '{language}'."
                            ),
                        )
                    if set(activity_payload.keys()) == {"error"}:
                        raise HTTPException(
                            status_code=409,
                            detail=(
                                "Split ZIP export requires DB-backed activities payloads. "
                                f"Study '{study_name_short}', language '{language}' has no importable activities config."
                            ),
                        )

                    relative_path = _build_split_export_activities_relative_path(
                        study_name_short,
                        str(language),
                    )
                    activities_json_files[str(language)] = relative_path
                    archive.writestr(
                        relative_path,
                        json.dumps(
                            jsonable_encoder(activity_payload),
                            indent=2,
                            ensure_ascii=False,
                        ),
                    )

                study_entry = dict(exported_study)
                study_entry.pop("activities_json_data", None)
                study_entry["activities_json_files"] = activities_json_files
                split_studies.append(jsonable_encoder(study_entry))

            studies_config_payload = {
                "schema_version": STUDIES_CONFIG_SCHEMA_VERSION,
                "studies": split_studies,
            }
            archive.writestr(
                "studies_config.json",
                json.dumps(
                    studies_config_payload,
                    indent=2,
                    ensure_ascii=False,
                ),
            )
            archive.writestr(
                "export_manifest.json",
                json.dumps(
                    {
                        "mode": "split_zip",
                        "exported_at": utc_now().isoformat(),
                        "study_count": len(split_studies),
                        "schema_version": STUDIES_CONFIG_SCHEMA_VERSION,
                        "tud_backend_version": tud_version,
                    },
                    indent=2,
                    ensure_ascii=False,
                ),
            )

        archive_buffer.seek(0)
        zip_filename = filename.replace(".json", ".zip")
        response = Response(
            content=archive_buffer.getvalue(),
            media_type="application/zip",
        )
        response.headers["Content-Disposition"] = f"attachment; filename={zip_filename}"
        response.headers["Content-Type"] = "application/zip"
        return response

    if mode != "embedded_json":
        raise HTTPException(
            status_code=400,
            detail="Unsupported mode. Allowed values: embedded_json, split_zip",
        )

    encoded_payload = jsonable_encoder(response_payload)
    formatted_content = json.dumps(encoded_payload, indent=2, ensure_ascii=False)
    response = Response(content=formatted_content, media_type="application/json")
    response.headers["Content-Disposition"] = f"attachment; filename={filename}"
    response.headers["Content-Type"] = "application/json; charset=utf-8"
    return response


@app.post(
    "/admin/participant-management/lookup",
    name="Admin Participant Lookup By Supplied ID",
)
async def admin_lookup_participant_by_supplied_id(
    request: Request,
    study_name_short: str = Form(...),
    supplied_participant_id: str = Form(...),
    per_page: int = Form(50),
    identity: AdminIdentity = Depends(require_admin_identity),
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Resolve a supplied id and redirect to the alias-filtered participant page.

    The supplied id arrives in the form body and never appears in a URL, the
    browser history or an access log. The redirect carries the app key (the
    alias), which the normal GET page may contain.
    """
    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()
    if not study:
        raise HTTPException(
            status_code=404, detail=f"Study '{study_name_short}' not found"
        )
    ensure_can_access_study(identity, study)
    supplied = normalize_supplied_participant_id(supplied_participant_id) or ""
    row = (
        session.exec(
            select(StudyParticipant).where(
                StudyParticipant.study_id == study.id,
                StudyParticipant.supplied_participant_id == supplied,
            )
        ).first()
        if supplied
        else None
    )
    target = (
        f"{request.scope.get('root_path', '')}/admin/participant-management"
        f"?study_name_short={quote(study.name_short, safe='')}"
        f"&per_page={per_page}"
    )
    if row is None:
        # Never echo the supplied id back, not even in an error message.
        return RedirectResponse(
            url=f"{target}&lookup_failed=1",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    return RedirectResponse(
        url=f"{target}&participant={quote(row.participant_id, safe='')}",
        status_code=status.HTTP_303_SEE_OTHER,
    )


def _render_admin_page_not_found(request: Request, message: str) -> HTMLResponse:
    """A minimal, escaped 404 page for admin links that name no row.

    Mirrors the study-detail page's 404. The message is server-built, but it is
    escaped anyway: a participant id is a credential in a closed study, and an
    error page must never reflect request text into HTML.
    """
    safe_message = html.escape(message)
    safe_root_path = html.escape(str(request.scope.get("root_path", "")))
    return HTMLResponse(
        content=(
            f"<html><body><h1>{safe_message}</h1>"
            f"<a href='{safe_root_path}/admin/participant-management'>"
            "Back to participant management</a></body></html>"
        ),
        status_code=404,
    )


@app.get(
    "/admin/participant",
    name="Admin Participant Detail Page",
    response_class=HTMLResponse,
)
async def admin_participant_detail(
    request: Request,
    study_name_short: str = Query(
        ..., description="Short name of the study the participant belongs to."
    ),
    participant_id: str = Query(
        ..., description="The participant app key, as carried by the invitation link."
    ),
    identity: AdminIdentity = Depends(require_admin_identity),
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Everything the server knows about one participant, on one page.

    The roster table stays narrow (see ``admin_participant_management``); the
    long tail - consent revision, per-day coverage, browser snapshot, sessions,
    task tokens and a proxy family's children - lives here, so inspecting one
    participant never widens the table for everybody else.

    @param request FastAPI request object for template rendering.
    @param study_name_short Study the participant belongs to.
    @param participant_id Participant app key (the id in the invitation link).
    @param identity Authenticated admin identity (role + study scope).
    @param current_admin Authenticated admin username from Basic Auth dependency.
    @param session Database session dependency.
    @returns An HTML page for one participant, or a 404 page when either name
        matches nothing.
    """
    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()
    if not study:
        return _render_admin_page_not_found(
            request, f"Study '{study_name_short}' not found"
        )
    ensure_can_access_study(identity, study)

    association = session.exec(
        select(StudyParticipant).where(
            StudyParticipant.study_id == study.id,
            StudyParticipant.participant_id == participant_id,
        )
    ).first()
    if association is None:
        return _render_admin_page_not_found(
            request,
            f"Participant '{participant_id}' is not assigned to study "
            f"'{study.name_short}'",
        )

    audit_admin_action(
        current_admin,
        (
            f"opened participant detail page for '{participant_id}' in study "
            f"'{study.name_short}'"
        ),
    )

    is_child = association.proxy_participant_id is not None
    # In a proxy family the credential - the id that signs in and owns sessions
    # and task tokens - is the parent; the diary belongs to the child row.
    credential_pid = (
        association.proxy_participant_id if is_child else association.participant_id
    )
    parent_row = None
    children = []
    family = None
    deadline = None
    if is_proxy_study(study):
        parent_row = session.exec(
            select(StudyParticipant).where(
                StudyParticipant.study_id == study.id,
                StudyParticipant.participant_id == credential_pid,
            )
        ).first()
        children = list(
            session.exec(
                select(StudyParticipant)
                .where(
                    StudyParticipant.study_id == study.id,
                    StudyParticipant.proxy_participant_id == credential_pid,
                )
                .order_by(StudyParticipant.id)
            ).all()
        )
        role = "child" if is_child else ("parent" if children else "unlinked")
        if parent_row is not None:
            try:
                family = resolve_family(session, study, parent_row)
            except ProxyResolutionError:
                family = None
            if family is not None:
                deadline = family_deadline(family)
    else:
        role = "self"

    # --- Diary figures. The parent of a proxy family has no diary of its own.
    activity_count, last_activity_at = session.exec(
        select(func.count(Activity.id), func.max(Activity.created_at)).where(
            Activity.study_id == study.id,
            Activity.participant_id == association.participant_id,
        )
    ).first() or (0, None)

    completion = (
        _build_participant_completion_map(
            session, study, [association.participant_id]
        ).get(association.participant_id)
        or {}
    )
    day_status_by_order = completion.get("day_status") or {}

    day_labels = session.exec(
        select(DayLabel)
        .where(DayLabel.study_id == study.id)
        .order_by(DayLabel.display_order)
    ).all()
    day_rows = [
        {
            "display_name": day_label.display_name or day_label.name,
            "status": day_status_by_order.get(day_label.display_order, "empty"),
        }
        for day_label in day_labels
    ]

    # --- External task assignments (the credential's, in a proxy study) -------
    task_rows = session.exec(
        select(StudyExternalTaskAssignment, StudyExternalTask)
        .join(
            StudyExternalTask,
            StudyExternalTask.id == StudyExternalTaskAssignment.external_task_id,
        )
        .where(
            StudyExternalTask.study_id == study.id,
            StudyExternalTaskAssignment.participant_id == credential_pid,
        )
        .order_by(StudyExternalTask.task_key)
    ).all()
    external_tasks = [
        {
            "task_key": external_task.task_key,
            "task_type": external_task.task_type,
            "name": external_task.name,
            "task_level": external_task.task_level,
            "confirmation_type": external_task.confirmation_type,
            "token": (
                None
                if _external_task_is_inline(external_task)
                else assignment.assigned_token
            ),
            "is_confirmed": assignment.is_confirmed,
            "confirmed_at": assignment.confirmed_at,
            "launched_at": assignment.launched_at,
            "confirmation_source": assignment.confirmation_source,
            "confirmed_by": assignment.confirmed_by,
            "confirmation_note": assignment.confirmation_note,
        }
        for assignment, external_task in task_rows
    ]

    # --- Server sessions. Only a hash of the cookie token is ever stored. -----
    timeout_minutes = int(study.inactivity_timeout_minutes or 0)
    session_rows = [
        {
            "created_at": row.created_at,
            "last_seen_at": row.last_seen_at,
            "ended_at": row.ended_at,
            "is_active": row.ended_at is None
            and not session_is_expired(row.last_seen_at, timeout_minutes),
        }
        for row in session.exec(
            select(ParticipantSession)
            .where(
                ParticipantSession.study_id == study.id,
                ParticipantSession.participant_id == credential_pid,
            )
            .order_by(ParticipantSession.created_at.desc())
            .limit(20)
        ).all()
    ]

    # --- Browser/device snapshot ---------------------------------------------
    client_info = (
        association.client_info if isinstance(association.client_info, dict) else {}
    )
    client_info_rows: List[Dict[str, Any]] = []
    if client_info or association.client_info_captured_at is not None:
        captured_at = association.client_info_captured_at
        screen = _client_info_lookup(client_info, "screen")
        viewport = _client_info_lookup(client_info, "viewport")
        client_info_rows = [
            (
                "Captured at",
                captured_at.strftime("%Y-%m-%d %H:%M") if captured_at else None,
            ),
            ("Captures", _client_info_lookup(client_info, "capture_count")),
            (
                "First captured at",
                _client_info_lookup(client_info, "first_captured_at"),
            ),
            ("Schema version", _client_info_lookup(client_info, "schema_version")),
            ("User agent", _client_info_lookup(client_info, "user_agent")),
            ("Platform", _client_info_lookup(client_info, "platform")),
            ("Language", _client_info_lookup(client_info, "language")),
            ("Time zone", _client_info_lookup(client_info, "timezone")),
            (
                "Screen",
                (
                    f"{_client_info_lookup(client_info, 'screen', 'width')} × "
                    f"{_client_info_lookup(client_info, 'screen', 'height')}"
                    if isinstance(screen, dict)
                    else None
                ),
            ),
            (
                "Viewport",
                (
                    f"{_client_info_lookup(client_info, 'viewport', 'width')} × "
                    f"{_client_info_lookup(client_info, 'viewport', 'height')}"
                    if isinstance(viewport, dict)
                    else None
                ),
            ),
            (
                "Device pixel ratio",
                _client_info_lookup(client_info, "device_pixel_ratio"),
            ),
            (
                "Max touch points",
                _client_info_lookup(client_info, "max_touch_points"),
            ),
        ]

    child_rows = [
        {
            "participant_id": child.participant_id,
            "display_name": resolve_display_name(child),
            "study_submitted_at": child.study_submitted_at,
            "skipped_at": child.skipped_at,
            "is_active": (
                family is not None
                and family.active is not None
                and child.participant_id == family.active.participant_id
            ),
        }
        for child in children
    ]

    context_dict = {
        "request": request,
        "current_admin": current_admin,
        "current_time": utc_now(),
        "study": study,
        "participant": association,
        "participant_display_name": resolve_display_name(association),
        "role": role,
        "is_proxy_study": is_proxy_study(study),
        "is_child": is_child,
        "parent_participant": parent_row if is_child else None,
        "family_deadline": deadline,
        "children": child_rows,
        "credential_pid": credential_pid,
        # A child never signs in, so it has no invitation link of its own.
        "study_join_url": (
            None
            if is_child
            else _build_frontend_study_join_url(
                study.name_short, association.participant_id
            )
        ),
        "activity_count": int(activity_count or 0),
        "last_activity_at": last_activity_at,
        "days_meeting_min_coverage": completion.get("days_meeting_min_coverage", 0),
        "total_days": completion.get("total_days", len(day_labels)),
        "day_rows": day_rows,
        "external_tasks": external_tasks,
        "sessions": session_rows,
        "session_timeout_minutes": timeout_minutes,
        "client_info_rows": client_info_rows,
        "client_info_json": (
            json.dumps(client_info, indent=2, ensure_ascii=False, default=str)
            if client_info
            else None
        ),
        "consent_revision_short": (
            (association.consent_text_revision or "")[:12] or None
        ),
    }
    template = templates.get_template("admin_participant_detail.html")
    return HTMLResponse(content=template.render(context_dict))


@app.get(
    "/admin/participant-management",
    name="Admin Participant Management Page",
    response_class=HTMLResponse,
)
async def admin_participant_management(
    request: Request,
    study_name_short: Optional[str] = Query(None),
    q: Optional[str] = Query(
        None,
        description="Filter participants by a participant ID or display-name substring.",
    ),
    diary_status: Optional[
        Literal["all", "completed", "skipped", "in_progress", "not_started"]
    ] = Query(
        None,
        description=(
            "Filter by diary state: all (no filter), completed, skipped, "
            "in_progress (started but not closed) or not_started (roster row "
            "that never touched the app)."
        ),
    ),
    user_type: Optional[Literal["all", "parent", "child"]] = Query(
        None,
        description=(
            "Proxy studies only: show parents, children, or everyone. "
            "Ignored for a self-report study."
        ),
    ),
    participant: Optional[str] = Query(
        None,
        description=(
            "Exact app key to show. Used by the supplied-id lookup, which "
            "resolves the id server-side and redirects here."
        ),
    ),
    lookup_failed: Optional[str] = Query(
        None,
        description="Set when the supplied-id lookup found no participant.",
    ),
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=10, le=500),
    identity: AdminIdentity = Depends(require_admin_identity),
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Render participant-management page for assigning/removing study participants.

    The participant table is paginated in the database: ``page``/``per_page``
    become ``LIMIT``/``OFFSET`` and ``q`` a substring filter on the participant
    id and its display name, so the page cost stays constant for studies with
    thousands of participants.

    @param request FastAPI request object for template rendering.
    @param study_name_short Optional selected study short name.
    @param q Optional participant ID or display-name substring filter.
    @param diary_status Optional diary-state filter; ``all`` means no filter.
    @param user_type Optional proxy-study role filter; ``all`` means no filter.
    @param participant Optional exact app key to show.
    @param page 1-based page number of the participant table.
    @param per_page Page size of the participant table.
    @param identity Authenticated admin identity (role + study scope).
    @param current_admin Authenticated admin username from Basic Auth dependency.
    @param session Database session dependency.
    @returns HTML page with study selector and participant management controls.
    """
    logger.info(
        f"Admin '{current_admin}' accessed participant management page for study '{study_name_short}'."
    )
    if study_name_short:
        audit_admin_action(
            current_admin,
            f"opened participant management page for study '{study_name_short}'",
        )
    else:
        audit_admin_action(current_admin, "opened participant management page")

    all_studies = session.exec(select(Study).order_by(Study.name_short)).all()
    studies = [study for study in all_studies if identity.can_access_study(study)]
    studies_for_dropdown = []
    for study in studies:
        participant_count = (
            session.exec(
                select(func.count(StudyParticipant.id)).where(
                    StudyParticipant.study_id == study.id
                )
            ).first()
            or 0
        )

        studies_for_dropdown.append(
            {
                "name": study.name,
                "name_short": study.name_short,
                "allow_unlisted_participants": study.allow_unlisted_participants,
                "report_mode": study.report_mode,
                "participant_count": participant_count,
            }
        )
    selected_study = None
    selected_study_is_proxy = False
    current_participants = []
    selected_study_requires_consent = False

    # Pagination/filter state, also needed by the template when no study is selected.
    participant_query = (q or "").strip()
    # "all" is the filter form's explicit no-filter value; normalizing it here
    # keeps the count query unfiltered and the paging links clean.
    if diary_status == "all":
        diary_status = None
    if user_type == "all":
        user_type = None
    page_number = page
    total_participants = 0
    total_pages = 1
    first_row = 0
    last_row = 0
    invitation_link_total = 0

    if study_name_short:
        selected_study = session.exec(
            select(Study).where(Study.name_short == study_name_short)
        ).first()

        if not selected_study:
            raise HTTPException(
                status_code=404, detail=f"Study '{study_name_short}' not found"
            )

        # Study scope is carried in a query parameter here, so it is checked explicitly.
        ensure_can_access_study(identity, selected_study)

        selected_study_is_proxy = is_proxy_study(selected_study)
        selected_study_requires_consent = bool(selected_study.require_consent)
        if not selected_study_is_proxy:
            # A role filter only means something where roles exist; ignoring the
            # parameter also keeps a hand-typed URL from showing a stray filter.
            user_type = None

        # Most recently active first: that is the row an admin debugging a
        # study wants, and it still falls back to the join date for participants
        # who have not logged anything yet.
        last_activity_subquery = (
            select(
                Activity.participant_id.label("participant_id"),
                func.max(Activity.created_at).label("last_activity_at"),
            )
            .where(Activity.study_id == selected_study.id)
            .group_by(Activity.participant_id)
            .subquery()
        )
        # The same start signals the statistics page uses: saved activity,
        # consent decision, or completed instructions. created_at is the roster
        # import date, not a start.
        started_condition = sa_or_(
            StudyParticipant.study_started_at.is_not(None),
            last_activity_subquery.c.last_activity_at.is_not(None),
            StudyParticipant.instructions_completed_at.is_not(None),
            StudyParticipant.instructions_completed == true(),
            StudyParticipant.consent_decided_at.is_not(None),
            StudyParticipant.consent_given.is_not(None),
        )

        participant_filters = [StudyParticipant.study_id == selected_study.id]
        if participant:
            participant_filters.append(
                StudyParticipant.participant_id == participant
            )
        elif participant_query:
            # Escape LIKE wildcards so a pasted '%' or '_' searches literally.
            escaped_query = (
                participant_query.replace("\\", "\\\\")
                .replace("%", "\\%")
                .replace("_", "\\_")
            )
            participant_filters.append(
                sa_or_(
                    StudyParticipant.participant_id.ilike(
                        f"%{escaped_query}%", escape="\\"
                    ),
                    # The display name is what an admin knows about a
                    # participant ("Tim"), so it searches with the app key.
                    # The supplied id is deliberately not searched here: a GET
                    # query string would put it in the URL and the access log.
                    # The separate POST lookup handles that case.
                    StudyParticipant.display_name.ilike(
                        f"%{escaped_query}%", escape="\\"
                    ),
                )
            )

        if diary_status == "completed":
            participant_filters.append(
                StudyParticipant.study_submitted_at.is_not(None)
            )
            participant_filters.append(StudyParticipant.skipped_at.is_(None))
        elif diary_status == "skipped":
            participant_filters.append(StudyParticipant.skipped_at.is_not(None))
        elif diary_status == "in_progress":
            participant_filters.append(StudyParticipant.study_submitted_at.is_(None))
            participant_filters.append(StudyParticipant.skipped_at.is_(None))
            participant_filters.append(started_condition)
        elif diary_status == "not_started":
            participant_filters.append(StudyParticipant.study_submitted_at.is_(None))
            participant_filters.append(StudyParticipant.skipped_at.is_(None))
            participant_filters.append(sa_not_(started_condition))

        # The role is derived, never stored: a child carries its parent's id, so
        # "parent" is a subquery over the same study. A row that nobody names is
        # neither, and only the unfiltered table shows it.
        if selected_study_is_proxy and user_type == "child":
            participant_filters.append(
                StudyParticipant.proxy_participant_id.is_not(None)
            )
        elif selected_study_is_proxy and user_type == "parent":
            participant_filters.append(
                StudyParticipant.participant_id.in_(
                    select(StudyParticipant.proxy_participant_id).where(
                        StudyParticipant.study_id == selected_study.id,
                        StudyParticipant.proxy_participant_id.is_not(None),
                    )
                )
            )

        count_statement = select(func.count(StudyParticipant.id))
        if diary_status in ("in_progress", "not_started"):
            # Only the start-state filters read the activity subquery.
            count_statement = count_statement.select_from(
                StudyParticipant
            ).outerjoin(
                last_activity_subquery,
                last_activity_subquery.c.participant_id
                == StudyParticipant.participant_id,
            )
        total_participants = (
            session.exec(count_statement.where(*participant_filters)).first() or 0
        )
        total_pages = max(1, -(-total_participants // per_page))
        # A stale bookmark or a shrinking result set must not show an empty table.
        page_number = min(page, total_pages)

        # The download lists one row per invitee: every participant except a
        # proxy study's children, whose ids are refused as credentials. The
        # count has to match the file, and it covers the whole study even when
        # the table is filtered down to nothing.
        invitation_filters = [StudyParticipant.study_id == selected_study.id]
        if selected_study_is_proxy:
            invitation_filters.append(
                StudyParticipant.proxy_participant_id.is_(None)
            )
        invitation_link_total = (
            session.exec(
                select(func.count(StudyParticipant.id)).where(*invitation_filters)
            ).first()
            or 0
        )

        participant_page_rows = session.exec(
            select(StudyParticipant, last_activity_subquery.c.last_activity_at)
            .outerjoin(
                last_activity_subquery,
                last_activity_subquery.c.participant_id
                == StudyParticipant.participant_id,
            )
            .where(*participant_filters)
            # participant_id breaks ties so pages never overlap or skip rows.
            .order_by(
                func.coalesce(
                    last_activity_subquery.c.last_activity_at,
                    StudyParticipant.created_at,
                ).desc(),
                StudyParticipant.participant_id,
            )
            .offset((page_number - 1) * per_page)
            .limit(per_page)
        ).all()

        if total_participants:
            first_row = (page_number - 1) * per_page + 1
            last_row = min(page_number * per_page, total_participants)

        # Load external link tasks and assignments for this study to include
        # tokens in the UI. Inline questionnaires have internal tokens that are
        # deliberately not shown or managed here.
        external_tasks = session.exec(
            select(StudyExternalTask)
            .where(
                StudyExternalTask.study_id == selected_study.id,
                StudyExternalTask.task_type == TASK_TYPE_EXTERNAL_LINK,
            )
            .order_by(StudyExternalTask.task_key)
        ).all()
        external_task_ids = [t.id for t in external_tasks]

        assignments = []
        page_participant_ids = [
            association.participant_id for association, _ in participant_page_rows
        ]
        if external_task_ids and page_participant_ids:
            # Only the tokens for the visible page are needed to render it.
            assignments = session.exec(
                select(StudyExternalTaskAssignment).where(
                    StudyExternalTaskAssignment.external_task_id.in_(external_task_ids),
                    StudyExternalTaskAssignment.participant_id.in_(
                        page_participant_ids
                    ),
                )
            ).all()

        # build lookup: assignments_by_participant[participant_id][task_key] = token
        assignments_by_participant = {}
        if assignments:
            # need mapping from task_id to task_key
            task_id_to_key = {t.id: t.task_key for t in external_tasks}
            for a in assignments:
                pid = a.participant_id
                tk = task_id_to_key.get(a.external_task_id)
                if pid not in assignments_by_participant:
                    assignments_by_participant[pid] = {}
                assignments_by_participant[pid][tk] = a.assigned_token

        # Everything the table shows for this page is fetched in a handful of
        # queries, never per row: activity counts, day coverage and join links.
        activity_counts_by_participant = {}
        if page_participant_ids:
            for participant_id, activity_count in session.exec(
                select(Activity.participant_id, func.count(Activity.id))
                .where(
                    Activity.study_id == selected_study.id,
                    Activity.participant_id.in_(page_participant_ids),
                )
                .group_by(Activity.participant_id)
            ).all():
                activity_counts_by_participant[participant_id] = activity_count

        # Who is a parent is a property of the whole study (a parent's children
        # may be on another page), so one distinct query decides the role
        # column. Same vocabulary as roles_for: parent, child, unlinked.
        proxy_parent_ids = set()
        if selected_study_is_proxy:
            proxy_parent_ids = set(
                session.exec(
                    select(StudyParticipant.proxy_participant_id)
                    .where(
                        StudyParticipant.study_id == selected_study.id,
                        StudyParticipant.proxy_participant_id.is_not(None),
                    )
                    .distinct()
                ).all()
            )

        # How many children each visible parent owns, so the table can explain
        # why a parent's Remove button is unavailable. One grouped query.
        child_counts_by_parent = {}
        if selected_study_is_proxy and page_participant_ids:
            for parent_id, child_count in session.exec(
                select(
                    StudyParticipant.proxy_participant_id,
                    func.count(StudyParticipant.id),
                )
                .where(
                    StudyParticipant.study_id == selected_study.id,
                    StudyParticipant.proxy_participant_id.in_(page_participant_ids),
                )
                .group_by(StudyParticipant.proxy_participant_id)
            ).all():
                child_counts_by_parent[parent_id] = child_count

        study_day_labels = session.exec(
            select(DayLabel).where(DayLabel.study_id == selected_study.id)
        ).all()
        study_timelines = session.exec(
            select(Timeline).where(Timeline.study_id == selected_study.id)
        ).all()
        study_days_count = len(study_day_labels)
        days_meeting_by_participant = _get_days_meeting_min_coverage_bulk(
            session=session,
            study=selected_study,
            participant_ids=page_participant_ids,
            timelines=study_timelines,
            day_labels=study_day_labels,
        )

        for association, last_activity_at in participant_page_rows:
            participant_id = association.participant_id
            days_meeting = days_meeting_by_participant.get(participant_id, set())
            current_participants.append(
                {
                    "id": participant_id,
                    "supplied_participant_id": association.supplied_participant_id,
                    # In a proxy study the parent's row has no proxy link; the
                    # children point at it. Only parents can use a join link.
                    "is_proxy_parent": association.proxy_participant_id is None,
                    "proxy_role": (
                        role_for(association, proxy_parent_ids)
                        if selected_study_is_proxy
                        else None
                    ),
                    "child_count": child_counts_by_parent.get(participant_id, 0),
                    # The per-study join date; participants have no server-wide
                    # record any more.
                    "created_at": association.created_at,
                    "consent_given": association.consent_given,
                    "activity_count": activity_counts_by_participant.get(
                        participant_id, 0
                    ),
                    "study_submitted_at": association.study_submitted_at,
                    "skipped_at": association.skipped_at,
                    "skip_reason_code": association.skip_reason_code,
                    "last_activity_at": last_activity_at,
                    "started": bool(
                        association.study_started_at is not None
                        or last_activity_at is not None
                        or association.instructions_completed
                        or association.instructions_completed_at is not None
                        or association.consent_decided_at is not None
                        or association.consent_given is not None
                    ),
                    "days_meeting_min_coverage": len(days_meeting),
                    "total_days": study_days_count,
                    "all_days_meet_min_coverage": (
                        study_days_count > 0 and len(days_meeting) >= study_days_count
                    ),
                    "study_join_url": _build_frontend_study_join_url(
                        selected_study.name_short, participant_id
                    ),
                    "tokens": assignments_by_participant.get(participant_id, {})
                    if assignments_by_participant
                    else {},
                }
            )

    # Render template manually to avoid Starlette TemplateResponse caching issues with wheel-installed packages.
    # When templates are installed from a wheel, Starlette's TemplateResponse cache fails with "unhashable type: dict".
    context_dict = {
        "request": request,
        "current_admin": current_admin,
        "studies": studies_for_dropdown,
        "selected_study": selected_study,
        "selected_study_is_proxy": selected_study_is_proxy,
        "selected_study_requires_consent": selected_study_requires_consent,
        "selected_study_external_task_keys": [],
        "selected_study_external_task_count": 0,
        "selected_study_assigned_token_count": 0,
        "selected_study_pool_token_count": 0,
        "selected_study_is_open": False,
        "current_participants": current_participants,
        "current_time": utc_now(),
        "participant_query": participant_query,
        "diary_status": diary_status or "all",
        "user_type": user_type or "all",
        "participant_filter": participant,
        "lookup_failed": bool(lookup_failed),
        "page": page_number,
        "per_page": per_page,
        "total_participants": total_participants,
        "total_pages": total_pages,
        "first_row": first_row,
        "last_row": last_row,
        "invitation_link_total": invitation_link_total,
    }
    if selected_study:
        external_tasks = session.exec(
            select(StudyExternalTask)
            .where(
                StudyExternalTask.study_id == selected_study.id,
                StudyExternalTask.task_type == TASK_TYPE_EXTERNAL_LINK,
            )
            .order_by(StudyExternalTask.task_key)
        ).all()
        context_dict["selected_study_external_task_keys"] = [
            t.task_key for t in external_tasks
        ]
        context_dict["selected_study_external_task_count"] = len(external_tasks)

        # Count assigned and pool tokens for mass-delete UI
        ext_task_ids = [t.id for t in external_tasks]
        if ext_task_ids:
            assigned_count = (
                session.exec(
                    select(func.count(StudyExternalTaskAssignment.id)).where(
                        StudyExternalTaskAssignment.external_task_id.in_(ext_task_ids)
                    )
                ).first()
                or 0
            )
        else:
            assigned_count = 0
        pool_count = sum(len(t.tokens or []) for t in external_tasks)
        context_dict["selected_study_assigned_token_count"] = assigned_count
        context_dict["selected_study_pool_token_count"] = pool_count
        context_dict["selected_study_is_open"] = bool(
            selected_study.allow_unlisted_participants
        )
    template = templates.get_template("admin_participant_management.html")
    # The client-side hint and validation use the same text as the server rule.
    if (
        selected_study is not None
        and selected_study.participant_id_policy == PARTICIPANT_ID_POLICY_ALIAS
    ):
        context_dict["participant_id_rule_text"] = (
            "Supplied IDs are trimmed, must not be empty, are at most 255 "
            "characters and must not contain control characters."
        )
    else:
        context_dict["participant_id_rule_text"] = PARTICIPANT_ID_RULE_TEXT
    context_dict["supplied_ids_loose"] = bool(
        selected_study is not None
        and selected_study.participant_id_policy == PARTICIPANT_ID_POLICY_ALIAS
    )
    context_dict["display_name_rule_text"] = DISPLAY_NAME_RULE_TEXT
    context_dict["participant_id_pattern"] = PARTICIPANT_ID_PATTERN
    html_content = template.render(context_dict)
    return HTMLResponse(content=html_content)


@app.post(
    "/api/admin/studies/{study_name_short}/external-tasks",
    name="Create external task",
    status_code=status.HTTP_201_CREATED,
)
async def create_study_external_task(
    study_name_short: str,
    payload: CreateStudyExternalTaskRequest,
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Create an external task definition at runtime.

    The task starts without tokens: a closed study gets its ``by_participant``
    tokens from the existing CSV import, an open study gets its ``open_pool``
    tokens from the pool tools on participant management.
    """
    study = _get_study_or_404(session, study_name_short)

    task_key = payload.task_key.strip()
    existing = session.exec(
        select(StudyExternalTask).where(
            StudyExternalTask.study_id == study.id,
            StudyExternalTask.task_key == task_key,
        )
    ).first()
    if existing:
        raise HTTPException(
            status_code=409,
            detail=(
                f"External task '{task_key}' already exists in study "
                f"'{study.name_short}'"
            ),
        )

    description = (payload.description or "").strip()
    token_group_name: Optional[str] = None
    if payload.task_type == TASK_TYPE_INLINE_QUESTIONNAIRE:
        forbidden_supplied = sorted(
            field
            for field in (
                "outbound_url",
                "token_group_name",
                "callback_token_name",
                "hmac_secret_reference",
                "confirmation_type",
                "allow_self_confirmation",
                "self_confirmation_delay_minutes",
            )
            if field in payload.model_fields_set
        )
        if forbidden_supplied:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Inline questionnaire '{task_key}' does not use "
                    f"{', '.join(forbidden_supplied)}; tokens are generated "
                    "automatically per participant. Remove those fields."
                ),
            )
        external_task_payload = CfgFileExternalTask(
            task_key=task_key,
            task_type=TASK_TYPE_INLINE_QUESTIONNAIRE,
            name={study.default_language: (payload.name or "").strip()},
            description=({study.default_language: description} if description else None),
            task_level=payload.task_level,
            sections=payload.sections,
        )
    else:
        token_group_name = (payload.token_group_name or "token").strip()
        token_group = (
            CfgFileExternalTaskOutboundToken(name=token_group_name, open_pool=[])
            if study.allow_unlisted_participants
            else CfgFileExternalTaskOutboundToken(
                name=token_group_name, by_participant={}
            )
        )
        external_task_payload = CfgFileExternalTask(
            task_key=task_key,
            name={study.default_language: (payload.name or "").strip()},
            description=({study.default_language: description} if description else None),
            outbound_url=(payload.outbound_url or "").strip(),
            confirmation_type=payload.confirmation_type,
            outbound_tokens=[token_group],
            callback_token_name=(payload.callback_token_name or token_group_name).strip(),
            task_level=payload.task_level,
            hmac_secret_reference=(
                payload.hmac_secret_reference.strip()
                if payload.hmac_secret_reference
                else None
            ),
            allow_self_confirmation=payload.allow_self_confirmation,
            self_confirmation_delay_minutes=payload.self_confirmation_delay_minutes,
        )

    participant_ids_in_order = _ordered_study_participant_ids(session, study)
    _require_valid_external_task(study, external_task_payload, participant_ids_in_order)

    row = _add_external_task_row(
        session,
        study.id,
        external_task_payload,
        study.default_language,
        participant_ids_in_order,
    )
    if external_task_payload.task_type == TASK_TYPE_INLINE_QUESTIONNAIRE:
        session.flush()
        ensure_inline_task_assignments(
            session, study, _ordered_external_task_owner_ids(session, study)
        )
    session.commit()
    session.refresh(row)

    logger.info(
        "Admin '%s' created external task '%s' in study '%s'.",
        current_admin,
        row.task_key,
        study.name_short,
    )
    audit_admin_action(
        current_admin,
        f"created external task '{row.task_key}' in study '{study.name_short}'",
    )

    return {
        "task_key": row.task_key,
        "task_type": row.task_type,
        "name": row.name,
        "description": row.description,
        "outbound_url": row.url if row.task_type == TASK_TYPE_EXTERNAL_LINK else None,
        "confirmation_type": row.confirmation_type,
        "task_level": row.task_level,
        "allow_self_confirmation": _external_task_allow_self_confirmation(row),
        "self_confirmation_delay_minutes": (
            _external_task_self_confirmation_delay_minutes(row)
        ),
        "token_group_name": token_group_name,
        "token_mode": (
            "internal"
            if row.task_type == TASK_TYPE_INLINE_QUESTIONNAIRE
            else ("open_pool" if study.allow_unlisted_participants else "by_participant")
        ),
    }


@app.patch(
    "/api/admin/studies/{study_name_short}/external-tasks/{task_key}",
    name="Update external task",
)
async def update_study_external_task(
    study_name_short: str,
    task_key: str,
    payload: UpdateStudyExternalTaskRequest,
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Edit an existing external task definition.

    Only the fields sent in the body change. Task key and token group names are
    immutable, because callback URLs and token assignments reference them.
    """
    study = _get_study_or_404(session, study_name_short)
    row = session.exec(
        select(StudyExternalTask).where(
            StudyExternalTask.study_id == study.id,
            StudyExternalTask.task_key == task_key,
        )
    ).first()
    if not row:
        raise HTTPException(
            status_code=404,
            detail=(
                f"External task '{task_key}' not found in study "
                f"'{study.name_short}'"
            ),
        )

    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(
            status_code=400, detail="At least one field must be provided"
        )

    is_inline = row.task_type == TASK_TYPE_INLINE_QUESTIONNAIRE
    if is_inline:
        forbidden_changed = sorted(
            field
            for field in (
                "outbound_url",
                "confirmation_type",
                "allow_self_confirmation",
                "self_confirmation_delay_minutes",
            )
            if field in changes
        )
        if forbidden_changed:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Inline questionnaire '{task_key}' does not use "
                    f"{', '.join(forbidden_changed)}; those fields apply to "
                    "external link tasks only."
                ),
            )
    elif "sections" in changes:
        raise HTTPException(
            status_code=400,
            detail=(
                f"External task '{task_key}' does not support 'sections'; "
                "the field applies to inline questionnaires only."
            ),
        )

    external_task_payload = _external_task_payload_for_validation(row, study)

    if "name" in changes:
        new_name = (changes["name"] or "").strip()
        if not new_name:
            raise HTTPException(
                status_code=400, detail="External task name must not be empty"
            )
        external_task_payload.name = {
            **external_task_payload.name,
            study.default_language: new_name,
        }
    if "description" in changes:
        new_description = (changes["description"] or "").strip()
        external_task_payload.description = (
            {
                **(external_task_payload.description or {}),
                study.default_language: new_description,
            }
            if new_description
            else None
        )
    if "outbound_url" in changes:
        external_task_payload.outbound_url = (changes["outbound_url"] or "").strip()
    if "confirmation_type" in changes:
        external_task_payload.confirmation_type = changes["confirmation_type"]
    if "task_level" in changes:
        external_task_payload.task_level = changes["task_level"]
    if "allow_self_confirmation" in changes:
        external_task_payload.allow_self_confirmation = changes[
            "allow_self_confirmation"
        ]
    if "self_confirmation_delay_minutes" in changes:
        external_task_payload.self_confirmation_delay_minutes = changes[
            "self_confirmation_delay_minutes"
        ]
    if "sections" in changes:
        external_task_payload.sections = [
            CfgFileInlineQuestionSection.model_validate(section)
            for section in (changes["sections"] or [])
            if isinstance(section, dict)
        ]

    participant_ids_in_order = _ordered_study_participant_ids(session, study)
    _require_valid_external_task(study, external_task_payload, participant_ids_in_order)

    config = dict(row.config) if isinstance(row.config, dict) else {}
    config["name_i18n"] = dict(external_task_payload.name)
    if external_task_payload.description:
        config["description"] = dict(external_task_payload.description)
    else:
        config.pop("description", None)
    config["task_level"] = external_task_payload.task_level
    if is_inline:
        config["task_type"] = TASK_TYPE_INLINE_QUESTIONNAIRE
        config["sections"] = serialize_inline_sections(external_task_payload.sections)
    else:
        config["allow_self_confirmation"] = (
            external_task_payload.allow_self_confirmation
        )
        config["self_confirmation_delay_minutes"] = (
            external_task_payload.self_confirmation_delay_minutes
        )

    row.name = external_task_payload.name.get(study.default_language) or next(
        iter(external_task_payload.name.values())
    )
    row.description = (external_task_payload.description or {}).get(
        study.default_language
    ) or next(iter((external_task_payload.description or {}).values()), None)
    row.url = (
        external_task_payload.outbound_url or ""
        if not is_inline
        else ""
    )
    if not is_inline:
        row.confirmation_type = external_task_payload.confirmation_type
    row.task_level = external_task_payload.task_level
    row.config = config
    row.updated_at = utc_now()
    session.add(row)
    session.commit()
    session.refresh(row)

    changed_fields = ", ".join(sorted(changes))
    logger.info(
        "Admin '%s' updated external task '%s' in study '%s' (%s).",
        current_admin,
        row.task_key,
        study.name_short,
        changed_fields,
    )
    audit_admin_action(
        current_admin,
        "updated external task "
        f"'{row.task_key}' in study '{study.name_short}' ({changed_fields})",
    )

    return {
        "task_key": row.task_key,
        "task_type": row.task_type,
        "name": row.name,
        "description": row.description,
        "outbound_url": row.url if not is_inline else None,
        "confirmation_type": row.confirmation_type,
        "task_level": row.task_level,
        "allow_self_confirmation": _external_task_allow_self_confirmation(row),
        "self_confirmation_delay_minutes": (
            _external_task_self_confirmation_delay_minutes(row)
        ),
    }


@app.delete(
    "/api/admin/studies/{study_name_short}/external-tasks/{task_key}",
    name="Delete external task",
)
async def delete_study_external_task(
    study_name_short: str,
    task_key: str,
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Delete an external task definition and its token assignments.

    There is no database cascade on the assignment table, so the assignments
    are removed explicitly. Pool tokens live on the task row and disappear with
    it.
    """
    study = _get_study_or_404(session, study_name_short)
    row = session.exec(
        select(StudyExternalTask).where(
            StudyExternalTask.study_id == study.id,
            StudyExternalTask.task_key == task_key,
        )
    ).first()
    if not row:
        raise HTTPException(
            status_code=404,
            detail=(
                f"External task '{task_key}' not found in study "
                f"'{study.name_short}'"
            ),
        )

    assignment_rows = session.exec(
        select(StudyExternalTaskAssignment).where(
            StudyExternalTaskAssignment.external_task_id == row.id
        )
    ).all()
    deleted_assignments = len(assignment_rows)
    deleted_confirmed_assignments = sum(1 for a in assignment_rows if a.is_confirmed)
    deleted_pool_tokens = len(row.tokens or [])
    assignment_ids = [assignment.id for assignment in assignment_rows]

    if assignment_ids:
        session.exec(
            delete(StudyInlineTaskResponse).where(
                StudyInlineTaskResponse.assignment_id.in_(assignment_ids)
            )
        )
    session.exec(
        delete(StudyExternalTaskAssignment).where(
            StudyExternalTaskAssignment.external_task_id == row.id
        )
    )
    session.delete(row)
    session.commit()

    logger.info(
        "Admin '%s' deleted external task '%s' in study '%s' "
        "(assignments=%s, confirmed=%s, pool_tokens=%s).",
        current_admin,
        task_key,
        study.name_short,
        deleted_assignments,
        deleted_confirmed_assignments,
        deleted_pool_tokens,
    )
    audit_admin_action(
        current_admin,
        "deleted external task "
        f"'{task_key}' in study '{study.name_short}' "
        f"(assignments={deleted_assignments}, "
        f"confirmed={deleted_confirmed_assignments}, "
        f"pool_tokens={deleted_pool_tokens})",
    )

    return {
        "task_key": task_key,
        "deleted_assignments": deleted_assignments,
        "deleted_confirmed_assignments": deleted_confirmed_assignments,
        "deleted_pool_tokens": deleted_pool_tokens,
    }


@app.post(
    "/api/admin/studies/{study_name_short}/import-external-tokens",
    name="Import external task tokens for participants",
)
async def import_external_task_tokens(
    study_name_short: str,
    file: UploadFile = File(...),
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Import a CSV with header `pid` plus one column per external task `task_key`.

    CSV must include header row. For each row, a participant will be created if
    missing and associated with the study; for each task column the token will be
    upserted into `study_external_task_assignments` (existing assignments will be
    replaced).
    """
    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()
    if not study:
        raise HTTPException(
            status_code=404, detail=f"Study '{study_name_short}' not found"
        )

    external_tasks = session.exec(
        select(StudyExternalTask)
        .where(
            StudyExternalTask.study_id == study.id,
            StudyExternalTask.task_type == TASK_TYPE_EXTERNAL_LINK,
        )
        .order_by(StudyExternalTask.task_key)
    ).all()
    task_keys = [t.task_key for t in external_tasks]

    if not task_keys:
        raise HTTPException(
            status_code=400, detail="Study has no external tasks configured"
        )

    # Read CSV
    try:
        raw = await file.read()
        text = raw.decode("utf-8-sig")
    except Exception as e:
        raise HTTPException(
            status_code=400, detail=f"Failed to read uploaded file: {e}"
        )

    reader = csv.DictReader(StringIO(text))
    headers = [h for h in reader.fieldnames or []]
    required_headers = ["pid"] + task_keys
    missing = [h for h in required_headers if h not in headers]
    if missing:
        raise HTTPException(
            status_code=400,
            detail=f"Missing required CSV columns: {missing}. Required: {required_headers}",
        )

    # Track summary (participants are per study now, so "created" means
    # "newly assigned to this study")
    participants_assigned = 0
    participants_already_assigned = 0
    assignments_created = 0
    assignments_updated = 0
    assignment_skipped_same = 0
    errors: List[str] = []

    # Preload mappings
    tasks_by_key = {t.task_key: t for t in external_tasks}
    proxy_study = is_proxy_study(study)

    for lineno, row in enumerate(reader, start=2):
        pid = (row.get("pid") or "").strip()
        if not pid:
            errors.append(f"Line {lineno}: empty pid")
            continue
        try:
            require_valid_participant_id(pid, source="participant id")
        except HTTPException as error:
            errors.append(f"Line {lineno}: {error.detail}")
            continue

        # Ensure the study association exists. In a proxy study the roster is
        # the only way rows (and parent/child links) are created, and only the
        # parent signs in, so a token import may neither create nor target a
        # child row.
        assoc = session.exec(
            select(StudyParticipant).where(
                StudyParticipant.study_id == study.id,
                StudyParticipant.participant_id == pid,
            )
        ).first()
        if assoc:
            if proxy_study and assoc.proxy_participant_id is not None:
                errors.append(
                    f"Line {lineno}: '{pid}' is a child in this proxy study; "
                    "assign tokens to the parent instead."
                )
                continue
            participants_already_assigned += 1
        else:
            if proxy_study:
                errors.append(
                    f"Line {lineno}: participant '{pid}' is not in the proxy "
                    "roster; import the roster before assigning tokens."
                )
                continue
            session.add(StudyParticipant(study_id=study.id, participant_id=pid))
            participants_assigned += 1

        # handle each task column
        for key in task_keys:
            token = (row.get(key) or "").strip()
            if token == "":
                # record but skip empty tokens
                errors.append(
                    f"Line {lineno}: empty token for task '{key}' and pid '{pid}'"
                )
                continue

            task = tasks_by_key.get(key)
            if not task:
                errors.append(f"Line {lineno}: unknown task key '{key}'")
                continue

            # check for token collision (same token already assigned to other participant)
            collision = session.exec(
                select(StudyExternalTaskAssignment).where(
                    StudyExternalTaskAssignment.external_task_id == task.id,
                    StudyExternalTaskAssignment.assigned_token == token,
                )
            ).first()
            if collision and collision.participant_id != pid:
                errors.append(
                    f"Line {lineno}: token '{token}' for task '{key}' already assigned to participant '{collision.participant_id}'"
                )
                continue

            # upsert assignment
            assignment = session.exec(
                select(StudyExternalTaskAssignment).where(
                    StudyExternalTaskAssignment.external_task_id == task.id,
                    StudyExternalTaskAssignment.participant_id == pid,
                )
            ).first()

            if assignment:
                if assignment.assigned_token != token:
                    assignment.assigned_token = token
                    assignments_updated += 1
                else:
                    assignment_skipped_same += 1
            else:
                session.add(
                    StudyExternalTaskAssignment(
                        external_task_id=task.id,
                        participant_id=pid,
                        assigned_token=token,
                    )
                )
                assignments_created += 1

    ensure_inline_task_assignments(
        session, study, _ordered_external_task_owner_ids(session, study)
    )
    try:
        session.commit()
    except Exception as e:
        session.rollback()
        raise HTTPException(status_code=500, detail=f"Database commit failed: {e}")

    audit_admin_action(
        current_admin,
        f"imported external task tokens for study '{study_name_short}' from file {file.filename}: participants_assigned={participants_assigned}, assignments_created={assignments_created}, assignments_updated={assignments_updated}",
    )

    return {
        "ok": True,
        "summary": {
            "participants_assigned": participants_assigned,
            "participants_already_assigned": participants_already_assigned,
            "assignments_created": assignments_created,
            "assignments_updated": assignments_updated,
            "assignment_skipped_same": assignment_skipped_same,
        },
        "errors": errors,
    }


@app.post(
    "/api/admin/studies/{study_name_short}/import-pool-tokens",
    name="Import pool tokens for open study",
)
async def import_pool_tokens(
    study_name_short: str,
    file: UploadFile = File(...),
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Import a CSV with task_key columns into the token pool (no pid column).

    CSV must include header row with one column per external task `task_key`.
    Each row adds one token per task column to that task's token pool.
    Empty cells in a row are skipped for that task.
    """
    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()
    if not study:
        raise HTTPException(
            status_code=404, detail=f"Study '{study_name_short}' not found"
        )

    external_tasks = session.exec(
        select(StudyExternalTask)
        .where(
            StudyExternalTask.study_id == study.id,
            StudyExternalTask.task_type == TASK_TYPE_EXTERNAL_LINK,
        )
        .order_by(StudyExternalTask.task_key)
    ).all()
    task_keys = [t.task_key for t in external_tasks]

    if not task_keys:
        raise HTTPException(
            status_code=400, detail="Study has no external tasks configured"
        )

    # Read CSV
    try:
        raw = await file.read()
        text = raw.decode("utf-8-sig")
    except Exception as e:
        raise HTTPException(
            status_code=400, detail=f"Failed to read uploaded file: {e}"
        )

    reader = csv.DictReader(StringIO(text))
    headers = [h for h in reader.fieldnames or []]
    missing = [h for h in task_keys if h not in headers]
    if missing:
        raise HTTPException(
            status_code=400,
            detail=f"Missing required CSV columns: {missing}. Required: {task_keys}",
        )

    if "pid" in headers:
        raise HTTPException(
            status_code=400,
            detail="CSV must not contain a 'pid' column. For assigned tokens use the closed-study import.",
        )

    tasks_by_key = {t.task_key: t for t in external_tasks}
    tokens_added = 0
    duplicates_skipped = 0
    errors: List[str] = []

    for lineno, row in enumerate(reader, start=2):
        for key in task_keys:
            token = (row.get(key) or "").strip()
            if token == "":
                continue  # skip empty cells

            task = tasks_by_key.get(key)
            if not task:
                errors.append(f"Line {lineno}: unknown task key '{key}'")
                continue

            existing_set = set(task.tokens or [])
            if token in existing_set:
                duplicates_skipped += 1
                continue

            task.tokens = (task.tokens or []) + [token]
            tokens_added += 1

    try:
        session.commit()
    except Exception as e:
        session.rollback()
        raise HTTPException(status_code=500, detail=f"Database commit failed: {e}")

    audit_admin_action(
        current_admin,
        f"imported pool tokens for study '{study_name_short}' from file {file.filename}: tokens_added={tokens_added}, duplicates_skipped={duplicates_skipped}",
    )

    return {
        "ok": True,
        "summary": {
            "tokens_added": tokens_added,
            "duplicates_skipped": duplicates_skipped,
        },
        "errors": errors,
    }


TOKEN_ALPHABET = string.ascii_letters + string.digits
TOKEN_LENGTH = 20


def _generate_token() -> str:
    """Generate a random alphanumeric token of TOKEN_LENGTH characters."""
    return "".join(secrets.choice(TOKEN_ALPHABET) for _ in range(TOKEN_LENGTH))


@app.post(
    "/api/admin/studies/{study_name_short}/generate-tokens",
    name="Generate missing external task tokens",
)
async def generate_external_task_tokens(
    study_name_short: str,
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Generate random tokens for all task owners missing an assignment.

    For each external task in the study, iterates over the token-owning
    participants in order and generates a new unique token for each one that does
    not yet have an assignment for that task. A proxy study has one task set per
    parent, so children are never included. Tokens are appended to the task's
    token pool and individual assignment records are created.
    """
    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()
    if not study:
        raise HTTPException(
            status_code=404, detail=f"Study '{study_name_short}' not found"
        )

    external_tasks = session.exec(
        select(StudyExternalTask)
        .where(
            StudyExternalTask.study_id == study.id,
            StudyExternalTask.task_type == TASK_TYPE_EXTERNAL_LINK,
        )
        .order_by(StudyExternalTask.task_key)
    ).all()
    if not external_tasks:
        raise HTTPException(
            status_code=400,
            detail=f"Study '{study_name_short}' has no external tasks configured",
        )

    # Note: select(StudyParticipant.participant_id) returns scalar values
    # (strings), not Row objects. Iterating directly yields participant_id strings.
    # A proxy study has one task set per parent: children never hold tokens.
    participant_query = select(StudyParticipant.participant_id).where(
        StudyParticipant.study_id == study.id
    )
    if is_proxy_study(study):
        participant_query = participant_query.where(
            StudyParticipant.proxy_participant_id.is_(None)
        )
    participant_ids_in_order = list(
        dict.fromkeys(
            session.exec(participant_query.order_by(StudyParticipant.id)).all()
        )
    )

    if not participant_ids_in_order:
        return {
            "ok": True,
            "summary": {
                "participants_in_study": 0,
                "tokens_generated": 0,
                "tokens_skipped_existing": 0,
                "tasks": [],
            },
        }

    tasks_summary = []
    total_generated = 0
    total_skipped = 0

    for task in external_tasks:
        existing_assignments = session.exec(
            select(StudyExternalTaskAssignment).where(
                StudyExternalTaskAssignment.external_task_id == task.id
            )
        ).all()
        assigned_participants: set[str] = {
            a.participant_id for a in existing_assignments
        }

        generated_for_task = 0
        skipped_for_task = 0

        for pid in participant_ids_in_order:
            if pid in assigned_participants:
                skipped_for_task += 1
                continue

            # Generate a unique token that doesn't collide with any existing one
            # for this task
            existing_tokens = {a.assigned_token for a in existing_assignments}
            existing_tokens.update(set(task.tokens or []))
            for _ in range(100):
                token = _generate_token()
                if token not in existing_tokens:
                    break
            else:
                raise HTTPException(
                    status_code=500,
                    detail="Failed to generate a unique token after 100 attempts",
                )

            # Add to token pool
            task.tokens = (task.tokens or []) + [token]

            # Create assignment
            session.add(
                StudyExternalTaskAssignment(
                    external_task_id=task.id,
                    participant_id=pid,
                    assigned_token=token,
                    assignment_order=len(existing_assignments) + generated_for_task,
                )
            )
            # Track newly added participants so duplicates in the input list
            # are also skipped
            assigned_participants.add(pid)
            generated_for_task += 1

        tasks_summary.append(
            {
                "task_key": task.task_key,
                "tokens_generated": generated_for_task,
                "tokens_skipped_existing": skipped_for_task,
            }
        )
        total_generated += generated_for_task
        total_skipped += skipped_for_task

    try:
        session.commit()
    except Exception as e:
        session.rollback()
        raise HTTPException(status_code=500, detail=f"Database commit failed: {e}")

    audit_admin_action(
        current_admin,
        f"generated external task tokens for study '{study_name_short}': "
        f"{total_generated} new tokens, {total_skipped} existing skipped",
    )

    return {
        "ok": True,
        "summary": {
            "participants_in_study": len(participant_ids_in_order),
            "tokens_generated": total_generated,
            "tokens_skipped_existing": total_skipped,
            "tasks": tasks_summary,
        },
    }


class PoolTokenAddPayload(BaseModel):
    tokens: List[str] = Field(min_length=1)


class PoolTokenGeneratePayload(BaseModel):
    count: int = Field(ge=1, le=10000)


@app.post(
    "/api/admin/studies/{study_name_short}/external-tasks/{task_key}/pool/add-tokens",
    name="Add tokens to open-study token pool",
)
async def add_pool_tokens(
    study_name_short: str,
    task_key: str,
    payload: PoolTokenAddPayload,
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Add tokens to the open pool for an external task in an open study."""
    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()
    if not study:
        raise HTTPException(
            status_code=404, detail=f"Study '{study_name_short}' not found"
        )

    external_task = session.exec(
        select(StudyExternalTask).where(
            StudyExternalTask.study_id == study.id,
            StudyExternalTask.task_key == task_key,
        )
    ).first()
    if not external_task:
        raise HTTPException(
            status_code=404,
            detail=f"External task '{task_key}' not found in study '{study_name_short}'",
        )
    _require_external_link_task(external_task)

    # Validate tokens: non-empty strings, no duplicates within the new batch
    new_tokens = [t.strip() for t in payload.tokens if t and t.strip()]
    if len(new_tokens) != len(payload.tokens):
        raise HTTPException(
            status_code=400,
            detail="All tokens must be non-empty strings",
        )
    if len(set(new_tokens)) != len(new_tokens):
        raise HTTPException(
            status_code=400,
            detail="Duplicate tokens in the provided list",
        )

    # Check for collisions with existing pool tokens
    existing_set = set(external_task.tokens or [])
    collisions = [t for t in new_tokens if t in existing_set]
    if collisions:
        raise HTTPException(
            status_code=409,
            detail=f"Tokens already exist in pool: {collisions[:5]}{'...' if len(collisions) > 5 else ''}",
        )

    external_task.tokens = (external_task.tokens or []) + new_tokens
    external_task.updated_at = utc_now()
    session.add(external_task)
    session.commit()

    audit_admin_action(
        current_admin,
        f"added {len(new_tokens)} pool tokens to task '{task_key}' in study '{study_name_short}'",
    )

    return {
        "ok": True,
        "summary": {
            "task_key": task_key,
            "tokens_added": len(new_tokens),
            "pool_total": len(external_task.tokens),
        },
    }


@app.post(
    "/api/admin/studies/{study_name_short}/external-tasks/{task_key}/pool/generate",
    name="Generate random tokens for open-study token pool",
)
async def generate_pool_tokens_for_task(
    study_name_short: str,
    task_key: str,
    payload: PoolTokenGeneratePayload,
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Generate random tokens and add them to the open pool for an external task."""
    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()
    if not study:
        raise HTTPException(
            status_code=404, detail=f"Study '{study_name_short}' not found"
        )

    external_task = session.exec(
        select(StudyExternalTask).where(
            StudyExternalTask.study_id == study.id,
            StudyExternalTask.task_key == task_key,
        )
    ).first()
    if not external_task:
        raise HTTPException(
            status_code=404,
            detail=f"External task '{task_key}' not found in study '{study_name_short}'",
        )
    _require_external_link_task(external_task)

    existing_set = set(external_task.tokens or [])
    generated: list[str] = []
    for _ in range(payload.count):
        for _ in range(100):
            token = _generate_token()
            if token not in existing_set:
                break
        else:
            raise HTTPException(
                status_code=500,
                detail="Failed to generate a unique token after 100 attempts",
            )
        existing_set.add(token)
        generated.append(token)

    external_task.tokens = (external_task.tokens or []) + generated
    external_task.updated_at = utc_now()
    session.add(external_task)
    session.commit()

    audit_admin_action(
        current_admin,
        f"generated {len(generated)} pool tokens for task '{task_key}' in study '{study_name_short}'",
    )

    return {
        "ok": True,
        "summary": {
            "task_key": task_key,
            "tokens_generated": len(generated),
            "pool_total": len(external_task.tokens),
        },
    }


@app.get(
    "/api/admin/studies/{study_name_short}/external-tasks/{task_key}/pool/status",
    name="Get token pool status",
)
async def get_pool_status(
    study_name_short: str,
    task_key: str,
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Get the current status of the token pool for an external task."""
    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()
    if not study:
        raise HTTPException(
            status_code=404, detail=f"Study '{study_name_short}' not found"
        )

    external_task = session.exec(
        select(StudyExternalTask).where(
            StudyExternalTask.study_id == study.id,
            StudyExternalTask.task_key == task_key,
        )
    ).first()
    if not external_task:
        raise HTTPException(
            status_code=404,
            detail=f"External task '{task_key}' not found in study '{study_name_short}'",
        )
    _require_external_link_task(external_task)

    total_pool = len(external_task.tokens or [])
    claimed = session.exec(
        select(func.count()).where(
            StudyExternalTaskAssignment.external_task_id == external_task.id
        )
    ).one()
    confirmed = session.exec(
        select(func.count()).where(
            StudyExternalTaskAssignment.external_task_id == external_task.id,
            StudyExternalTaskAssignment.is_confirmed,
        )
    ).one()

    return {
        "ok": True,
        "task_key": task_key,
        "pool_total": total_pool,
        "pool_claimed": claimed,
        "pool_confirmed": confirmed,
        "pool_available": total_pool - claimed,
    }


@app.get(
    "/api/admin/studies/{study_name_short}/export-tokens",
    name="Export participants and tokens",
)
async def export_tokens(
    study_name_short: str,
    format: ExportFormat = Query(
        "csv", description="Delimited-text format: 'csv' or 'tsv'"
    ),
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Export participants and their external-task tokens as a table.

    For studies with external tasks: returns a table with header `pid` and one
    column per external task (labeled by task_key). For studies without external
    tasks: returns a single-column table with just `pid`. A proxy study exports
    its parents, because children never hold a task set of their own.

    @param study_name_short Short name of the study to export.
    @param format Delimited-text format, `csv` (default) or `tsv`.
    @param current_admin Authenticated admin username from Basic Auth dependency.
    @param session Database session dependency.
    """
    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()
    if not study:
        raise HTTPException(
            status_code=404, detail=f"Study '{study_name_short}' not found"
        )

    external_tasks = session.exec(
        select(StudyExternalTask)
        .where(
            StudyExternalTask.study_id == study.id,
            StudyExternalTask.task_type == TASK_TYPE_EXTERNAL_LINK,
        )
        .order_by(StudyExternalTask.task_key)
    ).all()
    task_keys = [t.task_key for t in external_tasks]

    participants_query = select(StudyParticipant).where(
        StudyParticipant.study_id == study.id
    )
    if is_proxy_study(study):
        participants_query = participants_query.where(
            StudyParticipant.proxy_participant_id.is_(None)
        )
    participants = session.exec(
        participants_query.order_by(StudyParticipant.id)
    ).all()

    # Build token lookup: (task_key, participant_id) -> token
    token_lookup: dict[tuple[str, str], str] = {}
    if task_keys:
        task_ids = [t.id for t in external_tasks]
        assignments = session.exec(
            select(StudyExternalTaskAssignment).where(
                StudyExternalTaskAssignment.external_task_id.in_(task_ids)
            )
        ).all()
        task_key_by_id = {t.id: t.task_key for t in external_tasks}
        for a in assignments:
            key = task_key_by_id.get(a.external_task_id)
            if key:
                token_lookup[(key, a.participant_id)] = a.assigned_token

    rows = [
        [p.participant_id]
        + [token_lookup.get((key, p.participant_id), "") for key in task_keys]
        for p in participants
    ]

    audit_admin_action(
        current_admin,
        f"exported participant tokens {format.upper()} for study "
        f"'{study_name_short}' ({len(participants)} participants, "
        f"{len(task_keys)} task columns)",
    )

    return tabular_export(
        ["pid"] + task_keys,
        rows,
        filename_base=f"{study_name_short}_participants_tokens",
        format=format,
        utf8_bom=True,
    )


@app.get(
    "/api/admin/studies/{study_name_short}/export-invitation-links",
    name="Export participant invitation links",
)
async def export_participant_invitation_links(
    study_name_short: str,
    format: ExportFormat = Query(
        "csv", description="Delimited-text format: 'csv' or 'tsv'"
    ),
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Export one row per participant with both identities and the invite link.

    The whole list is returned in one file, unpaginated: the recipients are a
    mailing list, so a partial download would silently drop invitees.

    The link is the participant's access credential for a closed study, so the
    response is marked ``no-store`` and the download is audited. The supplied id
    and the app key travel beside it: the first is what a human recognises, the
    second is what the link contains and what the admin interface can filter on.
    Consent state and external task tokens belong to different exports.

    @param study_name_short Short name of the study to export.
    @param format Delimited-text format, `csv` (default) or `tsv`.
    @param current_admin Authenticated admin username from Basic Auth dependency.
    @param session Database session dependency.
    @returns A download with columns `supplied_participant_id`,
        `participant_id` and `invitation_link`.
    """
    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()
    if not study:
        raise HTTPException(
            status_code=404, detail=f"Study '{study_name_short}' not found"
        )

    participants = session.exec(
        select(StudyParticipant)
        .where(StudyParticipant.study_id == study.id)
        .order_by(StudyParticipant.participant_id)
    ).all()

    build_invitation_link = _build_frontend_study_join_url
    roles = roles_for(participants, study)
    # A child's id is not a credential: it is refused by every participant
    # endpoint, so a link for it would only look like one (decision 5, §8.3).
    invitees = [
        participant
        for participant in participants
        if roles.get(participant.participant_id) != "child"
    ]

    # Written explicitly instead of via export_csv(), which sorts column names
    # and would put the link before the pid.
    rows = [
        [
            participant.supplied_participant_id or participant.participant_id,
            participant.participant_id,
            build_invitation_link(study.name_short, participant.participant_id),
        ]
        for participant in invitees
    ]

    audit_admin_action(
        current_admin,
        f"exported participant invitation links {format.upper()} for study "
        f"'{study_name_short}' ({len(participants)} participants)",
    )

    return tabular_export(
        ["supplied_participant_id", "participant_id", "invitation_link"],
        rows,
        filename_base=f"{study_name_short}_invitation_links",
        format=format,
        # The pid links are participant credentials; never let them be cached.
        no_store=True,
        utf8_bom=True,
    )


class GeneratePoolTokensRequest(BaseModel):
    count: int = Field(gt=0, le=10000)


@app.post(
    "/api/admin/studies/{study_name_short}/generate-pool-tokens",
    name="Generate pool tokens for open study",
)
async def generate_pool_tokens_for_study(
    study_name_short: str,
    payload: GeneratePoolTokensRequest,
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Generate N tokens for each external task's pool in an open study."""
    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()
    if not study:
        raise HTTPException(
            status_code=404, detail=f"Study '{study_name_short}' not found"
        )

    external_tasks = session.exec(
        select(StudyExternalTask)
        .where(
            StudyExternalTask.study_id == study.id,
            StudyExternalTask.task_type == TASK_TYPE_EXTERNAL_LINK,
        )
        .order_by(StudyExternalTask.task_key)
    ).all()
    if not external_tasks:
        raise HTTPException(
            status_code=400,
            detail=f"Study '{study_name_short}' has no external tasks configured",
        )

    total_generated = 0
    tasks_summary = []
    for task in external_tasks:
        existing_set = set(task.tokens or [])
        generated = 0
        for _ in range(payload.count):
            for _ in range(100):
                token = _generate_token()
                if token not in existing_set:
                    break
            else:
                raise HTTPException(
                    status_code=500,
                    detail="Failed to generate a unique token after 100 attempts",
                )
            existing_set.add(token)
            task.tokens = (task.tokens or []) + [token]
            generated += 1
        total_generated += generated
        tasks_summary.append({"task_key": task.task_key, "tokens_generated": generated})

    session.commit()
    logger.info(
        "Admin '%s' generated %s pool tokens across %s tasks for study '%s'",
        current_admin,
        total_generated,
        len(external_tasks),
        study_name_short,
    )
    audit_admin_action(
        current_admin,
        f"generated {total_generated} pool tokens for study '{study_name_short}'",
    )
    return {
        "ok": True,
        "summary": {
            "total_generated": total_generated,
            "tasks": tasks_summary,
        },
    }


@app.get(
    "/api/admin/studies/{study_name_short}/export-pool-tokens",
    name="Export pool tokens",
)
async def export_pool_tokens(
    study_name_short: str,
    format: ExportFormat = Query(
        "csv", description="Delimited-text format: 'csv' or 'tsv'"
    ),
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Export pool tokens as a table (no pid column — pool tokens are unassigned).

    Returns one column per external task (labeled by task_key). Each row contains
    one token per task column, aligned by index. Shorter pools are padded with
    empty cells.

    @param study_name_short Short name of the study to export.
    @param format Delimited-text format, `csv` (default) or `tsv`.
    @param current_admin Authenticated admin username from Basic Auth dependency.
    @param session Database session dependency.
    """
    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()
    if not study:
        raise HTTPException(
            status_code=404, detail=f"Study '{study_name_short}' not found"
        )

    external_tasks = session.exec(
        select(StudyExternalTask)
        .where(
            StudyExternalTask.study_id == study.id,
            StudyExternalTask.task_type == TASK_TYPE_EXTERNAL_LINK,
        )
        .order_by(StudyExternalTask.task_key)
    ).all()

    task_keys = [t.task_key for t in external_tasks]
    task_pools = [t.tokens or [] for t in external_tasks]

    # Determine the longest pool
    max_rows = max((len(pool) for pool in task_pools), default=0)
    rows = [
        [
            task_pools[j][i] if i < len(task_pools[j]) else ""
            for j in range(len(task_pools))
        ]
        for i in range(max_rows)
    ]

    audit_admin_action(
        current_admin,
        f"exported pool tokens {format.upper()} for study '{study_name_short}' "
        f"({len(task_keys)} task columns, up to {max_rows} rows)",
    )

    return tabular_export(
        task_keys,
        rows,
        filename_base=f"{study_name_short}_pool_tokens",
        format=format,
        utf8_bom=True,
    )


@app.get("/admin/tools", name="Admin Tools Page", response_class=HTMLResponse)
async def admin_tools(
    request: Request,
    identity: AdminIdentity = Depends(require_admin_identity),
    current_admin: str = Depends(verify_admin),
):
    """Render a small admin tools page with utilities for integration tasks.

    Uses direct Jinja rendering to avoid TemplateResponse caching issues when the package is
    installed from a wheel (Starlette/Jinja template cache bug). Super admins also get the
    tail of TRAC's own application event log; scientists never receive its content.
    """
    logger.info("Admin '%s' accessed the admin tools page.", current_admin)
    audit_admin_action(current_admin, "opened admin tools page")

    is_super_admin = identity.is_super_admin
    app_log_path = None
    app_log_lines: List[str] = []
    app_log_error = None
    audit_log_path = None
    audit_log_lines: List[str] = []
    audit_log_error = None
    if is_super_admin:
        app_log_path_obj = get_app_log_path()
        app_log_path = str(app_log_path_obj)
        try:
            app_log_lines = read_log_tail(
                app_log_path_obj, max_lines=APP_LOG_TAIL_LINES
            )
        except FileNotFoundError:
            app_log_error = "The application event log file does not exist yet."
        except OSError as error:
            app_log_error = (
                f"Could not read the application event log: {error.strerror or error}."
            )

        audit_log_path_obj = get_admin_audit_log_path()
        audit_log_path = str(audit_log_path_obj)
        try:
            audit_log_lines = read_log_tail(
                audit_log_path_obj, max_lines=APP_LOG_TAIL_LINES
            )
        except FileNotFoundError:
            audit_log_error = "The admin audit log file does not exist yet."
        except OSError as error:
            audit_log_error = (
                f"Could not read the admin audit log: {error.strerror or error}."
            )

    context_dict = {
        "request": request,
        "current_admin": current_admin,
        "current_time": utc_now(),
        "frontend_url": settings.frontend_url,
        "frontend_check": peek_frontend_check(settings.frontend_url),
        "is_super_admin": is_super_admin,
        "app_log_path": app_log_path,
        "app_log_lines": app_log_lines,
        "app_log_error": app_log_error,
        "audit_log_path": audit_log_path,
        "audit_log_lines": audit_log_lines,
        "audit_log_error": audit_log_error,
        "log_tail_lines": APP_LOG_TAIL_LINES,
    }
    template = templates.get_template("admin_tools.html")
    html_content = template.render(context_dict)
    return HTMLResponse(content=html_content)


@app.post(
    "/admin/tools/frontend-check",
    name="Admin Frontend Check Page",
    response_class=HTMLResponse,
)
async def admin_frontend_check(
    request: Request,
    current_admin: str = Depends(verify_admin),
):
    """Fetch the served participant app and report whether it can start.

    This is the explicit version of the cached check the overview shows: it
    always runs, and it names every file it looked at.
    """
    logger.info("Admin '%s' ran the frontend check.", current_admin)
    audit_admin_action(current_admin, "ran the participant frontend check")

    result = await get_frontend_check(settings.frontend_url, force=True, timeout=5.0)
    context_dict = {
        "request": request,
        "current_admin": current_admin,
        "current_time": utc_now(),
        "frontend_url": settings.frontend_url,
        "result": result,
    }
    template = templates.get_template("admin_frontend_check.html")
    html_content = template.render(context_dict)
    return HTMLResponse(content=html_content)


@app.get(
    "/admin/file-validation",
    name="Admin Study Setup Page",
    response_class=HTMLResponse,
)
async def admin_file_validation(
    request: Request,
    current_admin: str = Depends(verify_admin),
):
    """Render admin study setup utilities page."""
    logger.info("Admin '%s' accessed the admin study setup page.", current_admin)
    audit_admin_action(current_admin, "opened admin study setup page")

    context_dict = {
        "request": request,
        "current_admin": current_admin,
        "current_time": utc_now(),
        "study_name_short_pattern": STUDY_NAME_SHORT_PATTERN,
        "study_name_short_max_length": STUDY_NAME_SHORT_MAX_LENGTH,
        "study_name_short_rule_text": STUDY_NAME_SHORT_RULE_TEXT,
    }
    template = templates.get_template("admin_file_validation.html")
    html_content = template.render(context_dict)
    return HTMLResponse(content=html_content)


@app.post("/api/admin/validate/files")
async def validate_files_in_memory(
    mode: str = Form(...),
    default_language: Optional[str] = Form(None),
    supported_languages_csv: Optional[str] = Form(None),
    activities_language_map: Optional[str] = Form(None),
    full_study_name_short: Optional[str] = Form(None),
    study_name_short_override: Optional[str] = Form(None),
    activities_file: Optional[UploadFile] = File(None),
    activities_files: List[UploadFile] = File(default_factory=list),
    studies_config_file: Optional[UploadFile] = File(None),
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Validate uploaded config files in-memory without writing to disk.

    Modes:
    - single_activities: one activities JSON file
    - activities_multilang: several activities files + language config
    - full_study: studies_config (one or more studies) + activities files
    - full_study_embedded: one studies_config (one or more studies) with embedded activities_json_data

    ``study_name_short_override`` replaces only the selected study's
    ``name_short`` after selection, so the review panel can resolve a collision
    without requiring a new upload.
    """
    allowed_modes = {
        "single_activities",
        "activities_multilang",
        "full_study",
        "full_study_embedded",
    }
    if mode not in allowed_modes:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported mode '{mode}'. Allowed: {sorted(allowed_modes)}",
        )

    try:
        if mode == "single_activities":
            if activities_file is None:
                raise ValueError(
                    "single_activities mode requires one activities file upload"
                )
            activities_json = await _parse_json_upload(
                activities_file, "activities file"
            )
            parsed = ActivitiesConfig(**activities_json)

            timeline_count = len(parsed.timeline)
            category_count = sum(
                len(timeline_cfg.categories)
                for timeline_cfg in parsed.timeline.values()
            )
            activity_count = len(get_all_activity_codes(parsed))

            audit_admin_action(
                current_admin,
                f"validated single activities file '{activities_file.filename}' successfully",
            )
            return {
                "ok": True,
                "mode": mode,
                "summary": {
                    "timeline_count": timeline_count,
                    "category_count": category_count,
                    "activity_count": activity_count,
                },
                "errors": [],
            }

        if mode == "activities_multilang":
            supported_languages = _normalize_languages(
                (supported_languages_csv or "").split(",")
            )
            if not supported_languages:
                raise ValueError(
                    "activities_multilang mode requires supported languages (comma-separated)"
                )

            normalized_default_language = _normalize_language_code(default_language)
            if not normalized_default_language:
                raise ValueError(
                    "activities_multilang mode requires a valid default language"
                )
            if normalized_default_language not in supported_languages:
                raise ValueError(
                    "default_language must be included in supported languages"
                )

            activities_by_lang = await _parse_activities_uploads_by_language(
                activities_files=activities_files,
                explicit_map_json=activities_language_map,
            )

            multilang_validated = _validate_activities_multilang_in_memory(
                activities_by_lang=activities_by_lang,
                supported_languages=supported_languages,
                default_language=normalized_default_language,
            )

            audit_admin_action(
                current_admin,
                "validated multilingual activities file set successfully",
            )
            return {
                "ok": True,
                "mode": mode,
                "summary": {
                    "languages": supported_languages,
                    "default_language": normalized_default_language,
                    "uploaded_languages": sorted(activities_by_lang.keys()),
                    "timeline_count": multilang_validated["timeline_count"],
                    "category_count": multilang_validated["category_count"],
                    "activity_count": multilang_validated["activity_count"],
                    "per_language_stats": multilang_validated["per_language_stats"],
                },
                "errors": [],
            }

        if mode in {"full_study", "full_study_embedded"}:
            if studies_config_file is None:
                raise ValueError(f"{mode} mode requires a studies_config file upload")

            studies_config_json = await _parse_json_upload(
                studies_config_file,
                "studies_config file",
            )
            (
                study,
                available_studies,
                selection_required,
            ) = _extract_study_from_studies_config_for_validation(
                studies_config_json,
                selected_study_name_short=full_study_name_short,
            )

            if selection_required:
                return {
                    "ok": False,
                    "mode": mode,
                    "summary": {
                        "selection_required": True,
                        "available_studies": sorted(available_studies),
                    },
                    "errors": [
                        {
                            "message": (
                                "Uploaded studies_config contains multiple studies. "
                                "Select one study_name_short and validate again."
                            ),
                            "path": "studies",
                            "type": "selection_required",
                        }
                    ],
                }

            # The studies_config upload has already been read once to decide whether
            # selection is required. Rewind before passing it to the shared parser.
            await studies_config_file.seek(0)

            if mode == "full_study":
                (
                    import_study_payload,
                    validated,
                    available_studies,
                ) = await _prepare_full_study_import_from_uploads(
                    studies_config_file=studies_config_file,
                    activities_files=activities_files,
                    activities_language_map=activities_language_map,
                    full_study_name_short=full_study_name_short,
                    study_name_short_override=study_name_short_override,
                )
            else:
                (
                    import_study_payload,
                    validated,
                    available_studies,
                ) = await _prepare_embedded_full_study_import_from_upload(
                    studies_config_file=studies_config_file,
                    full_study_name_short=full_study_name_short,
                    study_name_short_override=study_name_short_override,
                )
        else:
            raise ValueError(
                f"Unsupported mode '{mode}'. Allowed: {sorted(allowed_modes)}"
            )

        parsed_activities_by_lang: Dict[str, ActivitiesConfig] = validated[
            "parsed_activities_by_lang"
        ]
        per_language_stats: Dict[str, Dict[str, Any]] = {}
        for language, parsed_activities in parsed_activities_by_lang.items():
            timeline_count = len(parsed_activities.timeline)
            category_count = sum(
                len(timeline_cfg.categories)
                for timeline_cfg in parsed_activities.timeline.values()
            )
            activity_count = len(get_all_activity_codes(parsed_activities))
            per_language_stats[language] = {
                "timeline_count": timeline_count,
                "category_count": category_count,
                "activity_count": activity_count,
            }

        default_language_stats = per_language_stats.get(
            validated["default_language"],
            {},
        )

        existing_name_short_study = session.exec(
            select(Study).where(Study.name_short == import_study_payload.name_short)
        ).first()
        existing_name_study = session.exec(
            select(Study).where(Study.name == import_study_payload.name)
        ).first()

        creation_conflicts: List[Dict[str, Any]] = []
        validation_notices: List[Dict[str, str]] = []
        # Duplicate long names are allowed (the label is not an identifier); they
        # are reported as warnings so the admin can still tell copies apart.
        creation_warnings: List[Dict[str, Any]] = []
        validation_warnings: List[Dict[str, str]] = []

        # The admin upload flow also restores existing exports, where legacy
        # rows can have partial translations. They are warnings, not blockers.
        for message in validated.get("text_warnings", []):
            validation_warnings.append(
                {
                    "message": message,
                    "path": "studies[0]",
                    "type": "text_translation_warning",
                }
            )

        if existing_name_short_study:
            creation_conflicts.append(
                {
                    "field": "name_short",
                    "value": import_study_payload.name_short,
                    "existing_study_name_short": existing_name_short_study.name_short,
                    "existing_study_name": existing_name_short_study.name,
                }
            )
            validation_notices.append(
                {
                    "message": _study_name_short_conflict_message(
                        import_study_payload.name_short,
                        existing_name_short_study,
                    ),
                    "path": "studies[0].name_short",
                    "type": "conflict_notice",
                }
            )

        if existing_name_study:
            creation_warnings.append(
                {
                    "field": "name",
                    "value": import_study_payload.name,
                    "existing_study_name_short": existing_name_study.name_short,
                    "existing_study_name": existing_name_study.name,
                }
            )
            validation_warnings.append(
                {
                    "message": _study_name_duplicate_notice(
                        import_study_payload.name,
                        existing_name_study,
                    ),
                    "path": "studies[0].name",
                    "type": "duplicate_name_notice",
                }
            )

        audit_admin_action(
            current_admin,
            (
                "validated full study package successfully "
                f"(study_name_short='{import_study_payload.name_short}')"
            ),
        )
        return {
            "ok": True,
            "mode": mode,
            "summary": {
                "study_name_short": import_study_payload.name_short,
                # Review data: the admin confirms this card before creating, so it
                # must carry what the study will actually be, not just the counts.
                "study_name": import_study_payload.name,
                "report_mode": import_study_payload.report_mode,
                "allow_unlisted_participants": import_study_payload.allow_unlisted_participants,
                "is_listed_publicly": import_study_payload.is_listed_publicly,
                "require_consent": import_study_payload.require_consent,
                "day_label_count": len(import_study_payload.day_labels),
                "external_task_count": len(import_study_payload.external_tasks),
                "available_studies": sorted(available_studies),
                "supported_languages": validated["supported_languages"],
                "default_language": validated["default_language"],
                "timeline_count": default_language_stats.get("timeline_count", 0),
                "category_count": default_language_stats.get("category_count", 0),
                "activity_count": default_language_stats.get("activity_count", 0),
                "per_language_stats": per_language_stats,
                "creation_mode": "create_only",
                "transaction_mode": "all_or_nothing",
                "creation_eligible": len(creation_conflicts) == 0,
                "creation_conflicts": creation_conflicts,
                "creation_warnings": creation_warnings,
            },
            "errors": validation_notices,
            "warnings": validation_warnings,
        }

    except Exception as error:
        logger.warning(
            "Admin '%s' study setup validation failed in mode '%s': %s",
            current_admin,
            mode,
            error,
        )
        audit_admin_action(
            current_admin,
            f"attempted study setup validation in mode '{mode}' and received validation errors",
        )
        return {
            "ok": False,
            "mode": mode,
            "summary": {},
            "errors": _format_exception_for_client(error),
        }


@app.post("/api/admin/studies/create-from-files")
async def create_study_from_validated_uploads(
    mode: str = Form("full_study"),
    full_study_name_short: Optional[str] = Form(None),
    study_name_short_override: Optional[str] = Form(None),
    activities_language_map: Optional[str] = Form(None),
    activities_files: List[UploadFile] = File(default_factory=list),
    studies_config_file: Optional[UploadFile] = File(None),
    identity: AdminIdentity = Depends(require_admin_identity),
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Create exactly one new study from uploaded full-study package.

    Enforced constraints:
    - create_only
    - all_or_nothing
    - fail if a study with the same name_short already exists (name_short is the
      study identifier; the long display name does not have to be unique)

    ``study_name_short_override`` replaces only the selected study's
    ``name_short`` after selection, matching the validation request that the
    admin reviewed.

    A study created by a scientist is owned by that scientist; studies created by
    a super admin stay unowned (only super admins can manage them).
    """
    normalized_mode = mode if isinstance(mode, str) else "full_study"
    normalized_mode = normalized_mode.strip() or "full_study"

    allowed_modes = {
        "full_study",
        "full_study_embedded",
    }
    if normalized_mode not in allowed_modes:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported mode '{normalized_mode}'. Allowed: {sorted(allowed_modes)}",
        )

    if studies_config_file is None:
        raise HTTPException(
            status_code=400,
            detail=f"{normalized_mode} creation requires a studies_config file upload",
        )
    if normalized_mode == "full_study" and not activities_files:
        raise HTTPException(
            status_code=400,
            detail="full_study creation requires related activities files",
        )

    try:
        if normalized_mode == "full_study":
            (
                import_study_payload,
                validated_data,
                available_studies,
            ) = await _prepare_full_study_import_from_uploads(
                studies_config_file=studies_config_file,
                activities_files=activities_files,
                activities_language_map=activities_language_map,
                full_study_name_short=full_study_name_short,
                study_name_short_override=study_name_short_override,
            )
        else:
            (
                import_study_payload,
                validated_data,
                available_studies,
            ) = await _prepare_embedded_full_study_import_from_upload(
                studies_config_file=studies_config_file,
                full_study_name_short=full_study_name_short,
                study_name_short_override=study_name_short_override,
            )

        existing_by_name_short = session.exec(
            select(Study).where(Study.name_short == import_study_payload.name_short)
        ).first()
        if existing_by_name_short:
            # Only name_short is unique; duplicate long names are allowed (see
            # migration 0010), so this is the single hard creation constraint.
            raise ValueError(
                _study_name_short_conflict_message(
                    import_study_payload.name_short,
                    existing_by_name_short,
                )
            )

        new_study_owner_usernames = (
            None if identity.is_super_admin else [identity.username]
        )
        _create_study_from_import_payload(
            session,
            import_study_payload,
            validated_data,
            owner_usernames=new_study_owner_usernames,
        )
        session.commit()

        logger.info(
            "Admin '%s' created study from study setup package: study_name_short='%s', owner_usernames=%s",
            current_admin,
            import_study_payload.name_short,
            new_study_owner_usernames,
        )
        audit_admin_action(
            current_admin,
            (
                "created study from validated full-study package "
                f"(study_name_short='{import_study_payload.name_short}', source_mode='{normalized_mode}', mode=create_only, transaction_mode=all_or_nothing)"
            ),
        )

        return {
            "ok": True,
            "mode": "create_only",
            "transaction_mode": "all_or_nothing",
            "summary": {
                "study_name_short": import_study_payload.name_short,
                "available_studies": sorted(available_studies),
                "created": 1,
                "failed": 0,
            },
            "errors": [],
        }
    except Exception as error:
        session.rollback()
        logger.warning(
            "Admin '%s' create-from-files failed: %s",
            current_admin,
            error,
        )
        audit_admin_action(
            current_admin,
            "attempted study creation from validated full-study package and received errors",
        )
        return {
            "ok": False,
            "mode": "create_only",
            "transaction_mode": "all_or_nothing",
            "summary": {
                "created": 0,
                "failed": 1,
            },
            "errors": _format_exception_for_client(error),
        }


def apply_participant_assignment(
    session: Session,
    study: Study,
    supplied_participant_ids: Sequence[str],
    *,
    dry_run: bool = False,
    display_names: Optional[Mapping[str, str]] = None,
) -> Dict[str, int]:
    """Assign supplied ids to a study, generating app keys under the policy.

    Shared by the paste box and the file upload so both report the same counts.
    Ids are expected to be validated against ``study.participant_id_policy`` by
    ``participant_ids.normalize_supplied_participant_ids``, and display names
    by ``display_names.validate_display_name``.

    Participants exist only inside a study, so an id that is already used in
    another study is not "existing" here: it is assigned like any other id.

    A display name is written for every id the mapping has one for, including
    ids that are already assigned: that is what makes a corrected roster
    re-upload the way to fix a typo, instead of requiring a second admin screen.

    @param session Database session.
    @param study Study to assign the participants to.
    @param supplied_participant_ids Supplied ids, already validated and de-duplicated.
    @param dry_run When true, only count what would happen and write nothing.
    @param display_names Optional normalized display names keyed by supplied id.
    @returns Counts keyed by ``assigned`` (newly assigned to this study) and
        ``already_assigned`` and ``display_names_updated``.
    """
    if is_proxy_study(study):
        # A proxy study's participants are parents and children with links that
        # only the roster import can write; a plain id list would create rows
        # that are neither (proxy_studies.md §5). Stated here rather than in the
        # two endpoints so the paste box and the file upload cannot drift.
        raise HTTPException(
            status_code=400,
            detail=(
                f"Study '{study.name_short}' is a proxy study: its participants "
                "come from the parent/child roster upload, not from a plain id "
                "list."
            ),
        )

    names = display_names or {}
    identities = ParticipantIdentityMap(session, study)
    summary = {
        "assigned": 0,
        "already_assigned": 0,
        "display_names_updated": 0,
    }

    for supplied_id in supplied_participant_ids:
        display_name = names.get(supplied_id)
        existing_association = identities.existing_row(supplied_id)

        if existing_association:
            summary["already_assigned"] += 1
            if display_name and existing_association.display_name != display_name:
                summary["display_names_updated"] += 1
                if not dry_run:
                    existing_association.display_name = display_name
                    session.add(existing_association)
            continue

        participant_id = identities.participant_id_for(supplied_id)
        if not dry_run:
            row = StudyParticipant(
                study_id=study.id,
                participant_id=participant_id,
                supplied_participant_id=supplied_id,
                display_name=display_name,
            )
            identities.register_row(row)
            session.add(row)

        summary["assigned"] += 1

    return summary

@app.post("/api/admin/studies/{study_name_short}/assign-participants")
async def assign_participants_to_study(
    study_name_short: str,
    payload: AssignParticipantsRequest,
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Assign a list of participants to a study, creating participant records when needed.

    @param study_name_short Study short name.
    @param payload Participant assignment request payload.
    @param current_admin Authenticated admin username from Basic Auth dependency.
    @param session Database session dependency.
    @returns Assignment summary and resulting study participant count.
    """
    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()
    if not study:
        raise HTTPException(
            status_code=404, detail=f"Study '{study_name_short}' not found"
        )

    # A proxy study's participants are parents and children, and the only place
    # that link can come from is the roster file. Allowing the generic assign
    # endpoint would create parentless "children" that no family can submit.
    if is_proxy_study(study):
        raise HTTPException(
            status_code=400,
            detail=(
                "Proxy studies add participants through the parent/child roster "
                "upload, not one by one."
            ),
        )

    try:
        normalized_ids = normalize_supplied_participant_ids(
            payload.participant_ids,
            policy=study.participant_id_policy,
            source="supplied participant ids",
        )
    except InvalidSuppliedParticipantIdError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    if not normalized_ids:
        raise HTTPException(status_code=400, detail="No valid participant IDs provided")

    if payload.must_be_new:
        # "New" is scoped to this study and is about the supplied id: the same
        # id in another study is an unrelated participant.
        identities = ParticipantIdentityMap(session, study)
        already_assigned_ids = [
            supplied_id
            for supplied_id in normalized_ids
            if identities.existing_row(supplied_id) is not None
        ]
        if already_assigned_ids:
            raise HTTPException(
                status_code=400,
                detail={
                    "message": "Some participants are already assigned to this study and must_be_new is enabled",
                    "existing_participant_ids": sorted(already_assigned_ids),
                },
            )

    summary = apply_participant_assignment(
        session, study, normalized_ids, dry_run=False
    )
    ensure_inline_task_assignments(
        session, study, _ordered_external_task_owner_ids(session, study)
    )

    session.commit()

    total_after_assignment = (
        session.exec(
            select(func.count(StudyParticipant.id)).where(
                StudyParticipant.study_id == study.id
            )
        ).first()
        or 0
    )

    logger.info(
        f"Admin '{current_admin}' assigned participants to study '{study_name_short}'. "
        f"Summary: {summary}, total_after_assignment={total_after_assignment}"
    )
    assigned_count = summary["assigned"]
    audit_admin_action(
        current_admin,
        (
            f"assigned participants to study '{study_name_short}' "
            f"(new_assignments={assigned_count}, already_assigned={summary['already_assigned']}, "
            f"total_after_assignment={total_after_assignment})"
        ),
    )

    return {
        "study_name_short": study_name_short,
        "summary": {
            **summary,
            "total_after_assignment": total_after_assignment,
        },
    }


async def _import_proxy_roster(
    *,
    study: Study,
    file,
    dry_run: bool,
    current_admin: str,
    session: Session,
    layout: str = "long",
):
    """The proxy branch of the roster import: parent/child rows plus links.

    Same contract as the self-report path - whole file or nothing, ``dry_run``
    writes nothing - but the columns are one of the KI's two roster layouts and
    the ids are grouped into families (``proxy_roster.py``).

    @param layout ``long`` (one row per child) or ``twins`` (one row per family
        with both twins).
    """
    is_twins = layout == "twins"
    parser = parse_twins_roster if is_twins else parse_proxy_roster
    used_names = (
        TWINS_COLUMNS
        if is_twins
        else (PARENT_COLUMN, SUBJECT_COLUMN, NAME_COLUMN, DEADLINE_COLUMN)
    )
    try:
        parsed = parse_delimited_upload(await file.read())
        families, warnings = parser(parsed, study)
    except (DelimitedUploadError, ProxyRosterError) as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    # Extra columns are ignored for every roster type; report them so a
    # spreadsheet error is visible instead of silently carrying a stray column.
    used_headers = [
        find_header(parsed.headers, name) for name in used_names
    ]
    used_lower = {header.strip().lower() for header in used_headers}
    ignored_columns = [
        header
        for header in parsed.headers
        if header.strip().lower() not in used_lower
    ]

    summary = apply_proxy_roster(session, study, families, dry_run=dry_run)
    if not dry_run:
        ensure_inline_task_assignments(
            session, study, _ordered_external_task_owner_ids(session, study)
        )
        session.commit()
        audit_admin_action(
            current_admin,
            (
                f"imported proxy roster for study '{study.name_short}' from file "
                f"'{file.filename}' (format={parsed.format}, layout={layout}, "
                f"families={summary['families']}, "
                f"children_created={summary['children_created']}, "
                f"children_updated={summary['children_updated']}, "
                f"children_unlinked={summary['children_unlinked']})"
            ),
        )

    return {
        "study_name_short": study.name_short,
        "dry_run": dry_run,
        "format": parsed.format,
        "layout": layout,
        "report_mode": study.report_mode,
        "summary": {**summary, "rows_in_file": len(parsed.rows)},
        "columns": {
            "used": used_headers,
            "ignored": ignored_columns,
            "ignored_count": len(ignored_columns),
        },
        "warnings": warnings,
        "errors": [],
    }


@app.post(
    "/api/admin/studies/{study_name_short}/import-participants",
    name="Import participants from a CSV/TSV file",
)
async def import_participants_from_file(
    study_name_short: str,
    file: UploadFile = File(...),
    dry_run: bool = Query(False, description="Validate only, no database writes"),
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Add the participants listed in an uploaded CSV or TSV file to a study.

    The first line must be a header. Two columns are read, both matched
    case-insensitively: ``pid`` or ``supplied_id`` (the id from study setup) and
    the optional ``display_name`` (the label shown to the participant, e.g. a
    child's name). The app key is assigned according to the study's
    ``participant_id_policy``. Every other column is ignored and reported, so a
    roster can carry extra context without being rejected. Delimiter and
    encoding are detected from the content: tab, semicolon and comma are
    accepted, and a UTF-8 BOM is tolerated.

    Re-uploading a roster updates the display name of participants that already
    exist, which makes a corrected file the way to fix a typo. Activity data is
    never touched.

    An invalid id or display name is an error for the whole file: a roster is a
    mailing list, and silently dropping an invitee - or storing half a name -
    is worse than refusing the upload.

    @param study_name_short Study short name.
    @param file Uploaded CSV or TSV file.
    @param dry_run Validate and count without writing.
    @param current_admin Authenticated admin username from Basic Auth dependency.
    @param session Database session dependency.
    @returns Counts of what was (or would be) created, plus the ignored columns.
    """
    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()
    if not study:
        raise HTTPException(
            status_code=404, detail=f"Study '{study_name_short}' not found"
        )

    if is_proxy_study(study):
        return await _import_proxy_roster(
            study=study,
            file=file,
            dry_run=dry_run,
            current_admin=current_admin,
            session=session,
        )

    try:
        parsed = parse_delimited_upload(await file.read())
        pid_header = find_optional_header(parsed.headers, "pid")
        supplied_header = find_optional_header(parsed.headers, "supplied_id")
        if pid_header and supplied_header:
            raise DelimitedUploadError(
                "The file has both a 'pid' and a 'supplied_id' column. "
                "Use one of them."
            )
        id_header = pid_header or supplied_header
        if id_header is None:
            raise DelimitedUploadError(
                "The file has no 'pid' or 'supplied_id' column. "
                f"Found columns: {', '.join(parsed.headers)}."
            )
        name_header = find_optional_header(parsed.headers, "display_name")
    except DelimitedUploadError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    supplied_ids: List[str] = []
    display_names: Dict[str, str] = {}
    seen: set[str] = set()
    duplicates_in_file = 0
    errors: List[str] = []

    for line_number, row in parsed.rows:
        raw_pid = row.get(id_header, "")
        try:
            supplied_id = validate_supplied_participant_id(
                raw_pid,
                policy=study.participant_id_policy,
                source="supplied participant id",
            )
        except InvalidSuppliedParticipantIdError as error:
            errors.append(f"Line {line_number}: {error}")
            continue
        if supplied_id in seen:
            duplicates_in_file += 1
            continue
        seen.add(supplied_id)

        raw_name = row.get(name_header, "") if name_header else ""
        if raw_name.strip():
            try:
                display_names[supplied_id] = require_valid_display_name(
                    raw_name
                )
            except HTTPException as error:
                errors.append(f"Line {line_number}: {error.detail}")
                continue

        supplied_ids.append(supplied_id)

    if errors:
        shown = "; ".join(errors[:5])
        hidden = len(errors) - 5
        if hidden > 0:
            shown += f"; and {hidden} more"
        raise HTTPException(
            status_code=400,
            detail=f"Nothing was imported. {shown}",
        )

    used_headers = {id_header} | ({name_header} if name_header else set())
    ignored_columns = [
        header for header in parsed.headers if header.strip() not in used_headers
    ]

    summary = apply_participant_assignment(
        session,
        study,
        supplied_ids,
        dry_run=dry_run,
        display_names=display_names,
    )
    if not dry_run:
        ensure_inline_task_assignments(
            session, study, _ordered_external_task_owner_ids(session, study)
        )
        session.commit()

    if not dry_run:
        audit_admin_action(
            current_admin,
            (
                f"imported {len(supplied_ids)} participants for study "
                f"'{study_name_short}' from file '{file.filename}' "
                f"(format={parsed.format}, "
                f"ignored_columns={len(ignored_columns)})"
            ),
        )

    return {
        "study_name_short": study_name_short,
        "dry_run": dry_run,
        "format": parsed.format,
        "summary": {
            **summary,
            "rows_in_file": len(parsed.rows),
            "duplicates_in_file": duplicates_in_file,
        },
        "columns": {
            "used": [id_header, name_header] if name_header else [id_header],
            "ignored": ignored_columns,
            "ignored_count": len(ignored_columns),
        },
        "errors": [],
    }


@app.post(
    "/api/admin/studies/{study_name_short}/import-twins-roster",
    name="Import a short-format proxy roster (one parent and two twins per row)",
)
async def import_twins_roster_from_file(
    study_name_short: str,
    file: UploadFile = File(...),
    dry_run: bool = Query(False, description="Validate only, no database writes"),
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Add a proxy study's families from a twins short-format CSV or TSV file.

    One row is one family: the parent, both twins and the family's deadline.
    The columns are the institute's own export - ``parent_uid``, ``twin1_uid``,
    ``twin1_firstname``, ``twin2_uid``, ``twin2_firstname`` and
    ``latest_possible_submission_date``. The deadline accepts the same two
    spellings as the long format: an ISO 8601 instant, or a bare
    ``YYYY-MM-DD`` date read as the last second of that day in UTC.

    The write is the same whole-file-or-nothing import as the long format, so
    both layouts share ids, sealing and the unlink-not-delete rule; only the
    shape of the uploaded file differs.

    @param study_name_short Study short name.
    @param file Uploaded CSV or TSV file.
    @param dry_run Validate and count without writing.
    @param current_admin Authenticated admin username from Basic Auth dependency.
    @param session Database session dependency.
    @returns Counts of what was (or would be) created, plus the ignored columns.
    """
    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()
    if not study:
        raise HTTPException(
            status_code=404, detail=f"Study '{study_name_short}' not found"
        )
    if not is_proxy_study(study):
        raise HTTPException(
            status_code=400,
            detail=(
                "The twins short format is only for proxy studies. Use the "
                "regular participant upload for a self-report study."
            ),
        )
    return await _import_proxy_roster(
        study=study,
        file=file,
        dry_run=dry_run,
        current_admin=current_admin,
        session=session,
        layout="twins",
    )


@app.delete("/api/admin/studies/{study_name_short}/participants/{participant_id}")
async def remove_participant_from_study(
    study_name_short: str,
    participant_id: str,
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Remove a participant from a study, including their reported data.

    The roster row, its token assignments, its sessions and its activity rows
    are removed together: a "deleted" participant must not keep appearing in the
    activity exports or in the extraction API.

    @param study_name_short Study short name.
    @param participant_id Participant identifier.
    @param current_admin Authenticated admin username from Basic Auth dependency.
    @param session Database session dependency.
    @returns A confirmation object when association is deleted.
    """
    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()
    if not study:
        raise HTTPException(
            status_code=404, detail=f"Study '{study_name_short}' not found"
        )

    association = session.exec(
        select(StudyParticipant).where(
            StudyParticipant.study_id == study.id,
            StudyParticipant.participant_id == participant_id,
        )
    ).first()

    if not association:
        raise HTTPException(
            status_code=404,
            detail=f"Participant '{participant_id}' is not assigned to study '{study_name_short}'",
        )

    # A parent's children point at it through the composite foreign key. The
    # schema deliberately has no ON DELETE action: deleting the parent would
    # either cascade (losing children) or leave them unreachable. Refuse with a
    # clear message instead of letting the database raise a 500.
    if is_proxy_study(study) and association.proxy_participant_id is None:
        child_count = (
            session.exec(
                select(func.count(StudyParticipant.id)).where(
                    StudyParticipant.study_id == study.id,
                    StudyParticipant.proxy_participant_id == participant_id,
                )
            ).first()
            or 0
        )
        if child_count:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"'{participant_id}' is a parent of {child_count} child"
                    f"{'' if child_count == 1 else 'ren'} in this proxy study. "
                    "Remove the children first, or delete the parent together "
                    "with all of its children in one bulk request; removing the "
                    "parent alone would leave the children unreachable."
                ),
            )

    # Delete any external task assignments for this participant scoped to the study
    external_task_ids = session.exec(
        select(StudyExternalTask.id).where(StudyExternalTask.study_id == study.id)
    ).all()

    deleted_assignments = 0
    if external_task_ids:
        assignment_ids = session.exec(
            select(StudyExternalTaskAssignment.id).where(
                StudyExternalTaskAssignment.participant_id == participant_id,
                StudyExternalTaskAssignment.external_task_id.in_(external_task_ids),
            )
        ).all()
        if assignment_ids:
            session.exec(
                delete(StudyInlineTaskResponse).where(
                    StudyInlineTaskResponse.assignment_id.in_(assignment_ids)
                )
            )
        deleted_assignments = (
            session.exec(
                delete(StudyExternalTaskAssignment).where(
                    StudyExternalTaskAssignment.participant_id == participant_id,
                    StudyExternalTaskAssignment.external_task_id.in_(external_task_ids),
                )
            ).rowcount
            or 0
        )

    session.delete(association)
    delete_participant_sessions(session, study.id, [participant_id])
    deleted_activities = (
        session.exec(
            delete(Activity).where(
                Activity.study_id == study.id,
                Activity.participant_id == participant_id,
            )
        ).rowcount
        or 0
    )
    session.commit()

    logger.info(
        f"Admin '{current_admin}' removed participant '{participant_id}' from study '{study_name_short}' (deleted_activities={deleted_activities}, deleted_assignments={deleted_assignments})."
    )
    audit_admin_action(
        current_admin,
        f"removed participant '{participant_id}' from study '{study_name_short}' (deleted_activities={deleted_activities}, deleted_assignments={deleted_assignments})",
    )

    return {
        "message": "Participant removed from study",
        "study_name_short": study_name_short,
        "participant_id": participant_id,
        "deleted_activities": int(deleted_activities),
        "deleted_assignments": int(deleted_assignments),
    }


@app.post("/api/admin/studies/{study_name_short}/delete-participants")
async def delete_multiple_participants_from_study(
    study_name_short: str,
    payload: DeleteParticipantsRequest,
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Remove multiple participants from a study and delete their data.

    The roster row, its token assignments, its browser sessions and its reported
    activities all go together: leaving the activity rows behind would keep
    them in every export and in the extraction API after the participant was
    "deleted", with no participant row left to join them to.

    @param study_name_short Study short name.
    @param payload Request body with list of participant IDs.
    @param current_admin Authenticated admin username.
    @param session Database session.
    @returns Summary with deleted activity, association and assignment counts.
    """
    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()
    if not study:
        raise HTTPException(
            status_code=404, detail=f"Study '{study_name_short}' not found"
        )

    pids = list(set(payload.participant_ids))
    if not pids:
        raise HTTPException(status_code=400, detail="No participant IDs provided")

    associations = session.exec(
        select(StudyParticipant).where(
            StudyParticipant.study_id == study.id,
            StudyParticipant.participant_id.in_(pids),
        )
    ).all()

    found_pids = [a.participant_id for a in associations]
    not_found_pids = [pid for pid in pids if pid not in found_pids]

    # The schema has no cascade, so a parent may only go when every child is
    # selected too. A parent left with an unselected child would orphan it.
    if is_proxy_study(study) and found_pids:
        selected = set(found_pids)
        child_rows = session.exec(
            select(
                StudyParticipant.proxy_participant_id,
                StudyParticipant.participant_id,
            ).where(
                StudyParticipant.study_id == study.id,
                StudyParticipant.proxy_participant_id.in_(found_pids),
            )
        ).all()
        unselected_children: dict[str, list[str]] = {}
        for parent_id, child_id in child_rows:
            if parent_id is None or child_id in selected:
                continue
            unselected_children.setdefault(parent_id, []).append(child_id)
        if unselected_children:
            blocked = "; ".join(
                f"'{parent_id}' (unselected children: {', '.join(children)})"
                for parent_id, children in unselected_children.items()
            )
            raise HTTPException(
                status_code=409,
                detail=(
                    "Cannot remove a parent while it still has unselected "
                    f"children: {blocked}. Select the children too, or remove "
                    "them first."
                ),
            )

    deleted_assignments = 0
    deleted_activities = 0
    if found_pids:
        # The diary is the participant's data; deleting the participant without
        # it would leave rows that still show up in the exports.
        deleted_activities = (
            session.exec(
                delete(Activity).where(
                    Activity.study_id == study.id,
                    Activity.participant_id.in_(found_pids),
                )
            ).rowcount
            or 0
        )

        external_task_ids = session.exec(
            select(StudyExternalTask.id).where(StudyExternalTask.study_id == study.id)
        ).all()

        if external_task_ids:
            assignment_ids = session.exec(
                select(StudyExternalTaskAssignment.id).where(
                    StudyExternalTaskAssignment.participant_id.in_(found_pids),
                    StudyExternalTaskAssignment.external_task_id.in_(external_task_ids),
                )
            ).all()
            if assignment_ids:
                session.exec(
                    delete(StudyInlineTaskResponse).where(
                        StudyInlineTaskResponse.assignment_id.in_(assignment_ids)
                    )
                )
            deleted_assignments = (
                session.exec(
                    delete(StudyExternalTaskAssignment).where(
                        StudyExternalTaskAssignment.participant_id.in_(found_pids),
                        StudyExternalTaskAssignment.external_task_id.in_(
                            external_task_ids
                        ),
                    )
                ).rowcount
                or 0
            )

        # Delete children before parents: the self-referential FK would
        # otherwise reject a parent whose selected children are still there.
        children = [
            association
            for association in associations
            if association.proxy_participant_id is not None
        ]
        parents = [
            association
            for association in associations
            if association.proxy_participant_id is None
        ]
        for association in children:
            session.delete(association)
        if children:
            session.flush()
        for association in parents:
            session.delete(association)
        delete_participant_sessions(session, study.id, found_pids)

    session.commit()

    logger.info(
        "Admin '%s' deleted %d participants (activities=%d, assignments=%d) from study '%s'",
        current_admin,
        len(found_pids),
        deleted_activities,
        deleted_assignments,
        study_name_short,
    )
    audit_admin_action(
        current_admin,
        f"deleted {len(found_pids)} participants from study '{study_name_short}' "
        f"(deleted_activities={deleted_activities}, "
        f"deleted_assignments={deleted_assignments}, not_found={len(not_found_pids)})",
    )

    return {
        "message": "Participants removed from study",
        "study_name_short": study_name_short,
        "deleted_participants": len(found_pids),
        "deleted_activities": int(deleted_activities),
        "deleted_assignments": int(deleted_assignments),
        "not_found": len(not_found_pids),
        "not_found_pids": not_found_pids,
    }


@app.delete("/api/admin/studies/{study_name_short}/participants/{participant_id}/data")
async def reset_participant_study_data(
    study_name_short: str,
    participant_id: str,
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Reset participant data scoped to one study.

    Deletes submitted activity rows for the participant in this study, deletes
    external task assignments for this study, and resets every per-participant
    state field on the study-participant association: consent (including the
    stored consent-text revision), instructions, submission, skip state and the
    stored browser/device snapshot. Clearing the submission makes the participant
    active again: a submitted participant is redirected away from the diary by
    the frontend (see ``_is_participant_study_complete``), so without this the
    reset would leave the participant unable to record anything.
    """
    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()
    if not study:
        raise HTTPException(
            status_code=404, detail=f"Study '{study_name_short}' not found"
        )

    deleted_activity_rows = (
        session.exec(
            delete(Activity).where(
                Activity.study_id == study.id,
                Activity.participant_id == participant_id,
            )
        ).rowcount
        or 0
    )

    external_task_ids = session.exec(
        select(StudyExternalTask.id).where(StudyExternalTask.study_id == study.id)
    ).all()

    reset_external_task_assignment_rows = 0
    if external_task_ids:
        participant_assignments = session.exec(
            select(StudyExternalTaskAssignment).where(
                StudyExternalTaskAssignment.participant_id == participant_id,
                StudyExternalTaskAssignment.external_task_id.in_(external_task_ids),
            )
        ).all()

        assignment_ids = [assignment.id for assignment in participant_assignments]
        if assignment_ids:
            session.exec(
                delete(StudyInlineTaskResponse).where(
                    StudyInlineTaskResponse.assignment_id.in_(assignment_ids)
                )
            )

        for assignment in participant_assignments:
            assignment.is_confirmed = False
            assignment.confirmed_at = None
            assignment.confirmation_source = None
            assignment.confirmed_by = None
            assignment.confirmation_note = None
            assignment.launched_at = None
            session.add(assignment)

        reset_external_task_assignment_rows = len(participant_assignments)

    association = _get_study_participant_association(session, study, participant_id)
    association_reset = False
    submission_reset = False
    client_info_cleared = False
    skip_state_cleared = False
    if association:
        # A submitted participant is redirected to the post-diary page by the
        # frontend, so resetting the data must also clear the submission flag --
        # otherwise the reset would leave the participant locked out of the diary.
        submission_reset = association.study_submitted_at is not None
        # The reset is "all per-participant state", not only the diary: a
        # leftover browser snapshot, a consent revision pointing at text the
        # participant never re-approved, or a skip reason on an active diary
        # would all describe a state that no longer exists.
        client_info_cleared = association.client_info is not None
        skip_state_cleared = (
            association.skipped_at is not None
            or association.skip_reason_code is not None
            or association.skip_note is not None
        )
        association.consent_given = None
        association.consent_decided_at = None
        association.consent_text_revision = None
        association.instructions_completed = False
        association.instructions_completed_at = None
        association.study_first_seen_at = None
        association.study_started_at = None
        association.consent_entered_at = None
        association.instructions_entered_at = None
        association.diary_entered_at = None
        association.study_submitted_at = None
        association.skipped_at = None
        association.skip_reason_code = None
        association.skip_note = None
        association.client_info = None
        association.client_info_captured_at = None
        session.add(association)
        association_reset = True

    delete_participant_sessions(session, study.id, [participant_id])
    session.commit()

    logger.info(
        "Admin '%s' reset participant '%s' data in study '%s' (activities_deleted=%s, external_assignments_deleted=%s, association_reset=%s, submission_reset=%s, client_info_cleared=%s, skip_state_cleared=%s).",
        current_admin,
        participant_id,
        study_name_short,
        deleted_activity_rows,
        reset_external_task_assignment_rows,
        association_reset,
        submission_reset,
        client_info_cleared,
        skip_state_cleared,
    )
    audit_admin_action(
        current_admin,
        (
            f"reset participant '{participant_id}' data in study '{study_name_short}' "
            f"(activities_deleted={deleted_activity_rows}, "
            f"external_assignments_reset={reset_external_task_assignment_rows}, "
            f"association_reset={association_reset}, "
            f"submission_reset={submission_reset}, "
            f"client_info_cleared={client_info_cleared}, "
            f"skip_state_cleared={skip_state_cleared})"
        ),
    )

    return {
        "message": "Participant study data reset",
        "study_name_short": study_name_short,
        "participant_id": participant_id,
        "deleted_activity_rows": deleted_activity_rows,
        "reset_external_task_assignment_rows": reset_external_task_assignment_rows,
        "association_reset": association_reset,
        "submission_reset": submission_reset,
        "client_info_cleared": client_info_cleared,
        "skip_state_cleared": skip_state_cleared,
    }


def _ensure_external_task_assignments_for_participant(
    session: Session, study: Study, participant_id: str
) -> int:
    """Give one participant an assignment for each task with an unclaimed token.

    The proxy equivalent of `ensure_external_task_assignments`: it touches only
    the requested parent, so a partially imported token pool or a newly added
    parent cannot renumber another parent's assignment.
    """
    tasks = session.exec(
        select(StudyExternalTask)
        .where(StudyExternalTask.study_id == study.id)
        .order_by(StudyExternalTask.task_key)
    ).all()
    created = 0
    for task in tasks:
        existing = session.exec(
            select(StudyExternalTaskAssignment).where(
                StudyExternalTaskAssignment.external_task_id == task.id,
                StudyExternalTaskAssignment.participant_id == participant_id,
            )
        ).first()
        if existing:
            continue
        if task.task_type == TASK_TYPE_INLINE_QUESTIONNAIRE:
            assignment_count = (
                session.exec(
                    select(func.count(StudyExternalTaskAssignment.id)).where(
                        StudyExternalTaskAssignment.external_task_id == task.id
                    )
                ).one()
                or 0
            )
            session.add(
                StudyExternalTaskAssignment(
                    external_task_id=task.id,
                    participant_id=participant_id,
                    assigned_token=generate_assignment_token(),
                    assignment_order=assignment_count,
                )
            )
            created += 1
            continue
        claimed_tokens = set(
            session.exec(
                select(StudyExternalTaskAssignment.assigned_token).where(
                    StudyExternalTaskAssignment.external_task_id == task.id
                )
            ).all()
        )
        available = [t for t in (task.tokens or []) if t not in claimed_tokens]
        if not available:
            continue
        session.add(
            StudyExternalTaskAssignment(
                external_task_id=task.id,
                participant_id=participant_id,
                assigned_token=available[0],
                assignment_order=len(claimed_tokens),
            )
        )
        created += 1
    return created


@app.post(
    "/api/admin/studies/{study_name_short}/participants/{participant_id}/external-tasks/reseed"
)
async def reseed_external_tasks_for_participant(
    study_name_short: str,
    participant_id: str,
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Ensure external task assignments exist for one participant in one study."""
    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()
    if not study:
        raise HTTPException(
            status_code=404, detail=f"Study '{study_name_short}' not found"
        )

    association = _get_study_participant_association(session, study, participant_id)
    if not association:
        raise HTTPException(
            status_code=404,
            detail=f"Participant '{participant_id}' is not assigned to study '{study_name_short}'",
        )
    if is_proxy_study(study) and association.proxy_participant_id is not None:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Participant '{participant_id}' is a child in this proxy study; "
                "external tasks belong to the parent."
            ),
        )

    if is_proxy_study(study):
        # A parent owns the task set; reconcile only this parent so a partial
        # token pool cannot renumber another parent's assignment.
        _ensure_external_task_assignments_for_participant(
            session, study, participant_id
        )
    else:
        # Self-report: reconcile using the full participant order to keep the
        # token-to-participant mapping stable.
        ordered_participant_ids = session.exec(
            select(StudyParticipant.participant_id)
            .where(StudyParticipant.study_id == study.id)
            .order_by(StudyParticipant.id)
        ).all()
        ensure_external_task_assignments(
            session, study, list(ordered_participant_ids)
        )
    session.commit()

    external_task_ids = session.exec(
        select(StudyExternalTask.id).where(StudyExternalTask.study_id == study.id)
    ).all()

    assignment_count = 0
    if external_task_ids:
        assignment_count = (
            session.exec(
                select(func.count(StudyExternalTaskAssignment.id)).where(
                    StudyExternalTaskAssignment.participant_id == participant_id,
                    StudyExternalTaskAssignment.external_task_id.in_(external_task_ids),
                )
            ).first()
            or 0
        )

    logger.info(
        "Admin '%s' reseeded external task assignments for participant '%s' in study '%s' (assignment_count=%s).",
        current_admin,
        participant_id,
        study_name_short,
        assignment_count,
    )
    audit_admin_action(
        current_admin,
        (
            f"reseeded external task assignments for participant '{participant_id}' "
            f"in study '{study_name_short}' (assignment_count={assignment_count})"
        ),
    )

    return {
        "message": "Participant external task assignments reseeded",
        "study_name_short": study_name_short,
        "participant_id": participant_id,
        "assignment_count": int(assignment_count),
    }


class AdminManualExternalTaskConfirmationPayload(BaseModel):
    """Optional provenance for a manual external-task completion."""

    note: Optional[str] = Field(default=None, max_length=2048)


def _admin_external_task_or_404(
    session: Session, study: Study, task_key: str
) -> StudyExternalTask:
    external_task = session.exec(
        select(StudyExternalTask).where(
            StudyExternalTask.study_id == study.id,
            StudyExternalTask.task_key == task_key,
        )
    ).first()
    if not external_task:
        raise HTTPException(
            status_code=404,
            detail=f"Task '{task_key}' not found in study '{study.name_short}'",
        )
    return external_task


def _admin_external_task_assignment_or_404(
    session: Session,
    study: Study,
    participant_id: str,
    task_key: str,
) -> Tuple[StudyExternalTask, StudyExternalTaskAssignment]:
    external_task = _admin_external_task_or_404(session, study, task_key)
    assignment = session.exec(
        select(StudyExternalTaskAssignment).where(
            StudyExternalTaskAssignment.external_task_id == external_task.id,
            StudyExternalTaskAssignment.participant_id == participant_id,
        )
    ).first()
    if not assignment:
        raise HTTPException(
            status_code=404,
            detail=(
                f"No external task assignment for participant '{participant_id}' "
                f"and task '{task_key}' in study '{study.name_short}'"
            ),
        )
    return external_task, assignment


def _reject_proxy_child_for_external_tasks(
    session: Session, study: Study, participant_id: str
) -> None:
    """External tasks belong to the parent in a proxy study."""
    association = _get_study_participant_association(session, study, participant_id)
    if (
        association is not None
        and is_proxy_study(study)
        and association.proxy_participant_id is not None
    ):
        raise HTTPException(
            status_code=400,
            detail=(
                f"Participant '{participant_id}' is a child in this proxy study; "
                "external tasks belong to the parent."
            ),
        )


def _manual_confirmation_note(
    payload: AdminManualExternalTaskConfirmationPayload,
) -> Optional[str]:
    note = (payload.note or "").strip()
    return note or None


@app.post(
    "/api/admin/studies/{study_name_short}/participants/{participant_id}/external-tasks/{task_key}/confirm"
)
async def admin_confirm_external_task(
    study_name_short: str,
    participant_id: str,
    task_key: str,
    payload: AdminManualExternalTaskConfirmationPayload,
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Mark one external task complete without a provider callback.

    This is the recovery path for a callback that never reached the server. It
    deliberately ignores the participant-facing diary and task-level locks: an
    administrator advances the participant, and the stage machine then derives
    the next stage from ``is_confirmed``. The action is audited and the row
    records that it was confirmed manually.
    """
    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()
    if not study:
        raise HTTPException(
            status_code=404, detail=f"Study '{study_name_short}' not found"
        )
    _reject_proxy_child_for_external_tasks(session, study, participant_id)
    external_task, assignment = _admin_external_task_assignment_or_404(
        session, study, participant_id, task_key
    )

    if assignment.is_confirmed:
        return {
            "message": "External task was already confirmed",
            "study_name_short": study_name_short,
            "participant_id": participant_id,
            "task_key": external_task.task_key,
            "is_confirmed": True,
            "already_confirmed": True,
            "confirmed_at": assignment.confirmed_at,
            "confirmation_source": assignment.confirmation_source,
            "confirmed_by": assignment.confirmed_by,
        }

    note = _manual_confirmation_note(payload)
    assignment.is_confirmed = True
    assignment.confirmed_at = utc_now()
    assignment.confirmation_source = "admin"
    assignment.confirmed_by = current_admin
    assignment.confirmation_note = note
    session.add(assignment)
    session.commit()
    session.refresh(assignment)

    logger.info(
        "Admin '%s' manually confirmed external task '%s' for participant '%s' in study '%s' (note=%s).",
        current_admin,
        external_task.task_key,
        participant_id,
        study_name_short,
        note,
    )
    audit_admin_action(
        current_admin,
        (
            f"manually confirmed external task '{external_task.task_key}' for "
            f"participant '{participant_id}' in study '{study_name_short}'"
            + (f" (note: {note})" if note else "")
        ),
    )

    return {
        "message": "External task marked completed manually",
        "study_name_short": study_name_short,
        "participant_id": participant_id,
        "task_key": external_task.task_key,
        "is_confirmed": True,
        "already_confirmed": False,
        "confirmed_at": assignment.confirmed_at,
        "confirmation_source": assignment.confirmation_source,
        "confirmed_by": assignment.confirmed_by,
    }


@app.post(
    "/api/admin/studies/{study_name_short}/participants/{participant_id}/external-tasks/confirm-all"
)
async def admin_confirm_all_external_tasks(
    study_name_short: str,
    participant_id: str,
    payload: AdminManualExternalTaskConfirmationPayload,
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Mark every still-unconfirmed external task of one participant complete.

    Convenience for a participant who hit several failed callbacks (or a task
    set with levels) while the administrator is already on their detail page.
    One audit entry records the whole batch.
    """
    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()
    if not study:
        raise HTTPException(
            status_code=404, detail=f"Study '{study_name_short}' not found"
        )
    _reject_proxy_child_for_external_tasks(session, study, participant_id)

    rows = session.exec(
        select(StudyExternalTaskAssignment, StudyExternalTask)
        .join(
            StudyExternalTask,
            StudyExternalTask.id == StudyExternalTaskAssignment.external_task_id,
        )
        .where(
            StudyExternalTask.study_id == study.id,
            StudyExternalTaskAssignment.participant_id == participant_id,
        )
        .order_by(StudyExternalTask.task_level, StudyExternalTask.task_key)
    ).all()

    pending = [
        (assignment, external_task)
        for assignment, external_task in rows
        if not assignment.is_confirmed
    ]
    if not pending:
        return {
            "message": "No unconfirmed external tasks",
            "study_name_short": study_name_short,
            "participant_id": participant_id,
            "confirmed_count": 0,
            "task_keys": [],
        }

    note = _manual_confirmation_note(payload)
    confirmed_at = utc_now()
    for assignment, _external_task in pending:
        assignment.is_confirmed = True
        assignment.confirmed_at = confirmed_at
        assignment.confirmation_source = "admin"
        assignment.confirmed_by = current_admin
        assignment.confirmation_note = note
        session.add(assignment)
    session.commit()

    task_keys = [external_task.task_key for _, external_task in pending]
    logger.info(
        "Admin '%s' manually confirmed %s external task(s) for participant '%s' in study '%s': %s (note=%s).",
        current_admin,
        len(task_keys),
        participant_id,
        study_name_short,
        ", ".join(task_keys),
        note,
    )
    audit_admin_action(
        current_admin,
        (
            f"manually confirmed external tasks {', '.join(task_keys)} for "
            f"participant '{participant_id}' in study '{study_name_short}'"
            + (f" (note: {note})" if note else "")
        ),
    )

    return {
        "message": "External tasks marked completed manually",
        "study_name_short": study_name_short,
        "participant_id": participant_id,
        "confirmed_count": len(task_keys),
        "task_keys": task_keys,
    }


@app.post(
    "/api/admin/studies/{study_name_short}/participants/{participant_id}/external-tasks/{task_key}/unconfirm"
)
async def admin_unconfirm_external_task(
    study_name_short: str,
    participant_id: str,
    task_key: str,
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Undo a manual or self-reported confirmation, never a provider callback.

    A callback-confirmed task reflects something that happened at the provider;
    clearing it from the admin portal would silently rewrite that record. Use
    "Reset data" when a real confirmation must be cleared as part of a reset.
    """
    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()
    if not study:
        raise HTTPException(
            status_code=404, detail=f"Study '{study_name_short}' not found"
        )
    _reject_proxy_child_for_external_tasks(session, study, participant_id)
    external_task, assignment = _admin_external_task_assignment_or_404(
        session, study, participant_id, task_key
    )

    if not assignment.is_confirmed:
        return {
            "message": "External task is already unconfirmed",
            "study_name_short": study_name_short,
            "participant_id": participant_id,
            "task_key": external_task.task_key,
            "is_confirmed": False,
        }
    if assignment.confirmation_source not in {"admin", "self_reported", "inline"}:
        raise HTTPException(
            status_code=409,
            detail=(
                "Only manual, self-reported or inline confirmations can be undone; "
                "this task was confirmed by the provider."
            ),
        )

    previous_source = assignment.confirmation_source
    if _external_task_is_inline(external_task):
        # Undoing an inline submission removes the stored answers as well; a
        # confirmed row without an answer would look like missing data.
        session.exec(
            delete(StudyInlineTaskResponse).where(
                StudyInlineTaskResponse.assignment_id == assignment.id
            )
        )
    assignment.is_confirmed = False
    assignment.confirmed_at = None
    assignment.confirmation_source = None
    assignment.confirmed_by = None
    assignment.confirmation_note = None
    session.add(assignment)
    session.commit()
    session.refresh(assignment)

    logger.info(
        "Admin '%s' undid %s confirmation of external task '%s' for participant '%s' in study '%s'.",
        current_admin,
        previous_source,
        external_task.task_key,
        participant_id,
        study_name_short,
    )
    audit_admin_action(
        current_admin,
        (
            f"undid {previous_source} confirmation of external task '{external_task.task_key}' "
            f"for participant '{participant_id}' in study '{study_name_short}'"
        ),
    )

    return {
        "message": "External task confirmation undone",
        "study_name_short": study_name_short,
        "participant_id": participant_id,
        "task_key": external_task.task_key,
        "is_confirmed": False,
    }


@app.post("/api/admin/studies/{study_name_short}/delete-tokens/by-pid/preview")
async def preview_delete_tokens_by_pid(
    study_name_short: str,
    payload: DeleteTokensByPidRequest,
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Preview which StudyExternalTaskAssignment rows would be deleted for the given study+task when supplying participant ids."""
    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()
    if not study:
        raise HTTPException(
            status_code=404, detail=f"Study '{study_name_short}' not found"
        )

    task = session.exec(
        select(StudyExternalTask).where(
            StudyExternalTask.study_id == study.id,
            StudyExternalTask.task_key == payload.task_key,
        )
    ).first()
    if not task:
        raise HTTPException(
            status_code=404,
            detail=f"Task '{payload.task_key}' not found in study '{study_name_short}'",
        )
    _require_external_link_task(task)

    normalized = [p.strip() for p in payload.participant_ids if (p or "").strip()]
    items: List[DeletePreviewItem] = []
    matched = 0
    for inp in normalized:
        assignment = session.exec(
            select(StudyExternalTaskAssignment).where(
                StudyExternalTaskAssignment.external_task_id == task.id,
                StudyExternalTaskAssignment.participant_id == inp,
            )
        ).first()
        if assignment:
            items.append(
                DeletePreviewItem(
                    input_value=inp,
                    found=True,
                    participant_id=assignment.participant_id,
                    assigned_token=assignment.assigned_token,
                )
            )
            matched += 1
        else:
            items.append(DeletePreviewItem(input_value=inp, found=False))

    resp = DeletePreviewResponse(
        total_input=len(normalized),
        matched=matched,
        not_found=len(normalized) - matched,
        items=items,
    )
    return jsonable_encoder(resp)


@app.post("/api/admin/studies/{study_name_short}/delete-tokens/by-token/preview")
async def preview_delete_tokens_by_token(
    study_name_short: str,
    payload: DeleteTokensByTokenRequest,
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Preview which tokens would be deleted for the given study+task when supplying tokens.

    Searches both StudyExternalTaskAssignment rows (assigned tokens) and the
    task's open token pool (unassigned tokens in StudyExternalTask.tokens).
    """
    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()
    if not study:
        raise HTTPException(
            status_code=404, detail=f"Study '{study_name_short}' not found"
        )

    task = session.exec(
        select(StudyExternalTask).where(
            StudyExternalTask.study_id == study.id,
            StudyExternalTask.task_key == payload.task_key,
        )
    ).first()
    if not task:
        raise HTTPException(
            status_code=404,
            detail=f"Task '{payload.task_key}' not found in study '{study_name_short}'",
        )
    _require_external_link_task(task)

    normalized = [t.strip() for t in payload.tokens if (t or "").strip()]
    pool_token_set = set(task.tokens or [])
    items: List[DeletePreviewItem] = []
    matched = 0
    for tok in normalized:
        assignment = session.exec(
            select(StudyExternalTaskAssignment).where(
                StudyExternalTaskAssignment.external_task_id == task.id,
                StudyExternalTaskAssignment.assigned_token == tok,
            )
        ).first()
        if assignment:
            items.append(
                DeletePreviewItem(
                    input_value=tok,
                    found=True,
                    participant_id=assignment.participant_id,
                    assigned_token=assignment.assigned_token,
                )
            )
            matched += 1
        elif tok in pool_token_set:
            # Token exists in the open pool (unassigned)
            items.append(
                DeletePreviewItem(
                    input_value=tok,
                    found=True,
                    participant_id=None,
                    assigned_token=tok,
                )
            )
            matched += 1
        else:
            items.append(DeletePreviewItem(input_value=tok, found=False))

    resp = DeletePreviewResponse(
        total_input=len(normalized),
        matched=matched,
        not_found=len(normalized) - matched,
        items=items,
    )
    return jsonable_encoder(resp)


@app.post("/api/admin/studies/{study_name_short}/delete-tokens/by-pid/commit")
async def commit_delete_tokens_by_pid(
    study_name_short: str,
    payload: DeleteTokensByPidRequest,
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Delete StudyExternalTaskAssignment rows scoped to the study+task for the provided participant ids."""
    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()
    if not study:
        raise HTTPException(
            status_code=404, detail=f"Study '{study_name_short}' not found"
        )

    task = session.exec(
        select(StudyExternalTask).where(
            StudyExternalTask.study_id == study.id,
            StudyExternalTask.task_key == payload.task_key,
        )
    ).first()
    if not task:
        raise HTTPException(
            status_code=404,
            detail=f"Task '{payload.task_key}' not found in study '{study_name_short}'",
        )
    _require_external_link_task(task)

    normalized = [p.strip() for p in payload.participant_ids if (p or "").strip()]
    deleted = 0
    for pid in normalized:
        count = (
            session.exec(
                delete(StudyExternalTaskAssignment).where(
                    StudyExternalTaskAssignment.external_task_id == task.id,
                    StudyExternalTaskAssignment.participant_id == pid,
                )
            ).rowcount
            or 0
        )
        deleted += int(count)

    session.commit()
    logger.info(
        "Admin '%s' deleted %s token assignments by participant for study '%s' task '%s'",
        current_admin,
        deleted,
        study_name_short,
        payload.task_key,
    )
    audit_admin_action(
        current_admin,
        f"deleted {deleted} token assignments by participant for study '{study_name_short}' task '{payload.task_key}'",
    )

    return {
        "deleted": deleted,
        "study_name_short": study_name_short,
        "task_key": payload.task_key,
    }


@app.post("/api/admin/studies/{study_name_short}/delete-tokens/by-token/commit")
async def commit_delete_tokens_by_token(
    study_name_short: str,
    payload: DeleteTokensByTokenRequest,
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Delete StudyExternalTaskAssignment rows and pool tokens scoped to the study+task for the provided tokens.

    Removes matching tokens from both the StudyExternalTaskAssignment table
    (assigned tokens) and the task's open token pool (StudyExternalTask.tokens).
    """
    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()
    if not study:
        raise HTTPException(
            status_code=404, detail=f"Study '{study_name_short}' not found"
        )

    task = session.exec(
        select(StudyExternalTask).where(
            StudyExternalTask.study_id == study.id,
            StudyExternalTask.task_key == payload.task_key,
        )
    ).first()
    if not task:
        raise HTTPException(
            status_code=404,
            detail=f"Task '{payload.task_key}' not found in study '{study_name_short}'",
        )
    _require_external_link_task(task)

    normalized = [t.strip() for t in payload.tokens if (t or "").strip()]
    deleted = 0

    # 1. Delete from StudyExternalTaskAssignment (assigned tokens)
    for tok in normalized:
        count = (
            session.exec(
                delete(StudyExternalTaskAssignment).where(
                    StudyExternalTaskAssignment.external_task_id == task.id,
                    StudyExternalTaskAssignment.assigned_token == tok,
                )
            ).rowcount
            or 0
        )
        deleted += int(count)

    # 2. Remove from token pool (unassigned tokens)
    if task.tokens:
        token_set = set(normalized)
        new_pool = [t for t in task.tokens if t not in token_set]
        pool_deleted = len(task.tokens) - len(new_pool)
        deleted += pool_deleted
        task.tokens = new_pool
        session.add(task)

    session.commit()
    logger.info(
        "Admin '%s' deleted %s token assignments by token for study '%s' task '%s'",
        current_admin,
        deleted,
        study_name_short,
        payload.task_key,
    )
    audit_admin_action(
        current_admin,
        f"deleted {deleted} token assignments by token for study '{study_name_short}' task '{payload.task_key}'",
    )

    return {
        "deleted": deleted,
        "study_name_short": study_name_short,
        "task_key": payload.task_key,
    }


@app.post("/api/admin/studies/{study_name_short}/delete-all-tokens/assigned")
async def delete_all_assigned_tokens(
    study_name_short: str,
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Delete ALL StudyExternalTaskAssignment rows for this study (all tasks)."""
    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()
    if not study:
        raise HTTPException(
            status_code=404, detail=f"Study '{study_name_short}' not found"
        )

    external_tasks = session.exec(
        select(StudyExternalTask).where(
            StudyExternalTask.study_id == study.id,
            StudyExternalTask.task_type == TASK_TYPE_EXTERNAL_LINK,
        )
    ).all()
    ext_task_ids = [t.id for t in external_tasks]

    deleted = 0
    if ext_task_ids:
        deleted = (
            session.exec(
                delete(StudyExternalTaskAssignment).where(
                    StudyExternalTaskAssignment.external_task_id.in_(ext_task_ids)
                )
            ).rowcount
            or 0
        )

    session.commit()
    logger.info(
        "Admin '%s' deleted ALL %s assigned tokens for study '%s'",
        current_admin,
        deleted,
        study_name_short,
    )
    audit_admin_action(
        current_admin,
        f"deleted ALL {deleted} assigned tokens for study '{study_name_short}'",
    )
    return {"deleted": deleted, "study_name_short": study_name_short}


@app.post("/api/admin/studies/{study_name_short}/delete-all-tokens/pool")
async def delete_all_pool_tokens(
    study_name_short: str,
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Clear ALL pool tokens (StudyExternalTask.tokens) for this study (all tasks)."""
    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()
    if not study:
        raise HTTPException(
            status_code=404, detail=f"Study '{study_name_short}' not found"
        )

    external_tasks = session.exec(
        select(StudyExternalTask).where(StudyExternalTask.study_id == study.id)
    ).all()

    deleted = 0
    for task in external_tasks:
        deleted += len(task.tokens or [])
        task.tokens = []
        session.add(task)

    session.commit()
    logger.info(
        "Admin '%s' deleted ALL %s pool tokens for study '%s'",
        current_admin,
        deleted,
        study_name_short,
    )
    audit_admin_action(
        current_admin,
        f"deleted ALL {deleted} pool tokens for study '{study_name_short}'",
    )
    return {"deleted": deleted, "study_name_short": study_name_short}


@app.delete("/api/admin/studies/{study_name_short}/participant-data")
async def delete_study_participant_data(
    study_name_short: str,
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Delete all participant data for a study, keeping the study operational.

    Removes every participant-attached row for this study: recorded diary
    activities, per-user external-task assignments, and the study-participant
    associations (consent/instructions/submission flags).

    Study configuration is deliberately kept intact so the study can keep
    running: the study row itself, day labels, timelines, the available
    activities catalog (incl. i18n), the activities-config blobs, and the
    external-task definitions (incl. their token pool, which becomes
    available again once assignments are removed).

    Participants exist only inside a study, so removing the study-participant
    associations is also removing the participants themselves from the admin
    interface, exports, and task assignments. Other studies are unaffected.
    """
    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()
    if not study:
        raise HTTPException(
            status_code=404, detail=f"Study '{study_name_short}' not found"
        )

    # Per-user external-task assignments (scoped to this study's tasks).
    external_task_ids = session.exec(
        select(StudyExternalTask.id).where(StudyExternalTask.study_id == study.id)
    ).all()

    deleted_assignments = 0
    if external_task_ids:
        session.exec(
            delete(StudyInlineTaskResponse).where(
                StudyInlineTaskResponse.study_id == study.id
            )
        )
        deleted_assignments = (
            session.exec(
                delete(StudyExternalTaskAssignment).where(
                    StudyExternalTaskAssignment.external_task_id.in_(external_task_ids)
                )
            ).rowcount
            or 0
        )

    # Recorded diary activities.
    deleted_activities = (
        session.exec(delete(Activity).where(Activity.study_id == study.id)).rowcount
        or 0
    )

    # Study-participant associations (participant membership in this study).
    deleted_participant_associations = (
        session.exec(
            delete(StudyParticipant).where(StudyParticipant.study_id == study.id)
        ).rowcount
        or 0
    )

    delete_study_sessions(session, study.id)
    session.commit()

    logger.info(
        "Admin '%s' deleted all participant data for study '%s' "
        "(activities_deleted=%s, assignments_deleted=%s, participant_associations_deleted=%s).",
        current_admin,
        study_name_short,
        deleted_activities,
        deleted_assignments,
        deleted_participant_associations,
    )
    audit_admin_action(
        current_admin,
        (
            f"deleted all participant data for study '{study_name_short}' "
            f"(activities_deleted={deleted_activities}, "
            f"assignments_deleted={deleted_assignments}, "
            f"participant_associations_deleted={deleted_participant_associations})"
        ),
    )

    return {
        "message": "All participant data deleted",
        "study_name_short": study_name_short,
        "deleted_activities": int(deleted_activities),
        "deleted_external_task_assignments": int(deleted_assignments),
        "deleted_participant_associations": int(deleted_participant_associations),
    }


@app.post("/api/admin/studies/{study_name_short}/auxiliary-data/purge")
async def purge_study_auxiliary_data(
    study_name_short: str,
    payload: AuxiliaryDataPurgeRequest,
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Delete opted-in auxiliary data older than ``older_than_days``.

    This is the age-based retention control for the two datasets that are not
    research data: the unlinked usability signals (``ux_events``) and the
    browser/device snapshots on the participant rows (``client_info``). Diary
    rows, participant associations, consent and study configuration are never
    touched.

    ``dry_run`` defaults to true, so a caller must ask explicitly to delete.
    The response reports how many rows matched and how many were affected, per
    dataset. Deleting a browser snapshot is durable only while the study does
    not collect new ones: a participant who loads the app again while
    ``save_browser_identification`` is on stores a fresh snapshot.

    @param study_name_short Short name of the study.
    @param payload Datasets, retention window and dry-run flag.
    @param current_admin Authenticated admin username.
    @param session Database session dependency.
    @returns The cutoff and per-dataset counts; 400 for an invalid request.
    """
    study = _get_study_or_404(session, study_name_short)

    try:
        summary = purge_auxiliary_data(
            session,
            study=study,
            datasets=payload.datasets,
            older_than_days=payload.older_than_days,
            dry_run=payload.dry_run,
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    counts = " ".join(
        f"{dataset}={summary[dataset]}"
        for dataset in AUXILIARY_DATASETS
        if dataset in summary
    )
    if payload.dry_run:
        logger.info(
            "Admin '%s' previewed auxiliary-data purge for study '%s' (%s).",
            current_admin,
            study_name_short,
            counts,
        )
    else:
        logger.info(
            "Admin '%s' purged auxiliary data for study '%s' (%s).",
            current_admin,
            study_name_short,
            counts,
        )
        audit_admin_action(
            current_admin,
            f"purged auxiliary data for study '{study_name_short}' "
            f"(older_than_days={payload.older_than_days}, {counts})",
        )

    return summary


@app.delete("/api/admin/studies/{study_name_short}")
async def delete_study(
    study_name_short: str,
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Delete a study and all its data.

    This is intended for administrative cleanup (e.g., integration test artifacts).
    Participants belong to the study, so they are deleted with it; other studies
    are unaffected.
    """
    if not delete_study_data(session, study_name_short):
        raise HTTPException(
            status_code=404, detail=f"Study '{study_name_short}' not found"
        )

    session.commit()

    logger.info("Admin '%s' deleted study '%s'", current_admin, study_name_short)
    audit_admin_action(current_admin, f"deleted study '{study_name_short}'")

    return {
        "message": "Study deleted",
        "study_name_short": study_name_short,
    }


def _validate_export_format(
    format: Optional[str], *, default: str = "csv"
) -> str:
    """Normalize and validate the ``format`` query parameter of a data export.

    Unknown values are a client error, not a silent fallback to CSV: a script
    that asks for ``json`` and gets CSV would fail later, far from the cause.
    """
    normalized = (format or default).strip().lower()
    if normalized not in {"csv", "json"}:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported format '{format}'. Use 'csv' or 'json'.",
        )
    return normalized


def build_study_activity_export_rows(
    session: Session,
    study: Study,
    *,
    include_metadata: bool = True,
    include_path: bool = True,
) -> List[Dict[str, Any]]:
    """Rows of the study activities export (the admin CSV/JSON download).

    Shared by ``GET /api/admin/export/{study}/activities`` and
    ``tud studies export-results-csv`` so both produce identical columns.
    Empty when the study has no activities; the caller decides whether that
    is a 404 or a skip.
    """
    # Get all activities for this study with related data
    activities = session.exec(
        select(Activity, DayLabel, Timeline)
        .join(DayLabel, Activity.day_label_id == DayLabel.id)
        .join(Timeline, Activity.timeline_id == Timeline.id)
        .where(Activity.study_id == study.id)
        .order_by(
            Activity.participant_id, DayLabel.display_order, Activity.start_minutes
        )
    ).all()

    # Load the study-participant associations once. Needed for the consent
    # fields (consent studies) and for the instructions-completion timestamp
    # (all studies), which is the best available proxy for when a participant
    # started filling in their diary.
    study_participant_by_id: Dict[str, StudyParticipant] = {
        sp.participant_id: sp
        for sp in session.exec(
            select(StudyParticipant).where(StudyParticipant.study_id == study.id)
        ).all()
    }

    # A proxy child's diary belongs to the child, but consent, instructions and
    # the browser snapshot live on the parent (decision 14). Resolve the owning
    # row once so the export does not report them as missing on every entry.
    family_owner_by_child = (
        family_state_owner(list(study_participant_by_id.values()))
        if is_proxy_study(study)
        else {}
    )
    participant_roles = roles_for(list(study_participant_by_id.values()), study)

    completion_map = _build_participant_completion_map(session, study)

    # Prepare the data with dereferenced fields
    export_data = []
    for activity, day_label, timeline in activities:
        # Duration is the authoritative quantity; the wall-clock start/end
        # times are derived from start + duration and wrapped to a 24 h day.
        # The timeline runs 04:00 -> 04:00 (+1 day), so end_minutes can reach
        # 1680 (= 04:00 next day). Without wrapping, naive `minutes // 60`
        # formatting would emit invalid times like "28:00".
        duration_minutes = activity.end_minutes - activity.start_minutes

        start_clock = activity.start_minutes % (24 * 60)
        end_clock = (activity.start_minutes + duration_minutes) % (24 * 60)

        start_time = f"{start_clock // 60:02d}:{start_clock % 60:02d}"
        end_time = f"{end_clock // 60:02d}:{end_clock % 60:02d}"

        # Base data that everyone wants
        record = {
            # Core activity data
            "activity_id_backend": activity.id,
            "activity_code": activity.activity_code,
            "activity_name": activity.activity_name,
            "frequency": activity.frequency_key or "",
            "start_time": start_time,
            "end_time": end_time,
            "start_minutes": activity.start_minutes,
            "end_minutes": activity.end_minutes,
            "duration_minutes": duration_minutes,
            # Derived on read for the scientists, never stored: minutes since the
            # start of the first reporting day, so day 0 22:00 -> 1320 and 04:00
            # on day 1 -> 1440 instead of restarting at 0 every day.
            "start_minutes_since_diary_start": to_study_relative_minutes(
                day_label.display_order,
                activity.start_minutes,
                study.day_start_minutes,
            ),
            "end_minutes_since_diary_start": to_study_relative_minutes(
                day_label.display_order,
                activity.end_minutes,
                study.day_start_minutes,
            ),
            "category": activity.category,
            # Row identity (D17). Additive columns: existing analyses are
            # unaffected, and the new frontend can be reconciled against an
            # export.
            "client_uuid": activity.client_uuid,
            "group_id": activity.group_id or "",
            "catalogue_version": activity.catalogue_version or "",
            "activity_updated_at": (
                activity.updated_at.isoformat() if activity.updated_at else None
            ),
            # Context data
            "participant_id": activity.participant_id,
            "supplied_participant_id": (
                study_participant_by_id[activity.participant_id].supplied_participant_id
                if activity.participant_id in study_participant_by_id
                else None
            ),
            # parent / child / self. Derived from the roster, so a row cannot
            # disagree with who actually filled in the diary.
            "participant_role": participant_roles.get(activity.participant_id),
            "day_label": day_label.name,
            "day_label_index": day_label.display_order,
            "timeline_name": timeline.name,
            "timeline_display_name": timeline.display_name,
            "timeline_mode": timeline.mode,
            # Study info
            "study_name": study.name,
            "study_name_short": study.name_short,
            "study_id": study.id,
        }

        # Instructions-completion time: the participant clicked "Continue" on
        # the instructions page, right before entering the diary. It is the
        # best available proxy for when they started filling in their diary.
        # None when the study shows no instructions page or the participant
        # never completed that step. Researchers can combine this with
        # participant_diary_completed_at to compute filling duration themselves.
        study_participant = study_participant_by_id.get(activity.participant_id)
        state_owner = family_owner_by_child.get(activity.participant_id, study_participant)
        record["participant_instructions_completed_at"] = (
            state_owner.instructions_completed_at.isoformat()
            if state_owner and state_owner.instructions_completed_at
            else None
        )

        if study.require_consent:
            consent_decided_at = (
                state_owner.consent_decided_at.isoformat()
                if state_owner and state_owner.consent_decided_at
                else None
            )
            record.update(
                {
                    "study_requires_consent": True,
                    "participant_consent_given": (
                        state_owner.consent_given if state_owner else None
                    ),
                    "participant_consent_decided_at": consent_decided_at,
                    "participant_consent_text_revision": (
                        state_owner.consent_text_revision if state_owner else None
                    ),
                }
            )

        comp = completion_map.get(activity.participant_id, {})
        diary_at = comp.get("diary_completed_at")
        everything_at = comp.get("everything_completed_at")
        study_submitted = comp.get("study_submitted_at")
        record.update(
            {
                "participant_diary_completed_at": (
                    diary_at.isoformat() if diary_at else None
                ),
                "participant_everything_completed_at": (
                    everything_at.isoformat() if everything_at else None
                ),
                "participant_study_submitted_at": (
                    study_submitted.isoformat() if study_submitted else None
                ),
                "participant_all_days_meet_min_coverage": comp.get(
                    "all_days_meet_min_coverage", False
                ),
                "participant_days_with_data": comp.get("days_with_data", 0),
                "participant_days_meeting_min_coverage": comp.get(
                    "days_meeting_min_coverage", 0
                ),
                "participant_total_days": comp.get("total_days", 0),
            }
        )

        # Per-day status columns: day_0_status, day_1_status, ...
        day_status = comp.get("day_status", {})
        for day_idx, day_state in day_status.items():
            record[f"day_{day_idx}_status"] = day_state

        task_times = comp.get("task_confirmed_at", {})
        for task_key, confirmed_at in task_times.items():
            col = f"participant_task_{task_key}_completed_at"
            record[col] = confirmed_at.isoformat() if confirmed_at else None

        # Add parent activity info if available
        if activity.parent_activity_code:
            record["parent_activity_code"] = activity.parent_activity_code
        else:
            record["parent_activity_code"] = ""

        # Add metadata if requested
        if include_metadata:
            study_participant = study_participant_by_id.get(activity.participant_id)
            record.update(
                {
                    "created_at": activity.created_at.isoformat(),
                    "data_collection_start": study.data_collection_start.isoformat(),
                    "data_collection_end": study.data_collection_end.isoformat(),
                    # The participant's join date in this study. There is no
                    # server-wide participant record any more.
                    "participant_created_at": (
                        study_participant.created_at.isoformat()
                        if study_participant
                        else None
                    ),
                    "timeline_description": timeline.description or "",
                    "timeline_min_coverage": timeline.min_coverage or 0,
                    # Origin of the *_since_diary_start columns, so an analysis
                    # can move them to any other anchor (e.g. midnight).
                    "study_day_start_minutes": study.day_start_minutes,
                }
            )

        # Add activity path components if requested
        if include_path:
            # Parse the activity_path_frontend to get structured components
            path_parts = {}
            if activity.activity_path_frontend:
                parts = activity.activity_path_frontend.split(" > ")
                for part in parts:
                    if ":" in part:
                        key, value = part.split(":", 1)
                        path_parts[f"path_{key}"] = value

            record.update(
                {"activity_path_full": activity.activity_path_frontend, **path_parts}
            )

        export_data.append(record)

    return export_data


def build_study_participant_export_rows(
    session: Session,
    study: Study,
    *,
    only_with_client_info: bool = False,
) -> List[Dict[str, Any]]:
    """Rows of the study participant export (the admin CSV/JSON download).

    Shared by ``GET /api/admin/export/{study}/participants`` and
    ``tud studies export-results-csv``. Empty when the study has no matching
    participants; the caller decides whether that is a 404 or a skip.
    """
    study_participants = session.exec(
        select(StudyParticipant)
        .where(StudyParticipant.study_id == study.id)
        .order_by(StudyParticipant.participant_id)
    ).all()

    completion_map = _build_participant_completion_map(session, study)
    roles = roles_for(study_participants, study)
    # Consent and instructions are family-level in a proxy study (parent row),
    # while the diary rows belong to the children.
    family_owner_by_child = (
        family_state_owner(study_participants) if is_proxy_study(study) else {}
    )

    inline_tasks = session.exec(
        select(StudyExternalTask)
        .where(
            StudyExternalTask.study_id == study.id,
            StudyExternalTask.task_type == TASK_TYPE_INLINE_QUESTIONNAIRE,
        )
        .order_by(StudyExternalTask.task_key)
    ).all()
    inline_task_by_id = {task.id: task for task in inline_tasks}
    inline_question_keys_by_task_key: Dict[str, List[str]] = {
        task.task_key: question_keys_from_sections(sections_from_config(task.config))
        for task in inline_tasks
    }
    inline_answers_by_participant_task: Dict[Tuple[str, str], Dict[str, Any]] = {}
    if inline_tasks:
        response_rows = session.exec(
            select(StudyInlineTaskResponse, StudyExternalTaskAssignment)
            .join(
                StudyExternalTaskAssignment,
                StudyExternalTaskAssignment.id
                == StudyInlineTaskResponse.assignment_id,
            )
            .where(StudyInlineTaskResponse.study_id == study.id)
        ).all()
        for response, assignment in response_rows:
            task = inline_task_by_id.get(assignment.external_task_id)
            if not task:
                continue
            question_keys = inline_question_keys_by_task_key.setdefault(
                task.task_key, []
            )
            for question_key in question_keys_from_sections(
                response.questionnaire_snapshot or []
            ):
                if question_key not in question_keys:
                    question_keys.append(question_key)
            inline_answers_by_participant_task[
                (assignment.participant_id, task.task_key)
            ] = response.answers if isinstance(response.answers, dict) else {}

    export_data = []
    for study_participant in study_participants:
        state_owner = family_owner_by_child.get(
            study_participant.participant_id, study_participant
        )
        record: Dict[str, Any] = {
            "participant_id": study_participant.participant_id,
            "supplied_participant_id": study_participant.supplied_participant_id,
            # The parent whose family this child belongs to; empty for parents
            # and for self-report studies.
            "proxy_participant_id": study_participant.proxy_participant_id,
            # parent / child / self. Derived from the roster, so it cannot
            # disagree with who actually fills in a diary.
            "participant_role": roles.get(study_participant.participant_id),
            # The date the participant joined this study. Kept under the old
            # column name for analyses that already read it; participants have no
            # server-wide record any more.
            "participant_created_at": study_participant.created_at.isoformat(),
            "study_name": study.name,
            "study_name_short": study.name_short,
            "study_id": study.id,
            "participant_study_association_created_at": (
                study_participant.created_at.isoformat()
            ),
            "participant_instructions_completed": bool(
                state_owner.instructions_completed
            ),
            "participant_instructions_completed_at": (
                state_owner.instructions_completed_at.isoformat()
                if state_owner.instructions_completed_at
                else None
            ),
            "participant_study_first_seen_at": (
                state_owner.study_first_seen_at.isoformat()
                if state_owner.study_first_seen_at
                else None
            ),
            "participant_study_started_at": (
                state_owner.study_started_at.isoformat()
                if state_owner.study_started_at
                else None
            ),
            "participant_instructions_entered_at": (
                state_owner.instructions_entered_at.isoformat()
                if state_owner.instructions_entered_at
                else None
            ),
            "participant_diary_entered_at": (
                study_participant.diary_entered_at.isoformat()
                if study_participant.diary_entered_at
                else None
            ),
            "participant_study_submitted_at": (
                study_participant.study_submitted_at.isoformat()
                if study_participant.study_submitted_at
                else None
            ),
        }

        if study.require_consent:
            record.update(
                {
                    "study_requires_consent": True,
                    "participant_consent_given": state_owner.consent_given,
                    "participant_consent_decided_at": (
                        state_owner.consent_decided_at.isoformat()
                        if state_owner.consent_decided_at
                        else None
                    ),
                    "participant_consent_entered_at": (
                        state_owner.consent_entered_at.isoformat()
                        if state_owner.consent_entered_at
                        else None
                    ),
                    "participant_consent_text_revision": (
                        state_owner.consent_text_revision
                    ),
                }
            )

        comp = completion_map.get(study_participant.participant_id, {})
        diary_at = comp.get("diary_completed_at")
        everything_at = comp.get("everything_completed_at")
        record.update(
            {
                "participant_diary_completed_at": (
                    diary_at.isoformat() if diary_at else None
                ),
                "participant_everything_completed_at": (
                    everything_at.isoformat() if everything_at else None
                ),
                "participant_all_days_meet_min_coverage": comp.get(
                    "all_days_meet_min_coverage", False
                ),
                "participant_days_with_data": comp.get("days_with_data", 0),
                "participant_days_meeting_min_coverage": comp.get(
                    "days_meeting_min_coverage", 0
                ),
                "participant_total_days": comp.get("total_days", 0),
            }
        )

        if study.allow_skip_timeuse:
            # A skip closes the diary without filling it; without these columns
            # it would look like a (possibly partial) submission. Only the
            # participant export carries them, like the client-info block.
            record.update(
                {
                    "participant_skipped_at": (
                        study_participant.skipped_at.isoformat()
                        if study_participant.skipped_at
                        else None
                    ),
                    "participant_skip_reason_code": study_participant.skip_reason_code,
                    "participant_skip_note": study_participant.skip_note,
                }
            )

        for day_idx, day_state in comp.get("day_status", {}).items():
            record[f"day_{day_idx}_status"] = day_state

        for task_key, confirmed_at in comp.get("task_confirmed_at", {}).items():
            record[f"participant_task_{task_key}_completed_at"] = (
                confirmed_at.isoformat() if confirmed_at else None
            )
            record[f"participant_task_{task_key}_confirmation_source"] = comp.get(
                "task_confirmation_source", {}
            ).get(task_key)
            record[f"participant_task_{task_key}_confirmed_by"] = comp.get(
                "task_confirmed_by", {}
            ).get(task_key)

        for task_key, question_keys in inline_question_keys_by_task_key.items():
            task_answers = inline_answers_by_participant_task.get(
                (study_participant.participant_id, task_key), {}
            )
            for question_key in question_keys:
                record[f"participant_task_{task_key}_answer_{question_key}"] = (
                    task_answers.get(question_key)
                )

        # One row per participant, so the full stored blob is safe to include.
        # A study that does not collect this data contributes no columns.
        record.update(
            _client_info_export_columns(
                study_participant,
                enabled=study.save_browser_identification,
                include_raw_json=True,
            )
        )

        if only_with_client_info and not record.get("client_info_collected"):
            continue

        export_data.append(record)

    return export_data


@app.get("/api/admin/export/{study_name_short}/activities")
async def export_study_activities(
    request: Request,
    study_name_short: str,
    format: Optional[str] = Query("csv", description="Output format: 'csv' or 'json'"),
    include_metadata: Optional[bool] = Query(
        True, description="Include metadata columns"
    ),
    include_path: Optional[bool] = Query(
        True, description="Include activity path columns"
    ),
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """
    Export activities for a specific study in CSV or JSON format.
    Defaults to CSV format for scientific analysis.

    Rows are ordered by participant, then day label display order, then start
    time. On top of the stored clock values each row carries
    `start_minutes_since_diary_start` / `end_minutes_since_diary_start`: derived,
    non-authoritative minutes since the start of the first reporting day (day
    label 0), so day 0 22:00 is 1320 and 04:00 on day 1 is 1440.
    `study_day_start_minutes` (metadata) documents the origin of that axis.

    @param request FastAPI request object.
    @param study_name_short Short name of the study to export.
    @param format Output format, either `csv` or `json`.
    @param include_metadata Whether metadata columns are included.
    @param include_path Whether activity path columns are included.
    @param current_admin Authenticated admin username from Basic Auth dependency.
    @param session Database session dependency.
    @returns A file-download response containing exported activities for the study.
    """

    format = _validate_export_format(format)
    logger.info(
        f"Admin '{current_admin}' requested export of activities for study '{study_name_short}' in format '{format}'"
    )

    # Validate study exists
    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()

    if not study:
        raise HTTPException(
            status_code=404, detail=f"Study '{study_name_short}' not found"
        )

    export_data = build_study_activity_export_rows(
        session,
        study,
        include_metadata=bool(include_metadata),
        include_path=bool(include_path),
    )

    if not export_data:
        raise HTTPException(
            status_code=404,
            detail=f"No activities found for study '{study_name_short}'",
        )

    # Generate filename with timestamp
    timestamp = utc_now().strftime("%Y%m%d_%H%M%S")
    filename = f"{study_name_short}_activities_{timestamp}"

    audit_admin_action(
        current_admin,
        (
            f"downloaded activities export for study '{study_name_short}' "
            f"(format={format}, records={len(export_data)}, include_metadata={include_metadata}, include_path={include_path})"
        ),
    )

    if format == "json":
        return export_json(export_data, filename)
    else:
        return export_csv(export_data, filename, utf8_bom=True)


@app.get("/api/admin/export/{study_name_short}/participants")
async def export_study_participants(
    request: Request,
    study_name_short: str,
    format: Optional[str] = Query("csv", description="Output format: 'csv' or 'json'"),
    only_with_client_info: Optional[bool] = Query(
        False,
        description=(
            "When true, export only participants for whom browser identification "
            "data was actually stored. Requires a study that collects it."
        ),
    ),
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Export one row per study participant.

    This export has a participant-level grain, in contrast to the activities
    export (one row per activity), so participants who never logged a single
    activity -- the drop-outs most likely to reveal device problems -- are still
    represented. It intentionally contains **no activity data**; join it to the
    activities export on ``participant_id`` when per-activity context is needed.

    It is also the only export that carries the browser/device identification
    (``client_*`` columns), because that data is captured once per participant:
    repeating it on every activity row would add columns without information.
    A study with ``save_browser_identification`` disabled gets no ``client_*``
    columns at all. A proxy study stores the snapshot on the parent
    (decision 14), so ``only_with_client_info`` selects parent rows and omits
    the children whose diaries were filled in from that browser.

    Studies that allow skipping (``allow_skip_timeuse``) also get the three
    ``participant_skip*`` columns; ``study_submitted_at`` alone cannot tell a
    skipped diary from a filled one.

    Display names are deliberately absent: the participant label ("Tim") lives
    in the runtime config backup, and never in a result export, so analysis
    data cannot be associated with a person's name.

    @param request FastAPI request object.
    @param study_name_short Short name of the study to export.
    @param format Output format, either `csv` or `json`.
    @param only_with_client_info When true, skip participants without stored
        browser data.
    @param current_admin Authenticated admin username from Basic Auth dependency.
    @param session Database session dependency.
    @returns A file-download response with one record per study participant.
    """
    format = _validate_export_format(format)
    logger.info(
        f"Admin '{current_admin}' requested participant export for study '{study_name_short}' in format '{format}'"
    )

    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()

    if not study:
        raise HTTPException(
            status_code=404, detail=f"Study '{study_name_short}' not found"
        )

    if only_with_client_info and not study.save_browser_identification:
        # "Nothing to filter" is a configuration answer, not an empty result.
        raise HTTPException(
            status_code=400,
            detail=(
                f"Study '{study_name_short}' does not collect browser "
                "identification (save_browser_identification is disabled)"
            ),
        )

    export_data = build_study_participant_export_rows(
        session,
        study,
        only_with_client_info=bool(only_with_client_info),
    )

    if not export_data:
        has_any_participant = (
            session.exec(
                select(StudyParticipant.id)
                .where(StudyParticipant.study_id == study.id)
                .limit(1)
            ).first()
            is not None
        )
        if not has_any_participant:
            raise HTTPException(
                status_code=404,
                detail=f"No participants found for study '{study_name_short}'",
            )
        raise HTTPException(
            status_code=404,
            detail=(
                f"No participants to export for study '{study_name_short}'"
                + (
                    " with stored browser identification data"
                    if only_with_client_info
                    else ""
                )
            ),
        )

    timestamp = utc_now().strftime("%Y%m%d_%H%M%S")
    filename = f"{study_name_short}_participants_{timestamp}"

    audit_admin_action(
        current_admin,
        (
            f"downloaded participant export for study '{study_name_short}' "
            f"(format={format}, records={len(export_data)}, "
            f"only_with_client_info={only_with_client_info})"
        ),
    )

    if format == "json":
        return export_json(export_data, filename)
    else:
        return export_csv(export_data, filename, utf8_bom=True)


# ─────────────────────────────────────────────────────────────────────────────
# Admin backup extraction API
#
# Read-only endpoints for an admin team that copies TRAC data into a separate
# system. They are split by grain so the copy can be loaded without joins and
# without de-duplication:
#
#   GET /api/admin/studies       reference data (study metadata, day labels,
#                                timelines, activity definitions) so the copy
#                                stays interpretable without the source server
#   GET /api/admin/participants  one row per participant-per-study, incl. the
#                                submission status ("who has finished, when?")
#   GET /api/admin/activities    one row per reported activity
#
# Intended workflow: poll /participants for newly submitted participants, then
# pull those participants' rows from /activities once. Pulling once is safe
# because a submitted study is immutable - see the post-submission guards on the
# participant write endpoints (day save, copy day, consent).
#
# This is deliberately NOT the /api/admin/export/{study}/... family: those
# exports are built for scientists doing statistical analysis and repeat
# participant-level columns on every activity row, which makes them unusable as
# a relational copy.
#
# All three are restricted to super admins and to read-only backup accounts
# (TUD_API_BACKUP_USERS): scientists manage their own studies, running server
# backups is not their job. Backup accounts are denied everywhere else by
# require_admin_identity, so this dependency is the only way in for them.
# ─────────────────────────────────────────────────────────────────────────────

# Page size of the activity extract, counted in PARTICIPANTS (a participant
# contributes days x timelines x entries rows). The default keeps a page in the
# low megabytes even for a data-heavy study; measured at ~670 bytes per row, so
# 200 participants x 7 days x 30 entries is ~40k rows / ~27 MB of JSON.
EXTRACT_ACTIVITIES_PAGE_PARTICIPANTS = 200
EXTRACT_ACTIVITIES_MAX_PAGE_PARTICIPANTS = 2000


def _resolve_extract_study_filter(
    session: Session, study_short_names: Optional[List[str]]
) -> List[Study]:
    """Resolve the optional ``study`` query filter into Study rows.

    Without a filter every study is returned, ordered by the immutable numeric
    id (never by ``name_short``, which admins can rename). Requested studies
    that do not exist raise 404 so an extractor cannot silently copy less than
    it asked for.

    @param session Database session.
    @param study_short_names Zero or more ``name_short`` values to include.
    @returns The matching studies, possibly an empty list for an empty database.
    """
    query = select(Study).order_by(Study.id)
    if study_short_names:
        query = query.where(Study.name_short.in_(study_short_names))

    studies = list(session.exec(query).all())

    if study_short_names:
        missing = sorted(set(study_short_names) - {s.name_short for s in studies})
        if missing:
            raise HTTPException(
                status_code=404,
                detail=f"Study/studies not found: {', '.join(missing)}",
            )

    return studies


def _validate_extract_format(format: str) -> str:
    """Normalize and validate the ``format`` query parameter for extracts."""
    return _validate_export_format(format, default="json")


def _encode_activity_cursor(study_id: int, participant_id: str) -> str:
    """Encode a page position as an opaque cursor for the activities extract."""
    return f"{study_id}:{participant_id}"


def _parse_activity_cursor(cursor: str) -> Tuple[int, str]:
    """Decode a cursor produced by :func:`_encode_activity_cursor`.

    Raises HTTP 400 for anything else, so a client that mangles the cursor gets
    a clear error instead of a silently wrong page.
    """
    study_part, separator, participant_part = (cursor or "").partition(":")
    valid = separator and participant_part
    if valid:
        try:
            return int(study_part), participant_part
        except ValueError:
            valid = False
    raise HTTPException(
        status_code=400,
        detail=(
            f"Invalid cursor '{cursor}'. Pass the 'next_cursor' value from the "
            "previous page unchanged."
        ),
    )


def _key_after(
    study_id_column, participant_id_column, study_id: int, participant_id: str
):
    """SQL predicate for ``(study_id, participant_id)`` keys strictly after the given one.

    Extraction pages are half-open key ranges ordered by
    ``(study_id, participant_id)``. Two range predicates therefore carry the
    whole page boundary - no condition per participant, and no dialect-specific
    tuple comparison.
    """
    return sa_or_(
        study_id_column > study_id,
        sa_and_(
            study_id_column == study_id,
            participant_id_column > participant_id,
        ),
    )


def _key_before(
    study_id_column, participant_id_column, study_id: int, participant_id: str
):
    """SQL predicate for ``(study_id, participant_id)`` keys strictly before the given one."""
    return sa_or_(
        study_id_column < study_id,
        sa_and_(
            study_id_column == study_id,
            participant_id_column < participant_id,
        ),
    )


def _extract_response(
    records: List[Dict[str, Any]],
    filename: str,
    format: str,
    *,
    extra_metadata: Optional[Dict[str, Any]] = None,
    headers: Optional[Dict[str, str]] = None,
) -> Response:
    """Render extraction records as JSON or CSV, allowing an empty result.

    Pagination state goes into the JSON metadata envelope and into response
    headers: headers are the only channel both formats share, so a CSV consumer
    can follow the cursor too.
    """
    if format == "csv":
        response = export_csv(records, filename, allow_empty=True)
    else:
        response = export_json(
            records,
            filename,
            allow_empty=True,
            extra_metadata=extra_metadata,
        )

    for header_name, header_value in (headers or {}).items():
        response.headers[header_name] = header_value

    return response


@app.get("/api/admin/studies")
async def admin_extract_studies(
    study: Optional[List[str]] = Query(
        None,
        description=(
            "Short name of a study to include; repeat the parameter to select "
            "several. Omit to include every study."
        ),
    ),
    identity: AdminIdentity = Depends(require_extraction_identity),
    session: Session = Depends(get_session),
):
    """Export study configuration/reference data so an off-server copy is self-contained.

    Returns one record per study containing the study metadata, its day labels,
    its timelines (including ``min_coverage``) and the per-language
    ``activities_json_data`` blobs. ``report_mode`` and
    ``participant_id_policy`` explain what the participant ids mean: a proxy
    study's rows are parents and children, and an ``alias`` study's
    ``participant_id`` is a generated app key rather than the supplied id.
    Together with the id/key columns on the participant and activity extracts
    this is enough to interpret the copied diary rows without the source server.

    JSON only: the payload is nested (lists of day labels/timelines/language
    blobs), which CSV cannot represent meaningfully.

    @param study Optional repeated ``name_short`` filter.
    @param identity Authenticated super admin or backup identity, used for audit logging.
    @param session Database session dependency.
    @returns A JSON document with one record per study.
    """
    studies = _resolve_extract_study_filter(session, study)

    records: List[Dict[str, Any]] = []
    for current_study in studies:
        day_labels = session.exec(
            select(DayLabel)
            .where(DayLabel.study_id == current_study.id)
            .order_by(DayLabel.display_order)
        ).all()
        timelines = session.exec(
            select(Timeline)
            .where(Timeline.study_id == current_study.id)
            .order_by(Timeline.name)
        ).all()
        activity_configs = session.exec(
            select(StudyActivityConfigBlob)
            .where(StudyActivityConfigBlob.study_id == current_study.id)
            .order_by(StudyActivityConfigBlob.language)
        ).all()

        records.append(
            {
                "study_id": current_study.id,
                "name": current_study.name,
                "name_short": current_study.name_short,
                "description": current_study.description,
                "default_language": current_study.default_language,
                "activities_json_url": current_study.activities_json_url,
                "data_collection_start": current_study.data_collection_start.isoformat(),
                "data_collection_end": current_study.data_collection_end.isoformat(),
                "created_at": current_study.created_at.isoformat(),
                # How the study is filled in and how the id columns relate:
                # without these a copy cannot tell a parent/child role apart or
                # know whether `participant_id` is the supplied id or an alias.
                "report_mode": current_study.report_mode,
                "participant_id_policy": current_study.participant_id_policy,
                # Behavioural flags: needed to interpret what was shown to the
                # participant (e.g. whether a consent step or a skip button
                # existed at all).
                "allow_unlisted_participants": current_study.allow_unlisted_participants,
                "is_listed_publicly": current_study.is_listed_publicly,
                "require_consent": current_study.require_consent,
                "is_paused": current_study.is_paused,
                "allow_skip_timeuse": current_study.allow_skip_timeuse,
                "show_skip_option_in_review_screen": current_study.show_skip_option_in_review_screen,
                "allow_diary_feedback": current_study.allow_diary_feedback,
                "allow_template_copy": current_study.allow_template_copy,
                "require_diary_before_external_tasks": (
                    current_study.require_diary_before_external_tasks
                ),
                "hide_server_wide_links": current_study.hide_server_wide_links,
                "save_browser_identification": current_study.save_browser_identification,
                "save_ux_events": current_study.save_ux_events,
                "inactivity_timeout_minutes": current_study.inactivity_timeout_minutes,
                "owner_usernames": current_study.owner_usernames,
                "footer_links": current_study.footer_links,
                "study_texts": {
                    "intro": current_study.study_text_intro,
                    "instructions": current_study.study_text_instructions,
                    "instructions_title": current_study.study_text_instructions_title,
                    "consent": current_study.study_text_consent,
                    "end_completed": current_study.study_text_end_completed,
                    "end_skipped": current_study.study_text_end_skipped,
                    "end_noconsent": current_study.study_text_end_noconsent,
                    "proxy_handoff": current_study.study_text_proxy_handoff,
                    "inactivity_page_custom_text": (
                        current_study.inactivity_page_custom_text
                    ),
                },
                "day_labels": [
                    {
                        "name": day_label.name,
                        "display_order": day_label.display_order,
                        "display_name": day_label.display_name,
                        "display_names": day_label.display_names,
                    }
                    for day_label in day_labels
                ],
                # Presentation config: the copy dialog's shortcut groups.
                "day_groups": list(current_study.day_groups or []),
                "timelines": [
                    {
                        "name": timeline.name,
                        "display_name": timeline.display_name,
                        "description": timeline.description,
                        "mode": timeline.mode,
                        "min_coverage": timeline.min_coverage,
                    }
                    for timeline in timelines
                ],
                "activity_configs": [
                    {
                        "language": config.language,
                        "content_hash": config.content_hash,
                        "updated_at": config.updated_at.isoformat(),
                        "activities_json_data": config.activities_json_data,
                    }
                    for config in activity_configs
                ],
            }
        )

    timestamp = utc_now().strftime("%Y%m%d_%H%M%S")
    audit_admin_action(
        identity.username,
        (
            "downloaded admin study reference extract "
            f"(studies={[s.name_short for s in studies]}, records={len(records)})"
        ),
    )

    return export_json(records, f"admin_studies_{timestamp}", allow_empty=True)


#: How many stored values the encryption health check looks at. Small on
#: purpose: it answers "can this deployment still read what it wrote?", which a
#: handful of rows settles.
ENCRYPTION_PROBE_LIMIT = 20


@app.get("/api/admin/diagnostics/encryption")
async def encryption_diagnostics(
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Can this deployment read the encrypted columns? (§7.6)

    A wrong or missing key has to be found *before* a parent hits it, and the
    parent cannot be helped by a fallback: showing a pid instead of a child's
    name does not tell twins apart. So the check is an admin action that can be
    run after a key change, a restore or a redeploy.

    Reads at most ``ENCRYPTION_PROBE_LIMIT`` stored names across all studies and
    reports counts plus the participant ids that failed. It never returns, logs
    or raises with a name or a token, and it never fails the request: an
    unreadable value is a finding, not an error.

    @param current_admin Authenticated admin username.
    @param session Database session dependency.
    @returns Key count, sampled/decrypted/failed counts, and the failing ids.
    """
    try:
        key_count = len(configured_keys())
    except EncryptionConfigError as error:
        key_count = 0
        config_error = str(error)
    else:
        config_error = None

    if key_count == 0:
        return {
            "status": "not_configured",
            "configured_keys": 0,
            "checked": 0,
            "decrypted": 0,
            "failed": 0,
            "failed_values": [],
            "message": config_error
            or (
                "No field-encryption key is configured. Encrypted values cannot "
                "be stored or read."
            ),
        }

    # Both sealed columns, because a broken deadline token blocks every write of
    # a family just as a broken name token blocks its page: an admin check that
    # only looked at names would call that server healthy.
    sampled = session.exec(
        select(
            StudyParticipant.participant_id,
            StudyParticipant.subject_name_encrypted,
            StudyParticipant.proxy_deadline_at_encrypted,
        )
        .where(
            sa_or_(
                StudyParticipant.subject_name_encrypted.is_not(None),
                StudyParticipant.proxy_deadline_at_encrypted.is_not(None),
            )
        )
        .order_by(StudyParticipant.id)
        .limit(ENCRYPTION_PROBE_LIMIT)
    ).all()

    items = []
    for participant_id, name_token, deadline_token in sampled:
        items.append((f"{participant_id}:name", name_token, participant_id))
        items.append((f"{participant_id}:deadline", deadline_token, participant_id))

    result = probe_encrypted_values(items)

    audit_admin_action(
        current_admin,
        (
            "ran the encryption diagnostics "
            f"(configured_keys={key_count}, checked={result.checked}, "
            f"failed={result.failed})"
        ),
    )
    return {
        "status": "ok" if result.failed == 0 else "failures",
        "configured_keys": key_count,
        "checked": result.checked,
        "decrypted": result.decrypted,
        "failed": result.failed,
        # "participant:column", so an operator can tell a name token from a
        # deadline token without going back to the database.
        "failed_values": list(result.failed_ids),
        "message": (
            "All sampled values could be read."
            if result.failed == 0
            else (
                "Some stored values cannot be decrypted with the configured key. "
                "Check TUD_FIELD_ENCRYPTION_KEYS."
            )
        ),
    }


@app.get("/api/admin/participants")
async def admin_extract_participants(
    study: Optional[List[str]] = Query(
        None,
        description=(
            "Short name of a study to include; repeat the parameter to select "
            "several. Omit to include every study."
        ),
    ),
    submitted: Optional[bool] = Query(
        None,
        description=(
            "Filter by submission status: true = only submitted participants, "
            "false = only participants who have not submitted. Omit for all."
        ),
    ),
    submitted_after: Optional[datetime] = Query(
        None,
        description=(
            "Only participants whose submission happened at or after this "
            "ISO 8601 timestamp. Useful for incremental polling."
        ),
    ),
    format: str = Query("json", description="Output format: 'json' or 'csv'"),
    identity: AdminIdentity = Depends(require_extraction_identity),
    session: Session = Depends(get_session),
):
    """Export one row per participant-per-study, including their completion status.

    ``submitted`` mirrors completion: for a self-report participant or a proxy
    child it is ``study_submitted_at``; for a proxy parent it is the moment the
    last child finished (a parent never submits itself). **Submission is the
    definition of "done"** - external task confirmations are deliberately
    ignored here. From that moment the diary is immutable (see the
    post-submission guards on the participant write endpoints), so a submitted
    participant can be pulled exactly once and the copy stays valid.

    ``submitted_after`` makes the endpoint usable as a poll target: a script can
    remember the newest ``effective_submitted_at`` it has already copied and ask
    only for what came after it.

    Participants who never logged an activity are included (they are the
    drop-outs); their day statuses are reported as ``empty``. An empty result is
    a normal 200 with no records, not a 404.

    @param study Optional repeated ``name_short`` filter.
    @param submitted Optional submission-status filter.
    @param submitted_after Optional lower bound on ``study_submitted_at``.
    @param format Output format, ``json`` (default) or ``csv``.
    @param identity Authenticated super admin or backup identity, used for audit logging.
    @param session Database session dependency.
    @returns A file-download response with one record per participant-per-study.
    """
    normalized_format = _validate_extract_format(format)
    studies = _resolve_extract_study_filter(session, study)

    # Compare on normalized UTC wall time so the same code works on PostgreSQL
    # (tz-aware column) and SQLite (naive column).
    cutoff = (
        _to_utc_naive(_coerce_utc_aware(submitted_after))
        if submitted_after is not None
        else None
    )

    records: List[Dict[str, Any]] = []
    for current_study in studies:
        day_label_orders = list(
            session.exec(
                select(DayLabel.display_order)
                .where(DayLabel.study_id == current_study.id)
                .order_by(DayLabel.display_order)
            ).all()
        )

        query = select(StudyParticipant).where(
            StudyParticipant.study_id == current_study.id
        )

        study_participants = session.exec(
            query.order_by(StudyParticipant.participant_id)
        ).all()

        roles = roles_for(study_participants, current_study)
        children_lookup = children_by_parent(study_participants)

        selected: List[Tuple[StudyParticipant, Optional[str], Optional[datetime]]] = []
        for study_participant in study_participants:
            submitted_at = study_participant.study_submitted_at
            # A parent never submits (decision 15); the family is done when its
            # children are. The filter must therefore run on the derived state,
            # not on the parent row's own NULL timestamp, or a finished family's
            # parent would show up as "not submitted" forever.
            children = children_lookup.get(study_participant.participant_id, [])
            effective_submitted_at = (
                family_submitted_at(children) if children else submitted_at
            )
            effective_submitted = effective_submitted_at is not None

            if submitted is True and not effective_submitted:
                continue
            if submitted is False and effective_submitted:
                continue
            if cutoff is not None and (
                effective_submitted_at is None
                or _to_utc_naive(effective_submitted_at) < cutoff
            ):
                continue

            selected.append(
                (
                    study_participant,
                    roles.get(study_participant.participant_id),
                    effective_submitted_at,
                )
            )

        completion_map = (
            _build_participant_completion_map(
                session,
                current_study,
                [participant.participant_id for participant, _, _ in selected],
            )
            if selected
            else {}
        )

        for study_participant, role, effective_submitted_at in selected:
            submitted_at = study_participant.study_submitted_at
            effective_submitted = effective_submitted_at is not None

            completion = completion_map.get(study_participant.participant_id) or {}
            day_status = completion.get("day_status") or {}

            record: Dict[str, Any] = {
                "study_id": current_study.id,
                "study_name": current_study.name,
                "study_name_short": current_study.name_short,
                "participant_id": study_participant.participant_id,
                "supplied_participant_id": study_participant.supplied_participant_id,
                "participant_role": role,
                "participant_study_created_at": study_participant.created_at.isoformat(),
                "submitted": effective_submitted,
                "study_submitted_at": (
                    submitted_at.isoformat() if submitted_at else None
                ),
                # For a proxy parent this is when the last child finished; for
                # everyone else it equals study_submitted_at. This is the value
                # `submitted_after` compares against, so it is also the watermark
                # an incremental backup should keep.
                "effective_submitted_at": (
                    effective_submitted_at.isoformat()
                    if effective_submitted_at
                    else None
                ),
                "total_days": len(day_label_orders),
                "days_with_data": completion.get("days_with_data", 0),
                "days_meeting_min_coverage": completion.get(
                    "days_meeting_min_coverage", 0
                ),
                "all_days_meet_min_coverage": completion.get(
                    "all_days_meet_min_coverage", False
                ),
            }

            # Flat per-day columns so the row survives a CSV round-trip. Every
            # day label of the study gets a column, defaulting to "empty" for
            # participants the completion map does not know about (no data yet).
            for day_order in day_label_orders:
                record[f"day_{day_order}_status"] = day_status.get(day_order, "empty")

            records.append(record)

    timestamp = utc_now().strftime("%Y%m%d_%H%M%S")
    audit_admin_action(
        identity.username,
        (
            "downloaded admin participant extract "
            f"(studies={[s.name_short for s in studies]}, submitted={submitted}, "
            f"submitted_after={submitted_after.isoformat() if submitted_after else None}, "
            f"format={normalized_format}, records={len(records)})"
        ),
    )

    return _extract_response(
        records, f"admin_participants_{timestamp}", normalized_format
    )


@app.get("/api/admin/activities")
async def admin_extract_activities(
    study: Optional[List[str]] = Query(
        None,
        description=(
            "Short name of a study to include; repeat the parameter to select "
            "several. Omit to include every study."
        ),
    ),
    participant: Optional[List[str]] = Query(
        None,
        description=(
            "Participant id to include; repeat the parameter to select several. "
            "Disables paging: the requested participants' rows are returned in "
            "one page. Use this when you already know which participants you "
            "want (the usual backup flow)."
        ),
    ),
    limit: int = Query(
        EXTRACT_ACTIVITIES_PAGE_PARTICIPANTS,
        ge=1,
        le=EXTRACT_ACTIVITIES_MAX_PAGE_PARTICIPANTS,
        description=(
            "Maximum number of PARTICIPANTS per page (not rows). One participant "
            "contributes as many rows as the study has day labels x timelines x "
            "entries, so this is the knob that bounds the response size."
        ),
    ),
    cursor: Optional[str] = Query(
        None,
        description=(
            "Page position. Pass the 'next_cursor' value of the previous page "
            "unchanged (it is opaque; do not construct it yourself)."
        ),
    ),
    format: str = Query("json", description="Output format: 'json' or 'csv'"),
    identity: AdminIdentity = Depends(require_extraction_identity),
    session: Session = Depends(get_session),
):
    """Export one row per reported activity, across all studies or a subset.

    This is the flat time-use diary data. It deliberately carries **no**
    participant-level columns (consent, browser identification, completion
    timestamps): those live in ``/api/admin/participants`` and would otherwise
    be duplicated on every row. Join the two on ``(study_id, participant_id)``.

    The usual flow is to first ask ``/api/admin/participants?submitted=true``
    which participants are done, then request exactly their rows here via
    ``participant``. Because a submitted diary is immutable, that pull only has
    to happen once.

    **Paging.** Without ``participant`` the endpoint returns one page of
    participants at a time, ordered by ``(study_id, participant_id)``:

    * ``limit`` counts **participants**, not rows. A page contains every row of
      its participants, so a participant is never split across pages.
    * Read ``metadata.next_cursor`` (or the ``X-Next-Cursor`` header) and pass it
      back as ``cursor`` until ``metadata.has_more`` is false. State is reported
      in both the JSON envelope and response headers, so CSV consumers can follow
      the cursor too.
    * Paging by participant rather than by row offset is deliberate: saving a day
      deletes and re-inserts that day's rows, so row positions shift under a
      concurrent write. Participant keys only move when a participant is added,
      which cannot re-order or skip an already returned page.
    * A page can legitimately contain **zero** rows: participants are paged by
      registration order, so a page whose participants have not reported
      anything yet is empty while ``has_more`` is still true. Keep following the
      cursor until ``has_more`` is false; do not stop at the first empty page.
      Filtering the roster first (``/api/admin/participants?submitted=true`` and
      then pulling those ids with ``participant``) avoids empty pages entirely
      and is the recommended flow.

    Note ``activity_id`` is a database id that changes whenever a day is
    re-saved, so it is not a stable key; use the ``(study_id, participant_id,
    day_label, timeline_name, activity_code, start_minutes)`` tuple when the copy
    needs to identify a row across pulls. It is stable for submitted data.

    @param study Optional repeated ``name_short`` filter.
    @param participant Optional repeated participant id filter (disables paging).
    @param limit Maximum participants per page when paging.
    @param cursor Opaque position of the next page.
    @param format Output format, ``json`` (default) or ``csv``.
    @param identity Authenticated super admin or backup identity, used for audit logging.
    @param session Database session dependency.
    @returns A file-download response with one record per activity.
    """
    normalized_format = _validate_extract_format(format)

    if participant and cursor:
        raise HTTPException(
            status_code=400,
            detail=(
                "cursor cannot be combined with participant: an explicit "
                "participant selection is returned in a single page."
            ),
        )

    studies = _resolve_extract_study_filter(session, study)
    study_ids = [current_study.id for current_study in studies]
    study_by_id = {current_study.id: current_study for current_study in studies}

    rows = []
    has_more = False
    next_cursor: Optional[str] = None
    participants_returned = 0

    if study_ids and participant:
        # Explicit selection: one page, no cursor.
        rows = session.exec(
            select(Activity, DayLabel, Timeline)
            .join(DayLabel, Activity.day_label_id == DayLabel.id)
            .join(Timeline, Activity.timeline_id == Timeline.id)
            .where(
                Activity.study_id.in_(study_ids),
                Activity.participant_id.in_(participant),
            )
            .order_by(
                Activity.study_id,
                Activity.participant_id,
                DayLabel.display_order,
                Activity.start_minutes,
            )
        ).all()
        participants_returned = len({row[0].participant_id for row in rows})

    elif study_ids:
        # Page over the roster of the selected studies. One extra row decides
        # `has_more`, and its key becomes the exclusive upper bound of this page.
        cursor_key = _parse_activity_cursor(cursor) if cursor else None

        roster_query = select(
            StudyParticipant.study_id, StudyParticipant.participant_id
        ).where(StudyParticipant.study_id.in_(study_ids))
        if cursor_key:
            roster_query = roster_query.where(
                _key_after(
                    StudyParticipant.study_id,
                    StudyParticipant.participant_id,
                    *cursor_key,
                )
            )

        roster_rows = session.exec(
            roster_query.order_by(
                StudyParticipant.study_id, StudyParticipant.participant_id
            ).limit(limit + 1)
        ).all()

        has_more = len(roster_rows) > limit
        page_rows = roster_rows[:limit]
        participants_returned = len(page_rows)

        if has_more:
            last_study_id, last_participant_id = page_rows[-1]
            next_cursor = _encode_activity_cursor(last_study_id, last_participant_id)

        if page_rows:
            activities_query = (
                select(Activity, DayLabel, Timeline)
                .join(DayLabel, Activity.day_label_id == DayLabel.id)
                .join(Timeline, Activity.timeline_id == Timeline.id)
                .where(Activity.study_id.in_(study_ids))
            )
            if cursor_key:
                activities_query = activities_query.where(
                    _key_after(Activity.study_id, Activity.participant_id, *cursor_key)
                )
            if has_more:
                # rows[limit] is the first key of the NEXT page; excluding it
                # keeps a participant out of two pages.
                upper_study_id, upper_participant_id = roster_rows[limit]
                activities_query = activities_query.where(
                    _key_before(
                        Activity.study_id,
                        Activity.participant_id,
                        upper_study_id,
                        upper_participant_id,
                    )
                )

            rows = session.exec(
                activities_query.order_by(
                    Activity.study_id,
                    Activity.participant_id,
                    DayLabel.display_order,
                    Activity.start_minutes,
                )
            ).all()

    supplied_participant_ids = {}
    activity_study_ids = {activity.study_id for activity, _, _ in rows}
    if activity_study_ids:
        for participant in session.exec(
            select(StudyParticipant).where(
                StudyParticipant.study_id.in_(activity_study_ids)
            )
        ).all():
            supplied_participant_ids[
                (participant.study_id, participant.participant_id)
            ] = participant.supplied_participant_id

    records: List[Dict[str, Any]] = []
    for activity, day_label, timeline in rows:
        current_study = study_by_id.get(activity.study_id)

        # Duration is the authoritative quantity; the wall-clock times are
        # derived from start + duration and wrapped to a 24 h day, because the
        # timeline runs 04:00 -> 04:00 (+1 day) and end_minutes can reach 1680.
        duration_minutes = activity.end_minutes - activity.start_minutes
        start_clock = activity.start_minutes % (24 * 60)
        end_clock = (activity.start_minutes + duration_minutes) % (24 * 60)

        records.append(
            {
                "activity_id": activity.id,
                "study_id": activity.study_id,
                "study_name": current_study.name if current_study else None,
                "study_name_short": current_study.name_short if current_study else None,
                "participant_id": activity.participant_id,
                "supplied_participant_id": supplied_participant_ids.get(
                    (activity.study_id, activity.participant_id)
                ),
                "day_label": day_label.name,
                "day_label_index": day_label.display_order,
                "timeline_name": timeline.name,
                "timeline_display_name": timeline.display_name,
                "timeline_mode": timeline.mode,
                "activity_code": activity.activity_code,
                "activity_name": activity.activity_name,
                "category": activity.category,
                "frequency": activity.frequency_key or "",
                "parent_activity_code": activity.parent_activity_code,
                "start_minutes": activity.start_minutes,
                "end_minutes": activity.end_minutes,
                "duration_minutes": duration_minutes,
                "start_time": f"{start_clock // 60:02d}:{start_clock % 60:02d}",
                "end_time": f"{end_clock // 60:02d}:{end_clock % 60:02d}",
                "created_at": activity.created_at.isoformat(),
            }
        )

    timestamp = utc_now().strftime("%Y%m%d_%H%M%S")
    audit_admin_action(
        identity.username,
        (
            "downloaded admin activity extract "
            f"(studies={[s.name_short for s in studies]}, "
            f"participants={participant}, limit={limit}, cursor={cursor}, "
            f"format={normalized_format}, participants_returned={participants_returned}, "
            f"records={len(records)}, has_more={has_more})"
        ),
    )

    return _extract_response(
        records,
        f"admin_activities_{timestamp}",
        normalized_format,
        extra_metadata={
            "limit": limit,
            "cursor": cursor,
            "participants_returned": participants_returned,
            "has_more": has_more,
            "next_cursor": next_cursor,
            "paged": not participant,
        },
        headers={
            "X-Participants-Returned": str(participants_returned),
            "X-Record-Count": str(len(records)),
            "X-Has-More": "true" if has_more else "false",
            **({"X-Next-Cursor": next_cursor} if next_cursor else {}),
        },
    )


def _client_info_lookup(blob: Any, *path: str) -> Any:
    """Safely read a nested value from a stored client-info blob.

    Returns None as soon as any level is missing or not a dict, so downstream
    exports never fail on partial/legacy payloads.
    """
    current = blob
    for key in path:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return current


def _client_info_export_columns(
    study_participant: Optional[StudyParticipant],
    *,
    enabled: bool,
    include_raw_json: bool = False,
) -> Dict[str, Any]:
    """Flatten stored browser/device identification into export columns.

    Only the participant-level export calls this: the values are captured once
    per participant, so repeating them on every activity row would multiply the
    same constants by the number of activities without adding information. Join
    the activities export on ``participant_id`` when per-activity context is
    needed.

    A study that does not collect this data produces **no columns at all**
    (empty dict) instead of a wide block of nulls: the presence of the
    ``client_*`` block is what tells a reader that collection was configured.

    @param study_participant The study-participant association, if any.
    @param enabled The study's ``save_browser_identification`` flag.
    @param include_raw_json When true, also emit the stored blob as a JSON
        string, so values outside the curated columns stay available.
    @returns A dict of export column names to values (empty when disabled).
    """
    if not enabled:
        return {}

    blob = (
        study_participant.client_info
        if study_participant and isinstance(study_participant.client_info, dict)
        else {}
    )
    captured_at = (
        study_participant.client_info_captured_at if study_participant else None
    )

    columns: Dict[str, Any] = {
        "client_info_collected": bool(blob),
        "client_info_captured_at": captured_at.isoformat() if captured_at else None,
        "client_info_capture_count": _client_info_lookup(blob, "capture_count"),
        "client_info_first_captured_at": _client_info_lookup(blob, "first_captured_at"),
        "client_info_schema_version": _client_info_lookup(blob, "schema_version"),
        "client_user_agent": _client_info_lookup(blob, "user_agent"),
        "client_platform": _client_info_lookup(blob, "platform"),
        "client_language": _client_info_lookup(blob, "language"),
        "client_timezone": _client_info_lookup(blob, "timezone"),
        "client_screen_width": _client_info_lookup(blob, "screen", "width"),
        "client_screen_height": _client_info_lookup(blob, "screen", "height"),
        "client_viewport_width": _client_info_lookup(blob, "viewport", "width"),
        "client_viewport_height": _client_info_lookup(blob, "viewport", "height"),
        "client_device_pixel_ratio": _client_info_lookup(blob, "device_pixel_ratio"),
        "client_max_touch_points": _client_info_lookup(blob, "max_touch_points"),
    }

    if include_raw_json:
        columns["client_info_json"] = json.dumps(blob, default=str) if blob else None

    return columns


def tabular_export(
    header: Sequence[Any],
    rows: Iterable[Sequence[Any]],
    *,
    filename_base: str,
    format: ExportFormat = "csv",
    write_header: bool = True,
    no_store: bool = False,
    utf8_bom: bool = False,
) -> Response:
    """Render a table as a CSV or TSV download.

    Quoting is left to `csv.writer` for both formats, so a value containing the
    delimiter, a quote or a newline is quoted instead of corrupting the row.

    Written by hand rather than as a `StreamingResponse` because these exports
    are small (a study's participant list) and the content length is then known.

    @param header Column labels, written as the first row unless `write_header`
        is false.
    @param rows One sequence of cell values per row.
    @param filename_base Filename without extension; the dialect picks it.
    @param format Delimited-text format to write, `csv` or `tsv`.
    @param write_header When false, nothing but data rows is written.
    @param no_store Mark the response as never cacheable, for credentials such
        as participant invitation links.
    @param utf8_bom Prefix the file with a UTF-8 byte order mark. Off for
        machine readers, which would see the mark as part of the first column
        name; on for downloads a human opens in a spreadsheet, since Excel
        otherwise guesses the system encoding (cp1252 on a German Windows) and
        renders every umlaut as mojibake.
    @returns A download response in the requested format.
    """
    delimiter, media_type, extension = EXPORT_DIALECTS[format]

    output = StringIO()
    writer = csv.writer(output, delimiter=delimiter)
    if write_header:
        writer.writerow(header)
    writer.writerows(rows)

    content = output.getvalue()
    if utf8_bom:
        content = UTF8_BOM + content

    response = Response(content=content, media_type=media_type)
    response.headers["Content-Disposition"] = (
        f'attachment; filename="{filename_base}.{extension}"'
    )
    response.headers["Content-Type"] = f"{media_type}; charset=utf-8"
    # Delimited text cannot carry the version in-band without breaking
    # csv.reader and Excel, so it travels in a header. Within one schema version
    # columns may be added, never removed or renamed.
    response.headers[EXPORT_SCHEMA_VERSION_HEADER] = str(EXPORT_SCHEMA_VERSION)
    if no_store:
        response.headers["Cache-Control"] = "no-store"

    return response


def export_csv(
    data: list,
    filename: str,
    allow_empty: bool = False,
    utf8_bom: bool = False,
) -> Response:
    """
    Export data as CSV with proper headers. Used in admin interface.
    @param data: List of records to export
    @param filename: Base filename without extension (timestamp and extension will be added)
    @param allow_empty: When true, an empty result is a valid outcome (an empty
        file) instead of a 404. Used by the extraction endpoints, where "nothing
        to copy yet" must not look like a request failure.
    @param utf8_bom: Mark the file as UTF-8 for spreadsheet programs. Set for
        admin downloads a human opens in Excel, left off for the extraction API,
        whose reader is a script.
    @return A Response object containing the CSV data with appropriate headers for file download.
    """
    if not data and not allow_empty:
        raise HTTPException(status_code=404, detail="No data to export")

    # Collect all possible fieldnames from all records. Sorted so the column
    # order is stable across exports.
    all_fieldnames = set()
    for row in data:
        all_fieldnames.update(row.keys())
    fieldnames = sorted(all_fieldnames)

    # An empty result writes nothing at all (no stray blank line from a header
    # with zero columns).
    return tabular_export(
        fieldnames,
        ([row.get(name) for name in fieldnames] for row in data),
        filename_base=filename,
        format="csv",
        write_header=bool(data),
        utf8_bom=utf8_bom,
    )


def export_json(
    data: list,
    filename: str,
    allow_empty: bool = False,
    extra_metadata: Optional[Dict[str, Any]] = None,
) -> Response:
    """
    Export data as JSON with pretty formatting. Used in admin interface.

    @param data: List of records to export
    @param filename: Base filename without extension (timestamp and extension will be added)
    @param allow_empty: When true, an empty result keeps the metadata envelope
        with ``total_records: 0`` instead of raising a 404. Used by the
        extraction endpoints so a script can distinguish "no new data" from a
        failed request.
    @param extra_metadata: Additional keys merged into the metadata envelope
        (used for pagination state by the extraction endpoints).
    @return A Response object containing the JSON data with appropriate headers for file download.
    """
    if not data and not allow_empty:
        raise HTTPException(status_code=404, detail="No data to export")

    # Create JSON response
    metadata: Dict[str, Any] = {
        "export_timestamp": utc_now().isoformat(),
        "total_records": len(data),
        "format": "json",
        # Export schema version, not the app version: consumers compare this to
        # decide whether the columns they read still exist.
        "version": str(EXPORT_SCHEMA_VERSION),
        "schema_version": EXPORT_SCHEMA_VERSION,
        "tud_backend_version": tud_version,
    }
    if extra_metadata:
        metadata.update(extra_metadata)

    response_data = {
        "metadata": metadata,
        "data": data,
    }

    content = json.dumps(response_data, indent=2, default=str)
    response = Response(content=content, media_type="application/json")
    response.headers["Content-Disposition"] = f"attachment; filename={filename}.json"
    response.headers["Content-Type"] = "application/json; charset=utf-8"

    return response


def timelines_to_json(timelines: List[Timeline]) -> List[dict]:
    """Convert list of Timeline objects to JSON list with selected fields.

    @param timelines: List of Timeline objects to convert
    @return: List of dictionaries with timeline data for frontend
    """
    return [
        timeline.dict(include={"name", "display_name", "mode", "min_coverage"})
        for timeline in timelines
    ]


class PublicStudyResponse(BaseModel):
    name_short: str
    name: Optional[str] = None
    description: Optional[str] = None


def _localized_study_description(study: Study, language: Optional[str]) -> Optional[str]:
    """Resolve a study description for one interface language.

    Uses the shared rule for localized study texts (requested language, then the
    study's own default language, then English) and falls back to the legacy
    resolver, which also understands a plain string and a JSON-encoded one.
    """
    return (
        localized_study_text(study, "description", language)
        or _resolve_description(study)
        or None
    )


@app.get("/api/listed_public_studies", response_model=List[PublicStudyResponse])
async def get_listed_public_studies(
    lang: Optional[str] = Query(
        None, description="Interface language for the study description."
    ),
    session: Session = Depends(get_session),
):
    """Public list of studies a visitor can join without an invitation link.

    This is what the entry page shows when it is opened without ``study`` in the
    URL. A study appears when all of these hold:

    1. ``is_listed_publicly`` is set (opt-in; the default is not listed),
    2. it is an open study (``allow_unlisted_participants``) - an
       invitation-only study cannot be joined from here,
    3. its collection window contains now, and
    4. it is not paused.

    Ordering and filtering are identical for every caller, so the list never
    suggests a study the diary would refuse. Descriptions are resolved for the
    requested language and fall back to the study's own default language.

    @param lang Optional interface language (e.g. ``sv``) for descriptions.
    @param session Database session dependency.
    @returns A JSON list of joinable, publicly listed studies, ordered by name.
    """
    try:
        now = utc_now()
        language = _normalize_language_code(lang)

        studies = session.exec(
            select(Study)
            .where(
                Study.is_listed_publicly,
                Study.allow_unlisted_participants,
                Study.is_paused == false(),
                Study.data_collection_start <= now,
                Study.data_collection_end >= now,
            )
            .order_by(Study.name_short)
        ).all()

        return [
            PublicStudyResponse(
                name_short=study.name_short,
                name=study.name,
                description=_localized_study_description(study, language),
            )
            for study in studies
        ]
    except Exception as e:
        logger.error(f"Error fetching listed public studies: {e}", exc_info=True)
        raise HTTPException(
            status_code=500,
            detail="Internal server error while fetching study information",
        )


class TimelineConfigResponse(BaseModel):
    name: str  # timeline key like "primary", "digitalmediause", "device"
    display_name: str
    description: Optional[str] = None
    mode: str  # "single-choice" or "multiple-choice"
    min_coverage: Optional[int] = None


class DayLabelConfigResponse(BaseModel):
    name: str  # e.g., "monday", "typical_weekend"
    display_order: int
    display_name: Optional[str] = None
    # Full per-language display names map, e.g. {"en": "Monday", "sv": "Måndag"}.
    # Lets clients localize day labels for the requested language.
    display_names: Optional[Dict[str, str]] = None


class ParticipantInlineQuestionOptionResponse(BaseModel):
    key: str
    label: str


class ParticipantInlineQuestionResponse(BaseModel):
    question_key: str
    type: str
    text: str
    required: bool = False
    labels: Optional[Dict[str, str]] = None
    options: List[ParticipantInlineQuestionOptionResponse] = []
    min: Optional[int] = None
    max: Optional[int] = None
    max_length: Optional[int] = None


class ParticipantInlineSectionResponse(BaseModel):
    title: Optional[str] = None
    questions: List[ParticipantInlineQuestionResponse] = []


class ParticipantExternalTaskResponse(BaseModel):
    task_key: str
    task_type: str = TASK_TYPE_EXTERNAL_LINK
    name: str
    description: Optional[str] = None
    confirmation_type: str
    assigned_token: Optional[str] = None
    continuation_url: str = ""
    sections: List[ParticipantInlineSectionResponse] = []
    is_confirmed: bool = False
    confirmed_at: Optional[datetime] = None
    #: When the participant last followed this task's launch link. A hint that
    #: the task was started but the provider has not confirmed it yet; never a
    #: confirmation itself.
    launched_at: Optional[datetime] = None
    task_level: int = 1
    #: None when the participant may open the task now. "task_level" while an
    #: unconfirmed lower-level task holds it closed, "diary" while the study
    #: requires a submitted diary first (D37, D41).
    locked_reason: Optional[str] = None
    #: Callback tasks may optionally let the participant self-report completion
    #: after a delay when the provider callback never arrives.
    allow_self_confirmation: bool = False
    self_confirmation_delay_minutes: int = DEFAULT_SELF_CONFIRMATION_DELAY_MINUTES
    self_confirmation_available_at: Optional[datetime] = None


class ProxyCopySourceResponse(BaseModel):
    """The finished sibling a parent may copy into the active questionnaire."""

    participant_id: str
    #: The child's first name, decrypted for the family's own browser.
    display_name: Optional[str] = None
    #: 1-based position in the roster, so the page can say which child it is.
    index: int


class ProxyActiveSubjectResponse(BaseModel):
    """The child whose questionnaire is open right now."""

    participant_id: str
    #: The child's first name ("Tim"), decrypted for the family's own browser.
    display_name: Optional[str] = None
    #: 1-based position in the roster, so the client can say "2 of 3".
    index: int
    total: int
    #: False while the questionnaire is empty. The client shows the handoff page
    #: between children only for an empty target; a started child is reopened.
    has_entries: bool = False


class ProxyChildResponse(BaseModel):
    """One child of the family, in roster order, for the welcome page.

    Name and position only: the client names the children it will fill in, and
    never gets an id to act with.
    """

    display_name: Optional[str] = None
    #: 1-based position in the roster, the same numbering as the active child.
    index: int


class ProxyFamilyResponse(BaseModel):
    """Where the family stands. Absent for a self-report study.

    The client uses this only to *show* progress ("child 2 of 3"). The subject
    itself is derived by the server on every request, never sent back.
    """

    #: Every child, in roster order, so the welcome page can name them in the
    #: order they will be filled in. Display text only, no participant ids.
    children: List[ProxyChildResponse] = []
    active: Optional[ProxyActiveSubjectResponse] = None
    finished_count: int = 0
    total: int = 0
    #: The last finished sibling, whether or not it has entries. The page names
    #: it in the explanatory text even when there is nothing to copy.
    previous_child: Optional[ProxyCopySourceResponse] = None
    #: The previous child when it has entries and the study allows copying.
    #: None means the between-children page has no copy button.
    copy_source: Optional[ProxyCopySourceResponse] = None


class StudyConfigResponse(BaseModel):
    study_name: str
    study_name_short: str
    #: The label the diary is filled out for ("Tim"), or None when the study
    #: does not use display names. Display only - `pid` stays the identity.
    participant_display_name: Optional[str] = None
    #: Proxy studies only: the family's progress, for a "1 of 2" hint.
    proxy: Optional[ProxyFamilyResponse] = None
    description: Optional[Union[str, Dict[str, str]]] = None
    allow_unlisted_participants: bool
    require_consent: bool = False
    allow_skip_timeuse: bool = True
    show_skip_option_in_review_screen: bool = True
    allow_diary_feedback: bool = False
    allow_template_copy: bool = True
    require_diary_before_external_tasks: bool = False
    data_collection_start: datetime
    data_collection_end: datetime
    default_language: str
    activities_json_url: str
    supported_languages: List[str]
    selected_language: str
    study_text_intro: Optional[str] = None
    study_text_end_completed: Optional[str] = None
    study_text_end_skipped: Optional[str] = None
    study_text_end_noconsent: Optional[str] = None
    study_text_consent: Optional[str] = None
    study_text_instructions: Optional[str] = None
    study_text_instructions_title: Optional[str] = None
    study_text_proxy_handoff: Optional[str] = None
    # Contact page (issue #193): the study team's address and optional note,
    # plus the deployment's technical support contact.
    study_contact_email: Optional[str] = None
    study_contact_note: Optional[str] = None
    support_contact: Optional[str] = None
    consent_given: Optional[bool] = None
    consent_decided_at: Optional[datetime] = None
    instructions_completed: bool = False
    instructions_completed_at: Optional[datetime] = None
    participant_has_completed_study: bool = False
    study_submitted_at: Optional[datetime] = None
    study_skipped_at: Optional[datetime] = None
    # Where this participant belongs right now (D37). Computed here and nowhere
    # else, so the client never has to re-derive the rules.
    stage: str = stages.STAGE_DIARY
    done_reason: Optional[str] = None
    # Why the stage is `unavailable` (D39): "paused", "not_started" or "ended".
    # The client shows one page for all three and needs to say which it is.
    unavailable_reason: Optional[str] = None
    external_tasks: List[ParticipantExternalTaskResponse] = []
    all_external_tasks_confirmed: bool = False
    timelines: List[TimelineConfigResponse]
    day_labels: List[DayLabelConfigResponse]
    study_days_count: int
    # Inactivity timeout configuration: 0 means off and is the default.
    inactivity_timeout_minutes: int = 0
    inactivity_page_custom_text: Optional[Dict[str, str]] = None
    # Study-specific footer links
    footer_links: Optional[List[Dict[str, Any]]] = None
    hide_server_wide_links: bool = False
    # The deployment's legal pages (see `server_settings.py`). Sent with the
    # study config so the client does not have to read a served JS file for them.
    imprint_url: Optional[str] = None
    privacy_url: Optional[str] = None
    save_browser_identification: bool = False
    save_ux_events: bool = False


@app.get(
    "/api/studies/{study_name_short}/study-config", response_model=StudyConfigResponse
)
def get_study_config(
    study_name_short: str,
    lang: Optional[str] = Query(
        None,
        description="Optional language code for localized day labels/texts. Defaults to study default language.",
    ),
    participant_id: Optional[str] = Query(
        None,
        description="Participant ID for authorization check. Required unless study is open for everyone.",
    ),
    include_unavailable: bool = Query(
        False,
        description=(
            "Return the configuration even when the study is not collecting right now, "
            "with stage='unavailable' and unavailable_reason set (D39). Off by default, "
            "so a plain request still gets a 403 when the study is not collecting."
        ),
    ),
    session: Session = Depends(get_session),
):
    """
    Get the study configuration including timelines and day labels.
    Access is restricted to:
    1. Study is open for everyone (allow_unlisted_participants=True), OR
    2. The provided participant_id is listed as a study participant.

    Example requests:
    - For open study (no auth required):
      GET /api/studies/default/study-config

    - For restricted study:
      GET /api/studies/restricted-study/study-config?participant_id=user123

    @param study_name_short: Short name of the study to retrieve config for
    @param participant_id: (Optional) Participant ID for authorization check. Required if study is not open for everyone.
    @param include_unavailable: (Optional) Answer with stage='unavailable' instead of a 403 when the study is paused or outside its collection window.
    @param session Database session dependency.
    @returns A JSON response containing study configuration, timelines, and day labels.
    """
    # Find the study
    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()

    if not study:
        raise HTTPException(
            status_code=404, detail=f"Study '{study_name_short}' not found"
        )

    # The participant app asks for the payload so it can say *why* the study is
    # closed (D39). Writes are refused either way.
    if not include_unavailable:
        _ensure_study_is_currently_available(study)

    # Authorize the id, and refuse a child's id: in a proxy study the id in the
    # link is a credential, never a subject (proxy_studies.md §8.1). This
    # endpoint takes the id as a query parameter instead of through the shared
    # context dependency, so the rule is applied here as well.
    credential: Optional[StudyParticipant] = None
    if not study.allow_unlisted_participants or is_proxy_study(study):
        if participant_id is None:
            raise HTTPException(
                status_code=400,
                detail="Participant ID is required for this study. "
                "Please provide 'participant_id' query parameter.",
            )
        try:
            credential = require_credential_link(session, study, participant_id)
        except CredentialDenied as error:
            if error.reason == CredentialDenied.IS_CHILD:
                raise proxy_denied(error.message) from error
            logger.info(
                f"Unauthorized participant '{participant_id}' attempted to access study config for '{study_name_short}'"
            )
            raise HTTPException(
                status_code=403,
                detail={
                    "code": "study_access_denied",
                    "message": "You are not authorized to participate in this study.",
                },
            ) from error
    elif participant_id is not None:
        credential = _get_study_participant_association(session, study, participant_id)

    # Two identities: the parent (family state) and the active child (the diary).
    family = None
    if credential is not None and is_proxy_study(study):
        try:
            family = resolve_family(session, study, credential)
        except ProxyResolutionError as error:
            raise proxy_denied(str(error)) from error
    state = family.parent if family is not None else credential
    # External tasks belong to the person who signs in and follows the links:
    # the parent in a proxy study, the participant otherwise. The subject/child
    # never holds a task set of its own.
    external_task_owner_id = (
        family.credential_participant_id if family is not None else participant_id
    )

    # The study-wide check above cannot see the family deadline; this one can, so
    # a closed family gets the same 403 a closed study does.
    if not include_unavailable and family is not None:
        ensure_study_is_currently_available(study, family=family)
    normalized_lang = _normalize_language_code(lang)
    selected_language = normalized_lang or study.default_language
    supported_languages: List[str] = _get_study_blob_languages(session, study.id) or [
        study.default_language
    ]

    if selected_language not in supported_languages:
        selected_language = study.default_language

    logger.info(
        "[TRAC day-label-debug] study-config language resolution: requested_lang='%s' normalized_lang='%s' selected_language='%s' supported_languages=%s",
        lang,
        normalized_lang,
        selected_language,
        supported_languages,
    )

    # Get all timelines for this study
    timelines = session.exec(
        select(Timeline).where(Timeline.study_id == study.id)
    ).all()

    # Get all day labels for this study
    day_labels = session.exec(
        select(DayLabel)
        .where(DayLabel.study_id == study.id)
        .order_by(DayLabel.display_order)
    ).all()

    # Prepare response
    timeline_responses = [
        TimelineConfigResponse(
            name=timeline.name,
            display_name=timeline.display_name,
            description=timeline.description,
            mode=timeline.mode,
            min_coverage=timeline.min_coverage,
        )
        for timeline in timelines
    ]

    day_label_responses = []
    for day_label in day_labels:
        day_label_responses.append(
            DayLabelConfigResponse(
                name=day_label.name,
                display_order=day_label.display_order,
                display_name=day_label.display_name,
                display_names=day_label.display_names,
            )
        )

    study_text_intro = _get_localized_study_text(
        study, "study_text_intro", selected_language
    )
    study_text_end_completed = _get_localized_study_text(
        study, "study_text_end_completed", selected_language
    )
    study_text_end_skipped = _get_localized_study_text(
        study, "study_text_end_skipped", selected_language
    )
    study_text_end_noconsent = _get_localized_study_text(
        study, "study_text_end_noconsent", selected_language
    )
    study_text_consent = _get_localized_study_text(
        study, "study_text_consent", selected_language
    )
    study_text_instructions = _get_localized_study_text(
        study, "study_text_instructions", selected_language
    )
    study_text_instructions_title = _get_localized_study_text(
        study, "study_text_instructions_title", selected_language
    )
    study_text_proxy_handoff = _get_localized_study_text(
        study, "study_text_proxy_handoff", selected_language
    )
    study_contact_note = _get_localized_study_text(
        study, "study_contact_note", selected_language
    )
    require_consent = bool(study.require_consent)

    # Consent and instructions are family-level in a proxy study (decision 14),
    # so they are read from the parent's row; the diary state is the child's.
    consent_given = None
    consent_decided_at = None
    instructions_completed = False
    instructions_completed_at = None
    study_submitted_at = None
    skipped_at = None
    if state is not None:
        consent_given = state.consent_given
        consent_decided_at = state.consent_decided_at
        instructions_completed = bool(state.instructions_completed)
        instructions_completed_at = state.instructions_completed_at
    diary_owner = family.subject if family is not None else state
    if diary_owner is not None:
        study_submitted_at = diary_owner.study_submitted_at
        skipped_at = diary_owner.skipped_at

    if family is not None:
        participant_display_name = resolve_display_name(family.subject)
    elif state is not None:
        participant_display_name = resolve_display_name(state)
    else:
        participant_display_name = None
    # Study texts may reference the person the diary is for. Substitution runs
    # here, after the language was resolved and before the client renders the
    # text as Markdown, and every participant-facing text gets the same values.
    text_values = {"display_name": participant_display_name}
    study_text_intro = substitute_study_text_placeholders(
        study_text_intro, text_values
    )
    study_text_end_completed = substitute_study_text_placeholders(
        study_text_end_completed, text_values
    )
    study_text_end_skipped = substitute_study_text_placeholders(
        study_text_end_skipped, text_values
    )
    study_text_end_noconsent = substitute_study_text_placeholders(
        study_text_end_noconsent, text_values
    )
    study_text_consent = substitute_study_text_placeholders(
        study_text_consent, text_values
    )
    study_text_instructions = substitute_study_text_placeholders(
        study_text_instructions, text_values
    )
    study_text_instructions_title = substitute_study_text_placeholders(
        study_text_instructions_title, text_values
    )
    study_text_proxy_handoff = substitute_study_text_placeholders(
        study_text_proxy_handoff, text_values
    )
    study_contact_note = substitute_study_text_placeholders(
        study_contact_note, text_values
    )

    participant_external_tasks = _get_participant_external_tasks(
        session,
        study,
        external_task_owner_id,
        selected_language,
        len(day_labels),
        family=family,
    )
    all_external_tasks_confirmed = bool(participant_external_tasks) and all(
        external_task.is_confirmed for external_task in participant_external_tasks
    )
    if family is not None:
        # "Done" for a family means every child is finished (decision 17), not
        # that one row carries a submission timestamp (decision 15).
        participant_has_completed_study = family.finished
    else:
        participant_has_completed_study = _is_participant_study_complete(
            session=session,
            study=study,
            participant_id=participant_id,
            study_days_count=len(day_labels),
        )

    if family is not None:
        # Same function the diary endpoints use, so the stage a parent sees here
        # and the stage a submit returns cannot disagree.
        placement = stages.stage_for_family(
            session, study, family, selected_language
        )
    else:
        availability = study_availability(study)
        placement = stages.resolve_placement(
            available=availability.available,
            unavailable_reason=availability.reason,
            started=stages.participant_has_started(state),
            require_consent=require_consent,
            consent_given=consent_given,
            require_instructions=any(
                isinstance(text, str) and text.strip()
                for text in (
                    study_text_intro,
                    study_text_instructions_title,
                    study_text_instructions,
                )
            ),
            instructions_completed=instructions_completed,
            submitted=participant_has_completed_study,
            pending_external_tasks=sum(
                1
                for external_task in participant_external_tasks
                if not external_task.is_confirmed
            ),
            skipped=skipped_at is not None,
            require_diary_before_external_tasks=bool(
                study.require_diary_before_external_tasks
            ),
        )

    proxy_payload = None
    if family is not None:
        children = family.children
        active = family.active
        child_ids = [child.participant_id for child in children]
        # One grouped count is enough to tell an empty target from a started one
        # and to know whether the copy source has anything to copy.
        activity_counts = {
            participant_id: int(count)
            for participant_id, count in session.exec(
                select(Activity.participant_id, func.count(Activity.id))
                .where(
                    Activity.study_id == study.id,
                    Activity.participant_id.in_(child_ids),
                )
                .group_by(Activity.participant_id)
            ).all()
        }
        # Predictable source: the last finished sibling. It is offered only if
        # it actually has entries; an earlier sibling is never substituted.
        last_finished = None
        last_finished_index = 0
        for position, child in enumerate(children, start=1):
            if active is not None and child.participant_id == active.participant_id:
                continue
            if child.study_submitted_at is not None:
                last_finished = child
                last_finished_index = position
        previous_child = (
            ProxyCopySourceResponse(
                participant_id=last_finished.participant_id,
                display_name=resolve_display_name(last_finished),
                index=last_finished_index,
            )
            if last_finished is not None
            else None
        )
        copy_source = None
        if (
            active is not None
            and study.allow_template_copy
            and previous_child is not None
            and activity_counts.get(previous_child.participant_id, 0) > 0
        ):
            copy_source = previous_child
        proxy_payload = ProxyFamilyResponse(
            children=[
                ProxyChildResponse(
                    display_name=resolve_display_name(child),
                    index=position,
                )
                for position, child in enumerate(children, start=1)
            ],
            active=(
                ProxyActiveSubjectResponse(
                    participant_id=active.participant_id,
                    display_name=resolve_display_name(active),
                    index=next(
                        position
                        for position, child in enumerate(children, start=1)
                        if child.participant_id == active.participant_id
                    ),
                    total=len(children),
                    has_entries=activity_counts.get(active.participant_id, 0) > 0,
                )
                if active is not None
                else None
            ),
            finished_count=sum(
                1 for child in children if child.study_submitted_at is not None
            ),
            total=len(children),
            previous_child=previous_child,
            copy_source=copy_source,
        )

    # Resolve localized study description for the selected language when possible
    localized_description = _get_localized_study_text(
        study, "description", selected_language
    )
    if localized_description is None:
        localized_description = _resolve_description(study)
    localized_description = substitute_study_text_placeholders(
        localized_description, text_values
    )

    imprint_url, privacy_url = effective_legal_links(session)
    support_contact = effective_support_contact(session)

    return StudyConfigResponse(
        study_name=study.name,
        study_name_short=study.name_short,
        participant_display_name=participant_display_name,
        proxy=proxy_payload,
        description=localized_description,
        allow_unlisted_participants=study.allow_unlisted_participants,
        require_consent=require_consent,
        allow_skip_timeuse=study.allow_skip_timeuse,
        show_skip_option_in_review_screen=study.show_skip_option_in_review_screen,
        allow_diary_feedback=study.allow_diary_feedback,
        allow_template_copy=study.allow_template_copy,
        require_diary_before_external_tasks=study.require_diary_before_external_tasks,
        data_collection_start=study.data_collection_start,
        data_collection_end=study.data_collection_end,
        default_language=study.default_language,
        activities_json_url=study.activities_json_url,
        supported_languages=supported_languages,
        selected_language=selected_language,
        study_text_intro=study_text_intro,
        study_text_end_completed=study_text_end_completed,
        study_text_end_skipped=study_text_end_skipped,
        study_text_end_noconsent=study_text_end_noconsent,
        study_text_consent=study_text_consent,
        study_text_instructions=study_text_instructions,
        study_text_instructions_title=study_text_instructions_title,
        study_text_proxy_handoff=study_text_proxy_handoff,
        consent_given=consent_given,
        consent_decided_at=consent_decided_at,
        instructions_completed=instructions_completed,
        instructions_completed_at=instructions_completed_at,
        participant_has_completed_study=participant_has_completed_study,
        study_submitted_at=study_submitted_at,
        study_skipped_at=skipped_at,
        stage=placement.stage,
        done_reason=placement.done_reason,
        unavailable_reason=placement.unavailable_reason,
        external_tasks=participant_external_tasks,
        all_external_tasks_confirmed=all_external_tasks_confirmed,
        timelines=timeline_responses,
        day_labels=day_label_responses,
        study_days_count=len(day_labels),
        inactivity_timeout_minutes=study.inactivity_timeout_minutes,
        inactivity_page_custom_text=study.inactivity_page_custom_text,
        footer_links=study.footer_links,
        hide_server_wide_links=study.hide_server_wide_links,
        study_contact_email=study.study_contact_email,
        study_contact_note=study_contact_note,
        support_contact=support_contact,
        imprint_url=imprint_url,
        privacy_url=privacy_url,
        save_browser_identification=study.save_browser_identification,
        save_ux_events=study.save_ux_events,
    )


class ConfirmExternalTaskCallbackPayload(BaseModel):
    task_key: str
    assigned_token: str
    hmac: Optional[str] = None


class ConfirmExternalTaskSelfPayload(BaseModel):
    confirmed: bool


class SubmitInlineTaskPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answers: Dict[str, Any]


class CompleteInstructionsPayload(BaseModel):
    completed: bool = True


class StageEnteredPayload(BaseModel):
    """First render of one participant-facing page.

    The client reports the stage it just mounted, and the server records the
    first entry only. Unknown stages are rejected; a later repeat is a no-op.
    """

    model_config = ConfigDict(extra="forbid")

    stage: Literal["welcome", "consent", "instructions", "diary"]


STAGE_ENTRY_FIELDS = {
    "welcome": "study_first_seen_at",
    "consent": "consent_entered_at",
    "instructions": "instructions_entered_at",
    "diary": "diary_entered_at",
}


@app.post(
    "/api/studies/{study_name_short}/participants/{participant_id}/study/start"
)
def start_participant_study(
    study_name_short: str,
    participant_id: str,
    session: Session = Depends(get_session),
    context: ParticipantContext = Depends(get_participant_context),
):
    """The explicit Start click on the welcome page.

    Idempotent: reopening the invitation link must not show the welcome page
    again, and a retried request is not an error. The row is materialised for an
    open study, which is also what makes "opened the link" visible in the
    roster. The first-seen timestamp is filled here as a fallback in case the
    welcome page's entry beacon was lost.
    """
    require_valid_participant_id(participant_id)
    study = context.study
    ensure_study_is_currently_available(study, family=context.family)

    association = _state_participant(context, session, study, participant_id)
    if association is None:
        if not study.allow_unlisted_participants:
            raise HTTPException(
                status_code=403,
                detail=f"Participant '{participant_id}' not authorized for this study",
            )
        association = StudyParticipant(
            study_id=study.id, participant_id=participant_id
        )
        session.add(association)
    ensure_study_participant_row(session, association)

    now = utc_now()
    if association.study_first_seen_at is None:
        association.study_first_seen_at = now
    if association.study_started_at is None:
        association.study_started_at = now
    session.add(association)
    session.commit()
    session.refresh(association)

    return {
        "study_name_short": study_name_short,
        "participant_id": participant_id,
        "study_first_seen_at": association.study_first_seen_at,
        "study_started_at": association.study_started_at,
        "stage": _next_stage_after_flow_change(context, session, study),
    }


@app.post(
    "/api/studies/{study_name_short}/participants/{participant_id}/stage/entered"
)
def record_stage_entered(
    study_name_short: str,
    participant_id: str,
    payload: StageEnteredPayload,
    session: Session = Depends(get_session),
    context: ParticipantContext = Depends(get_participant_context),
):
    """Record the first render of one stage, once.

    Family-level pages (welcome, consent, instructions) live on the parent row in
    a proxy study; the diary page belongs to the active child. Only the first
    entry is kept: this is a timing anchor, not an event log.
    """
    require_valid_participant_id(participant_id)
    study = context.study
    ensure_study_is_currently_available(study, family=context.family)

    if payload.stage == "diary":
        association = context.study_participant
    else:
        association = context.family_participant

    state_row = context.family_participant
    if payload.stage != "welcome" and not stages.participant_has_started(state_row):
        raise HTTPException(
            status_code=409,
            detail={
                "code": "study_not_started",
                "message": "The study must be started before a later page can be entered.",
            },
        )

    ensure_study_participant_row(session, association)
    field = STAGE_ENTRY_FIELDS[payload.stage]
    recorded = False
    if getattr(association, field) is None:
        setattr(association, field, utc_now())
        recorded = True
    if recorded:
        session.add(association)
        session.commit()
        session.refresh(association)

    return {
        "study_name_short": study_name_short,
        "participant_id": participant_id,
        "stage": payload.stage,
        "recorded": recorded,
    }


@app.post(
    "/api/studies/{study_name_short}/participants/{participant_id}/external-tasks/confirm"
)
def confirm_external_task_callback(
    request: Request,
    study_name_short: str,
    participant_id: str,
    payload: ConfirmExternalTaskCallbackPayload,
    session: Session = Depends(get_session),
    context: ParticipantContext = Depends(get_participant_context),
    participant_session: Optional[ParticipantSessionContext] = Depends(
        require_participant_session
    ),
):
    event_at = utc_now().isoformat()
    request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
    x_forwarded_for = request.headers.get("x-forwarded-for", "")
    source_ip = (
        x_forwarded_for.split(",")[0].strip()
        if x_forwarded_for
        else (request.client.host if request.client else "unknown")
    )
    user_agent = request.headers.get("user-agent", "")
    referer = request.headers.get("referer", "")
    token_hash = (
        hashlib.sha256(payload.assigned_token.encode("utf-8")).hexdigest()
        if payload.assigned_token
        else "none"
    )

    def log_callback(success: bool, reason: str, status_code: int) -> None:
        logger.info(
            "external_task_callback event_type=%s event_at=%s study=%s task_key=%s participant_id=%s token_hash=%s hmac_present=%s success=%s reason=%s status=%s request_id=%s source_ip=%s user_agent=%s referer=%s",
            "confirm",
            event_at,
            study_name_short,
            payload.task_key,
            participant_id,
            token_hash,
            bool(payload.hmac),
            success,
            reason,
            status_code,
            request_id,
            source_ip,
            user_agent,
            referer,
        )

    def reject(status_code: int, reason: str, detail: str) -> NoReturn:
        log_callback(False, reason, status_code)
        raise HTTPException(status_code=status_code, detail=detail)

    require_valid_participant_id(participant_id)
    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()
    if not study:
        reject(404, "study_not_found", f"Study '{study_name_short}' not found")

    if not study.allow_unlisted_participants:
        study_participant = _get_study_participant_association(
            session, study, participant_id
        )
        if not study_participant:
            reject(
                403,
                "participant_not_authorized",
                f"Participant '{participant_id}' not authorized for this study",
            )

    day_labels = session.exec(
        select(DayLabel).where(DayLabel.study_id == study.id)
    ).all()
    if _external_tasks_are_locked(
        session=session,
        study=study,
        participant_id=participant_id,
        study_days_count=len(day_labels),
        family=context.family,
    ):
        reject(
            409,
            "diary_not_completed",
            "External tasks are locked until the diary is completed",
        )

    assignment_row = session.exec(
        select(StudyExternalTaskAssignment, StudyExternalTask)
        .join(
            StudyExternalTask,
            StudyExternalTask.id == StudyExternalTaskAssignment.external_task_id,
        )
        .where(
            StudyExternalTask.study_id == study.id,
            StudyExternalTask.task_key == payload.task_key,
            StudyExternalTask.task_type == TASK_TYPE_EXTERNAL_LINK,
            StudyExternalTask.confirmation_type == "callback",
            StudyExternalTaskAssignment.participant_id == participant_id,
            StudyExternalTaskAssignment.assigned_token == payload.assigned_token,
        )
    ).first()

    if not assignment_row:
        reject(
            404,
            "assignment_not_found",
            "No matching callback external task assignment found",
        )

    assignment, external_task = assignment_row

    # --- HMAC validation (optional, per-task) ---
    try:
        _validate_callback_hmac(
            external_task=external_task,
            hmac_from_client=payload.hmac,
            study_name_short=study_name_short,
            participant_id=participant_id,
            task_key=payload.task_key,
            assigned_token=payload.assigned_token,
        )
    except HTTPException as error:
        reason = {
            400: "hmac_missing",
            403: "hmac_invalid",
            500: "hmac_secret_missing",
        }.get(error.status_code, "hmac_rejected")
        log_callback(False, reason, error.status_code)
        raise

    participant_rows = session.exec(
        select(StudyExternalTaskAssignment, StudyExternalTask)
        .join(
            StudyExternalTask,
            StudyExternalTask.id == StudyExternalTaskAssignment.external_task_id,
        )
        .where(
            StudyExternalTask.study_id == study.id,
            StudyExternalTaskAssignment.participant_id == participant_id,
        )
    ).all()
    unlock_by_task_id = _build_participant_external_task_unlock_map(participant_rows)
    if not unlock_by_task_id.get(external_task.id, True):
        reject(
            409,
            "task_locked",
            "External task is locked until lower-level tasks are completed",
        )

    if not assignment.is_confirmed:
        assignment.is_confirmed = True
        assignment.confirmed_at = utc_now()
        assignment.confirmation_source = "callback"
        assignment.confirmed_by = None
        assignment.confirmation_note = None
        session.add(assignment)
        session.commit()
        session.refresh(assignment)
        log_callback(True, "confirmed", 200)
    elif assignment.confirmation_source in {"admin", "self_reported"}:
        # A provider callback that arrives after a manual recovery or a
        # participant self-report is the authoritative confirmation. Keep
        # confirmed_at (the first completion) and confirmed_by as the audit
        # trail, but record that the provider ultimately confirmed.
        reason = (
            "confirmed_after_manual"
            if assignment.confirmation_source == "admin"
            else "confirmed_after_self_report"
        )
        assignment.confirmation_source = "callback"
        session.add(assignment)
        session.commit()
        session.refresh(assignment)
        log_callback(True, reason, 200)
    else:
        log_callback(True, "already_confirmed", 200)

    return {
        "study_name_short": study_name_short,
        "participant_id": participant_id,
        "task_key": external_task.task_key,
        "confirmation_type": external_task.confirmation_type,
        "is_confirmed": assignment.is_confirmed,
        "confirmed_at": assignment.confirmed_at,
    }


@app.post(
    "/api/studies/{study_name_short}/participants/{participant_id}/external-tasks/{task_key}/self-confirm"
)
def confirm_external_task_self(
    request: Request,
    study_name_short: str,
    participant_id: str,
    task_key: str,
    payload: ConfirmExternalTaskSelfPayload,
    session: Session = Depends(get_session),
    context: ParticipantContext = Depends(get_participant_context),
    participant_session: Optional[ParticipantSessionContext] = Depends(
        require_participant_session
    ),
):
    event_at = utc_now().isoformat()
    request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
    x_forwarded_for = request.headers.get("x-forwarded-for", "")
    source_ip = (
        x_forwarded_for.split(",")[0].strip()
        if x_forwarded_for
        else (request.client.host if request.client else "unknown")
    )
    user_agent = request.headers.get("user-agent", "")
    referer = request.headers.get("referer", "")

    def log_self_confirm(success: bool, reason: str, status_code: int) -> None:
        logger.info(
            "external_task_self_confirm event_type=%s event_at=%s study=%s task_key=%s participant_id=%s success=%s reason=%s status=%s request_id=%s source_ip=%s user_agent=%s referer=%s",
            "self_confirm",
            event_at,
            study_name_short,
            task_key,
            participant_id,
            success,
            reason,
            status_code,
            request_id,
            source_ip,
            user_agent,
            referer,
        )

    def reject(status_code: int, reason: str, detail: str) -> NoReturn:
        log_self_confirm(False, reason, status_code)
        raise HTTPException(status_code=status_code, detail=detail)

    require_valid_participant_id(participant_id)
    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()
    if not study:
        reject(404, "study_not_found", f"Study '{study_name_short}' not found")

    if not study.allow_unlisted_participants:
        study_participant = _get_study_participant_association(
            session, study, participant_id
        )
        if not study_participant:
            reject(
                403,
                "participant_not_authorized",
                f"Participant '{participant_id}' not authorized for this study",
            )

    if not payload.confirmed:
        reject(
            400,
            "confirmation_required",
            "Explicit confirmation is required to self-confirm this task.",
        )

    day_labels = session.exec(
        select(DayLabel).where(DayLabel.study_id == study.id)
    ).all()
    if _external_tasks_are_locked(
        session=session,
        study=study,
        participant_id=participant_id,
        study_days_count=len(day_labels),
        family=context.family,
    ):
        reject(
            409,
            "diary_not_completed",
            "External tasks are locked until the diary is completed",
        )

    external_task = session.exec(
        select(StudyExternalTask).where(
            StudyExternalTask.study_id == study.id,
            StudyExternalTask.task_key == task_key,
        )
    ).first()
    if not external_task:
        reject(404, "task_not_found", f"External task '{task_key}' not found")

    if _external_task_is_inline(external_task):
        reject(
            400,
            "inline_task",
            "Inline questionnaires are submitted through the inline-task endpoint.",
        )

    if not _external_task_allow_self_confirmation(external_task):
        reject(
            409,
            "self_confirmation_not_allowed",
            "Self-confirmation is not enabled for this task.",
        )

    assignment = session.exec(
        select(StudyExternalTaskAssignment).where(
            StudyExternalTaskAssignment.external_task_id == external_task.id,
            StudyExternalTaskAssignment.participant_id == participant_id,
        )
    ).first()
    if not assignment:
        reject(
            404,
            "assignment_not_found",
            "No matching external task assignment found",
        )

    participant_rows = session.exec(
        select(StudyExternalTaskAssignment, StudyExternalTask)
        .join(
            StudyExternalTask,
            StudyExternalTask.id == StudyExternalTaskAssignment.external_task_id,
        )
        .where(
            StudyExternalTask.study_id == study.id,
            StudyExternalTaskAssignment.participant_id == participant_id,
        )
    ).all()
    unlock_by_task_id = _build_participant_external_task_unlock_map(participant_rows)
    if not unlock_by_task_id.get(external_task.id, True):
        reject(
            409,
            "task_locked",
            "External task is locked until lower-level tasks are completed",
        )

    if assignment.is_confirmed:
        log_self_confirm(True, "already_confirmed", 200)
    else:
        if assignment.launched_at is None:
            reject(
                409,
                "not_launched",
                "This task must be opened before it can be confirmed.",
            )
        delay_minutes = _external_task_self_confirmation_delay_minutes(
            external_task
        )
        available_at = _coerce_utc_aware(assignment.launched_at) + timedelta(
            minutes=delay_minutes
        )
        if _coerce_utc_aware(utc_now()) < available_at:
            reject(
                409,
                "self_confirmation_too_early",
                "Self-confirmation is not available yet.",
            )

        assignment.is_confirmed = True
        assignment.confirmed_at = utc_now()
        assignment.confirmation_source = "self_reported"
        assignment.confirmed_by = None
        assignment.confirmation_note = None
        session.add(assignment)
        session.commit()
        session.refresh(assignment)
        log_self_confirm(True, "self_confirmed", 200)

    return {
        "study_name_short": study_name_short,
        "participant_id": participant_id,
        "task_key": external_task.task_key,
        "confirmation_type": external_task.confirmation_type,
        "is_confirmed": assignment.is_confirmed,
        "confirmed_at": assignment.confirmed_at,
        "confirmation_source": assignment.confirmation_source,
        "launched_at": assignment.launched_at,
    }


@app.post(
    "/api/studies/{study_name_short}/participants/{participant_id}/inline-tasks/{task_key}/submit"
)
def submit_inline_task(
    study_name_short: str,
    participant_id: str,
    task_key: str,
    payload: SubmitInlineTaskPayload,
    session: Session = Depends(get_session),
    context: ParticipantContext = Depends(get_participant_context),
    participant_session: Optional[ParticipantSessionContext] = Depends(
        require_participant_session
    ),
):
    """Validate and store an inline questionnaire submission.

    One submission per participant and task: the response marks the assignment
    confirmed with ``confirmation_source="inline"``. Resubmission is refused so
    an answer cannot silently change after the diary has been handed in.
    """
    study = context.study
    ensure_study_is_currently_available(study, family=context.family)
    task_owner_id = context.credential

    external_task = session.exec(
        select(StudyExternalTask).where(
            StudyExternalTask.study_id == study.id,
            StudyExternalTask.task_key == task_key,
        )
    ).first()
    if not external_task:
        raise HTTPException(
            status_code=404,
            detail=f"Task '{task_key}' not found in study '{study.name_short}'",
        )
    if not _external_task_is_inline(external_task):
        raise HTTPException(
            status_code=400,
            detail=(
                f"Task '{task_key}' is an external link task; open it through its "
                "launch link instead."
            ),
        )

    day_labels = session.exec(
        select(DayLabel).where(DayLabel.study_id == study.id)
    ).all()
    if _external_tasks_are_locked(
        session=session,
        study=study,
        participant_id=task_owner_id,
        study_days_count=len(day_labels),
        family=context.family,
    ):
        raise HTTPException(
            status_code=409,
            detail="Additional tasks are locked until the diary is completed",
        )

    assignment = session.exec(
        select(StudyExternalTaskAssignment).where(
            StudyExternalTaskAssignment.external_task_id == external_task.id,
            StudyExternalTaskAssignment.participant_id == task_owner_id,
        )
    ).first()
    if assignment is not None and assignment.is_confirmed:
        raise HTTPException(
            status_code=409,
            detail="This questionnaire has already been submitted.",
        )

    all_tasks = session.exec(
        select(StudyExternalTask).where(StudyExternalTask.study_id == study.id)
    ).all()
    participant_assignments = session.exec(
        select(
            StudyExternalTaskAssignment.external_task_id,
            StudyExternalTaskAssignment.is_confirmed,
        ).where(StudyExternalTaskAssignment.participant_id == task_owner_id)
    ).all()
    confirmed_by_task_id = {
        task_id: bool(is_confirmed)
        for task_id, is_confirmed in participant_assignments
    }
    this_level = _get_external_task_level(external_task)
    for other_task in all_tasks:
        if other_task.id == external_task.id:
            continue
        if _get_external_task_level(other_task) < this_level and not (
            confirmed_by_task_id.get(other_task.id, False)
        ):
            raise HTTPException(
                status_code=409,
                detail="This task is locked until lower-level tasks are completed.",
            )

    sections = sections_from_config(external_task.config)
    try:
        normalized_answers = validate_inline_answers(sections, payload.answers)
    except InlineTaskValidationError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    now = utc_now()
    if assignment is None:
        assignment_count = (
            session.exec(
                select(func.count(StudyExternalTaskAssignment.id)).where(
                    StudyExternalTaskAssignment.external_task_id
                    == external_task.id
                )
            ).one()
            or 0
        )
        assignment = StudyExternalTaskAssignment(
            external_task_id=external_task.id,
            participant_id=task_owner_id,
            assigned_token=generate_assignment_token(),
            assignment_order=assignment_count,
        )
        session.add(assignment)
        session.flush()

    response_row = StudyInlineTaskResponse(
        study_id=study.id,
        assignment_id=assignment.id,
        answers=normalized_answers,
        schema_revision=inline_task_schema_revision(sections),
        questionnaire_snapshot=sections,
        submitted_at=now,
    )
    assignment.is_confirmed = True
    assignment.confirmed_at = now
    assignment.confirmation_source = "inline"
    assignment.confirmed_by = None
    assignment.confirmation_note = None
    session.add(response_row)
    session.add(assignment)
    try:
        session.commit()
    except sa_exc.IntegrityError as error:
        session.rollback()
        raise HTTPException(
            status_code=409,
            detail="This questionnaire has already been submitted.",
        ) from error
    session.refresh(assignment)

    logger.info(
        "Participant '%s' submitted inline task '%s' in study '%s'.",
        task_owner_id,
        external_task.task_key,
        study.name_short,
    )
    return {
        "study_name_short": study_name_short,
        "participant_id": participant_id,
        "task_key": external_task.task_key,
        "task_type": external_task.task_type,
        "is_confirmed": assignment.is_confirmed,
        "confirmed_at": assignment.confirmed_at,
        "confirmation_source": assignment.confirmation_source,
    }


@app.get(
    "/api/studies/{study_name_short}/participants/{participant_id}/external-tasks/{task_key}/launch"
)
def launch_external_task(
    request: Request,
    study_name_short: str,
    participant_id: str,
    task_key: str,
    assigned_token: str = Query(""),
    session: Session = Depends(get_session),
    context: ParticipantContext = Depends(get_participant_context),
    participant_session: Optional[ParticipantSessionContext] = Depends(
        require_participant_session
    ),
):
    require_valid_participant_id(participant_id)
    event_at = utc_now().isoformat()
    request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
    x_forwarded_for = request.headers.get("x-forwarded-for", "")
    source_ip = (
        x_forwarded_for.split(",")[0].strip()
        if x_forwarded_for
        else (request.client.host if request.client else "unknown")
    )
    user_agent = request.headers.get("user-agent", "")
    referer = request.headers.get("referer", "")
    token_hash = (
        hashlib.sha256(assigned_token.encode("utf-8")).hexdigest()
        if assigned_token
        else "none"
    )

    def log_launch(success: bool, reason: str) -> None:
        logger.info(
            "external_task_launch event_type=%s event_at=%s study=%s task_key=%s participant_id=%s token_hash=%s success=%s reason=%s request_id=%s source_ip=%s user_agent=%s referer=%s",
            "launch",
            event_at,
            study_name_short,
            task_key,
            participant_id,
            token_hash,
            success,
            reason,
            request_id,
            source_ip,
            user_agent,
            referer,
        )

    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()
    if not study:
        log_launch(False, "study_not_found")
        raise HTTPException(
            status_code=404, detail=f"Study '{study_name_short}' not found"
        )

    if not study.allow_unlisted_participants:
        study_participant = _get_study_participant_association(
            session, study, participant_id
        )
        if not study_participant:
            log_launch(False, "participant_not_authorized")
            raise HTTPException(
                status_code=403,
                detail=f"Participant '{participant_id}' not authorized for this study",
            )

    day_labels = session.exec(
        select(DayLabel).where(DayLabel.study_id == study.id)
    ).all()
    if _external_tasks_are_locked(
        session=session,
        study=study,
        participant_id=participant_id,
        study_days_count=len(day_labels),
        family=context.family,
    ):
        log_launch(False, "diary_not_completed")
        raise HTTPException(
            status_code=409,
            detail="External tasks are locked until the diary is completed",
        )

    # Look up the external task.
    external_task = session.exec(
        select(StudyExternalTask).where(
            StudyExternalTask.study_id == study.id,
            StudyExternalTask.task_key == task_key,
        )
    ).first()
    if not external_task:
        log_launch(False, "task_not_found")
        raise HTTPException(
            status_code=404, detail=f"External task '{task_key}' not found"
        )
    if _external_task_is_inline(external_task):
        log_launch(False, "inline_task")
        raise HTTPException(
            status_code=400,
            detail=(
                f"Task '{task_key}' is an inline questionnaire answered inside TRAC."
            ),
        )

    # Try to find an existing assignment for this participant+task.
    assignment = session.exec(
        select(StudyExternalTaskAssignment).where(
            StudyExternalTaskAssignment.external_task_id == external_task.id,
            StudyExternalTaskAssignment.participant_id == participant_id,
        )
    ).first()

    if assigned_token:
        # A token was provided — verify it matches the assignment.
        if not assignment or assignment.assigned_token != assigned_token:
            log_launch(False, "assignment_not_found")
            raise HTTPException(
                status_code=404,
                detail="No matching external task assignment found",
            )
    elif study.allow_unlisted_participants:
        # Open study: no pre-assigned token — claim one from the pool.
        if assignment:
            # Already has an assignment from a previous claim — reuse it.
            pass
        else:
            # Claim a token from the pool atomically.
            claimed_tokens = set(
                row[0]
                for row in session.exec(
                    select(StudyExternalTaskAssignment.assigned_token).where(
                        StudyExternalTaskAssignment.external_task_id == external_task.id
                    )
                ).all()
            )
            available = [
                t for t in (external_task.tokens or []) if t not in claimed_tokens
            ]
            if not available:
                log_launch(False, "pool_exhausted")
                raise HTTPException(
                    status_code=409,
                    detail="All tokens for this task have been claimed. Please contact the study administrator.",
                )

            chosen_token = available[0]
            try:
                new_assignment = StudyExternalTaskAssignment(
                    external_task_id=external_task.id,
                    participant_id=participant_id,
                    assigned_token=chosen_token,
                    assignment_order=len(claimed_tokens),
                )
                session.add(new_assignment)
                session.commit()
                session.refresh(new_assignment)
                assignment = new_assignment
            except sa_exc.IntegrityError:
                session.rollback()
                # Token was claimed concurrently — retry once with the next
                # available token.
                claimed_tokens = set(
                    row[0]
                    for row in session.exec(
                        select(StudyExternalTaskAssignment.assigned_token).where(
                            StudyExternalTaskAssignment.external_task_id
                            == external_task.id
                        )
                    ).all()
                )
                available = [
                    t for t in (external_task.tokens or []) if t not in claimed_tokens
                ]
                if not available:
                    log_launch(False, "pool_exhausted_retry")
                    raise HTTPException(
                        status_code=409,
                        detail="All tokens for this task have been claimed. Please contact the study administrator.",
                    )
                chosen_token = available[0]
                new_assignment = StudyExternalTaskAssignment(
                    external_task_id=external_task.id,
                    participant_id=participant_id,
                    assigned_token=chosen_token,
                    assignment_order=len(claimed_tokens),
                )
                session.add(new_assignment)
                session.commit()
                session.refresh(new_assignment)
                assignment = new_assignment
    else:
        # Closed study with no token provided — should not happen in normal
        # flow since the frontend always sends the token.
        log_launch(False, "no_token")
        raise HTTPException(
            status_code=400,
            detail="assigned_token query parameter is required",
        )

    if not assignment:
        log_launch(False, "assignment_not_found")
        raise HTTPException(
            status_code=404,
            detail="No matching external task assignment found",
        )

    participant_rows = session.exec(
        select(StudyExternalTaskAssignment, StudyExternalTask)
        .join(
            StudyExternalTask,
            StudyExternalTask.id == StudyExternalTaskAssignment.external_task_id,
        )
        .where(
            StudyExternalTask.study_id == study.id,
            StudyExternalTaskAssignment.participant_id == participant_id,
        )
    ).all()
    unlock_by_task_id = _build_participant_external_task_unlock_map(participant_rows)
    if not unlock_by_task_id.get(external_task.id, True):
        log_launch(False, "task_locked")
        raise HTTPException(
            status_code=409,
            detail="External task is locked until lower-level tasks are completed",
        )

    # The participant is leaving for the provider. Record it so a return without
    # a callback can say "confirmation pending" instead of "not started"; only
    # the provider's confirmation changes `is_confirmed`.
    assignment.launched_at = utc_now()
    session.add(assignment)
    session.commit()
    session.refresh(assignment)

    target_url = _build_external_task_continuation_url(
        external_task,
        assignment.assigned_token,
        study_name_short,
        participant_id=participant_id,
    )
    log_launch(True, "redirect")
    return RedirectResponse(
        url=target_url, status_code=status.HTTP_307_TEMPORARY_REDIRECT
    )


@app.post(
    "/api/studies/{study_name_short}/participants/{participant_id}/instructions/complete"
)
def complete_participant_instructions(
    study_name_short: str,
    participant_id: str,
    payload: CompleteInstructionsPayload,
    session: Session = Depends(get_session),
    context: ParticipantContext = Depends(get_participant_context),
    participant_session: Optional[ParticipantSessionContext] = Depends(
        require_participant_session
    ),
):
    require_valid_participant_id(participant_id)
    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()
    if not study:
        raise HTTPException(
            status_code=404, detail=f"Study '{study_name_short}' not found"
        )

    association = _state_participant(context, session, study, participant_id)
    if not association:
        if not study.allow_unlisted_participants:
            raise HTTPException(
                status_code=403,
                detail=f"Participant '{participant_id}' not authorized for this study",
            )
        association = StudyParticipant(study_id=study.id, participant_id=participant_id)

    association.instructions_completed = bool(payload.completed)
    association.instructions_completed_at = utc_now() if payload.completed else None
    session.add(association)
    session.commit()
    session.refresh(association)

    return {
        "study_name_short": study_name_short,
        "participant_id": participant_id,
        "instructions_completed": association.instructions_completed,
        "instructions_completed_at": association.instructions_completed_at,
        # The next stage, so the client moves on without asking again (D37).
        "stage": stages.stage_for_participant(session, study, participant_id).stage,
    }


@app.post("/api/studies/{study_name_short}/participants/{participant_id}/consent")
async def set_participant_consent(
    study_name_short: str,
    participant_id: str,
    payload: UpdateConsentRequest,
    session: Session = Depends(get_session),
    context: ParticipantContext = Depends(get_participant_context),
    participant_session: Optional[ParticipantSessionContext] = Depends(
        require_participant_session
    ),
):
    require_valid_participant_id(participant_id)
    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()
    if not study:
        raise HTTPException(
            status_code=404, detail=f"Study '{study_name_short}' not found"
        )

    association = _state_participant(context, session, study, participant_id)

    if association is None:
        if not study.allow_unlisted_participants:
            raise HTTPException(
                status_code=403,
                detail=f"Participant '{participant_id}' not authorized for this study",
            )

        association = StudyParticipant(
            study_id=study.id,
            participant_id=participant_id,
        )
        session.add(association)

    # Consent is part of the submitted record: once the study has been
    # submitted it can no longer be changed. External task confirmations are
    # intentionally left mutable (see confirm_external_task_callback).
    if association.study_submitted_at is not None:
        logger.info(
            "Rejected consent change for participant '%s' in study '%s': "
            "already submitted at %s",
            participant_id,
            study_name_short,
            association.study_submitted_at.isoformat(),
        )
        raise HTTPException(
            status_code=403,
            detail=f"Study '{study_name_short}' has already been submitted; consent can no longer be changed.",
        )

    association.consent_given = payload.consent_given
    association.consent_decided_at = utc_now()
    # Record which consent wording the participant answered, so a later edit to
    # the study text cannot make the stored decision unattributable. The hash
    # covers only the consent text, not the other study texts.
    association.consent_text_revision = consent_text_revision(
        canonical_study_text_values(study)
    )
    session.commit()

    return {
        "study_name_short": study_name_short,
        "participant_id": participant_id,
        "consent_given": association.consent_given,
        "consent_decided_at": association.consent_decided_at,
        "consent_text_revision": association.consent_text_revision,
        # Declining lands in `done`, agreeing in `instructions` or `diary` (D37).
        "stage": stages.stage_for_participant(session, study, participant_id).stage,
    }


# Maximum accepted size (in characters) for a single client-info snapshot. The
# payload is client-controlled, so this bounds what a single request can store.
CLIENT_INFO_MAX_JSON_CHARACTERS = 32 * 1024

# Bumped whenever the stored blob changes shape, so exports and analyses can tell
# old rows apart instead of guessing from which keys happen to be present.
CLIENT_INFO_SCHEMA_VERSION = 1

# The blob is owned by the server: these are the only keys a client may set.
# Everything else is dropped, so an older frontend cannot smuggle in a parsed
# ua-parser snapshot that goes stale as soon as the parsing rules improve, and
# the stored shape does not depend on which frontend version sent it.
CLIENT_INFO_CLIENT_KEYS = (
    "platform",
    "language",
    "timezone",
    "screen",
    "viewport",
    "device_pixel_ratio",
    "max_touch_points",
)


class ClientInfoSubmitRequest(BaseModel):
    """Client-side browser/device identification snapshot.

    ``user_agent`` is ``navigator.userAgent`` verbatim. ``client_info`` carries
    the environment signals the server cannot see (screen, viewport, touch
    support, time zone, ...). The browser deliberately parses nothing: parsing
    rules improve, so the raw values are stored and interpreted later (see
    ``CLIENT_INFO_CLIENT_KEYS``).
    """

    model_config = ConfigDict(extra="forbid")

    user_agent: Optional[str] = Field(default=None, max_length=2048)
    client_info: Optional[Dict[str, Any]] = None


@app.post("/api/studies/{study_name_short}/participants/{participant_id}/client-info")
def submit_participant_client_info(
    study_name_short: str,
    participant_id: str,
    payload: ClientInfoSubmitRequest,
    request: Request,
    session: Session = Depends(get_session),
    context: ParticipantContext = Depends(get_participant_context),
    participant_session: Optional[ParticipantSessionContext] = Depends(
        require_participant_session
    ),
):
    """Store browser/device identification for a participant.

    Called by the frontend on every load when the study's
    ``save_browser_identification`` flag is enabled. A snapshot that has not
    changed is not a new capture: the client has no device storage to remember
    what it already sent (D33), so posting per load is the normal case and must
    not inflate ``capture_count``.

    The feature is enforced server-side: when the study disables it, nothing is
    stored.

    @param study_name_short Short name of the study.
    @param participant_id Participant the snapshot belongs to.
    @param payload The client-supplied snapshot.
    @param request FastAPI request, used to read the raw User-Agent header.
    @param session Database session dependency.
    @returns Whether anything was stored, whether it changed, and when it was
        captured.
    """
    require_valid_participant_id(participant_id)
    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()
    if not study:
        raise HTTPException(
            status_code=404, detail=f"Study '{study_name_short}' not found"
        )

    if not study.save_browser_identification:
        logger.debug(
            "Ignoring client-info submission for study '%s' (save_browser_identification disabled)",
            study_name_short,
        )
        return {
            "saved": False,
            "reason": "save_browser_identification_disabled",
            "client_info_captured_at": None,
        }

    if payload.client_info is not None:
        try:
            serialized_size = len(json.dumps(payload.client_info, default=str))
        except (TypeError, ValueError):
            raise HTTPException(
                status_code=400, detail="client_info must be JSON-serializable"
            )
        if serialized_size > CLIENT_INFO_MAX_JSON_CHARACTERS:
            raise HTTPException(
                status_code=413,
                detail=(
                    "client_info payload too large "
                    f"(max {CLIENT_INFO_MAX_JSON_CHARACTERS} characters)"
                ),
            )

    _ensure_study_is_currently_available(study)

    # Resolve the association, mirroring the consent/instructions endpoints:
    # open studies auto-create it, closed studies require authorization, and a
    # proxy study writes it to the parent's row.
    association = _state_participant(context, session, study, participant_id)

    if association is None and not study.allow_unlisted_participants:
        logger.info(
            "Unauthorized participant '%s' attempted to submit client info for study '%s'",
            participant_id,
            study_name_short,
        )
        raise HTTPException(
            status_code=403,
            detail=f"Participant '{participant_id}' is not authorized for this study",
        )

    if association is None:
        association = StudyParticipant(
            study_id=study.id,
            participant_id=participant_id,
        )
        session.add(association)

    now = _coerce_utc_aware(utc_now())
    # One user agent, no duplicate column: the header is what actually reached
    # us (nothing in the page can rewrite it in flight); the JS value is the
    # fallback for a client that sends no header at all.
    user_agent = request.headers.get("user-agent") or payload.user_agent or None

    supplied = payload.client_info if isinstance(payload.client_info, dict) else {}
    signals = {key: supplied[key] for key in CLIENT_INFO_CLIENT_KEYS if key in supplied}

    existing_blob = (
        association.client_info if isinstance(association.client_info, dict) else {}
    )
    existing_signals = {
        key: value
        for key, value in existing_blob.items()
        if key in CLIENT_INFO_CLIENT_KEYS
    }

    # Nothing changed since the last visit: report the stored capture instead of
    # counting another one. The comparison covers only what the client owns, so
    # an improved server-side field does not look like a new device.
    if (
        existing_blob
        and existing_signals == signals
        and existing_blob.get("user_agent") == user_agent
    ):
        return {
            "saved": True,
            "unchanged": True,
            "study_name_short": study_name_short,
            "participant_id": participant_id,
            "capture_count": existing_blob.get("capture_count"),
            "client_info_captured_at": association.client_info_captured_at,
        }

    try:
        capture_count = int(existing_blob.get("capture_count") or 0) + 1
    except (TypeError, ValueError):
        capture_count = 1

    # Bookkeeping is written here, never taken from the payload.
    stored_blob: Dict[str, Any] = {
        **signals,
        "schema_version": CLIENT_INFO_SCHEMA_VERSION,
        "user_agent": user_agent,
        "capture_count": capture_count,
        "first_captured_at": (
            existing_blob.get("first_captured_at") or now.isoformat()
        ),
    }
    association.client_info = stored_blob
    association.client_info_captured_at = now
    session.add(association)
    session.flush()

    if capture_count == 1:
        # The sub-second precision of a timestamp column is a DBMS property
        # (MySQL/MariaDB DATETIME keeps whole seconds, SQL Server rounds to
        # milliseconds, PostgreSQL keeps microseconds). Read the value that was
        # actually stored and record that exact instant as the blob's
        # first_captured_at, so the blob and the client_info_captured_at column
        # never claim two different instants for the same capture -- they are
        # exported side by side.
        session.refresh(association)
        stored_captured_at = association.client_info_captured_at
        if stored_captured_at is not None:
            stored_blob["first_captured_at"] = stored_captured_at.isoformat()
            association.client_info = stored_blob
            session.add(association)

    session.commit()
    session.refresh(association)

    logger.info(
        "Stored client info for participant '%s' in study '%s' (capture #%s)",
        participant_id,
        study_name_short,
        capture_count,
    )

    return {
        "saved": True,
        "unchanged": False,
        "study_name_short": study_name_short,
        "participant_id": participant_id,
        "capture_count": capture_count,
        "client_info_captured_at": association.client_info_captured_at,
    }


# ---------------------------------------------------------------------------
# Unlinked usability signals (opt-in per study)
# ---------------------------------------------------------------------------


class UxEventBatchRequest(BaseModel):
    """A batch of usability signals from one page load.

    ``load_id`` is a random id the client keeps in memory for the lifetime of the
    page. It is not derived from the participant and is never persisted by the
    client; it exists only so the admin page can count distinct visits.

    The body is not the participant-scoped shape used by the diary: there is no
    participant id anywhere here, which is what keeps these rows unlinkable to
    research data.
    """

    model_config = ConfigDict(extra="forbid")

    load_id: str = Field(min_length=8, max_length=36)
    language: Optional[str] = Field(default=None, max_length=8)
    app_version: Optional[str] = Field(default=None, max_length=32)
    events: List[Dict[str, Any]]


# One limiter per worker process; see `ux_events.LoadRateLimiter`.
_ux_rate_limiter = LoadRateLimiter()


@app.post("/api/studies/{study_name_short}/ux-events")
def submit_ux_events(
    study_name_short: str,
    payload: UxEventBatchRequest,
    request: Request,
    session: Session = Depends(get_session),
):
    """Store usability signals for a study that opted in.

    Everything here answers ``200`` with a reason instead of raising: the client
    drops the response on the floor, and a diary must never be held up (or
    broken) by its own instrumentation. Nothing is stored when the study's
    ``save_ux_events`` flag is off, and the event names and properties are
    filtered against the fixed catalogue in :mod:`ux_events`.

    Consent is honoured by the client (see D38: no capture
    from someone who has not consented), because this endpoint has no
    participant to check - that is the price of keeping the rows unlinked.
    """
    declared_length = request.headers.get("content-length")
    try:
        too_large = (
            declared_length is not None
            and int(declared_length) > UX_EVENTS_MAX_BODY_BYTES
        )
    except ValueError:
        too_large = False
    if too_large:
        return {"accepted": 0, "dropped": 0, "reason": "payload_too_large"}

    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()
    if not study:
        raise HTTPException(
            status_code=404, detail=f"Study '{study_name_short}' not found"
        )

    if not study.save_ux_events:
        logger.debug(
            "Ignoring ux-events submission for study '%s' (save_ux_events disabled)",
            study_name_short,
        )
        return {"accepted": 0, "dropped": 0, "reason": "ux_events_disabled"}

    now = datetime.now(timezone.utc)
    try:
        load_id, context, raw_events = ux_clean_batch(payload.model_dump(), now=now)
    except ValueError as exc:
        return {"accepted": 0, "dropped": len(payload.events), "reason": str(exc)}

    if not _ux_rate_limiter.allow(f"{study.id}:{load_id}", len(raw_events), now=now):
        return {"accepted": 0, "dropped": len(raw_events), "reason": "rate_limited"}

    rows: List[UxEvent] = []
    dropped = 0
    for raw_event in raw_events:
        try:
            event = ux_clean_event(raw_event, now=now)
        except ValueError:
            dropped += 1
            continue
        rows.append(
            UxEvent(
                study_id=study.id,
                load_id=load_id,
                name=event["name"],
                occurred_at=event["occurred_at"] or now,
                received_at=now,
                language=context["language"],
                app_version=context["app_version"],
                props=event["props"],
            )
        )

    if rows:
        session.add_all(rows)
        session.commit()

    return {"accepted": len(rows), "dropped": dropped, "reason": None}


# ---------------------------------------------------------------------------
# Admin: usability signals (aggregate only, never per participant)
# ---------------------------------------------------------------------------


def _load_ux_event_rows(
    session: Session,
    study_id: int,
    since: datetime,
    until: Optional[datetime] = None,
    limit: int = 200_000,
) -> List[Dict[str, Any]]:
    """Read the rows of one study and window as plain dicts for aggregation.

    Deliberately returns no `load_id` column in the report layer's terms; it is
    carried here because the aggregation needs it for distinct loads, but it
    never reaches the template.
    """
    statement = (
        select(UxEvent)
        .where(UxEvent.study_id == study_id)
        .where(UxEvent.received_at >= since)
        .order_by(UxEvent.received_at)
        .limit(limit)
    )
    if until is not None:
        statement = statement.where(UxEvent.received_at < until)

    return [
        {
            "load_id": row.load_id,
            "name": row.name,
            "occurred_at": row.occurred_at,
            "received_at": row.received_at,
            "language": row.language,
            "app_version": row.app_version,
            "props": row.props,
        }
        for row in session.exec(statement).all()
    ]


def _load_client_info_rows(
    session: Session,
    study_id: int,
    since: datetime,
    until: Optional[datetime] = None,
    limit: int = 200_000,
) -> List[Dict[str, Any]]:
    """Read one window of browser/device snapshots for aggregation.

    Only the blob and its capture time leave the query - not the participant
    row - so an id cannot leak into the report or the template.
    """
    statement = (
        select(
            StudyParticipant.client_info,
            StudyParticipant.client_info_captured_at,
        )
        .where(StudyParticipant.study_id == study_id)
        .where(StudyParticipant.client_info_captured_at.is_not(None))
        .where(StudyParticipant.client_info_captured_at >= since)
        .order_by(StudyParticipant.client_info_captured_at)
        .limit(limit)
    )
    if until is not None:
        statement = statement.where(StudyParticipant.client_info_captured_at < until)

    rows: List[Dict[str, Any]] = []
    for blob, captured_at in session.exec(statement).all():
        if not isinstance(blob, dict):
            continue
        user_agent = blob.get("user_agent")
        rows.append(
            {
                "user_agent": user_agent if isinstance(user_agent, str) else None,
                "client_info": blob,
                "captured_at": captured_at,
            }
        )
    return rows


#: The admin page shows the latest messages; the CSV export carries the rest.
FEEDBACK_ADMIN_PAGE_LIMIT = 200
FEEDBACK_ADMIN_EXPORT_LIMIT = 50_000
FEEDBACK_ENTRY_LABELS = {
    "0": "0 entries",
    "1to5": "1–5 entries",
    "6to20": "6–20 entries",
    "gt20": "more than 20 entries",
}


def _feedback_rows_for_admin(
    session: Session, study: Study, limit: Optional[int] = None
) -> List[StudyFeedback]:
    statement = (
        select(StudyFeedback)
        .where(StudyFeedback.study_id == study.id)
        .order_by(StudyFeedback.received_at.desc())
    )
    if limit is not None:
        statement = statement.limit(limit)
    return list(session.exec(statement).all())


def _feedback_device_text(row: StudyFeedback) -> str:
    """Browser, OS and device class as one short line, or a dash."""
    browser = row.client_browser or ""
    if browser and row.client_browser_version:
        browser = f"{browser} {row.client_browser_version}"
    parts = [value for value in (browser, row.client_os, row.client_device) if value]
    return " · ".join(parts) or "—"


def _feedback_context_text(row: StudyFeedback) -> str:
    parts = []
    if row.entries_bucket:
        parts.append(
            FEEDBACK_ENTRY_LABELS.get(
                row.entries_bucket, f"{row.entries_bucket} entries"
            )
        )
    if row.viewport_class:
        parts.append(row.viewport_class)
    if row.language:
        parts.append(row.language)
    if row.app_version:
        parts.append(row.app_version)
    return " · ".join(parts) or "—"


@app.get(
    "/admin/study/{name_short}/feedback",
    name="Admin Study Feedback Page",
    response_class=HTMLResponse,
)
async def admin_study_feedback(
    request: Request,
    name_short: str,
    identity: AdminIdentity = Depends(require_admin_identity),
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Participant feedback for one study.

    The messages are participant-authored free text, so the page is restricted to
    the study's owners and renders the text escaped. The rows are unlinked: there
    is no participant id to show, only the coarse context stored at submission.
    """
    study = _get_study_or_404(session, name_short)
    if not identity.can_access_study(study):
        raise HTTPException(status_code=404, detail="Study not found")

    total = session.exec(
        select(func.count())
        .select_from(StudyFeedback)
        .where(StudyFeedback.study_id == study.id)
    ).one()
    rows = [
        {
            "received_at": row.received_at,
            "source": row.source,
            "category_label": FEEDBACK_CATEGORY_LABELS.get(
                row.category or "", row.category or "—"
            ),
            "context": _feedback_context_text(row),
            "device": _feedback_device_text(row),
            "message": row.message or "",
        }
        for row in _feedback_rows_for_admin(
            session, study, FEEDBACK_ADMIN_PAGE_LIMIT
        )
    ]

    logger.info(
        "Admin '%s' accessed participant feedback for study '%s'.",
        current_admin,
        study.name_short,
    )
    audit_admin_action(
        current_admin,
        f"opened participant feedback page for '{study.name_short}'",
    )

    context_dict = {
        "request": request,
        "current_admin": current_admin,
        "current_time": utc_now(),
        "study": study,
        "rows": rows,
        "total": int(total or 0),
        "shown": len(rows),
        "page_limit": FEEDBACK_ADMIN_PAGE_LIMIT,
    }
    template = templates.get_template("admin_study_feedback.html")
    return HTMLResponse(content=template.render(context_dict))


@app.get(
    "/admin/study/{name_short}/feedback/export.csv",
    name="Admin Study Feedback CSV",
)
async def admin_study_feedback_export(
    name_short: str,
    identity: AdminIdentity = Depends(require_admin_identity),
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Export the stored feedback messages as CSV, newest first."""
    study = _get_study_or_404(session, name_short)
    if not identity.can_access_study(study):
        raise HTTPException(status_code=404, detail="Study not found")

    rows = _feedback_rows_for_admin(session, study, FEEDBACK_ADMIN_EXPORT_LIMIT)
    buffer = io.StringIO()
    fieldnames = [
        "received_at",
        "source",
        "category",
        "stage",
        "viewport_class",
        "entries_bucket",
        "client_browser",
        "client_browser_version",
        "client_os",
        "client_device",
        "language",
        "app_version",
        "message",
    ]
    writer = csv.DictWriter(buffer, fieldnames=fieldnames)
    writer.writeheader()
    for row in rows:
        writer.writerow(
            {
                "received_at": row.received_at.isoformat(),
                "source": row.source,
                "category": row.category or "",
                "stage": row.stage,
                "viewport_class": row.viewport_class or "",
                "entries_bucket": row.entries_bucket or "",
                "client_browser": row.client_browser or "",
                "client_browser_version": row.client_browser_version or "",
                "client_os": row.client_os or "",
                "client_device": row.client_device or "",
                "language": row.language or "",
                "app_version": row.app_version or "",
                "message": row.message or "",
            }
        )

    audit_admin_action(
        current_admin,
        f"exported participant feedback for study '{study.name_short}'",
    )
    filename = f"study_feedback_{study.name_short}.csv"
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get(
    "/admin/ux-signals",
    name="Admin UX Signals Page",
    response_class=HTMLResponse,
)
async def admin_ux_signals(
    request: Request,
    study_name_short: Optional[str] = Query(
        None, description="Study to show; defaults to the first one in scope."
    ),
    days: int = Query(30, ge=1, le=365, description="Window length in days"),
    identity: AdminIdentity = Depends(require_admin_identity),
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Aggregate usability signals and browser snapshots per study.

    The UX tab shows where participants get stuck without exposing anyone: it
    only ever renders aggregates, never an event row and never a ``load_id``.
    The browser tab is derived from per-participant snapshots but likewise
    renders aggregates only - never a participant id and never a raw UA.
    """
    logger.info("Admin '%s' accessed the ux-signals page.", current_admin)
    audit_admin_action(current_admin, "opened ux signals page")

    all_studies = session.exec(select(Study).order_by(Study.name_short)).all()
    studies = [study for study in all_studies if identity.can_access_study(study)]

    selected: Optional[Study] = None
    if study_name_short:
        selected = next(
            (study for study in studies if study.name_short == study_name_short), None
        )
        if selected is None:
            raise HTTPException(
                status_code=404,
                detail=f"Study '{study_name_short}' not found or not accessible",
            )
    elif studies:
        # Prefer a study that actually collects one of the two datasets: that is
        # what the page is for, and an empty page for a disabled study reads
        # like a bug.
        selected = next(
            (
                study
                for study in studies
                if study.save_ux_events or study.save_browser_identification
            ),
            studies[0],
        )

    now = datetime.now(timezone.utc)
    report = None
    browser_report = None
    previous_kpis: Dict[str, Any] = {}
    if selected is not None:
        since = now - timedelta(days=days)
        if selected.save_ux_events:
            rows = _load_ux_event_rows(session, selected.id, since)
            previous_rows = _load_ux_event_rows(
                session, selected.id, since - timedelta(days=days), until=since
            )
            report = ux_signals.build_report(
                rows, start=(now - timedelta(days=days - 1)).date(), days=days
            )
            previous_kpis = ux_signals.kpis(previous_rows)
            # Absolute deltas keep the unit of the KPI: percentage points for a
            # share, and the same per-100 rate for an event rate.
            report["deltas"] = {
                key: ux_signals.delta_abs(report["kpis"], previous_kpis, key)
                for key in report["kpis"]
            }

        # Historical snapshots are shown even when collection is currently off:
        # turning the flag off stops new captures but does not delete old ones.
        browser_report = browser_insights.build_report(
            _load_client_info_rows(session, selected.id, since)
        )

    context_dict = {
        "request": request,
        "current_admin": current_admin,
        "current_time": utc_now(),
        "studies": studies,
        "selected": selected,
        "days": days,
        "report": report,
        "browser_report": browser_report,
        "previous_kpis": previous_kpis,
    }
    template = templates.get_template("admin_ux_signals.html")
    return HTMLResponse(content=template.render(context_dict))


_UX_SIGNAL_EXPORTS = {
    "events": ("event", lambda report: report["by_name"]),
    "blocked": ("code", lambda report: report["blocked_codes"]),
    "queries": ("query", lambda report: report["no_result_queries"]),
    "help_searches": ("query", lambda report: report["help_searches"]),
    "api_errors": ("route", lambda report: report["api_errors"]),
    "client_errors": ("name", lambda report: report["client_errors"]),
    "form": ("source", lambda report: report["form_by_source"]),
}

_BROWSER_EXPORT_DATASETS = {"browsers"}


@app.get("/admin/ux-signals/export.csv", name="Admin UX Signals CSV")
async def admin_ux_signals_export(
    study_name_short: str,
    dataset: str = Query("queries"),
    days: int = Query(30, ge=1, le=365),
    identity: AdminIdentity = Depends(require_admin_identity),
    current_admin: str = Depends(verify_admin),
    session: Session = Depends(get_session),
):
    """Export one aggregate table as CSV, for a paper or an alias workshop."""
    allowed_datasets = set(_UX_SIGNAL_EXPORTS) | _BROWSER_EXPORT_DATASETS
    if dataset not in allowed_datasets:
        raise HTTPException(
            status_code=400,
            detail=f"dataset must be one of {sorted(allowed_datasets)}",
        )

    study = session.exec(
        select(Study).where(Study.name_short == study_name_short)
    ).first()
    if study is None or not identity.can_access_study(study):
        raise HTTPException(status_code=404, detail="Study not found")

    audit_admin_action(
        current_admin, f"exported ux-signals {dataset} for study '{study_name_short}'"
    )

    now = datetime.now(timezone.utc)
    if dataset in _BROWSER_EXPORT_DATASETS:
        # Browsers are a per-participant snapshot dataset, independent of the
        # UX-events flag: an old snapshot survives turning collection off.
        browser_report = browser_insights.build_report(
            _load_client_info_rows(session, study.id, now - timedelta(days=days))
        )
        table = browser_report["browsers"]
        fieldnames = ["browser", "version", "count", "share"]
    else:
        rows = (
            _load_ux_event_rows(session, study.id, now - timedelta(days=days))
            if study.save_ux_events
            else []
        )
        report = ux_signals.build_report(
            rows, start=(now - timedelta(days=days - 1)).date(), days=days
        )
        table = _UX_SIGNAL_EXPORTS[dataset][1](report)
        fieldnames = list(table[0].keys()) if table else ["count"]
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fieldnames)
    writer.writeheader()
    for entry in table:
        writer.writerow(entry)

    filename = f"study_insights_{study_name_short}_{dataset}_{days}d.csv"
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
