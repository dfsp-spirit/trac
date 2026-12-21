import uuid
from sqlmodel import SQLModel, Field, Relationship, JSON
from typing import Optional, List, Dict, Any, Union
from datetime import datetime
from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    UniqueConstraint,
    Column,
    String,
    Text,
)

from .participant_ids import PARTICIPANT_ID_POLICY_DEFAULT
from .utils import utc_now

# The values of ``studies.report_mode``. A study is either filled in by the
# person themselves or by a proxy reporting for someone else (a parent for their
# children) - never both. Kept here because the column needs them and a module
# that imports ``models`` cannot be imported by it.
REPORT_MODE_SELF = "self"
REPORT_MODE_PROXY = "proxy"
REPORT_MODES = (REPORT_MODE_SELF, REPORT_MODE_PROXY)

# The two shapes of a failed admin login the dashboard reports. Attempts that
# name a configured account are the interesting signal; unknown names are mostly
# internet scanning. No username is stored with either kind.
ADMIN_AUTH_ACCOUNT_KNOWN = "known_account"
ADMIN_AUTH_ACCOUNT_UNKNOWN = "unknown_account"
ADMIN_AUTH_ACCOUNT_KINDS = (ADMIN_AUTH_ACCOUNT_KNOWN, ADMIN_AUTH_ACCOUNT_UNKNOWN)

# What a follow-up task asks the participant to do. An external link sends the
# browser to a provider site; an inline questionnaire is answered inside TRAC.
TASK_TYPE_EXTERNAL_LINK = "external_link"
TASK_TYPE_INLINE_QUESTIONNAIRE = "inline_questionnaire"
TASK_TYPES = (TASK_TYPE_EXTERNAL_LINK, TASK_TYPE_INLINE_QUESTIONNAIRE)


