# database.py
from functools import lru_cache

from alembic import command as alembic_command
from alembic.config import Config as AlembicConfig
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlmodel import create_engine, Session, select
from typing import Generator, Optional
from .models import (
    Study,
    DayLabel,
    StudyParticipant,
    Timeline,
    Activity,
    StudyActivityConfigBlob,
    StudyAvailableTimeline,
    StudyAvailableCategory,
    StudyAvailableActivity,
    StudyAvailableActivityI18n,
    StudyExternalTask,
    StudyExternalTaskAssignment,
    TASK_TYPE_INLINE_QUESTIONNAIRE,
)
from .inline_tasks import generate_assignment_token
from .settings import settings
from .parsers.studies_config import (
    load_studies_config,
    CfgFileStudies,
    get_external_task_effective_config,
    get_external_task_callback_tokens,
    rewrite_external_task_token_keys,
)
from .parsers.activities_config import (
    ActivitiesConfig,
    get_activity_codes_set,
    get_all_activity_codes,
)
from .participant_identity import (
    ParticipantIdentityMap,
    ensure_policy_can_change,
    validate_participant_id_policy,
)
from .participant_ids import (
    PARTICIPANT_ID_POLICY_DEFAULT,
    normalize_participant_ids,
    normalize_supplied_participant_ids,
)
import logging
from pathlib import Path
import json
import hashlib

logger = logging.getLogger(__name__)


def _engine_pool_options(url: str) -> dict:
    """Connection-pool settings for the configured database.

    The defaults SQLAlchemy picks are fine for a single process and too many for
    a multi-worker server: with 8 gunicorn workers and the stock
    `pool_size=5, max_overflow=10`, one deployment can hold 120 connections,
    which PostgreSQL's default `max_connections = 100` refuses. `pool_pre_ping`
    makes a connection that died with a database restart fail as one transparent
    retry instead of one 500 per worker, and `pool_recycle` drops connections
    older than 30 minutes, before a firewall or a proxy drops them silently.

    SQLite (used by the tests) has its own single-threaded pool type that does
    not accept these arguments, so it keeps SQLAlchemy's defaults.
    """
    if url.startswith("sqlite"):
        return {}
    return {
        "pool_size": settings.db_pool_size,
        "max_overflow": settings.db_max_overflow,
        "pool_pre_ping": True,
        "pool_recycle": 1800,
    }


engine = create_engine(
    settings.database_url, **_engine_pool_options(settings.database_url)
)


def _backend_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _resolve_alembic_ini_path() -> Path:
    package_root = Path(__file__).resolve().parent
    package_candidate = package_root / "alembic.ini"
    if package_candidate.exists():
        return package_candidate

    source_candidate = _backend_root() / "alembic.ini"
    if source_candidate.exists():
        return source_candidate

    raise FileNotFoundError(
        "Unable to locate Alembic configuration file 'alembic.ini'. "
        "Expected it either next to the installed package or in the backend root."
    )


def _alembic_config() -> AlembicConfig:
    config_path = _resolve_alembic_ini_path()
    config = AlembicConfig(str(config_path))
    script_location = config_path.parent / "alembic"
    if script_location.exists():
        config.set_main_option("script_location", str(script_location))
    config.set_main_option("sqlalchemy.url", settings.database_url)
    return config


def upgrade_db_schema(revision: str = "head") -> None:
    alembic_cfg = _alembic_config()
    alembic_command.upgrade(alembic_cfg, revision)


def show_db_current_revision() -> None:
    alembic_cfg = _alembic_config()
    alembic_command.current(alembic_cfg)


@lru_cache(maxsize=1)
def alembic_head_revision() -> str:
    """The revision the migration scripts in this checkout expect.

    Read from the files, not from the database, so the readiness probe can
    compare what the code needs with what the database has.
    """
    script = ScriptDirectory.from_config(_alembic_config())
    head = script.get_current_head()
    if not head:
        raise RuntimeError("The Alembic script directory has no head revision.")
    return head


def database_schema_revision(session: Session) -> Optional[str]:
    """The revision the database is actually at, or None when unversioned.

    A pre-Alembic database has no ``alembic_version`` table; the caller sees an
    ``OperationalError``/``ProgrammingError``. Raising is deliberate: the
    readiness probe turns it into "not ready" instead of guessing.
    """
    row = session.exec(text("SELECT version_num FROM alembic_version")).first()
    if row is None or row[0] is None:
        return None
    return str(row[0])


_STUDY_TEXT_FIELDS = (
    "study_text_intro",
    "study_text_end_completed",
    "study_text_end_skipped",
    "study_text_end_noconsent",
    "study_text_consent",
    "study_text_instructions",
    "study_text_instructions_title",
    "study_contact_note",
)


