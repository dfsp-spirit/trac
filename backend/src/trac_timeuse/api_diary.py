"""Incremental diary API for the participant frontend (D18, D19, D27).

One row per activity, addressed by ``client_uuid``, instead of the old
"delete the whole day and insert a snapshot". Four properties matter here:

* **Idempotent creates.** The client sends a ``client_uuid`` per activity and the
  row id is ``"<client_uuid>:<day_index>"``, so a save retried after a lost
  response finds its rows instead of duplicating them.
* **Multi-day create** is one request with one transaction and one ``group_id``,
  with a per-day outcome (added, or skipped with a reason) (D19).
* **The same rules as the UI**: time range, the study's overlap limit, the
  duplicate rule and "the last day ends at midnight". The client mirrors them for
  instant feedback; this is the authority.
* **Reads return coverage per day**, computed by the same helper the submit gate
  uses, so the day rail cannot disagree with what submission will check.

There is no whole-day snapshot writer any more (D25).
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, delete, select

from .api_deps.available_activities import get_study_activities_config_model
from .api_deps.diary_access import (
    ensure_before_deadline,
    DiaryContext,
    ensure_study_participant_row,
    get_readable_diary_context,
    get_writable_diary_context,
)
from .api_deps.frequency import allowed_frequency_keys_by_code, frequency_key_errors
from .coverage import (
    TimedActivity,
    coverage_by_day_and_timeline,
    day_meets_requirements,
    required_coverage_by_timeline,
    to_day_relative,
)
from .parsers.activities_config import (
    get_activity_codes_by_timeline,
    get_activity_codes_set,
)

from . import browser_insights
from .database import get_session
from .feedback import (
    FEEDBACK_CATEGORY_CODES,
    FEEDBACK_SOURCES,
    FEEDBACK_STAGES,
    MAX_FEEDBACK_MESSAGE_CHARS,
    MIN_FEEDBACK_MESSAGE_CHARS,
    VIEWPORT_CLASSES,
    clean_message,
    entries_bucket,
)
from .models import Activity, DayLabel, Study, StudyFeedback, Timeline
from .settings import settings
from .stages import stage_for_family, stage_for_participant
from .ux_events import LoadRateLimiter
from .utils import utc_now

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/studies/{study_name_short}/participants/{participant_id}"
)

#: Reasons a target day is skipped. These are the same codes the frontend's
#: domain/validation.js produces, so the UI can map one set of messages.
CODE_OVERLAP = "overlap.limit_reached"
CODE_DUPLICATE = "activity.duplicate"
CODE_DAY_RANGE = "day.out_of_range"
CODE_LAST_MIDNIGHT = "day.ends_at_midnight"
CODE_BAD_TIME = "time.end_not_after_start"
CODE_TOO_LONG = "time.too_long"
CODE_COPY_SOURCE_EMPTY = "day.copy_source_empty"
CODE_COPY_SAME_DAY = "day.copy_same_day"
CODE_SELECTED_COPY_EMPTY = "selection_copy.none_selected"

MINUTES_PER_DAY = 1440

#: Fields an update may *clear* by sending null, as opposed to leaving alone by
#: omitting them. Changing what an activity is needs both meanings: "Sport ->
#: Swimming" becoming "Reading" must drop the parent code, and a type that
#: offers no "how often" answer must drop the frequency.
CLEARABLE_UPDATE_FIELDS = ("parent_activity_code", "frequency_key")


# --------------------------------------------------------------------------- #
# Request bodies
# --------------------------------------------------------------------------- #
class ActivityFields(BaseModel):
    """The data of one activity, independent of where it sits in the week."""

    timeline_key: Optional[str] = None
    activity_code: int
    activity_name: str
    category: Optional[str] = None
    activity_path: Optional[str] = None
    color: Optional[str] = None
    parent_activity_code: Optional[int] = None
    frequency_key: Optional[str] = None
    original_selection: Optional[str] = None
    catalogue_version: Optional[str] = None
    start_minutes: int = Field(ge=0, lt=1440)
    end_minutes: int = Field(gt=0, le=2880)


class NewActivityItem(ActivityFields):
    """One activity, optionally on several days (D19)."""

    client_uuid: Optional[str] = None
    group_id: Optional[str] = None
    day_label_indexes: List[int] = Field(default_factory=list)


class CreateActivitiesRequest(BaseModel):
    items: List[NewActivityItem]
    group_id: Optional[str] = None
    catalogue_version: Optional[str] = None


class CopyDayRequest(BaseModel):
    """Copy one day's activities onto one or more other days (D19).

    The target days are overwritten: their own rows are replaced by the copy.
    """

    source_day_index: int
    target_day_indexes: List[int] = Field(default_factory=list)
    group_id: Optional[str] = None
    catalogue_version: Optional[str] = None


class SelectedCopyRequest(BaseModel):
    """Copy chosen activities onto other days, keeping their time of day.

    Unlike ``CopyDayRequest`` the target day keeps everything the copy does not
    collide with: a free parallel lane is filled, and only a row fully covered by
    a copied activity is replaced. A partial overlap is refused for that activity
    so the copy never leaves an uncovered hole in someone else's entry.
    """

    client_uuids: List[str] = Field(default_factory=list)
    target_day_indexes: List[int] = Field(default_factory=list)
    group_id: Optional[str] = None
    catalogue_version: Optional[str] = None
    #: Remove each source row once it has been placed on at least one target,
    #: in the same transaction. This is what "move" means: a target that could
    #: not take a row leaves that row where it was, and only rows that travelled
    #: are removed.
    move_sources: bool = False


class BulkDeleteRequest(BaseModel):
    client_uuids: List[str] = Field(default_factory=list)


class BulkActivityUpdate(BaseModel):
    """What one row of a bulk activity change becomes.

    The full identity of the chosen activity travels per row (not one target for
    the whole request) because the same request shape is the undo: restoring a
    selection means writing each row's own previous values back.
    """

    client_uuid: str
    activity_code: int
    activity_name: str = Field(min_length=1)
    activity_path: Optional[str] = None
    category: Optional[str] = None
    color: Optional[str] = None
    parent_activity_code: Optional[int] = None
    frequency_key: Optional[str] = None
    catalogue_version: Optional[str] = None


class BulkUpdateRequest(BaseModel):
    updates: List[BulkActivityUpdate] = Field(default_factory=list)


class UpdateActivityRequest(BaseModel):
    day_label_index: Optional[int] = None
    start_minutes: Optional[int] = Field(default=None, ge=0, lt=1440)
    end_minutes: Optional[int] = Field(default=None, gt=0, le=2880)
    activity_code: Optional[int] = None
    activity_name: Optional[str] = None
    category: Optional[str] = None
    activity_path: Optional[str] = None
    color: Optional[str] = None
    parent_activity_code: Optional[int] = None
    frequency_key: Optional[str] = None
    original_selection: Optional[str] = None
    catalogue_version: Optional[str] = None


# --------------------------------------------------------------------------- #
# Study layout helpers
# --------------------------------------------------------------------------- #
def _next_stage(session: Session, context: DiaryContext) -> str:
    """The stage to show after a mutation: the family's in a proxy study.

    One helper so submit and skip cannot report different answers, and so the
    proxy case is decided in one place instead of at every call site.
    """
    if context.family is not None:
        return stage_for_family(session, context.study, context.family).stage
    return stage_for_participant(
        session, context.study, context.study_participant.participant_id
    ).stage


def _ordered_day_labels(session: Session, study: Study) -> List[DayLabel]:
    day_labels = session.exec(
        select(DayLabel).where(DayLabel.study_id == study.id)
    ).all()
    return sorted(day_labels, key=lambda label: (label.display_order, label.id))


def _day_ids_by_index(day_labels: Sequence[DayLabel]) -> Dict[int, int]:
    return {label.display_order: label.id for label in day_labels}


def _index_by_day_id(day_labels: Sequence[DayLabel]) -> Dict[int, int]:
    return {label.id: label.display_order for label in day_labels}


def _coverage_snapshot(
    session: Session, study: Study, rows: Sequence[Activity]
) -> Tuple[List[DayLabel], Dict[int, Dict[int, int]], Dict[int, int]]:
    """Days in order, covered minutes per day and timeline, and the requirement.

    The read endpoint and the submit gate both go through this, so the day rail
    cannot promise something the gate then rejects (D20). The arithmetic is
    ``coverage.py``'s, which the admin progress view uses as well.
    """
    day_labels = _ordered_day_labels(session, study)
    covered = coverage_by_day_and_timeline(
        (
            TimedActivity(
                day_label_id=row.day_label_id,
                timeline_id=row.timeline_id,
                start_minutes=row.start_minutes,
                end_minutes=row.end_minutes,
            )
            for row in rows
        ),
        day_labels_in_order=[label.id for label in day_labels],
        day_start_minutes=study.day_start_minutes,
    )
    timelines = session.exec(
        select(Timeline).where(Timeline.study_id == study.id)
    ).all()
    return day_labels, covered, required_coverage_by_timeline(timelines)


def _incomplete_days(
    day_labels: Sequence[DayLabel],
    covered: Dict[int, Dict[int, int]],
    required: Dict[int, int],
) -> List[int]:
    """Display orders of the days that are not complete yet, in day order."""
    return [
        label.display_order
        for label in day_labels
        if not day_meets_requirements(covered.get(label.id, {}), required)
    ]


def _resolve_timeline(
    session: Session, study: Study, timeline_key: Optional[str] = None
) -> Timeline:
    """The timeline a write belongs to.

    A study has exactly one timeline in the new model (D22). While a legacy study
    still has two, an explicit ``timeline_key`` selects one and otherwise the
    primary (or first) timeline is used.
    """
    timelines = session.exec(
        select(Timeline).where(Timeline.study_id == study.id).order_by(Timeline.id)
    ).all()
    if not timelines:
        raise HTTPException(
            status_code=409, detail="This study has no timeline configured."
        )
    if timeline_key:
        for timeline in timelines:
            if timeline.name == timeline_key:
                return timeline
        raise HTTPException(
            status_code=400, detail=f"Unknown timeline '{timeline_key}'"
        )
    for timeline in timelines:
        if timeline.name == "primary":
            return timeline
    return timelines[0]


def _absolute_interval(
    *,
    day_label_id: int,
    start_minutes: int,
    end_minutes: int,
    day_start_minutes: int,
    index_by_day_id: Dict[int, int],
) -> tuple[int, int]:
    """Interval on a study-wide minute axis, so days compare with each other."""
    base = index_by_day_id.get(day_label_id, 0) * MINUTES_PER_DAY
    start = to_day_relative(start_minutes, day_start_minutes)
    end = to_day_relative(end_minutes, day_start_minutes)
    if end <= start:
        end += MINUTES_PER_DAY
    return base + start, base + end


# --------------------------------------------------------------------------- #
# Rules
# --------------------------------------------------------------------------- #
def _range_error(start_minutes: int, end_minutes: int) -> Optional[str]:
    if end_minutes <= start_minutes:
        return CODE_BAD_TIME
    if end_minutes - start_minutes > MINUTES_PER_DAY:
        return CODE_TOO_LONG
    return None


def _crosses_day_window(row: Activity, day_start_minutes: int) -> bool:
    """Does this row run past the end of its own reporting day?

    Measured on the day-relative axis, which is the rule the client mirrors: a
    23:00-01:00 entry is intra-day for a study whose day starts at 04:00.
    ``end_minutes > MINUTES_PER_DAY`` would only be right for a 00:00 day start.
    """
    duration = row.end_minutes - row.start_minutes
    return (
        to_day_relative(row.start_minutes, day_start_minutes) + duration
        > MINUTES_PER_DAY
    )


def _duplicate_exists(
    rows: Iterable[Activity],
    *,
    day_label_id: int,
    activity_code: int,
    start_minutes: int,
    end_minutes: int,
    ignore_uuid: Optional[str] = None,
) -> bool:
    for row in rows:
        if row.client_uuid == ignore_uuid:
            continue
        if (
            row.day_label_id == day_label_id
            and row.activity_code == activity_code
            and row.start_minutes == start_minutes
            and row.end_minutes == end_minutes
        ):
            return True
    return False


def _overlap_violation(
    rows: Iterable[Activity],
    *,
    candidate: tuple[int, int],
    max_overlap: int,
    day_start_minutes: int,
    index_by_day_id: Dict[int, int],
    ignore_uuid: Optional[str] = None,
    step: int = 10,
) -> Optional[dict]:
    """First minute where the candidate would exceed the study's overlap limit."""
    from_start, to_end = candidate
    if to_end <= from_start:
        return None

    intervals = []
    for row in rows:
        if row.client_uuid == ignore_uuid:
            continue
        start, end = _absolute_interval(
            day_label_id=row.day_label_id,
            start_minutes=row.start_minutes,
            end_minutes=row.end_minutes,
            day_start_minutes=day_start_minutes,
            index_by_day_id=index_by_day_id,
        )
        if end > from_start and start < to_end:
            intervals.append((start, end))

    minute = from_start
    while minute < to_end:
        probe = minute + step / 2
        count = 1 + sum(1 for start, end in intervals if start <= probe < end)
        if count > max_overlap:
            return {
                "code": CODE_OVERLAP,
                "minute": minute,
                "count": count,
                "max_overlap": max_overlap,
            }
        minute += step
    return None