class Study(SQLModel, table=True):
    __tablename__ = "studies"
    __table_args__ = (
        CheckConstraint(
            "report_mode IN ('self', 'proxy')", name="ck_studies_report_mode"
        ),
        CheckConstraint(
            "participant_id_policy IN ('alias', 'as_supplied')",
            name="ck_studies_participant_id_policy",
        ),
        # The day window and the time grid are validated by the config parser and
        # by the runtime-settings endpoint. The database repeats the rules so no
        # other code path (a script, a manual UPDATE) can store a study the
        # participant client cannot render.
        CheckConstraint(
            "day_start_minutes >= 0 AND day_start_minutes <= 1439",
            name="ck_studies_day_start_minutes",
        ),
        CheckConstraint(
            "time_step_minutes IN (5, 10, 15, 20, 30, 60) "
            "AND min_duration_minutes >= time_step_minutes "
            "AND min_duration_minutes <= 1440 "
            "AND min_duration_minutes % time_step_minutes = 0",
            name="ck_studies_time_grid",
        ),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    # `name` is the human-readable label (not an identifier): studies are looked
    # up by `name_short` everywhere, so duplicate labels are allowed and the
    # admin interface only warns about them. Migration 0010 dropped the old
    # unique constraint on `name`.
    name: str = Field(index=True, sa_type=String(255))
    name_short: str = Field(index=True, unique=True, sa_type=String(255))
    # `description` stores either a single-string fallback or a localized
    # language->text map. Persisted as JSON so it can hold either form.
    description: Optional[Union[str, Dict[str, str]]] = Field(
        default=None, sa_column=Column(JSON, nullable=True)
    )
    # The data-source axis: `self` (the participant fills in their own diary) or
    # `proxy` (a parent fills in one questionnaire per child; see migration
    # 0025 and dev_tools/plans/proxy_studies.md). A mode rather than a flag,
    # because a study is never both and the value is stored per study, not
    # derived from the roster.
    report_mode: str = Field(default=REPORT_MODE_SELF, sa_type=String(16))
    # How a supplied participant id becomes the app key (proxy_studies.md §7a).
    # `alias` (the default) stores the supplied id separately and puts a random
    # 25-character alias in URLs; `as_supplied` uses the supplied id as the key
    # and the URL token. Immutable once the study has participants.
    participant_id_policy: str = Field(
        default=PARTICIPANT_ID_POLICY_DEFAULT, sa_type=String(16)
    )
    allow_unlisted_participants: bool = Field(default=True)
    # Opt-in (default false): whether the study is shown in the public list the
    # entry page offers to visitors who arrive without an invitation link. Only
    # an open study can be joined that way, so the config parser refuses the
    # combination "listed but invitation-only" instead of ignoring the flag.
    is_listed_publicly: bool = Field(default=False)
    require_consent: bool = Field(default=False)
    is_paused: bool = Field(default=False)
    # Opt-in: skipping is meant for studies where the diary is one part of a
    # longer protocol. A diary-only study does not need it, and a button that
    # ends the study must never appear by accident.
    allow_skip_timeuse: bool = Field(default=False)
    # UI-only companion to allow_skip_timeuse: whether the review screen's
    # incomplete-submit notice offers the skip route. Default true; skipping
    # itself remains gated by allow_skip_timeuse.
    show_skip_option_in_review_screen: bool = Field(default=True)
    # Opt-in: show a "Send feedback" entry on the diary page and accept its
    # submissions (issue #186). Off by default; a study that turns it on should
    # mention it in its consent text when consent is required.
    allow_diary_feedback: bool = Field(default=False)
    # Proxy studies only: offer the previous child's diary as a starting point
    # between two questionnaires. Default on; the handoff page itself is always
    # shown, with or without the copy option.
    allow_template_copy: bool = Field(default=True)
    require_diary_before_external_tasks: bool = Field(default=False)
    default_language: str = Field(default="en", sa_type=String(32))
    study_text_intro: Optional[Dict[str, str]] = Field(
        default=None, sa_column=Column(JSON, nullable=True)
    )
    study_text_end_completed: Optional[Dict[str, str]] = Field(
        default=None, sa_column=Column(JSON, nullable=True)
    )
    study_text_end_skipped: Optional[Dict[str, str]] = Field(
        default=None, sa_column=Column(JSON, nullable=True)
    )
    study_text_end_noconsent: Optional[Dict[str, str]] = Field(
        default=None, sa_column=Column(JSON, nullable=True)
    )
    study_text_consent: Optional[Dict[str, str]] = Field(
        default=None, sa_column=Column(JSON, nullable=True)
    )
    study_text_instructions: Optional[Dict[str, str]] = Field(
        default=None, sa_column=Column(JSON, nullable=True)
    )
    # Optional per-study override for the big title at the top of the
    # instructions page. When unset, the frontend keeps its localized
    # `instructions.welcomeTitle` default.
    study_text_instructions_title: Optional[Dict[str, str]] = Field(
        default=None, sa_column=Column(JSON, nullable=True)
    )
    # Proxy studies only: the page between two children's questionnaires.
    # Placeholders: {previous_child}, {next_child}.
    study_text_proxy_handoff: Optional[Dict[str, str]] = Field(
        default=None, sa_column=Column(JSON, nullable=True)
    )
    activities_json_url: str = Field(sa_type=String(2048))
    data_collection_start: datetime = Field(
        sa_column=Column(DateTime(timezone=True), nullable=False)
    )
    data_collection_end: datetime = Field(
        sa_column=Column(DateTime(timezone=True), nullable=False)
    )
    created_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
    # Where the reporting day starts, in minutes after midnight. 0 for new
    # studies; legacy 04:00 studies are imported with 240 (D26). Data is stored
    # as clock minutes and clipped to [day_start, day_start + 24h), so this is
    # the only place the window is defined.
    day_start_minutes: int = Field(default=0)
    # How many "Used recently" shortcuts the participant's activity panel shows
    # above the catalogue. Purely presentational: 0 hides the section, which is
    # what a study with a crowded catalogue sets to give the list the room.
    num_recent_activities_shown: int = Field(default=5)
    # The study's time grid (see timing.py): the step times are entered in, and
    # the shortest activity. The participant client enforces both; the backend
    # stores the minutes it is sent.
    time_step_minutes: int = Field(default=10)
    min_duration_minutes: int = Field(default=10)
    # Inactivity timeout configuration. 0 (the default) means off. When greater
    # than zero, participant data endpoints require a server-side session held
    # in an HttpOnly cookie; participants with cookies disabled cannot use the
    # study. See participant_sessions.py and README_CREATE_STUDY.md.
    inactivity_timeout_minutes: int = Field(default=0)
    inactivity_page_custom_text: Optional[Dict[str, str]] = Field(
        default=None, sa_column=Column(JSON, nullable=True)
    )
    # Study-specific footer links
    footer_links: Optional[List[Dict[str, Any]]] = Field(
        default=None, sa_column=Column(JSON, nullable=True)
    )
    hide_server_wide_links: bool = Field(default=False)
    # Participant-facing study contact (issue #193): one email address the
    # contact page shows for the study team, plus an optional localized note
    # (see `study_texts.py`). Both empty means the page offers only the
    # deployment's technical support contact, if any.
    study_contact_email: Optional[str] = Field(
        default=None, sa_type=String(320)
    )
    study_contact_note: Optional[Dict[str, str]] = Field(
        default=None, sa_column=Column(JSON, nullable=True)
    )
    # When true (opt-in, default false), the frontend captures browser/device
    # identification data (raw user agent + parsed ua-parser-js result + a few
    # environment signals) and stores it per participant. Used to assess whether
    # the app works across different devices. Off by default so that studies
    # have to make a deliberate choice about collecting this personal data.
    save_browser_identification: bool = Field(default=False)
    # When true (opt-in, default false), the frontend reports a small, fixed set
    # of usability signals (refused saves, searches that found nothing, client
    # errors) to `ux_events`. Those rows carry no participant id and are only
    # read as aggregates, so this is not linked to a person - but it is still
    # observation of participants and belongs in the consent text.
    save_ux_events: bool = Field(default=False)
    # Usernames of the scientists who own (i.e. administer) this study.
    # `None` means the study is not owned by any scientist and can only be
    # managed by super admins. Stored as JSON so a study can have several owners.
    owner_usernames: Optional[List[str]] = Field(
        default=None, sa_column=Column(JSON, nullable=True)
    )
    # One-click target groups for the copy dialog ("Alle Werktage",
    # "Wochenende", "Schultage"). Stored as JSON because the meaning is study
    # content, not an app concept: whether a study runs a Mon-Fri week, a
    # Sun-Thu week or a school week is the researcher's decision. Shape:
    # [{"key": "workdays", "names": {"de": "Alle Werktage"}, "days": ["monday"]}]
    # `days` refers to `day_labels.name`; the read API resolves it to indexes.
    day_groups: Optional[List[Dict[str, Any]]] = Field(
        default=None, sa_column=Column(JSON, nullable=True)
    )

    # Relationships
    day_labels: List["DayLabel"] = Relationship(back_populates="study")
    participants: List["StudyParticipant"] = Relationship(back_populates="study")
    timelines: List["Timeline"] = Relationship(back_populates="study")
    activities: List["Activity"] = Relationship(back_populates="study")
    activity_config_blobs: List["StudyActivityConfigBlob"] = Relationship(
        back_populates="study"
    )
    available_timelines: List["StudyAvailableTimeline"] = Relationship(
        back_populates="study"
    )
    available_categories: List["StudyAvailableCategory"] = Relationship(
        back_populates="study"
    )
    available_activities: List["StudyAvailableActivity"] = Relationship(
        back_populates="study"
    )
    external_tasks: List["StudyExternalTask"] = Relationship(back_populates="study")


class StudyExternalTask(SQLModel, table=True):
    __tablename__ = "study_external_tasks"
    __table_args__ = (
        UniqueConstraint("study_id", "task_key", name="uq_study_external_task_key"),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    study_id: int = Field(foreign_key="studies.id", index=True)
    task_key: str = Field(index=True, sa_type=String(255))
    task_type: str = Field(
        default=TASK_TYPE_EXTERNAL_LINK, sa_type=String(32)
    )
    name: str = Field(sa_type=String(512))
    description: Optional[str] = Field(default=None, sa_type=String(2048))
    # Unused for inline questionnaires; kept non-null so the row shape stays one
    # shape for both task kinds.
    url: str = Field(default="", sa_type=String(2048))
    confirmation_type: str = Field(default="none", index=True, sa_type=String(64))
    task_level: int = Field(default=1, index=True)
    tokens: List[str] = Field(
        default_factory=list, sa_column=Column(JSON, nullable=False)
    )
    config: Dict[str, Any] = Field(
        default_factory=dict, sa_column=Column(JSON, nullable=False)
    )
    created_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
    updated_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )

    study: Study = Relationship(back_populates="external_tasks")
    assignments: List["StudyExternalTaskAssignment"] = Relationship(
        back_populates="external_task"
    )


class StudyExternalTaskAssignment(SQLModel, table=True):
    __tablename__ = "study_external_task_assignments"
    __table_args__ = (
        UniqueConstraint(
            "external_task_id",
            "participant_id",
            name="uq_external_task_assignment_task_participant",
        ),
        UniqueConstraint(
            "external_task_id",
            "assigned_token",
            name="uq_external_task_assignment_task_token",
        ),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    external_task_id: int = Field(foreign_key="study_external_tasks.id", index=True)
    participant_id: str = Field(index=True, sa_type=String(255))
    assigned_token: str = Field(index=True, sa_type=String(512))
    assignment_order: int = Field(default=0, index=True)
    is_confirmed: bool = Field(default=False, index=True)
    confirmed_at: Optional[datetime] = Field(
        default=None, sa_column=Column(DateTime(timezone=True), nullable=True)
    )
    #: "callback" (provider) or "admin" (manual recovery); NULL on rows that
    #: predate the provenance columns, which were all provider confirmations.
    confirmation_source: Optional[str] = Field(
        default=None, sa_type=String(32)
    )
    #: Admin username for a manual confirmation, kept as an audit trace even
    #: when a late provider callback later upgrades the source.
    confirmed_by: Optional[str] = Field(default=None, sa_type=String(255))
    #: Optional reason the admin entered when completing the task manually.
    confirmation_note: Optional[str] = Field(
        default=None, sa_type=String(2048)
    )
    launched_at: Optional[datetime] = Field(
        default=None, sa_column=Column(DateTime(timezone=True), nullable=True)
    )
    created_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )

    external_task: StudyExternalTask = Relationship(back_populates="assignments")


class StudyInlineTaskResponse(SQLModel, table=True):
    """One submitted inline questionnaire for an assignment.

    The answers are stored as a JSON map keyed by the stable ``question_key``
    from the task's question definition. ``schema_revision`` and
    ``questionnaire_snapshot`` capture the definition at submission time so a
    later wording edit cannot silently reinterpret answers already given.
    """

    __tablename__ = "study_inline_task_responses"
    __table_args__ = (
        UniqueConstraint(
            "assignment_id", name="uq_inline_task_response_assignment"
        ),
        Index("ix_inline_task_responses_study", "study_id"),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    study_id: int = Field(foreign_key="studies.id")
    assignment_id: int = Field(
        foreign_key="study_external_task_assignments.id"
    )
    answers: Dict[str, Any] = Field(
        default_factory=dict, sa_column=Column(JSON, nullable=False)
    )
    schema_revision: str = Field(sa_type=String(64))
    questionnaire_snapshot: List[Dict[str, Any]] = Field(
        default_factory=list, sa_column=Column(JSON, nullable=False)
    )
    submitted_at: datetime = Field(
        sa_column=Column(DateTime(timezone=True), nullable=False)
    )


class StudyActivityConfigBlob(SQLModel, table=True):
    """Language-specific activities config blob for a study.

    This table stores the activities-config JSON payload as imported via admin APIs,
    allowing fully remote study creation without depending on filesystem JSON files.
    """

    __tablename__ = "study_activity_config_blobs"
    __table_args__ = (
        UniqueConstraint(
            "study_id", "language", name="uq_study_activity_blob_study_lang"
        ),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    study_id: int = Field(foreign_key="studies.id", index=True)
    language: str = Field(index=True, sa_type=String(32))
    activities_json_data: Dict[str, Any] = Field(sa_column=Column(JSON, nullable=False))
    content_hash: Optional[str] = Field(default=None, index=True, sa_type=String(128))
    created_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
    updated_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )

    study: Study = Relationship(back_populates="activity_config_blobs")


class StudyAvailableTimeline(SQLModel, table=True):
    """Available timeline definition for a study (catalog, not logged events)."""

    __tablename__ = "study_available_timelines"
    __table_args__ = (
        UniqueConstraint(
            "study_id", "timeline_key", name="uq_study_available_timeline_study_key"
        ),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    study_id: int = Field(foreign_key="studies.id", index=True)
    timeline_key: str = Field(index=True, sa_type=String(255))
    display_name: str = Field(sa_type=String(255))
    description: Optional[str] = Field(default=None, sa_type=String(2048))
    mode: str = Field(index=True, sa_type=String(64))
    min_coverage: Optional[int] = None
    sort_order: int = Field(default=0, index=True)
    created_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )

    study: Study = Relationship(back_populates="available_timelines")
    categories: List["StudyAvailableCategory"] = Relationship(back_populates="timeline")
    activities: List["StudyAvailableActivity"] = Relationship(back_populates="timeline")


class StudyAvailableCategory(SQLModel, table=True):
    """Available activity category for a study timeline (catalog, not logged events)."""

    __tablename__ = "study_available_categories"
    __table_args__ = (
        UniqueConstraint(
            "timeline_id",
            "category_name",
            name="uq_study_available_category_timeline_name",
        ),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    study_id: int = Field(foreign_key="studies.id", index=True)
    timeline_id: int = Field(foreign_key="study_available_timelines.id", index=True)
    category_name: str = Field(index=True, sa_type=String(255))
    sort_order: int = Field(default=0, index=True)
    created_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )

    study: Study = Relationship(back_populates="available_categories")
    timeline: StudyAvailableTimeline = Relationship(back_populates="categories")
    activities: List["StudyAvailableActivity"] = Relationship(back_populates="category")


class StudyAvailableActivity(SQLModel, table=True):
    """Available activity entry for a study (catalog, not logged events)."""

    __tablename__ = "study_available_activities"
    __table_args__ = (
        UniqueConstraint(
            "study_id", "activity_code", name="uq_study_available_activity_study_code"
        ),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    study_id: int = Field(foreign_key="studies.id", index=True)
    timeline_id: int = Field(foreign_key="study_available_timelines.id", index=True)
    category_id: int = Field(foreign_key="study_available_categories.id", index=True)
    activity_code: int = Field(index=True)
    parent_activity_code: Optional[int] = Field(default=None, index=True)
    is_custom_input: bool = Field(default=False)
    sort_order: int = Field(default=0, index=True)
    created_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )

    study: Study = Relationship(back_populates="available_activities")
    timeline: StudyAvailableTimeline = Relationship(back_populates="activities")
    category: StudyAvailableCategory = Relationship(back_populates="activities")
    i18n: List["StudyAvailableActivityI18n"] = Relationship(back_populates="activity")


class StudyAvailableActivityI18n(SQLModel, table=True):
    """Language-specific labels and metadata for available activities."""

    __tablename__ = "study_available_activity_i18n"
    __table_args__ = (
        UniqueConstraint(
            "activity_id",
            "language",
            name="uq_study_available_activity_i18n_activity_lang",
        ),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    activity_id: int = Field(foreign_key="study_available_activities.id", index=True)
    language: str = Field(index=True, sa_type=String(32))
    name: str = Field(index=True, sa_type=String(255))
    examples: Optional[str] = Field(default=None, sa_type=String(2048))
    color: Optional[str] = Field(default=None, sa_type=String(64))
    frequency_options: Optional[List[Dict[str, str]]] = Field(
        default=None, sa_column=Column(JSON, nullable=True)
    )
    created_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )

    activity: StudyAvailableActivity = Relationship(back_populates="i18n")


class DayLabel(SQLModel, table=True):
    """Valid day labels for a study (e.g., "monday", "tuesday", "typical_weekend")"""

    __tablename__ = "day_labels"
    __table_args__ = (
        UniqueConstraint("study_id", "name", name="uq_day_label_study_name"),
        UniqueConstraint(
            "study_id", "display_order", name="uq_day_label_study_display_order"
        ),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    study_id: int = Field(foreign_key="studies.id")
    name: str = Field(
        index=True, sa_type=String(255)
    )  # e.g., "monday", "typical_weekend"
    display_order: int = Field(default=0)  # For ordering in UI
    display_name: str = Field(
        index=True, sa_type=String(255)
    )  # e.g., "Monday", "Typical Weekend" (default-language value)
    # Full localized display names map, e.g. {"en": "Monday", "sv": "Måndag"}.
    # The single-language `display_name` column holds the default-language value;
    # this map lets the API localize day labels per requested language.
    display_names: Optional[Dict[str, str]] = Field(
        default=None, sa_column=Column(JSON, nullable=True)
    )

    # Relationships
    study: Study = Relationship(back_populates="day_labels")
    activities: List["Activity"] = Relationship(back_populates="day_label")


class Timeline(SQLModel, table=True):
    """Timelines defined in activities.json (primary, digitalmediause, device, etc.)"""

    __tablename__ = "timelines"
    __table_args__ = (
        UniqueConstraint("study_id", "name", name="uq_timeline_study_name"),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    study_id: int = Field(foreign_key="studies.id")
    name: str = Field(
        index=True, sa_type=String(255)
    )  # "primary", "digitalmediause", "device"
    display_name: str = Field(
        sa_type=String(255)
    )  # "Main Activity", "Digital Media Use", "Device"
    description: Optional[str] = Field(default=None, sa_type=String(2048))
    mode: str = Field(
        index=True, sa_type=String(64)
    )  # "single-choice", "multiple-choice"
    min_coverage: Optional[int] = None
    # How many activities may cover the same minute. PI answer to Q1: 2. It is a
    # study setting, not a constant, so a study that needs three can say so.
    max_overlap: int = Field(default=2)

    # Relationships
    study: Study = Relationship(back_populates="timelines")
    activities: List["Activity"] = Relationship(back_populates="timeline")


class StudyParticipant(SQLModel, table=True):
    """Link table for study-participant associations"""

    __tablename__ = "study_participants"
    __table_args__ = (
        UniqueConstraint("study_id", "participant_id", name="uq_study_participant"),
        # Not a UNIQUE constraint: SQL Server allows only one NULL in a unique
        # constraint, and every open-study row has no supplied id. The importers
        # enforce uniqueness per study (decision 37); this index serves the
        # lookup by supplied id.
        Index(
            "ix_study_participants_supplied",
            "study_id",
            "supplied_participant_id",
        ),
        # Proxy studies: the parent link lives on the *child* row and stores the
        # parent's participant_id, so this composite foreign key can reuse
        # `uq_study_participant` and a link can never cross studies. A NULL link
        # means the row is not a child (self-report studies, parents).
        ForeignKeyConstraint(
            ["study_id", "proxy_participant_id"],
            ["study_participants.study_id", "study_participants.participant_id"],
            name="fk_study_participant_proxy",
        ),
        CheckConstraint(
            "proxy_participant_id IS NULL OR proxy_participant_id <> participant_id",
            name="ck_study_participant_proxy_not_self",
        ),
        # A skip reason without a closed diary is half-written state: the skip
        # endpoint always sets `skipped_at` together with the reason.
        CheckConstraint(
            "skip_reason_code IS NULL OR skipped_at IS NOT NULL",
            name="ck_study_participant_skip_reason",
        ),
        # "Who are this parent's children?" is asked on every participant request.
        Index("ix_study_participants_proxy", "study_id", "proxy_participant_id"),
        # The extraction API polls `submitted=true&submitted_after=...`, which
        # filters on the submission timestamp within one study.
        Index(
            "ix_study_participants_study_submitted",
            "study_id",
            "study_submitted_at",
        ),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    study_id: int = Field(foreign_key="studies.id")
    # Study-scoped participant id. The same value in another study is a different
    # person: studies are independent, and nothing links participants across them.
    participant_id: str = Field(sa_type=String(255))
    # The id from study setup (roster, config, paste box). Never used in a URL.
    # Under `alias` policy this is what the admin recognises and what the
    # analysis exports carry beside the app key; NULL for open studies, which
    # have no supplied id. Under `as_supplied` it equals `participant_id`.
    supplied_participant_id: Optional[str] = Field(
        default=None, sa_type=String(255)
    )
    # Display text, never a key: shown in the participant frontend and available
    # to study texts as `{display_name}`. Per study, because the same person can
    # be "Tim" in one study and "participant 14" in the next, and because a
    # child's name must go when the study goes. The rule lives in
    # `display_names.py`; nothing writes this column without validating it.
    display_name: Optional[str] = Field(default=None, sa_type=String(64))
    # --- Proxy studies (a parent filling in one questionnaire per child) ------
    # The parent who fills in this row: a *child* row points at the parent's
    # participant_id, while parents (and every row of a self-report study) point
    # at nothing. The composite foreign key above keeps both rows in one study,
    # the CHECK stops a row from pointing at itself.
    proxy_participant_id: Optional[str] = Field(default=None, sa_type=String(255))
    # The child's first name, sealed by `encrypted_fields.py`. Only proxy
    # children use it: it is never searched, exported or listed, and its single
    # reader is the resolver that fills `participant_display_name` for the
    # family's own browser. 512 because 50 code points of 4-byte UTF-8 seal to
    # ~304 characters; 255 would overflow on a valid name.
    subject_name_encrypted: Optional[str] = Field(default=None, sa_type=String(512))
    # The family's hard deadline, set once per family at roster import, stored
    # once on the parent row. Sealed since 2026-11-30 (decision 27): the date is
    # derived from a birth date, so it identifies a child as surely as the name
    # does. Ciphertext cannot be compared in SQL, which is why the value is never
    # queried - `diary_access.family_deadline` decrypts it in Python for the one
    # check per write. Bound to this row's participant_id as AAD.
    proxy_deadline_at_encrypted: Optional[str] = Field(
        default=None, sa_type=String(255)
    )
    # Flow timing (D37). All nullable: existing participants before 0038 have
    # only `study_started_at` backfilled from their earliest known signal, and
    # the page-entry timestamps stay empty because the past cannot be
    # reconstructed. `study_first_seen_at` is the first rendered stage (the
    # welcome page in a new flow); `study_started_at` is the explicit Start
    # click. The family-level stages live on the parent row in a proxy study;
    # `diary_entered_at` lives on the subject row whose diary is being filled.
    study_first_seen_at: Optional[datetime] = Field(
        default=None, sa_column=Column(DateTime(timezone=True), nullable=True)
    )
    study_started_at: Optional[datetime] = Field(
        default=None, sa_column=Column(DateTime(timezone=True), nullable=True)
    )
    consent_entered_at: Optional[datetime] = Field(
        default=None, sa_column=Column(DateTime(timezone=True), nullable=True)
    )
    instructions_entered_at: Optional[datetime] = Field(
        default=None, sa_column=Column(DateTime(timezone=True), nullable=True)
    )
    diary_entered_at: Optional[datetime] = Field(
        default=None, sa_column=Column(DateTime(timezone=True), nullable=True)
    )
    consent_given: Optional[bool] = Field(default=None)
    consent_decided_at: Optional[datetime] = Field(
        default=None, sa_column=Column(DateTime(timezone=True), nullable=True)
    )
    # Hash of the consent text (the whole {language: text} map) at decision time.
    # The text is part of the study config and may be corrected later; without
    # this, a stored "consent given" cannot be tied to the wording it referred
    # to. Nullable because consent studies created before this column, and
    # studies without consent, have no revision to record.
    consent_text_revision: Optional[str] = Field(
        default=None, sa_type=String(64)
    )
    instructions_completed: bool = Field(default=False)
    instructions_completed_at: Optional[datetime] = Field(
        default=None, sa_column=Column(DateTime(timezone=True), nullable=True)
    )
    study_submitted_at: Optional[datetime] = Field(
        default=None, sa_column=Column(DateTime(timezone=True), nullable=True)
    )
    # Browser/device identification captured once per participant (see the
    # study's `save_browser_identification` flag). One column pair, one prefix:
    # the blob holds the client's raw signals plus the server-owned bookkeeping
    # (`user_agent`, `schema_version`, `capture_count`, `first_captured_at`), so
    # it can never disagree with a separate column. Nothing is derived here:
    # the browser does not parse its own user agent, which keeps the stored
    # values re-derivable when parsing rules improve.
    #
    # none_as_null=True so an empty capture is a real SQL NULL, not the JSON
    # value `null`. SQLAlchemy's default (none_as_null=False) would store "null",
    # which makes `WHERE client_info IS NOT NULL` match rows that hold no data.
    # The type has to be instantiated (not passed as a class) for the option to
    # reach the type instead of being treated as a Column dialect argument.
    client_info: Optional[Dict[str, Any]] = Field(
        default=None, sa_column=Column(JSON(none_as_null=True), nullable=True)
    )
    client_info_captured_at: Optional[datetime] = Field(
        default=None, sa_column=Column(DateTime(timezone=True), nullable=True)
    )
    # A skipped diary: `study_submitted_at` is the moment the diary closed (the
    # same field a submission sets, so every lock keeps working), and these three
    # record that it was skipped rather than filled, and why. Null means the
    # participant submitted (or has not finished yet).
    skipped_at: Optional[datetime] = Field(
        default=None, sa_column=Column(DateTime(timezone=True), nullable=True)
    )
    skip_reason_code: Optional[str] = Field(default=None, sa_type=String(32))
    skip_note: Optional[str] = Field(default=None, sa_type=String(500))
    created_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )

    # Relationships
    study: Study = Relationship(back_populates="participants")


class ParticipantSession(SQLModel, table=True):
    """One active browser session for a participant (opt-in inactivity timeout).

    Only a hash of the cookie token is stored. ``study_id`` is the foreign key
    rather than a link to ``StudyParticipant`` because an open study may create a
    session before the first diary write materialises the association row.
    """

    __tablename__ = "participant_sessions"
    __table_args__ = (
        Index(
            "ix_participant_sessions_study_participant",
            "study_id",
            "participant_id",
        ),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    study_id: int = Field(
        sa_column=Column(
            Integer,
            ForeignKey("studies.id", ondelete="CASCADE"),
            nullable=False,
        )
    )
    participant_id: str = Field(sa_type=String(255))
    token_hash: str = Field(sa_type=String(64), unique=True, index=True)
    created_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
    last_seen_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
    ended_at: Optional[datetime] = Field(
        default=None, sa_column=Column(DateTime(timezone=True), nullable=True)
    )


class Activity(SQLModel, table=True):
    __tablename__ = "activities"
    __table_args__ = (
        # Row identity for incremental writes and for idempotent retries: a
        # save retried after a lost response must not create a second row.
        UniqueConstraint(
            "study_id", "participant_id", "client_uuid", name="uq_activity_client_uuid"
        ),
        # D8: the same activity at the same time on the same day is a duplicate,
        # enforced by the database and not only by a check in the endpoint.
        UniqueConstraint(
            "study_id",
            "participant_id",
            "day_label_id",
            "activity_code",
            "start_minutes",
            "end_minutes",
            name="uq_activity_slot",
        ),
        # D21: cross-midnight is explicit, and no single record may exceed a day.
        CheckConstraint(
            "end_minutes > start_minutes", name="ck_activity_end_after_start"
        ),
        CheckConstraint(
            "end_minutes - start_minutes <= 1440", name="ck_activity_duration_max"
        ),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    study_id: int = Field(foreign_key="studies.id")
    participant_id: str = Field(sa_type=String(255))
    day_label_id: int = Field(
        foreign_key="day_labels.id"
    )  # Links to specific day label
    timeline_id: int = Field(foreign_key="timelines.id")  # Links to specific timeline

    # Core research data - time of day without date
    activity_code: int = Field(index=True)
    start_minutes: int  # Minutes since midnight (0-1439)
    end_minutes: int  # Minutes since midnight (0-1439)
    activity_name: str = Field(
        index=True, sa_type=String(512)
    )  # Name of the activity as per activities.json, or for a custom input the value the user entered
    activity_path_frontend: str = Field(sa_type=String(1024))
    color: Optional[str] = Field(
        default=None, sa_type=String(64)
    )  # e.g., "#FF0000", used in frontend for display
    category: Optional[str] = Field(
        default=None, sa_type=String(255)
    )  # e.g., "leisure", "work", "commuting", used for grouping in frontend
    frequency_key: Optional[str] = Field(default=None, index=True, sa_type=String(128))

    # Hierarchy information
    parent_activity_code: Optional[int] = Field(default=None, index=True)

    # Row identity (D17). `client_uuid` is generated here when a caller does not
    # supply one, which is what lets the old whole-day writer keep working
    # unchanged (D25).
    # The (study, participant, client_uuid) unique constraint below serves the
    # lookups, so the column needs no index of its own.
    client_uuid: str = Field(
        default_factory=lambda: str(uuid.uuid4()), sa_type=String(64)
    )
    # Activities created together (one multi-day save) share a group id, so one
    # undo reverses the whole action (D19).
    group_id: Optional[str] = Field(default=None, index=True, sa_type=String(64))
    # Which catalogue produced this row, for detecting stale frontends (D17).
    catalogue_version: Optional[str] = Field(default=None, sa_type=String(64))
    # Metadata
    created_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
    updated_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )

    # Relationships
    study: Study = Relationship(back_populates="activities")
    day_label: DayLabel = Relationship(back_populates="activities")
    timeline: Timeline = Relationship(back_populates="activities")


class UxEvent(SQLModel, table=True):
    """One usability signal from the participant client.

    Deliberately unlinked: there is no participant id, no IP, no user agent and
    no cookie here, so a row cannot be tied to a person or joined to research
    data. `load_id` is a random id for one page load (kept in memory by the
    client, never persisted) and exists only so the admin page can count
    distinct visits - no view may ever list it.

    Properties hold machine codes, counts and coarse buckets only: no activity
    codes, no custom text, nothing that also exists in the diary.
    """

    __tablename__ = "ux_events"
    __table_args__ = (
        Index("ix_ux_events_study_received", "study_id", "received_at"),
        Index("ix_ux_events_study_name_received", "study_id", "name", "received_at"),
        # The retention purge (`tud ux-events purge`) filters on `received_at`
        # alone, which a study-first index cannot serve.
        Index("ix_ux_events_received_at", "received_at"),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    # Deleting a study must delete its signals at the database level: nothing
    # else in the code path knows about them (they are unlinked, so no
    # per-participant cleanup applies), and an orphan would be a retention leak.
    study_id: int = Field(
        sa_column=Column(
            Integer, ForeignKey("studies.id", ondelete="CASCADE"), nullable=False
        )
    )
    load_id: str = Field(sa_type=String(36), index=True)
    name: str = Field(sa_type=String(48), index=True)
    # Client clock; the server falls back to `received_at` when it is implausible.
    occurred_at: datetime = Field(
        sa_column=Column(DateTime(timezone=True), nullable=False)
    )
    received_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
    language: Optional[str] = Field(default=None, sa_type=String(8))
    app_version: Optional[str] = Field(default=None, sa_type=String(32))
    props: Optional[Dict[str, Any]] = Field(
        default=None, sa_column=Column(JSON(none_as_null=True), nullable=True)
    )


class StudyFeedback(SQLModel, table=True):
    """One optional feedback message from a participant (issue #186).

    Deliberately unlinked, like ``ux_events``: the route carries the participant
    id so the server can validate the request and bucket the diary context, but
    no participant id, IP, user agent or cookie is stored. ``client_uuid`` is a
    random id generated by the client for one submission; it makes a retry after
    a lost response idempotent. The context columns are coarse buckets, not exact
    diary values, so a row cannot be matched back to a participant by its counts.
    """

    __tablename__ = "study_feedback"
    __table_args__ = (
        UniqueConstraint(
            "study_id", "client_uuid", name="uq_study_feedback_client_uuid"
        ),
        Index("ix_study_feedback_study_received", "study_id", "received_at"),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    study_id: int = Field(
        sa_column=Column(
            Integer, ForeignKey("studies.id", ondelete="CASCADE"), nullable=False
        )
    )
    client_uuid: str = Field(sa_type=String(36))
    # Optional because a category-only message is a useful signal too.
    message: Optional[str] = Field(
        default=None, sa_column=Column(Text, nullable=True)
    )
    category: Optional[str] = Field(default=None, sa_type=String(32))
    source: str = Field(sa_type=String(16))
    stage: str = Field(sa_type=String(16))
    viewport_class: Optional[str] = Field(default=None, sa_type=String(8))
    # Buckets rather than exact counts: 0, 1to5, 6to20, gt20.
    entries_bucket: Optional[str] = Field(default=None, sa_type=String(16))
    # Coarse device summary, derived on the server from the participant's stored
    # browser snapshot *only* while the study collects that data. No raw user
    # agent and no participant id: the point is "which browser had the problem",
    # not who reported it.
    client_browser: Optional[str] = Field(default=None, sa_type=String(32))
    client_browser_version: Optional[str] = Field(default=None, sa_type=String(16))
    client_os: Optional[str] = Field(default=None, sa_type=String(32))
    client_device: Optional[str] = Field(default=None, sa_type=String(16))
    language: Optional[str] = Field(default=None, sa_type=String(8))
    app_version: Optional[str] = Field(default=None, sa_type=String(32))
    received_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )


class ServerMessage(SQLModel, table=True):
    """The single server-wide banner message (see ``messages.py``).

    Exactly one row exists, and its primary key is fixed, so "one server
    message" is a property of the schema rather than a convention: there is no
    second id to insert. ``audience`` decides who sees it - study participants,
    scientists in the admin panel, or both.

    ``text`` is an optional ``{language: text}`` map: an admin may translate the
    message or write only one language, and readers fall back.
    """

    __tablename__ = "server_message"

    id: int = Field(
        default=1,
        sa_column=Column(Integer, primary_key=True, autoincrement=False),
    )
    text: Dict[str, str] = Field(
        default_factory=dict, sa_column=Column(JSON, nullable=False)
    )
    audience: str = Field(default="participants", sa_type=String(16))
    is_active: bool = Field(default=False)
    # Bumped whenever the content or a switch changes. Readers dismiss a banner
    # by its key (`messages.message_key`), so an edit or a fresh activation has
    # to produce a new key or nobody would see the message again.
    revision: int = Field(default=0)
    updated_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )


class StudyMessage(SQLModel, table=True):
    """The single banner message of one study, shown to its participants.

    One row per study (unique ``study_id``), switched on and off manually. Like
    the server message it carries an optional ``{language: text}`` map.
    """

    __tablename__ = "study_messages"
    __table_args__ = (UniqueConstraint("study_id", name="uq_study_messages_study"),)

    id: Optional[int] = Field(default=None, primary_key=True)
    study_id: int = Field(
        sa_column=Column(
            Integer, ForeignKey("studies.id", ondelete="CASCADE"), nullable=False
        )
    )
    text: Dict[str, str] = Field(
        default_factory=dict, sa_column=Column(JSON, nullable=False)
    )
    is_active: bool = Field(default=False)
    revision: int = Field(default=0)
    updated_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )


class ServerSettings(SQLModel, table=True):
    """Mutable deployment-wide settings, one row with a fixed primary key.

    These are server-wide facts that a super admin may change at runtime
    (currently the imprint and data-protection links). They live in the
    database instead of the environment so a change does not need a restart;
    the environment variables remain the defaults until the first save.

    A ``NULL`` column means "not configured" once the row exists. The resolver
    in ``server_settings.py`` decides when to fall back to the environment.
    """

    __tablename__ = "server_settings"

    id: int = Field(
        default=1,
        sa_column=Column(Integer, primary_key=True, autoincrement=False),
    )
    imprint_url: Optional[str] = Field(default=None, sa_type=String(2048))
    privacy_url: Optional[str] = Field(default=None, sa_type=String(2048))
    # Technical support contact for the participant app (issue #193): an email
    # address or an absolute http(s) URL. Shown on the in-app contact page.
    support_contact: Optional[str] = Field(default=None, sa_type=String(2048))
    updated_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
    updated_by: Optional[str] = Field(default=None, sa_type=String(255))


class AdminAuthFailureBucket(SQLModel, table=True):
    """Failed admin login attempts, aggregated per minute and account kind.

    Two rows per minute at most. The dashboard only needs four totals (known or
    unknown account, over 24 hours or 7 days), and the audit *file* is not
    reachable for an administrator without shell access.

    Deliberately no username and no address: the app cannot see the real client
    address behind a reverse proxy, and keying a row on an attacker-supplied
    username would let a bot create unbounded data with random names.
    """

    __tablename__ = "admin_auth_failure_buckets"
    __table_args__ = (
        UniqueConstraint("window_start", "kind", name="uq_admin_auth_failure_bucket"),
        Index("ix_admin_auth_failure_buckets_window_start", "window_start"),
        CheckConstraint(
            "kind IN ('known_account', 'unknown_account')",
            name="ck_admin_auth_failure_kind",
        ),
        CheckConstraint("attempts >= 0", name="ck_admin_auth_failure_attempts"),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    window_start: datetime = Field(
        sa_column=Column(DateTime(timezone=True), nullable=False)
    )
    kind: str = Field(sa_column=Column(String(32), nullable=False))
    attempts: int = Field(default=0, sa_column=Column(Integer, nullable=False))