def _hydrate_study_texts_from_config(
    session: Session, study: Study, study_config
) -> bool:
    updated = False

    for field_name in _STUDY_TEXT_FIELDS:
        if getattr(study, field_name) is None:
            config_value = getattr(study_config, field_name, None)
            if config_value is not None:
                setattr(study, field_name, config_value)
                updated = True
    # Handle description initialization from config (may be i18n map)
    try:
        description_map = study_config.get_description_map()
    except Exception:
        description_map = {}

    if description_map:
        # Store the i18n map in the single `description` JSON column if DB
        # doesn't already have a description value.
        if not getattr(study, "description", None):
            study.description = description_map
            updated = True

    return updated


def _ensure_report_mode_can_change(
    session: Session, study: Study, requested_mode: str
) -> None:
    """Refuse to switch a study that already has participants to another mode.

    A self-report study turns every participant into a diary owner; a proxy
    study turns them into either a parent or a child, with links that only the
    roster import can create. Reinterpreting rows that are already there would
    decide, silently and for real research data, who is a child - so the switch
    is only allowed while the study is still empty (``proxy_studies.md`` §9).
    """
    first_participant = session.exec(
        select(StudyParticipant.id)
        .where(StudyParticipant.study_id == study.id)
        .limit(1)
    ).first()
    if first_participant is None:
        return
    raise ValueError(
        f"Study '{study.name_short}': report_mode cannot change from "
        f"'{study.report_mode}' to '{requested_mode}' because the study already "
        "has participants. Create a new study instead."
    )


def _resolve_relative_to_studies_config(file_path: str) -> Path:
    candidate = Path(file_path)
    if candidate.is_absolute():
        return candidate
    studies_config_parent = Path(settings.studies_config_path).resolve().parent
    return (studies_config_parent / candidate).resolve()


def _load_json_dict_from_path(file_path: str) -> dict:
    resolved_path = _resolve_relative_to_studies_config(file_path)
    with resolved_path.open("r", encoding="utf-8") as file_handle:
        return json.load(file_handle)


def _upsert_study_activity_blob(
    session: Session, study_id: int, language: str, activities_json_data: dict
) -> None:
    content_hash = hashlib.sha256(
        json.dumps(activities_json_data, sort_keys=True, ensure_ascii=False).encode(
            "utf-8"
        )
    ).hexdigest()

    existing_blob = session.exec(
        select(StudyActivityConfigBlob).where(
            StudyActivityConfigBlob.study_id == study_id,
            StudyActivityConfigBlob.language == language,
        )
    ).first()

    if existing_blob:
        existing_blob.activities_json_data = activities_json_data
        existing_blob.content_hash = content_hash
    else:
        session.add(
            StudyActivityConfigBlob(
                study_id=study_id,
                language=language,
                activities_json_data=activities_json_data,
                content_hash=content_hash,
            )
        )


def _ensure_activity_blobs_from_config(
    session: Session, study: Study, study_config
) -> None:
    """Ensure language-specific activity config blobs are present for a study from config references or embedded payload."""
    activities_data_by_lang = study_config.get_supported_activities_json_data()
    files_by_lang = study_config.get_supported_activities_json_files()

    for language in study_config.get_supported_languages():
        activities_json_data = activities_data_by_lang.get(language)
        if activities_json_data is None:
            activity_file = files_by_lang.get(language)
            if not activity_file:
                continue
            activities_json_data = _load_json_dict_from_path(activity_file)
        _upsert_study_activity_blob(session, study.id, language, activities_json_data)


def _ensure_external_tasks_from_config(
    session: Session,
    study: Study,
    study_config,
    participant_id_by_supplied=None,
) -> None:
    existing_tasks = session.exec(
        select(StudyExternalTask).where(StudyExternalTask.study_id == study.id)
    ).all()
    existing_tasks_by_key = {task.task_key: task for task in existing_tasks}

    for external_task in getattr(study_config, "external_tasks", []):
        existing_task = existing_tasks_by_key.get(external_task.task_key)
        if existing_task:
            existing_task.task_level = external_task.task_level
            existing_task.task_type = external_task.task_type
            continue
        rewrite_external_task_token_keys(
            external_task, participant_id_by_supplied
        )
        session.add(
            StudyExternalTask(
                study_id=study.id,
                task_key=external_task.task_key,
                task_type=external_task.task_type,
                name=external_task.name.get(study.default_language)
                or next(iter(external_task.name.values())),
                description=(
                    (external_task.description or {}).get(study.default_language)
                    or next(iter((external_task.description or {}).values()), None)
                ),
                url=external_task.outbound_url or "",
                confirmation_type=external_task.confirmation_type,
                task_level=external_task.task_level,
                tokens=get_external_task_callback_tokens(
                    external_task,
                    [
                        (participant_id_by_supplied or {}).get(
                            supplied_id, supplied_id
                        )
                        for supplied_id in study_config.study_participant_ids
                    ],
                ),
                config=get_external_task_effective_config(
                    external_task, participant_id_by_supplied
                ),
            )
        )