# --------------------------------------------------------------------------- #
# Serialisation
# --------------------------------------------------------------------------- #
def _serialize_activity(
    row: Activity,
    index_by_day_id: Dict[int, int],
    timeline_names: Optional[Dict[int, str]] = None,
) -> dict:
    return {
        "client_uuid": row.client_uuid,
        "group_id": row.group_id,
        "day_label_index": index_by_day_id.get(row.day_label_id),
        "timeline_key": (timeline_names or {}).get(row.timeline_id),
        "activity_code": row.activity_code,
        "activity_name": row.activity_name,
        "activity_path": row.activity_path_frontend,
        "category": row.category,
        "color": row.color,
        "parent_activity_code": row.parent_activity_code,
        "frequency_key": row.frequency_key,
        "start_minutes": row.start_minutes,
        "end_minutes": row.end_minutes,
        "catalogue_version": row.catalogue_version,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def _row_uuid(client_uuid: Optional[str], day_index: int) -> str:
    """Row identity: one client activity can live on several days.

    A retry of the same request resolves to the same rows, which is what makes
    the create idempotent (D17).
    """
    if not client_uuid:
        return str(uuid.uuid4())
    return f"{client_uuid}:{day_index}"


def _activity_rows(
    session: Session,
    study: Study,
    participant_id: str,
    timeline_id: Optional[int] = None,
) -> List[Activity]:
    statement = (
        select(Activity)
        .join(DayLabel, DayLabel.id == Activity.day_label_id)
        .where(
            Activity.study_id == study.id,
            Activity.participant_id == participant_id,
        )
        # An unordered SELECT returns whatever the backend feels like (MariaDB
        # gave a different order than PostgreSQL), so the read order is stated
        # explicitly: day rail order, then time of day, then row identity.
        .order_by(DayLabel.display_order, Activity.start_minutes, Activity.id)
    )
    if timeline_id is not None:
        statement = statement.where(Activity.timeline_id == timeline_id)
    return list(session.exec(statement).all())


def _timeline_names(session: Session, study: Study) -> Dict[int, str]:
    """``{timeline_id: key}`` so a row can say which timeline it belongs to."""
    timelines = session.exec(
        select(Timeline).where(Timeline.study_id == study.id)
    ).all()
    return {int(timeline.id): timeline.name for timeline in timelines}


def _activity_rule_problems(
    *, study: Study, session: Session, items: Sequence[Tuple[Optional[str], ActivityFields]]
) -> List[Tuple[Optional[str], dict]]:
    """Code and frequency problems, tagged with the caller's own key per row.

    A code from another timeline is refused instead of being re-homed, and a
    frequency answer is only accepted for the code it belongs to. Returned rather
    than raised because a bulk write reports a bad row and keeps the others,
    while the create and single-update paths refuse the whole request (they pass
    ``None`` as the key and turn the list back into an HTTP error).
    """
    activities_config, _source, _lang = get_study_activities_config_model(
        session=session, study=study, lang=None
    )
    # Codes are unique across timelines (the catalogue parser enforces it), so a
    # named timeline can be checked on its own.
    codes_by_timeline = get_activity_codes_by_timeline(activities_config)
    all_codes = get_activity_codes_set(activities_config)
    allowed_by_code = allowed_frequency_keys_by_code(activities_config)

    problems: List[Tuple[Optional[str], dict]] = []
    for key, item in items:
        allowed = codes_by_timeline.get(item.timeline_key or "", all_codes)
        if item.activity_code not in allowed:
            problems.append(
                (
                    key,
                    {
                        "code": "invalid_activity_code",
                        "activity_code": item.activity_code,
                    },
                )
            )
            continue
        for error in frequency_key_errors(
            frequency_key=item.frequency_key,
            candidate_codes=[item.activity_code],
            allowed_by_code=allowed_by_code,
            timeline_key=item.timeline_key,
            activity_name=item.activity_name,
        ):
            problems.append((key, {"code": "invalid_frequency_key", "errors": [error]}))
    return problems


def _validate_codes_and_frequency(
    *,
    session: Session,
    study: Study,
    items: Sequence[ActivityFields],
) -> None:
    problems = _activity_rule_problems(
        study=study, session=session, items=[(None, item) for item in items]
    )
    invalid_codes = [
        problem["activity_code"]
        for _key, problem in problems
        if problem["code"] == "invalid_activity_code"
    ]
    if invalid_codes:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "invalid_activity_code",
                "message": "Activity code not found in the study configuration.",
                "activity_codes": sorted(set(invalid_codes)),
            },
        )

    frequency_errors = [
        error
        for _key, problem in problems
        if problem["code"] == "invalid_frequency_key"
        for error in problem["errors"]
    ]
    if frequency_errors:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "invalid_frequency_key",
                "message": "Invalid frequency_key for one or more activities.",
                "errors": frequency_errors,
            },
        )