def ensure_external_task_assignments(
    session: Session, study: Study, participant_ids_in_order: list[str]
) -> None:
    # For open studies, tokens are claimed at runtime from the pool —
    # do not pre-create assignments.
    if study.allow_unlisted_participants:
        return

    normalized_participant_ids = normalize_participant_ids(participant_ids_in_order)

    if not normalized_participant_ids:
        return

    external_tasks = session.exec(
        select(StudyExternalTask)
        .where(StudyExternalTask.study_id == study.id)
        .order_by(StudyExternalTask.task_key)
    ).all()
    if not external_tasks:
        return

    for external_task in external_tasks:
        existing_assignments = session.exec(
            select(StudyExternalTaskAssignment).where(
                StudyExternalTaskAssignment.external_task_id == external_task.id
            )
        ).all()
        assignments_by_participant = {
            assignment.participant_id: assignment for assignment in existing_assignments
        }

        if external_task.task_type == TASK_TYPE_INLINE_QUESTIONNAIRE:
            # Inline tasks need no provider tokens. The internal token is
            # generated here so the assignment table keeps its non-null unique
            # column, and existing rows are left untouched.
            for assignment_order, participant_id in enumerate(
                normalized_participant_ids
            ):
                if participant_id in assignments_by_participant:
                    continue
                session.add(
                    StudyExternalTaskAssignment(
                        external_task_id=external_task.id,
                        participant_id=participant_id,
                        assigned_token=generate_assignment_token(),
                        assignment_order=assignment_order,
                    )
                )
            continue

        for assignment_order, (participant_id, assigned_token) in enumerate(
            zip(normalized_participant_ids, external_task.tokens)
        ):
            assignment = assignments_by_participant.get(participant_id)
            if assignment:
                if (
                    assignment.assigned_token != assigned_token
                    or assignment.assignment_order != assignment_order
                ):
                    assignment.assigned_token = assigned_token
                    assignment.assignment_order = assignment_order
                continue

            session.add(
                StudyExternalTaskAssignment(
                    external_task_id=external_task.id,
                    participant_id=participant_id,
                    assigned_token=assigned_token,
                    assignment_order=assignment_order,
                )
            )


def ensure_inline_task_assignments(
    session: Session, study: Study, participant_ids_in_order: list[str]
) -> None:
    """Create missing inline-task assignments for the given task owners.

    Closed studies need a row per participant before the task can appear in the
    participant payload. Open studies skip this and create the assignment lazily
    on submit, like the external-link pool flow. Existing assignments are left
    untouched, so calling this repeatedly is safe.
    """
    if study.allow_unlisted_participants:
        return
    owner_ids = list(dict.fromkeys(participant_ids_in_order))
    if not owner_ids:
        return

    tasks = session.exec(
        select(StudyExternalTask).where(
            StudyExternalTask.study_id == study.id,
            StudyExternalTask.task_type == TASK_TYPE_INLINE_QUESTIONNAIRE,
        )
    ).all()
    for task in tasks:
        existing_ids = set(
            session.exec(
                select(StudyExternalTaskAssignment.participant_id).where(
                    StudyExternalTaskAssignment.external_task_id == task.id
                )
            ).all()
        )
        for assignment_order, participant_id in enumerate(owner_ids):
            if participant_id in existing_ids:
                continue
            session.add(
                StudyExternalTaskAssignment(
                    external_task_id=task.id,
                    participant_id=participant_id,
                    assigned_token=generate_assignment_token(),
                    assignment_order=assignment_order,
                )
            )


def _load_activities_configs_by_language(study_config) -> dict[str, ActivitiesConfig]:
    activities_cfg_by_language: dict[str, ActivitiesConfig] = {}
    activities_data_by_lang = study_config.get_supported_activities_json_data()
    files_by_lang = study_config.get_supported_activities_json_files()

    for language in study_config.get_supported_languages():
        activities_json_data = activities_data_by_lang.get(language)
        if activities_json_data is None:
            activity_file = files_by_lang.get(language)
            if not activity_file:
                continue
            activities_json_data = _load_json_dict_from_path(activity_file)

        activities_cfg_by_language[language] = ActivitiesConfig(**activities_json_data)

    return activities_cfg_by_language


def _ensure_available_catalog_from_activities_configs(
    session: Session,
    study: Study,
    activities_by_language: dict[str, ActivitiesConfig],
    default_language: str,
) -> None:
    existing_available_activity_count = session.exec(
        select(StudyAvailableActivity).where(
            StudyAvailableActivity.study_id == study.id
        )
    ).all()
    if existing_available_activity_count:
        return

    default_cfg = activities_by_language[default_language]
    activity_info_by_language = {
        language: get_all_activity_codes(activities_cfg)
        for language, activities_cfg in activities_by_language.items()
    }

    timeline_id_by_key: dict[str, int] = {}
    category_id_by_key: dict[tuple[str, str], int] = {}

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

    def _insert_activities_recursive(
        timeline_key: str,
        category_name: str,
        activity_items,
        parent_code: int | None = None,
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
                language_activity_info = info_by_code.get(activity_item.code, {})
                session.add(
                    StudyAvailableActivityI18n(
                        activity_id=activity_row.id,
                        language=language,
                        name=language_activity_info.get("name") or activity_item.name,
                        examples=language_activity_info.get("examples"),
                        color=language_activity_info.get("color"),
                        frequency_options=language_activity_info.get(
                            "frequency_options"
                        ),
                    )
                )

            if activity_item.childItems:
                _insert_activities_recursive(
                    timeline_key=timeline_key,
                    category_name=category_name,
                    activity_items=activity_item.childItems,
                    parent_code=activity_item.code,
                )

    for timeline_key, timeline_cfg in default_cfg.timeline.items():
        for category_cfg in timeline_cfg.categories:
            _insert_activities_recursive(
                timeline_key=timeline_key,
                category_name=category_cfg.name,
                activity_items=category_cfg.activities,
                parent_code=None,
            )


def _ensure_day_labels_for_study(
    session: Session,
    study: Study,
    study_config,
) -> dict[str, DayLabel]:
    existing_day_labels = session.exec(
        select(DayLabel).where(DayLabel.study_id == study.id)
    ).all()
    day_labels_by_name: dict[str, DayLabel] = {
        day_label.name: day_label for day_label in existing_day_labels
    }

    for day_label_inst in study_config.day_labels:
        existing_day_label = day_labels_by_name.get(day_label_inst.name)
        if existing_day_label:
            continue

        display_name = study_config.get_day_label_display_name(
            day_label_inst.name, study_config.default_language
        )
        display_names = (
            day_label_inst.get_display_names(study_config.default_language) or None
        )
        new_day_label = DayLabel(
            study_id=study.id,
            name=day_label_inst.name,
            display_order=day_label_inst.display_order,
            display_name=display_name or day_label_inst.name,
            display_names=display_names,
        )
        session.add(new_day_label)
        day_labels_by_name[new_day_label.name] = new_day_label

    return day_labels_by_name


def _backfill_day_label_display_names(
    session: Session, study: Study, study_config
) -> bool:
    """Backfill the per-language `display_names` map for existing day labels.

    Populated from the studies config file so the API can localize day label
    names per requested language. Returns True when any row was updated.
    """
    updated = False
    existing_day_labels = session.exec(
        select(DayLabel).where(DayLabel.study_id == study.id)
    ).all()
    day_labels_by_name = {
        day_label.name: day_label for day_label in existing_day_labels
    }

    for day_label_inst in study_config.day_labels:
        existing_day_label = day_labels_by_name.get(day_label_inst.name)
        if not existing_day_label:
            continue
        display_names = (
            day_label_inst.get_display_names(study_config.default_language) or None
        )
        if not display_names:
            continue
        if existing_day_label.display_names != display_names:
            existing_day_label.display_names = display_names
            updated = True

    return updated


def _ensure_timelines_for_study(
    session: Session,
    study: Study,
    activities_config: ActivitiesConfig,
) -> dict[str, Timeline]:
    existing_timelines = session.exec(
        select(Timeline).where(Timeline.study_id == study.id)
    ).all()
    timelines_by_name: dict[str, Timeline] = {
        timeline.name: timeline for timeline in existing_timelines
    }

    for timeline_name, timeline_config in activities_config.timeline.items():
        existing_timeline = timelines_by_name.get(timeline_name)
        if existing_timeline:
            continue

        new_timeline = Timeline(
            study_id=study.id,
            name=timeline_name,
            display_name=timeline_config.name,
            description=timeline_config.description,
            mode=timeline_config.mode,
            min_coverage=int(timeline_config.min_coverage)
            if timeline_config.min_coverage
            else None,
            max_overlap=int(timeline_config.max_overlap)
            if timeline_config.max_overlap
            else 2,
        )
        session.add(new_timeline)
        timelines_by_name[new_timeline.name] = new_timeline

    return timelines_by_name


def initialize_db_schema() -> None:
    logger.info("Applying DB schema migrations to head.")
    upgrade_db_schema("head")


def create_config_file_studies_in_database(config_path: str) -> list[dict[str, object]]:
    """Create studies in the database based on info in the studies_config.json configuration file"""

    import_results: list[dict[str, object]] = []
    studies_config: CfgFileStudies = load_studies_config(config_path)
    logger.info(
        f"Checking whether studies need to be created based on config file at '{config_path}'"
    )

    with Session(engine) as session:
        for study_config in studies_config.studies:
            try:
                # Check if study already exists
                existing_study = session.exec(
                    select(Study).where(Study.name_short == study_config.name_short)
                ).first()

                if existing_study:
                    study_updated = _hydrate_study_texts_from_config(
                        session, existing_study, study_config
                    )
                    if existing_study.report_mode != study_config.report_mode:
                        _ensure_report_mode_can_change(
                            session, existing_study, study_config.report_mode
                        )
                        existing_study.report_mode = study_config.report_mode
                        study_updated = True
                    if study_config.participant_id_policy is not None:
                        requested_policy = validate_participant_id_policy(
                            study_config.participant_id_policy,
                            study_name_short=study_config.name_short,
                        )
                        if existing_study.participant_id_policy != requested_policy:
                            ensure_policy_can_change(
                                session, existing_study, requested_policy
                            )
                            existing_study.participant_id_policy = requested_policy
                            study_updated = True
                    if (
                        existing_study.require_diary_before_external_tasks
                        != study_config.require_diary_before_external_tasks
                    ):
                        existing_study.require_diary_before_external_tasks = (
                            study_config.require_diary_before_external_tasks
                        )
                        study_updated = True
                    if (
                        existing_study.allow_skip_timeuse
                        != study_config.allow_skip_timeuse
                    ):
                        existing_study.allow_skip_timeuse = (
                            study_config.allow_skip_timeuse
                        )
                        study_updated = True
                    if (
                        existing_study.show_skip_option_in_review_screen
                        != study_config.show_skip_option_in_review_screen
                    ):
                        existing_study.show_skip_option_in_review_screen = (
                            study_config.show_skip_option_in_review_screen
                        )
                        study_updated = True
                    if (
                        existing_study.allow_diary_feedback
                        != study_config.allow_diary_feedback
                    ):
                        existing_study.allow_diary_feedback = (
                            study_config.allow_diary_feedback
                        )
                        study_updated = True
                    if (
                        existing_study.inactivity_timeout_minutes
                        != study_config.inactivity_timeout_minutes
                    ):
                        existing_study.inactivity_timeout_minutes = (
                            study_config.inactivity_timeout_minutes
                        )
                        study_updated = True
                    if (
                        existing_study.inactivity_page_custom_text
                        != study_config.inactivity_page_custom_text
                    ):
                        existing_study.inactivity_page_custom_text = (
                            study_config.inactivity_page_custom_text
                        )
                        study_updated = True
                    # Footer links: serialize CfgFileFooterLink objects to plain dicts for JSON storage
                    config_footer_links = None
                    if study_config.footer_links is not None:
                        config_footer_links = [
                            link.model_dump() for link in study_config.footer_links
                        ]
                    if existing_study.footer_links != config_footer_links:
                        existing_study.footer_links = config_footer_links
                        study_updated = True
                    if (
                        existing_study.hide_server_wide_links
                        != study_config.hide_server_wide_links
                    ):
                        existing_study.hide_server_wide_links = (
                            study_config.hide_server_wide_links
                        )
                        study_updated = True
                    if (
                        existing_study.save_browser_identification
                        != study_config.save_browser_identification
                    ):
                        existing_study.save_browser_identification = (
                            study_config.save_browser_identification
                        )
                        study_updated = True
                    if existing_study.save_ux_events != study_config.save_ux_events:
                        existing_study.save_ux_events = study_config.save_ux_events
                        study_updated = True
                    if (
                        existing_study.num_recent_activities_shown
                        != study_config.num_recent_activities_shown
                    ):
                        existing_study.num_recent_activities_shown = (
                            study_config.num_recent_activities_shown
                        )
                        study_updated = True
                    if (
                        existing_study.time_step_minutes
                        != study_config.time_step_minutes
                    ):
                        existing_study.time_step_minutes = (
                            study_config.time_step_minutes
                        )
                        study_updated = True
                    if (
                        existing_study.min_duration_minutes
                        != study_config.min_duration_minutes
                    ):
                        existing_study.min_duration_minutes = (
                            study_config.min_duration_minutes
                        )
                        study_updated = True
                    if (
                        existing_study.is_listed_publicly
                        != study_config.is_listed_publicly
                    ):
                        existing_study.is_listed_publicly = (
                            study_config.is_listed_publicly
                        )
                        study_updated = True
                    config_day_groups = (
                        [group.model_dump() for group in study_config.day_groups]
                        or None
                    )
                    if existing_study.day_groups != config_day_groups:
                        existing_study.day_groups = config_day_groups
                        study_updated = True
                    config_identities = ParticipantIdentityMap(
                        session, existing_study
                    )
                    config_supplied_ids = normalize_supplied_participant_ids(
                        study_config.study_participant_ids,
                        policy=existing_study.participant_id_policy,
                        source=(
                            f"participant ids of study "
                            f"'{study_config.name_short}'"
                        ),
                        reject_blank=True,
                    )
                    for supplied_id in config_supplied_ids:
                        existing_association = config_identities.existing_row(
                            supplied_id
                        )
                        configured_name = (
                            study_config.participant_display_names.get(supplied_id)
                        )
                        if not existing_association:
                            participant_id = config_identities.participant_id_for(
                                supplied_id
                            )
                            row = StudyParticipant(
                                study_id=existing_study.id,
                                participant_id=participant_id,
                                supplied_participant_id=(
                                    None
                                    if existing_study.allow_unlisted_participants
                                    else supplied_id
                                ),
                                display_name=configured_name,
                            )
                            config_identities.register_row(row)
                            session.add(row)
                        elif (
                            configured_name
                            and existing_association.display_name != configured_name
                        ):
                            # Re-running the import applies a corrected name,
                            # the same way a re-uploaded roster does.
                            existing_association.display_name = configured_name
                            session.add(existing_association)
                    config_participant_id_by_supplied = {
                        supplied_id: config_identities.participant_id_for(supplied_id)
                        for supplied_id in config_supplied_ids
                    }
                    config_assignment_ids = [
                        config_participant_id_by_supplied[supplied_id]
                        for supplied_id in config_supplied_ids
                    ]
                    _ensure_activity_blobs_from_config(
                        session, existing_study, study_config
                    )
                    _ensure_external_tasks_from_config(
                        session,
                        existing_study,
                        study_config,
                        config_participant_id_by_supplied,
                    )
                    if _backfill_day_label_display_names(
                        session, existing_study, study_config
                    ):
                        study_updated = True
                    ensure_external_task_assignments(
                        session,
                        existing_study,
                        config_assignment_ids,
                    )

                    activities_cfg_by_language = _load_activities_configs_by_language(
                        study_config
                    )

                    if study_config.default_language in activities_cfg_by_language:
                        _ensure_available_catalog_from_activities_configs(
                            session=session,
                            study=existing_study,
                            activities_by_language=activities_cfg_by_language,
                            default_language=study_config.default_language,
                        )
                    if study_updated:
                        logger.info(
                            "Hydrated DB-backed study texts for existing study '%s' from config",
                            study_config.name_short,
                        )
                    session.commit()
                    logger.info(
                        f"Study already exists: '{study_config.name_short}' with long name: '{study_config.name}'"
                    )
                    import_results.append(
                        {
                            "study_name_short": study_config.name_short,
                            "created": False,
                            "reason": "already exists in database",
                            "is_error": False,
                        }
                    )
                    continue  # Skip to next study

                # Create study
                activities_cfg_by_language = _load_activities_configs_by_language(
                    study_config
                )

                if study_config.default_language not in activities_cfg_by_language:
                    raise ValueError(
                        f"No activities configuration found for study '{study_config.name_short}' "
                        f"and default language '{study_config.default_language}'"
                    )

                activities_config: ActivitiesConfig = activities_cfg_by_language[
                    study_config.default_language
                ]
                valid_activity_codes = get_activity_codes_set(activities_config)
                activity_info_by_code = get_all_activity_codes(activities_config)

                default_activities_file = (
                    study_config.get_activities_json_file_for_language(
                        study_config.default_language
                    )
                )
                default_activities_url = (
                    default_activities_file
                    if default_activities_file
                    else f"db_blob://{study_config.name_short}/{study_config.default_language}"
                )

                activities_logged_by_userid = (
                    study_config.get_logged_activities_by_participant()
                )
                allowed_day_labels = {
                    day_label.name for day_label in study_config.day_labels
                }
                allowed_timeline_names = set(activities_config.timeline.keys())

                # Sanity checks before writing anything to DB
                if (
                    not study_config.allow_unlisted_participants
                    and activities_logged_by_userid
                ):
                    unauthorized_participants = sorted(
                        set(activities_logged_by_userid.keys())
                        - set(study_config.study_participant_ids)
                    )
                    if unauthorized_participants:
                        raise ValueError(
                            "Invalid studies_config JSON for study "
                            f"'{study_config.name_short}': closed study has logged activities for unauthorized participants "
                            f"{unauthorized_participants}. All participant IDs in activities_logged_by_userid "
                            "must be listed in study_participant_ids."
                        )

                invalid_codes = []
                invalid_days = []
                invalid_timelines = []

                for participant_id, day_map in activities_logged_by_userid.items():
                    for day_name, entries in day_map.items():
                        if day_name not in allowed_day_labels:
                            invalid_days.append(
                                f"participant='{participant_id}', day='{day_name}'"
                            )
                            continue

                        for index, activity_item in enumerate(entries):
                            if activity_item.activity_code not in valid_activity_codes:
                                invalid_codes.append(
                                    f"participant='{participant_id}', day='{day_name}', entry={index}, "
                                    f"activity_code={activity_item.activity_code}"
                                )

                            if activity_item.timeline not in allowed_timeline_names:
                                invalid_timelines.append(
                                    f"participant='{participant_id}', day='{day_name}', entry={index}, "
                                    f"timeline='{activity_item.timeline}'"
                                )

                if invalid_days:
                    raise ValueError(
                        "Invalid studies_config JSON for study "
                        f"'{study_config.name_short}': unknown day labels in activities_logged_by_userid: {invalid_days[:10]}"
                    )

                if invalid_timelines:
                    raise ValueError(
                        "Invalid studies_config JSON for study "
                        f"'{study_config.name_short}': unknown timelines in activities_logged_by_userid: {invalid_timelines[:10]}"
                    )

                if invalid_codes:
                    raise ValueError(
                        "Invalid studies_config JSON for study "
                        f"'{study_config.name_short}': activity codes in activities_logged_by_userid are missing in the study default-language activities file "
                        f"(default language '{study_config.default_language}'). Invalid entries: {invalid_codes[:10]}"
                    )

                # Prepare localized description map and fallback single-string
                try:
                    description_map = study_config.get_description_map()
                except Exception:
                    description_map = {}

                fallback_description = None
                if isinstance(study_config.description, str):
                    fallback_description = study_config.description
                elif description_map:
                    fallback_description = description_map.get(
                        study_config.default_language
                    ) or next(iter(description_map.values()), None)

                # Store either the i18n map (preferred) or a single-string
                # fallback into the unified `description` field.
                # Serialize footer links to plain dicts for JSON storage
                config_footer_links = None
                if study_config.footer_links is not None:
                    config_footer_links = [
                        link.model_dump() for link in study_config.footer_links
                    ]

                study = Study(
                    name=study_config.name,
                    name_short=study_config.name_short,
                    description=(description_map or fallback_description),
                    report_mode=study_config.report_mode,
                    participant_id_policy=(
                        study_config.participant_id_policy
                        or PARTICIPANT_ID_POLICY_DEFAULT
                    ),
                    allow_unlisted_participants=study_config.allow_unlisted_participants,
                    is_listed_publicly=study_config.is_listed_publicly,
                    require_consent=study_config.require_consent,
                    is_paused=study_config.is_paused,
                    allow_skip_timeuse=study_config.allow_skip_timeuse,
                    show_skip_option_in_review_screen=study_config.show_skip_option_in_review_screen,
                    allow_diary_feedback=study_config.allow_diary_feedback,
                    allow_template_copy=study_config.allow_template_copy,
                    require_diary_before_external_tasks=study_config.require_diary_before_external_tasks,
                    default_language=study_config.default_language,
                    num_recent_activities_shown=study_config.num_recent_activities_shown,
                    time_step_minutes=study_config.time_step_minutes,
                    min_duration_minutes=study_config.min_duration_minutes,
                    day_groups=(
                        [group.model_dump() for group in study_config.day_groups]
                        or None
                    ),
                    study_text_intro=study_config.study_text_intro,
                    study_text_end_completed=study_config.study_text_end_completed,
                    study_text_end_skipped=study_config.study_text_end_skipped,
                    study_text_end_noconsent=study_config.study_text_end_noconsent,
                    study_text_consent=study_config.study_text_consent,
                    study_text_instructions=study_config.study_text_instructions,
                    study_text_instructions_title=(
                        study_config.study_text_instructions_title
                    ),
                    study_text_proxy_handoff=study_config.study_text_proxy_handoff,
                    activities_json_url=default_activities_url,
                    data_collection_start=study_config.data_collection_start,
                    data_collection_end=study_config.data_collection_end,
                    day_start_minutes=study_config.day_start_minutes,
                    inactivity_timeout_minutes=study_config.inactivity_timeout_minutes,
                    inactivity_page_custom_text=study_config.inactivity_page_custom_text,
                    footer_links=config_footer_links,
                    hide_server_wide_links=study_config.hide_server_wide_links,
                    study_contact_email=study_config.study_contact_email,
                    study_contact_note=study_config.study_contact_note,
                    save_browser_identification=study_config.save_browser_identification,
                    save_ux_events=study_config.save_ux_events,
                )
                session.add(study)
                # Keep study creation in the same transaction as dependent rows.
                session.flush()

                new_study_identities = ParticipantIdentityMap(session, study)
                configured_supplied_ids = normalize_supplied_participant_ids(
                    study_config.study_participant_ids,
                    policy=study.participant_id_policy,
                    source=f"participant ids of study '{study_config.name_short}'",
                    reject_blank=True,
                )
                for hydrated_id in activities_logged_by_userid.keys():
                    if hydrated_id not in configured_supplied_ids:
                        configured_supplied_ids.append(hydrated_id)
                participant_id_by_supplied = {
                    supplied_id: new_study_identities.participant_id_for(supplied_id)
                    for supplied_id in configured_supplied_ids
                }

                _ensure_activity_blobs_from_config(session, study, study_config)
                _ensure_external_tasks_from_config(
                    session, study, study_config, participant_id_by_supplied
                )
                _ensure_available_catalog_from_activities_configs(
                    session=session,
                    study=study,
                    activities_by_language=activities_cfg_by_language,
                    default_language=study_config.default_language,
                )

                day_labels_by_name = _ensure_day_labels_for_study(
                    session=session,
                    study=study,
                    study_config=study_config,
                )

                timelines_by_name = _ensure_timelines_for_study(
                    session=session,
                    study=study,
                    activities_config=activities_config,
                )

                # Create participants for the configured list (closed studies)
                # and for anyone with hydrated activities (also open fixtures).
                if configured_supplied_ids:
                    for supplied_id in configured_supplied_ids:
                        if (
                            study_config.allow_unlisted_participants
                            and supplied_id not in activities_logged_by_userid
                        ):
                            continue
                        row = StudyParticipant(
                            study_id=study.id,
                            participant_id=participant_id_by_supplied[supplied_id],
                            supplied_participant_id=(
                                None
                                if study.allow_unlisted_participants
                                else supplied_id
                            ),
                            # None unless the config names this participant (a
                            # fixture or demo value; production names come from
                            # the roster upload).
                            display_name=study_config.participant_display_names.get(
                                supplied_id
                            ),
                        )
                        new_study_identities.register_row(row)
                        session.add(row)

                ensure_external_task_assignments(
                    session,
                    study,
                    [
                        participant_id_by_supplied[supplied_id]
                        for supplied_id in configured_supplied_ids
                    ],
                )

                # Flush so DayLabel/Timeline IDs exist for hydrated activities
                session.flush()

                # Hydrate activities from settings file
                for supplied_participant_id, day_map in activities_logged_by_userid.items():
                    participant_id = participant_id_by_supplied[
                        supplied_participant_id
                    ]
                    for day_name, entries in day_map.items():
                        day_label = day_labels_by_name[day_name]
                        for activity_item in entries:
                            timeline = timelines_by_name[activity_item.timeline]
                            activity_info = activity_info_by_code.get(
                                activity_item.activity_code, {}
                            )
                            activity_name = (
                                activity_info.get("name")
                                or f"Code {activity_item.activity_code}"
                            )
                            activity_category = activity_info.get("category")
                            activity_color = activity_info.get("color")
                            parent_name = activity_info.get("parent_name")

                            path_parts = [f"timeline:{timeline.name}"]
                            if activity_category:
                                path_parts.append(f"category:{activity_category}")
                            if parent_name and parent_name != activity_name:
                                path_parts.append(f"parent:{parent_name}")
                            path_parts.append(f"activity:{activity_name}")

                            session.add(
                                Activity(
                                    study_id=study.id,
                                    participant_id=participant_id,
                                    day_label_id=day_label.id,
                                    timeline_id=timeline.id,
                                    activity_code=activity_item.activity_code,
                                    start_minutes=activity_item.start_minutes,
                                    end_minutes=activity_item.end_minutes,
                                    activity_name=activity_name,
                                    activity_path_frontend=" > ".join(path_parts),
                                    color=activity_color,
                                    category=activity_category,
                                )
                            )

                session.commit()  # Commit all related entities atomically
                logger.info(f"Created study: {study_config.name}")
                import_results.append(
                    {
                        "study_name_short": study_config.name_short,
                        "created": True,
                        "reason": "",
                        "is_error": False,
                    }
                )

            except Exception as e:
                session.rollback()  # Rollback on error
                if "duplicate key" in str(e) or "already exists" in str(e):
                    logger.warning(
                        f"Study '{study_config.name_short}' may already exist: {e}"
                    )
                    import_results.append(
                        {
                            "study_name_short": study_config.name_short,
                            "created": False,
                            "reason": "already exists in database",
                            "is_error": False,
                        }
                    )
                else:
                    logger.error(
                        f"Error creating study '{study_config.name_short}': {e}"
                    )
                    raise

    return import_results


def get_session() -> Generator[Session, None, None]:
    with Session(engine) as session:
        yield session