def _resolve_day_groups(study: Study, day_labels: Sequence[DayLabel]) -> List[dict]:
    """Resolve configured day groups to day indexes for the diary payload.

    The config stores day *names* (stable identities); the participant client
    works with indexes. Groups whose days vanished are dropped instead of being
    sent as broken shortcuts.
    """
    index_by_name = {
        label.name.strip(): label.display_order
        for label in day_labels
        if isinstance(label.name, str)
    }
    resolved: List[dict] = []
    for group in study.day_groups or []:
        if not isinstance(group, dict):
            continue
        indexes = [
            index_by_name[name.strip()]
            for name in group.get("days") or []
            if isinstance(name, str) and name.strip() in index_by_name
        ]
        if not indexes:
            continue
        resolved.append(
            {
                "key": group.get("key"),
                "names": group.get("names") or {},
                "day_indexes": indexes,
            }
        )
    return resolved


# --------------------------------------------------------------------------- #
# Endpoints
# --------------------------------------------------------------------------- #
@router.get("/diary")
def get_diary(
    context: DiaryContext = Depends(get_readable_diary_context),
    session: Session = Depends(get_session),
    timelines: str = Query(
        "all",
        description=(
            "`resolved` returns only the timeline this participant's diary uses "
            "(the new frontend's mode, D1); `all` returns every timeline's rows."
        ),
    ),
):
    """The whole diary in one request: days, coverage, activities and limits."""
    study = context.study
    participant_id = context.study_participant.participant_id

    if timelines not in ("all", "resolved"):
        raise HTTPException(
            status_code=400,
            detail="`timelines` must be 'all' or 'resolved'.",
        )

    day_labels = _ordered_day_labels(session, study)
    index_by_day_id = _index_by_day_id(day_labels)
    timeline = _resolve_timeline(session, study)
    single = timelines == "resolved"
    rows = _activity_rows(
        session, study, participant_id, timeline.id if single else None
    )
    _, covered, required = _coverage_snapshot(session, study, rows)
    if single:
        # A timeline the participant cannot see must not hold the day back: with
        # every requirement kept, a two-timeline study would never complete.
        required = {
            timeline_id: minutes
            for timeline_id, minutes in required.items()
            if timeline_id == timeline.id
        }
    timeline_names = _timeline_names(session, study)

    days = []
    for label in day_labels:
        per_timeline = covered.get(label.id, {})
        days.append(
            {
                "index": label.display_order,
                "name": label.name,
                "display_name": label.display_name,
                "display_names": label.display_names or {},
                "has_data": label.id in covered,
                "coverage_minutes": sum(per_timeline.values()),
                "meets_requirement": day_meets_requirements(per_timeline, required),
            }
        )

    return {
        "schema_version": 1,
        "study": {
            "name_short": study.name_short,
            "name": study.name,
            "default_language": study.default_language,
            "day_start_minutes": study.day_start_minutes,
            "submitted_at": (
                context.study_participant.study_submitted_at.isoformat()
                if context.study_participant.study_submitted_at
                else None
            ),
            "allow_skip_timeuse": study.allow_skip_timeuse,
            "show_skip_option_in_review_screen": study.show_skip_option_in_review_screen,
            "num_recent_activities_shown": study.num_recent_activities_shown,
            "time_step_minutes": study.time_step_minutes,
            "min_duration_minutes": study.min_duration_minutes,
        },
        "timeline": {
            "key": timeline.name,
            "display_name": timeline.display_name,
            "mode": timeline.mode,
            "min_coverage": timeline.min_coverage,
            "max_overlap": timeline.max_overlap,
        },
        "days": days,
        "day_groups": _resolve_day_groups(study, day_labels),
        "activities": [
            _serialize_activity(row, index_by_day_id, timeline_names) for row in rows
        ],
    }


@router.post("/diary/submit")
def submit_diary(
    context: DiaryContext = Depends(get_readable_diary_context),
    session: Session = Depends(get_session),
):
    """Lock the diary: the participant is done (D20).

    The gate is the same coverage rule the day rail shows, so a participant
    never sees "7 of 7 days complete" and then a rejection. Idempotent: a second
    call returns the first timestamp instead of an error, which makes a retry
    after a lost response harmless.

    Lives under ``/diary`` rather than on the participant root, so it does not
    collide with the other participant routes.
    """
    study = context.study
    participant = context.study_participant

    # Decision 16: the family deadline blocks submitting too - a family that did
    # not submit in time did not submit.
    ensure_before_deadline(study, context.family)

    if participant.study_submitted_at is not None:
        return {
            "study_submitted_at": participant.study_submitted_at.isoformat(),
            "already_submitted": True,
            "stage": _next_stage(session, context),
        }

    rows = _activity_rows(session, study, participant.participant_id)
    day_labels, covered, required = _coverage_snapshot(session, study, rows)
    incomplete = _incomplete_days(day_labels, covered, required)

    if incomplete:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "days.incomplete",
                "message": "Not every day is complete yet.",
                "incomplete_day_indices": incomplete,
                "days_complete": len(day_labels) - len(incomplete),
                "total_days": len(day_labels),
            },
        )

    participant.study_submitted_at = utc_now()
    session.add(participant)
    session.commit()
    # Report what the database holds rather than the value we passed in, so this
    # response and a later GET /diary spell the same instant the same way.
    session.refresh(participant)
    submitted_at = participant.study_submitted_at
    assert submitted_at is not None

    return {
        "study_submitted_at": submitted_at.isoformat(),
        "already_submitted": False,
        # `diary` while another child is unfinished, `tasks` when external tasks
        # are owed, otherwise `done` (D37) - the family decides.
        "stage": _next_stage(session, context),
    }


#: Reasons a participant may pick when skipping. The codes are stored as-is, so
#: they are stable strings; their labels live in the client's locales.
SKIP_REASON_CODES = (
    "no_time_and_effort",
    "technical_problem",
    "did_not_understand",
    "do_not_want_to_report",
    "other",
)


class SkipDiaryRequest(BaseModel):
    """Why the participant is skipping. Both fields are optional on purpose."""

    reason_code: Optional[str] = None
    reason_note: Optional[str] = Field(default=None, max_length=500)


@router.post("/diary/skip")
def skip_diary(
    payload: Optional[SkipDiaryRequest] = None,
    context: DiaryContext = Depends(get_readable_diary_context),
    session: Session = Depends(get_session),
):
    """Close the diary because the participant does not want to fill it (D41).

    Skipping is a server action, not a redirect: it sets ``study_submitted_at``
    (the field every lock, the admin completion view and the exports already key
    off) plus ``skipped_at`` and the optional reason, so the decision survives a
    reload and the study team can tell a skip from an abandonment.

    What it does **not** do: satisfy ``require_diary_before_external_tasks``. A
    study that requires the diary before its questionnaires keeps them closed for
    a skipper (see ``stages.resolve_placement``), because that requirement exists
    to prevent exactly this - questionnaires without a diary.

    Idempotent: skipping again returns the stored state. Refused when the study
    does not offer the option, and when the diary was already submitted normally
    (then there is nothing to skip).

    @param payload Optional reason (code and/or short note).
    @param context Diary context dependency (study + participant).
    @param session Database session dependency.
    @returns When the diary closed, the reason, and the stage to show next.
    """
    study = context.study
    participant = context.study_participant
    payload = payload or SkipDiaryRequest()

    if not study.allow_skip_timeuse:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "diary.skip_not_allowed",
                "message": "This study does not allow skipping the diary.",
            },
        )

    reason_code = (payload.reason_code or "").strip() or None
    if reason_code is not None and reason_code not in SKIP_REASON_CODES:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "diary.unknown_skip_reason",
                "message": "Unknown skip reason.",
                "allowed_reason_codes": list(SKIP_REASON_CODES),
            },
        )
    note = (payload.reason_note or "").strip() or None

    # A first write from an open study still has to create the association;
    # the readable context hands out an unsaved stand-in on purpose. A proxy
    # study never has a stand-in: the roster created every row.
    ensure_study_participant_row(session, participant)

    # Decision 16: skipping is a family action and stops at the deadline too.
    ensure_before_deadline(study, context.family)

    if context.family is not None:
        # Decision 17: the parent abandons the *study*, not one twin - every
        # still-unfinished child is closed with the same reason. Children that
        # were submitted normally keep their submission.
        targets = [
            child
            for child in context.family.children
            if child.study_submitted_at is None
        ]
        if not targets:
            closed = context.family.subject
            return {
                "study_submitted_at": closed.study_submitted_at.isoformat(),
                "skipped_at": (
                    closed.skipped_at.isoformat() if closed.skipped_at else None
                ),
                "already_closed": True,
                "skipped_children": [],
                "stage": _next_stage(session, context),
            }

        closed_at = utc_now()
        for child in targets:
            child.study_submitted_at = closed_at
            child.skipped_at = closed_at
            child.skip_reason_code = reason_code
            child.skip_note = note
            session.add(child)
        session.commit()
        for child in targets:
            session.refresh(child)

        skipped_ids = [child.participant_id for child in targets]
        logger.info(
            "Proxy family '%s' skipped the diaries of study '%s' for %s (reason=%s)",
            context.family.credential_participant_id,
            study.name_short,
            skipped_ids,
            reason_code or "not given",
        )
        return {
            "study_submitted_at": closed_at.isoformat(),
            "skipped_at": closed_at.isoformat(),
            "already_closed": False,
            "skipped_children": skipped_ids,
            "stage": _next_stage(session, context),
        }

    # Already closed: report what is stored instead of overwriting it. A diary
    # submitted the normal way is not turned into a skipped one.
    if participant.study_submitted_at is not None:
        return {
            "study_submitted_at": participant.study_submitted_at.isoformat(),
            "skipped_at": (
                participant.skipped_at.isoformat() if participant.skipped_at else None
            ),
            "already_closed": True,
            "stage": _next_stage(session, context),
        }

    closed_at = utc_now()
    participant.study_submitted_at = closed_at
    participant.skipped_at = closed_at
    participant.skip_reason_code = reason_code
    participant.skip_note = note
    session.add(participant)
    session.commit()
    session.refresh(participant)

    skipped_at = participant.skipped_at
    assert skipped_at is not None
    logger.info(
        "Participant '%s' skipped the diary of study '%s' (reason=%s)",
        participant.participant_id,
        study.name_short,
        reason_code or "not given",
    )

    return {
        "study_submitted_at": participant.study_submitted_at.isoformat(),
        "skipped_at": skipped_at.isoformat(),
        "already_closed": False,
        "stage": _next_stage(session, context),
    }


class FeedbackRequest(BaseModel):
    """One participant feedback submission (issue #186).

    ``client_uuid`` is generated by the client for this submission, so a retry
    after a lost response finds the existing row instead of duplicating the
    message. The context fields are coarse machine codes; the server re-validates
    them and ignores an unknown value rather than storing free text.
    """

    model_config = ConfigDict(extra="forbid")

    client_uuid: str = Field(min_length=8, max_length=36)
    message: Optional[str] = Field(default=None, max_length=MAX_FEEDBACK_MESSAGE_CHARS)
    category: Optional[str] = None
    source: str = "menu"
    stage: Optional[str] = None
    viewport_class: Optional[str] = None
    language: Optional[str] = Field(default=None, max_length=8)
    app_version: Optional[str] = Field(default=None, max_length=32)


def _known(value: Optional[str]) -> Optional[str]:
    """A parsed device value, or None when the parser could not tell."""
    if not value or value == browser_insights.UNKNOWN:
        return None
    return value


# One limiter per worker process, keyed by a hash of the credential: a runaway
# client must not fill the table, and the key itself is never stored.
_feedback_rate_limiter = LoadRateLimiter(limit=settings.feedback_rate_limit)


@router.post("/feedback")
def submit_feedback(
    payload: FeedbackRequest,
    context: DiaryContext = Depends(get_readable_diary_context),
    session: Session = Depends(get_session),
):
    """Store one optional feedback message for this study.

    Opt-in per study (``allow_diary_feedback``). The route carries the
    participant id so the server can validate the request and bucket the diary
    context, but the row itself is unlinked: no participant id, IP, user agent or
    cookie is stored. Feedback must not create a participant row, so this
    endpoint deliberately does not call ``ensure_study_participant_row``.

    The collection window is not checked: a participant who hits a problem at
    the deadline should still be able to report it.

    @param payload The message, category and coarse context.
    @param context Readable diary context (validates the credential).
    @param session Database session dependency.
    @returns Whether the row was stored (or was already there).
    """
    study = context.study
    if not study.allow_diary_feedback:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "feedback_not_allowed",
                "message": "This study does not collect participant feedback.",
            },
        )

    try:
        uuid.UUID(payload.client_uuid)
    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "feedback.invalid_uuid",
                "message": "client_uuid must be a UUID.",
            },
        ) from error

    message = clean_message(payload.message)
    category = (payload.category or "").strip() or None
    if category is not None and category not in FEEDBACK_CATEGORY_CODES:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "feedback.unknown_category",
                "message": "Unknown feedback category.",
                "allowed_categories": list(FEEDBACK_CATEGORY_CODES),
            },
        )
    # The message is the point of the channel: a topic alone says almost
    # nothing, and a one-word message cannot be acted on. The client applies the
    # same minimum and explains it before the request is sent.
    if message is None or len(message) < MIN_FEEDBACK_MESSAGE_CHARS:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "feedback.too_short",
                "message": (
                    "The feedback message must be at least "
                    f"{MIN_FEEDBACK_MESSAGE_CHARS} characters long."
                ),
                "min_chars": MIN_FEEDBACK_MESSAGE_CHARS,
            },
        )

    existing = session.exec(
        select(StudyFeedback).where(
            StudyFeedback.study_id == study.id,
            StudyFeedback.client_uuid == payload.client_uuid,
        )
    ).first()
    if existing is not None:
        # A retry after a lost response is not a new submission, and must not
        # consume the rate limit.
        return {"saved": True, "duplicate": True}

    rate_key = hashlib.sha256(context.credential.encode("utf-8")).hexdigest()
    if not _feedback_rate_limiter.allow(rate_key, 1, now=utc_now()):
        raise HTTPException(
            status_code=429,
            detail={
                "code": "feedback.rate_limited",
                "message": "Too many feedback submissions. Please try again later.",
            },
        )

    source = (payload.source or "").strip()
    if source not in FEEDBACK_SOURCES:
        source = "menu"
    stage = (payload.stage or "").strip()
    if stage not in FEEDBACK_STAGES:
        stage = "diary"
    viewport = (payload.viewport_class or "").strip() or None
    if viewport not in VIEWPORT_CLASSES:
        viewport = None

    participant = context.study_participant
    if participant.id is None:
        entries = 0
    else:
        entries = session.exec(
            select(func.count())
            .select_from(Activity)
            .where(
                Activity.study_id == study.id,
                Activity.participant_id == participant.participant_id,
            )
        ).one()

    # "Which browser had the problem?" is the question a technical report has to
    # answer, so when the study already collects browser identification, the
    # stored snapshot is summarised onto the row: parsed browser, version, OS and
    # device class - never the raw user agent, and still no participant id. The
    # blob is the family's (the parent's) in a proxy study, as for consent.
    device: Dict[str, str] = {}
    owner = context.family_participant
    if study.save_browser_identification and isinstance(owner.client_info, dict):
        user_agent = owner.client_info.get("user_agent")
        if isinstance(user_agent, str) and user_agent.strip():
            device = browser_insights.parse_snapshot(user_agent)

    row = StudyFeedback(
        study_id=study.id,
        client_uuid=payload.client_uuid,
        message=message,
        category=category,
        source=source,
        stage=stage,
        viewport_class=viewport,
        entries_bucket=entries_bucket(int(entries or 0)),
        # "Unknown" is the parser's null: an unreadable UA is not a browser.
        client_browser=_known(device.get("browser")),
        client_browser_version=_known(device.get("version")),
        client_os=_known(device.get("os")),
        client_device=_known(device.get("device")),
        language=(payload.language or "").strip() or None,
        app_version=(payload.app_version or "").strip() or None,
    )
    session.add(row)
    try:
        session.commit()
    except IntegrityError:
        # The same submission raced another request; the first row wins.
        session.rollback()
        return {"saved": True, "duplicate": True}

    logger.info(
        "Stored participant feedback for study '%s' (source=%s, category=%s)",
        study.name_short,
        source,
        category or "not given",
    )
    return {"saved": True, "duplicate": False}


@router.post("/template-copy", status_code=201)
def copy_previous_questionnaire(
    context: DiaryContext = Depends(get_writable_diary_context),
    session: Session = Depends(get_session),
):
    """Seed this child's empty questionnaire from a sibling's (decision 18).

    The convenience for parents filling in several children: the diary of an
    already finished sibling is copied verbatim, all days in one transaction
    under one ``group_id``, so the existing undo removes the whole copy.

    Deliberately narrow:

    * proxy studies only - a self-report participant has no sibling;
    * the target must be empty, so a copy never overwrites work;
    * the source is the most recently finished sibling of the same family, so a
      parent can never reach across families;
    * **no provenance is stored** (decision 18). A copied questionnaire is not
      independent data, and nothing in the export says so - that is a documented
      consequence for the analysis, not an oversight.

    @returns How many rows were copied, the undo group and the source id.
    """
    if context.family is None:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "template_copy.not_proxy_study",
                "message": "Copying a questionnaire is only available in a proxy study.",
            },
        )

    study = context.study
    if not study.allow_template_copy:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "template_copy.disabled",
                "message": "Copying a questionnaire is not available for this study.",
            },
        )
    target_id = context.study_participant.participant_id

    if _activity_rows(session, study, target_id):
        raise HTTPException(
            status_code=400,
            detail={
                "code": "template_copy.target_not_empty",
                "message": "This questionnaire already has entries.",
            },
        )

    source = None
    for child in context.family.children:
        if child.participant_id == target_id:
            continue
        if child.study_submitted_at is not None:
            source = child
    if source is None:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "template_copy.no_source",
                "message": "There is no finished questionnaire to copy from yet.",
            },
        )

    source_rows = _activity_rows(session, study, source.participant_id)
    if not source_rows:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "template_copy.no_source_data",
                "message": "The finished questionnaire has no entries to copy.",
            },
        )

    group_id = str(uuid.uuid4())
    for row in source_rows:
        session.add(
            Activity(
                study_id=study.id,
                participant_id=target_id,
                day_label_id=row.day_label_id,
                timeline_id=row.timeline_id,
                activity_code=row.activity_code,
                start_minutes=row.start_minutes,
                end_minutes=row.end_minutes,
                activity_name=row.activity_name,
                activity_path_frontend=row.activity_path_frontend,
                color=row.color,
                category=row.category,
                frequency_key=row.frequency_key,
                parent_activity_code=row.parent_activity_code,
                catalogue_version=row.catalogue_version,
                group_id=group_id,
            )
        )
    session.commit()

    logger.info(
        "Copied %s activities from '%s' to '%s' in study '%s' (group=%s)",
        len(source_rows),
        source.participant_id,
        target_id,
        study.name_short,
        group_id,
    )
    return {
        "copied": len(source_rows),
        "group_id": group_id,
        "source_participant_id": source.participant_id,
        "target_participant_id": target_id,
    }


@router.post("/activities", status_code=201)
def create_activities(
    payload: CreateActivitiesRequest,
    context: DiaryContext = Depends(get_writable_diary_context),
    session: Session = Depends(get_session),
):
    """Create one activity, optionally on several days, in one transaction."""
    study = context.study
    participant_id = context.study_participant.participant_id

    if not payload.items:
        raise HTTPException(status_code=400, detail="No activities submitted.")

    day_labels = _ordered_day_labels(session, study)
    day_ids_by_index = _day_ids_by_index(day_labels)
    index_by_day_id = _index_by_day_id(day_labels)
    day_count = len(day_labels)

    _validate_codes_and_frequency(session=session, study=study, items=payload.items)

    existing = _activity_rows(session, study, participant_id)
    existing_by_uuid = {row.client_uuid: row for row in existing}
    group_id = payload.group_id or str(uuid.uuid4())

    results: List[dict] = []
    created: List[Activity] = []

    for item in payload.items:
        range_code = _range_error(item.start_minutes, item.end_minutes)
        if range_code:
            raise HTTPException(
                status_code=400,
                detail={
                    "code": range_code,
                    "message": "The end must be after the start, within 24 hours.",
                    "start_minutes": item.start_minutes,
                    "end_minutes": item.end_minutes,
                },
            )

        timeline = _resolve_timeline(session, study, item.timeline_key)
        targets = item.day_label_indexes or []

        for day_index in sorted(set(targets)):
            day_label_id = day_ids_by_index.get(day_index)
            if day_label_id is None:
                results.append(
                    {
                        "activity_code": item.activity_code,
                        "day_label_index": day_index,
                        "status": "skipped",
                        "code": CODE_DAY_RANGE,
                    }
                )
                continue

            row_uuid = _row_uuid(item.client_uuid, day_index)
            if row_uuid in existing_by_uuid:
                # A retry of a request whose response was lost: the row is there.
                results.append(
                    {
                        "activity_code": item.activity_code,
                        "day_label_index": day_index,
                        "status": "added",
                        "client_uuid": row_uuid,
                        "existing": True,
                    }
                )
                continue

            if item.end_minutes > MINUTES_PER_DAY and day_index >= day_count - 1:
                results.append(
                    {
                        "activity_code": item.activity_code,
                        "day_label_index": day_index,
                        "status": "skipped",
                        "code": CODE_LAST_MIDNIGHT,
                    }
                )
                continue

            if _duplicate_exists(
                [*existing, *created],
                day_label_id=day_label_id,
                activity_code=item.activity_code,
                start_minutes=item.start_minutes,
                end_minutes=item.end_minutes,
            ):
                results.append(
                    {
                        "activity_code": item.activity_code,
                        "day_label_index": day_index,
                        "status": "skipped",
                        "code": CODE_DUPLICATE,
                    }
                )
                continue

            violation = _overlap_violation(
                [*existing, *created],
                candidate=_absolute_interval(
                    day_label_id=day_label_id,
                    start_minutes=item.start_minutes,
                    end_minutes=item.end_minutes,
                    day_start_minutes=study.day_start_minutes,
                    index_by_day_id=index_by_day_id,
                ),
                max_overlap=timeline.max_overlap,
                day_start_minutes=study.day_start_minutes,
                index_by_day_id=index_by_day_id,
            )
            if violation:
                results.append(
                    {
                        "activity_code": item.activity_code,
                        "day_label_index": day_index,
                        "status": "skipped",
                        **violation,
                    }
                )
                continue

            row = Activity(
                study_id=study.id,
                participant_id=participant_id,
                day_label_id=day_label_id,
                timeline_id=timeline.id,
                activity_code=item.activity_code,
                start_minutes=item.start_minutes,
                end_minutes=item.end_minutes,
                activity_name=item.activity_name,
                activity_path_frontend=item.activity_path
                or f"timeline:{timeline.name} > activity:{item.activity_name}",
                color=item.color,
                category=item.category,
                frequency_key=item.frequency_key,
                parent_activity_code=item.parent_activity_code,
                client_uuid=row_uuid,
                group_id=item.group_id or group_id,
                catalogue_version=item.catalogue_version or payload.catalogue_version,
            )
            session.add(row)
            created.append(row)
            existing_by_uuid[row_uuid] = row
            results.append(
                {
                    "activity_code": item.activity_code,
                    "day_label_index": day_index,
                    "status": "added",
                    "client_uuid": row_uuid,
                }
            )

    try:
        session.commit()
    except IntegrityError:
        # Two requests raced through the checks above; the database has the last
        # word, which is the point of the constraint.
        session.rollback()
        raise HTTPException(
            status_code=409,
            detail={
                "code": CODE_DUPLICATE,
                "message": "This activity was already saved. Reload the diary.",
            },
        )
    for row in created:
        session.refresh(row)

    return {
        "group_id": group_id,
        "created": len(created),
        "results": results,
        "activities": [
            _serialize_activity(row, index_by_day_id, _timeline_names(session, study))
            for row in created
        ],
    }


@router.patch("/activities/{client_uuid}")
def update_activity(
    client_uuid: str,
    payload: UpdateActivityRequest,
    context: DiaryContext = Depends(get_writable_diary_context),
    session: Session = Depends(get_session),
):
    """Change one activity: move it, retime it, or change what it is.

    A field the body omits keeps its stored value; the ones in
    ``CLEARABLE_UPDATE_FIELDS`` are cleared when the body sends them as null.
    """
    study = context.study
    participant_id = context.study_participant.participant_id

    row = session.exec(
        select(Activity).where(
            Activity.study_id == study.id,
            Activity.participant_id == participant_id,
            Activity.client_uuid == client_uuid,
        )
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Activity not found.")

    day_labels = _ordered_day_labels(session, study)
    day_ids_by_index = _day_ids_by_index(day_labels)
    index_by_day_id = _index_by_day_id(day_labels)
    timeline_names = _timeline_names(session, study)

    if payload.day_label_index is not None:
        day_label_id = day_ids_by_index.get(payload.day_label_index)
        if day_label_id is None:
            raise HTTPException(status_code=400, detail={"code": CODE_DAY_RANGE})
        row.day_label_id = day_label_id

    sent = payload.model_fields_set
    # Everything in this loop has to hold a value, so an explicit null means
    # "leave it" - only the request actually saying which value it wants counts.
    for field in (
        "start_minutes",
        "end_minutes",
        "activity_code",
        "activity_name",
        "category",
        "activity_path",
        "color",
        "original_selection",
        "catalogue_version",
    ):
        value = getattr(payload, field)
        if field in sent and value is not None:
            setattr(row, field, value)

    # These two also have a meaning for null: "this row has no parent any more",
    # "this row answers no frequency". Omitting them still keeps the value.
    for field in CLEARABLE_UPDATE_FIELDS:
        if field in sent:
            setattr(row, field, getattr(payload, field))

    if "activity_name" in sent and payload.activity_name is not None:
        row.activity_path_frontend = payload.activity_path or (
            f"activity:{payload.activity_name}"
        )

    updated_fields = payload.model_dump(exclude_none=True)
    if updated_fields:
        _validate_codes_and_frequency(
            session=session,
            study=study,
            items=[
                ActivityFields(
                    # The row's own timeline, so a changed code cannot move the
                    # entry into another timeline that the create path refuses.
                    timeline_key=timeline_names.get(row.timeline_id),
                    activity_code=row.activity_code,
                    activity_name=row.activity_name,
                    frequency_key=row.frequency_key,
                    start_minutes=row.start_minutes,
                    end_minutes=row.end_minutes,
                )
            ],
        )

    range_code = _range_error(row.start_minutes, row.end_minutes)
    if range_code:
        raise HTTPException(status_code=400, detail={"code": range_code})

    timeline = _resolve_timeline(session, study)
    rows = _activity_rows(session, study, participant_id)

    if _duplicate_exists(
        rows,
        day_label_id=row.day_label_id,
        activity_code=row.activity_code,
        start_minutes=row.start_minutes,
        end_minutes=row.end_minutes,
        ignore_uuid=client_uuid,
    ):
        raise HTTPException(status_code=409, detail={"code": CODE_DUPLICATE})

    violation = _overlap_violation(
        rows,
        candidate=_absolute_interval(
            day_label_id=row.day_label_id,
            start_minutes=row.start_minutes,
            end_minutes=row.end_minutes,
            day_start_minutes=study.day_start_minutes,
            index_by_day_id=index_by_day_id,
        ),
        max_overlap=timeline.max_overlap,
        day_start_minutes=study.day_start_minutes,
        index_by_day_id=index_by_day_id,
        ignore_uuid=client_uuid,
    )
    if violation:
        raise HTTPException(status_code=409, detail=violation)

    row.updated_at = utc_now()
    session.add(row)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(
            status_code=409,
            detail={"code": CODE_DUPLICATE, "message": "This activity already exists."},
        )
    session.refresh(row)

    return _serialize_activity(row, index_by_day_id, timeline_names)


@router.delete("/activities/{client_uuid}")
def delete_activity(
    client_uuid: str,
    context: DiaryContext = Depends(get_writable_diary_context),
    session: Session = Depends(get_session),
):
    """Remove one activity. Deleting twice is reported, not an error."""
    study = context.study
    participant_id = context.study_participant.participant_id

    row = session.exec(
        select(Activity).where(
            Activity.study_id == study.id,
            Activity.participant_id == participant_id,
            Activity.client_uuid == client_uuid,
        )
    ).first()
    if row is None:
        return {"deleted": 0}

    session.delete(row)
    session.commit()
    return {"deleted": 1}


@router.delete("/activity-groups/{group_id}")
def delete_activity_group(
    group_id: str,
    context: DiaryContext = Depends(get_writable_diary_context),
    session: Session = Depends(get_session),
):
    """Remove every row of a multi-day action, which is what one undo reverses."""
    study = context.study
    participant_id = context.study_participant.participant_id

    result = session.exec(
        delete(Activity).where(
            Activity.study_id == study.id,
            Activity.participant_id == participant_id,
            Activity.group_id == group_id,
        )
    )
    session.commit()
    return {"deleted": result.rowcount or 0}


def _covered_victim(
    rows: Sequence[Activity],
    *,
    candidate_start: int,
    candidate_end: int,
    conflict_minute: int,
    target_label_id: int,
    planned_uuids: Set[str],
    day_start_minutes: int,
    index_by_day_id: Dict[int, int],
    step: int,
) -> Optional[Activity]:
    """The row to replace when a copied activity finds the lane full.

    Only a row of the target day that is *completely* inside the copied range may
    be removed: trimming a partly overlapping row would leave the minutes after
    the copy uncovered. The conflict minute narrows the choice to rows that
    actually stand in the way, and the shortest one loses the least.
    """
    probe = conflict_minute + step / 2
    best: Optional[Tuple[float, int, str, Activity]] = None
    for row in rows:
        if row.client_uuid in planned_uuids or row.day_label_id != target_label_id:
            continue
        start, end = _absolute_interval(
            day_label_id=row.day_label_id,
            start_minutes=row.start_minutes,
            end_minutes=row.end_minutes,
            day_start_minutes=day_start_minutes,
            index_by_day_id=index_by_day_id,
        )
        if start < candidate_start or end > candidate_end:
            continue
        if not (start <= probe < end):
            continue
        key = (end - start, start, str(row.client_uuid), row)
        if best is None or key[:3] < best[:3]:
            best = key
    return best[3] if best else None


@router.post("/selected-copies", status_code=201)
def copy_selected_activities(
    payload: SelectedCopyRequest,
    context: DiaryContext = Depends(get_writable_diary_context),
    session: Session = Depends(get_session),
):
    """Copy chosen activities onto other days at the same time of day.

    A free parallel lane is filled; a full lane replaces only a target row that
    the copied activity completely covers. A partial overlap is refused for that
    activity instead of trimming someone else's entry, so the target day never
    gains uncovered minutes. All targets land in one transaction and share one
    ``group_id``; the replaced rows travel back with the response for the undo.
    """
    study = context.study
    participant_id = context.study_participant.participant_id

    targets = sorted(set(payload.target_day_indexes))
    if not targets:
        raise HTTPException(status_code=400, detail="No target days given.")

    day_labels = _ordered_day_labels(session, study)
    day_ids_by_index = _day_ids_by_index(day_labels)
    index_by_day_id = _index_by_day_id(day_labels)
    day_count = len(day_labels)
    step = int(study.time_step_minutes or 10)

    existing = _activity_rows(session, study, participant_id)
    by_uuid = {row.client_uuid: row for row in existing}
    requested = list(dict.fromkeys(payload.client_uuids))
    sources = [by_uuid[client_uuid] for client_uuid in requested if client_uuid in by_uuid]
    if not sources:
        raise HTTPException(
            status_code=400,
            detail={
                "code": CODE_SELECTED_COPY_EMPTY,
                "message": "None of the selected activities exist any more.",
            },
        )
    sources.sort(
        key=lambda row: (
            index_by_day_id.get(row.day_label_id, 0),
            row.start_minutes,
            row.client_uuid,
        )
    )

    max_overlap_by_timeline = {
        int(timeline.id): timeline.max_overlap
        for timeline in session.exec(
            select(Timeline).where(Timeline.study_id == study.id)
        ).all()
    }
    group_id = payload.group_id or str(uuid.uuid4())
    current_rows = list(existing)
    results: List[dict] = []
    created: List[Activity] = []
    replaced: List[Activity] = []
    #: Sources that reached at least one target. A move removes exactly these, so
    #: a row that no target could take stays where the participant put it.
    travelled: Set[str] = set()

    for day_index in targets:
        target_label_id = day_ids_by_index.get(day_index)
        if target_label_id is None:
            results.append(
                {
                    "day_label_index": day_index,
                    "status": "skipped",
                    "code": CODE_DAY_RANGE,
                    "copied": 0,
                    "replaced": 0,
                    "skips": [],
                }
            )
            continue

        planned: List[Activity] = []
        planned_uuids: Set[str] = set()
        target_replaced: List[Activity] = []
        skips: List[dict] = []

        for source in sources:
            if source.day_label_id == target_label_id:
                skips.append(
                    {
                        "client_uuid": source.client_uuid,
                        "activity_name": source.activity_name,
                        "code": CODE_COPY_SAME_DAY,
                    }
                )
                continue
            if day_index >= day_count - 1 and _crosses_day_window(
                source, study.day_start_minutes
            ):
                skips.append(
                    {
                        "client_uuid": source.client_uuid,
                        "activity_name": source.activity_name,
                        "code": CODE_LAST_MIDNIGHT,
                    }
                )
                continue
            if _duplicate_exists(
                current_rows,
                day_label_id=target_label_id,
                activity_code=source.activity_code,
                start_minutes=source.start_minutes,
                end_minutes=source.end_minutes,
            ):
                skips.append(
                    {
                        "client_uuid": source.client_uuid,
                        "activity_name": source.activity_name,
                        "code": CODE_DUPLICATE,
                    }
                )
                continue

            candidate = Activity(
                study_id=study.id,
                participant_id=participant_id,
                day_label_id=target_label_id,
                timeline_id=source.timeline_id,
                activity_code=source.activity_code,
                start_minutes=source.start_minutes,
                end_minutes=source.end_minutes,
                activity_name=source.activity_name,
                activity_path_frontend=source.activity_path_frontend,
                color=source.color,
                category=source.category,
                frequency_key=source.frequency_key,
                parent_activity_code=source.parent_activity_code,
                client_uuid=_row_uuid(None, day_index),
                group_id=group_id,
                catalogue_version=source.catalogue_version or payload.catalogue_version,
            )
            candidate_start, candidate_end = _absolute_interval(
                day_label_id=target_label_id,
                start_minutes=candidate.start_minutes,
                end_minutes=candidate.end_minutes,
                day_start_minutes=study.day_start_minutes,
                index_by_day_id=index_by_day_id,
            )
            max_overlap = max_overlap_by_timeline.get(int(source.timeline_id), 1)

            attempt_rows = list(current_rows)
            attempt_replaced: List[Activity] = []
            violation = _overlap_violation(
                attempt_rows,
                candidate=(candidate_start, candidate_end),
                max_overlap=max_overlap,
                day_start_minutes=study.day_start_minutes,
                index_by_day_id=index_by_day_id,
                step=step,
            )
            while violation:
                victim = _covered_victim(
                    attempt_rows,
                    candidate_start=candidate_start,
                    candidate_end=candidate_end,
                    conflict_minute=int(violation["minute"]),
                    target_label_id=target_label_id,
                    planned_uuids=planned_uuids,
                    day_start_minutes=study.day_start_minutes,
                    index_by_day_id=index_by_day_id,
                    step=step,
                )
                if victim is None:
                    break
                attempt_rows = [row for row in attempt_rows if row is not victim]
                attempt_replaced.append(victim)
                violation = _overlap_violation(
                    attempt_rows,
                    candidate=(candidate_start, candidate_end),
                    max_overlap=max_overlap,
                    day_start_minutes=study.day_start_minutes,
                    index_by_day_id=index_by_day_id,
                    step=step,
                )

            if violation:
                skips.append(
                    {
                        "client_uuid": source.client_uuid,
                        "activity_name": source.activity_name,
                        "code": violation["code"],
                        "meta": violation,
                    }
                )
                continue

            current_rows = [*attempt_rows, candidate]
            planned.append(candidate)
            planned_uuids.add(candidate.client_uuid)
            travelled.add(source.client_uuid)
            target_replaced.extend(attempt_replaced)

        created.extend(planned)
        replaced.extend(target_replaced)
        if planned:
            results.append(
                {
                    "day_label_index": day_index,
                    "status": "copied",
                    "copied": len(planned),
                    "replaced": len(target_replaced),
                    "skips": skips,
                }
            )
        else:
            results.append(
                {
                    "day_label_index": day_index,
                    "status": "skipped",
                    "copied": 0,
                    "replaced": 0,
                    "code": skips[0]["code"] if skips else CODE_OVERLAP,
                    "skips": skips,
                }
            )

    timeline_names = _timeline_names(session, study)
    replaced_payload = [
        _serialize_activity(row, index_by_day_id, timeline_names) for row in replaced
    ]
    # A row that was itself replaced on a target day is already gone; it travels
    # back in `replaced`, so the undo restores it once, not twice.
    replaced_ids = {row.client_uuid for row in replaced}
    moved = (
        [
            row
            for row in sources
            if row.client_uuid in travelled and row.client_uuid not in replaced_ids
        ]
        if payload.move_sources
        else []
    )
    moved_payload = [
        _serialize_activity(row, index_by_day_id, timeline_names) for row in moved
    ]

    try:
        for row in replaced:
            session.delete(row)
        for row in moved:
            session.delete(row)
        session.flush()
        for row in created:
            session.add(row)
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(
            status_code=409,
            detail={
                "code": CODE_DUPLICATE,
                "message": "This activity was already saved. Reload the diary.",
            },
        )
    for row in created:
        session.refresh(row)

    logger.info(
        "Participant '%s' %s %d selected activities onto %d day(s) in study '%s': %d row(s), %d replaced, %d removed",
        participant_id,
        "moved" if payload.move_sources else "copied",
        len(sources),
        len(targets),
        study.name_short,
        len(created),
        len(replaced),
        len(moved),
    )

    return {
        "group_id": group_id,
        "results": results,
        "activities": [
            _serialize_activity(row, index_by_day_id, timeline_names) for row in created
        ],
        "replaced": replaced_payload,
        "moved": moved_payload,
    }


@router.post("/activities/bulk-delete")
def bulk_delete_activities(
    payload: BulkDeleteRequest,
    context: DiaryContext = Depends(get_writable_diary_context),
    session: Session = Depends(get_session),
):
    """Delete several activities in one transaction and return them for the undo.

    The rows are serialised before they are removed: after the commit their
    attributes are gone, and the client's undo recreates them under fresh
    identities, exactly like the single delete.
    """
    study = context.study
    participant_id = context.study_participant.participant_id
    requested = list(dict.fromkeys(payload.client_uuids))
    if not requested:
        return {"deleted": [], "count": 0}

    rows = session.exec(
        select(Activity).where(
            Activity.study_id == study.id,
            Activity.participant_id == participant_id,
            Activity.client_uuid.in_(requested),
        )
    ).all()
    if not rows:
        return {"deleted": [], "count": 0}

    day_labels = _ordered_day_labels(session, study)
    index_by_day_id = _index_by_day_id(day_labels)
    timeline_names = _timeline_names(session, study)
    payload_rows = [
        _serialize_activity(row, index_by_day_id, timeline_names) for row in rows
    ]
    for row in rows:
        session.delete(row)
    session.commit()

    logger.info(
        "Participant '%s' deleted %d selected activities in study '%s'",
        participant_id,
        len(rows),
        study.name_short,
    )
    return {"deleted": payload_rows, "count": len(payload_rows)}


@router.post("/activities/bulk-update")
def bulk_update_activities(
    payload: BulkUpdateRequest,
    context: DiaryContext = Depends(get_writable_diary_context),
    session: Session = Depends(get_session),
):
    """Change what several activities are, in one transaction.

    Time and day are not part of a bulk change: the selection keeps every row
    where it is and only writes the chosen activity's identity. A row that cannot
    take the code (another timeline) or that would duplicate an existing slot is
    reported and left untouched, so one impossible row does not undo the rest.

    The rows are serialised *before* they change and travel back in ``previous``:
    that list is the undo's request body, because the same per-row shape restores
    each row's own former identity.
    """
    study = context.study
    participant_id = context.study_participant.participant_id

    requested = list(dict.fromkeys(update.client_uuid for update in payload.updates))
    if not requested:
        return {"updated": [], "skipped": [], "previous": []}

    day_labels = _ordered_day_labels(session, study)
    index_by_day_id = _index_by_day_id(day_labels)
    timeline_names = _timeline_names(session, study)

    rows = _activity_rows(session, study, participant_id)
    by_uuid = {row.client_uuid: row for row in rows}
    known = [update for update in payload.updates if update.client_uuid in by_uuid]

    problems: Dict[str, dict] = {}
    for key, problem in _activity_rule_problems(
        study=study,
        session=session,
        items=[
            (
                update.client_uuid,
                ActivityFields(
                    timeline_key=timeline_names.get(by_uuid[update.client_uuid].timeline_id),
                    activity_code=update.activity_code,
                    activity_name=update.activity_name,
                    frequency_key=update.frequency_key,
                    start_minutes=by_uuid[update.client_uuid].start_minutes,
                    end_minutes=by_uuid[update.client_uuid].end_minutes,
                ),
            )
            for update in known
        ],
    ):
        if key is not None:
            problems.setdefault(key, problem)

    #: One (day, code, start, end) can only be occupied once, so the checks run in
    #: order against a map that earlier updates have already moved.
    occupancy: Dict[Tuple[int, int, int, int], str] = {
        (row.day_label_id, row.activity_code, row.start_minutes, row.end_minutes): row.client_uuid
        for row in rows
    }

    updated: List[Activity] = []
    previous: List[dict] = []
    skipped: List[dict] = []
    seen: Set[str] = set()
    for update in payload.updates:
        row = by_uuid.get(update.client_uuid)
        if row is None:
            skipped.append(
                {"client_uuid": update.client_uuid, "code": "activity.not_found"}
            )
            continue
        if row.client_uuid in seen:
            continue
        seen.add(row.client_uuid)
        problem = problems.get(row.client_uuid)
        if problem is not None:
            skipped.append({"client_uuid": row.client_uuid, **problem})
            continue

        target_key = (
            row.day_label_id,
            update.activity_code,
            row.start_minutes,
            row.end_minutes,
        )
        owner = occupancy.get(target_key)
        if owner is not None and owner != row.client_uuid:
            skipped.append({"client_uuid": row.client_uuid, "code": CODE_DUPLICATE})
            continue

        previous.append(_serialize_activity(row, index_by_day_id, timeline_names))
        occupancy.pop(
            (row.day_label_id, row.activity_code, row.start_minutes, row.end_minutes),
            None,
        )
        occupancy[target_key] = row.client_uuid

        row.activity_code = update.activity_code
        row.activity_name = update.activity_name
        row.activity_path_frontend = update.activity_path or (
            f"activity:{update.activity_name}"
        )
        row.category = update.category
        row.color = update.color
        row.parent_activity_code = update.parent_activity_code
        row.frequency_key = update.frequency_key
        if update.catalogue_version is not None:
            row.catalogue_version = update.catalogue_version
        row.updated_at = utc_now()
        session.add(row)
        updated.append(row)

    if not updated:
        return {"updated": [], "skipped": skipped, "previous": []}

    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(
            status_code=409,
            detail={
                "code": CODE_DUPLICATE,
                "message": "This activity was already saved. Reload the diary.",
            },
        )
    for row in updated:
        session.refresh(row)

    logger.info(
        "Participant '%s' changed %d activities in study '%s' (%d skipped)",
        participant_id,
        len(updated),
        study.name_short,
        len(skipped),
    )

    return {
        "updated": [
            _serialize_activity(row, index_by_day_id, timeline_names) for row in updated
        ],
        "skipped": skipped,
        "previous": previous,
    }


@router.post("/day-copies", status_code=201)
def copy_day(
    payload: CopyDayRequest,
    context: DiaryContext = Depends(get_writable_diary_context),
    session: Session = Depends(get_session),
):
    """Copy one day's activities onto one or more other days (D18, D19).

    Each target day is overwritten: its own rows are deleted and replaced by a
    verbatim copy of the source day's rows, with rows that started on the day
    after the target left alone. All targets land in one transaction and share
    one ``group_id``; every target gets its own outcome, so a target the rules
    refuse (the last day cannot hold a night entry, a neighbouring day already
    fills the same minutes) is reported while the others are copied.

    The same rules as the create endpoint apply to the result: the client mirrors
    them for instant feedback, this is the authority. Rows that were replaced
    travel back with the response, which is what lets the client offer an undo
    that restores them instead of a confirmation dialog (D9).
    """
    study = context.study
    participant_id = context.study_participant.participant_id

    day_labels = _ordered_day_labels(session, study)
    day_ids_by_index = _day_ids_by_index(day_labels)
    index_by_day_id = _index_by_day_id(day_labels)
    day_count = len(day_labels)

    source_label_id = day_ids_by_index.get(payload.source_day_index)
    if source_label_id is None:
        raise HTTPException(
            status_code=400,
            detail={
                "code": CODE_DAY_RANGE,
                "message": "The source day is not part of this study.",
            },
        )

    targets = sorted(set(payload.target_day_indexes))
    if not targets:
        raise HTTPException(status_code=400, detail="No target days given.")

    existing = _activity_rows(session, study, participant_id)
    source_rows = [row for row in existing if row.day_label_id == source_label_id]
    if not source_rows:
        raise HTTPException(
            status_code=400,
            detail={
                "code": CODE_COPY_SOURCE_EMPTY,
                "message": "The source day has no activities to copy.",
            },
        )

    max_overlap_by_timeline = {
        int(timeline.id): timeline.max_overlap
        for timeline in session.exec(
            select(Timeline).where(Timeline.study_id == study.id)
        ).all()
    }
    copy_contains_night = any(
        _crosses_day_window(row, study.day_start_minutes) for row in source_rows
    )
    group_id = payload.group_id or str(uuid.uuid4())
    # The simulated state of the diary as the targets are accepted one by one, so
    # a later target is validated against the rows the earlier ones created.
    current_rows = list(existing)
    results: List[dict] = []
    created: List[Activity] = []
    replaced: List[Activity] = []

    for day_index in targets:
        if day_index == payload.source_day_index:
            results.append(
                {
                    "day_label_index": day_index,
                    "status": "skipped",
                    "code": CODE_COPY_SAME_DAY,
                }
            )
            continue

        target_label_id = day_ids_by_index.get(day_index)
        if target_label_id is None:
            results.append(
                {
                    "day_label_index": day_index,
                    "status": "skipped",
                    "code": CODE_DAY_RANGE,
                }
            )
            continue

        if copy_contains_night and day_index >= day_count - 1:
            results.append(
                {
                    "day_label_index": day_index,
                    "status": "skipped",
                    "code": CODE_LAST_MIDNIGHT,
                }
            )
            continue

        target_rows = [
            row for row in current_rows if row.day_label_id == target_label_id
        ]
        remaining = [row for row in current_rows if row.day_label_id != target_label_id]

        planned: List[Activity] = []
        violation: Optional[dict] = None
        for source in source_rows:
            candidate = Activity(
                study_id=study.id,
                participant_id=participant_id,
                day_label_id=target_label_id,
                timeline_id=source.timeline_id,
                activity_code=source.activity_code,
                start_minutes=source.start_minutes,
                end_minutes=source.end_minutes,
                activity_name=source.activity_name,
                activity_path_frontend=source.activity_path_frontend,
                color=source.color,
                category=source.category,
                frequency_key=source.frequency_key,
                parent_activity_code=source.parent_activity_code,
                # A fresh identity per row: the copy is an independent set of
                # rows, and a retry must not be mistaken for the same write.
                client_uuid=_row_uuid(None, day_index),
                group_id=group_id,
                catalogue_version=source.catalogue_version or payload.catalogue_version,
            )
            violation = _overlap_violation(
                [*remaining, *planned],
                candidate=_absolute_interval(
                    day_label_id=target_label_id,
                    start_minutes=candidate.start_minutes,
                    end_minutes=candidate.end_minutes,
                    day_start_minutes=study.day_start_minutes,
                    index_by_day_id=index_by_day_id,
                ),
                # A study with no timeline cannot have activities, so the
                # strictest limit is also the unreachable one.
                max_overlap=max_overlap_by_timeline.get(int(source.timeline_id), 1),
                day_start_minutes=study.day_start_minutes,
                index_by_day_id=index_by_day_id,
            )
            if violation:
                break
            planned.append(candidate)

        if violation:
            results.append(
                {
                    "day_label_index": day_index,
                    "status": "skipped",
                    **violation,
                }
            )
            continue

        current_rows = [*remaining, *planned]
        created.extend(planned)
        replaced.extend(target_rows)
        results.append(
            {
                "day_label_index": day_index,
                "status": "copied",
                "copied": len(planned),
                "replaced": len(target_rows),
            }
        )

    # Serialise the rows that are about to disappear before they are deleted:
    # after the commit their attributes cannot be read any more.
    timeline_names = _timeline_names(session, study)
    replaced_payload = [
        _serialize_activity(row, index_by_day_id, timeline_names) for row in replaced
    ]

    try:
        for row in replaced:
            session.delete(row)
        session.flush()
        for row in created:
            session.add(row)
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(
            status_code=409,
            detail={
                "code": CODE_DUPLICATE,
                "message": "This activity was already saved. Reload the diary.",
            },
        )
    for row in created:
        session.refresh(row)

    logger.info(
        "Participant '%s' copied day index %d onto %d day(s) in study '%s': %d row(s), %d replaced",
        participant_id,
        payload.source_day_index,
        len(targets),
        study.name_short,
        len(created),
        len(replaced),
    )

    return {
        "group_id": group_id,
        "results": results,
        "activities": [
            _serialize_activity(row, index_by_day_id, timeline_names) for row in created
        ],
        "replaced": replaced_payload,
    }
