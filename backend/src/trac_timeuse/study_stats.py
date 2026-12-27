# study_stats.py -- aggregation for the admin participation statistics.
"""Turn participant and activity rows into the series and distributions an
admin reads on the study statistics page and the study-detail progress chart.

Kept separate from :mod:`api` and free of SQL so the arithmetic is testable
without a database, mirroring :mod:`ux_signals`. The caller loads aggregate
rows (never one row per activity), and everything here works on plain dicts.
"""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timedelta
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

#: A page or onboarding duration above this is treated as "left and came back".
#: Such gaps describe absence, not time spent with the page, and would dominate
#: the mean and p90 of a small study.
TIMING_LATE_LIMIT_MINUTES = 30
TIMING_LATE_LIMIT_SECONDS = TIMING_LATE_LIMIT_MINUTES * 60


def _as_date(value: Any) -> Optional[date]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return None


def _share(numerator: float, denominator: float) -> Optional[float]:
    if not denominator:
        return None
    return round(numerator / denominator * 100.0, 1)


def _quantile(values: Sequence[float], fraction: float) -> float:
    """Linear-interpolated quantile of an already sorted, non-empty sequence."""
    if len(values) == 1:
        return float(values[0])
    position = (len(values) - 1) * fraction
    lower = int(position)
    upper = min(lower + 1, len(values) - 1)
    weight = position - lower
    return float(values[lower]) + (float(values[upper]) - float(values[lower])) * weight


def summarize(values: Iterable[float]) -> Dict[str, Any]:
    """Count, total, mean and the quantiles a box plot needs.

    Empty input is a normal case (a study day nobody filled): every field is
    ``None`` rather than zero, so the view can tell "no data" from "zero
    entries" and the canvas can skip the box.
    """
    numbers = sorted(float(value) for value in values)
    count = len(numbers)
    if count == 0:
        return {
            "n": 0,
            "total": 0,
            "mean": None,
            "min": None,
            "p10": None,
            "p25": None,
            "median": None,
            "p75": None,
            "p90": None,
            "max": None,
        }

    total = sum(numbers)
    return {
        "n": count,
        "total": round(total, 1),
        "mean": round(total / count, 1),
        "min": round(numbers[0], 1),
        "p10": round(_quantile(numbers, 0.10), 1),
        "p25": round(_quantile(numbers, 0.25), 1),
        "median": round(_quantile(numbers, 0.50), 1),
        "p75": round(_quantile(numbers, 0.75), 1),
        "p90": round(_quantile(numbers, 0.90), 1),
        "max": round(numbers[-1], 1),
    }


def _duration_label(seconds: Optional[float]) -> Optional[str]:
    """A compact human duration for an admin table."""
    if seconds is None:
        return None
    total = max(0, int(round(seconds)))
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours} h {minutes} min"
    if minutes:
        return f"{minutes} min {secs} s"
    return f"{secs} s"


def _seconds_between(
    start: Optional[datetime], end: Optional[datetime]
) -> Optional[float]:
    if start is None or end is None:
        return None
    return max(0.0, (end - start).total_seconds())


def _timing_spread(summary: Mapping[str, Any]) -> Optional[Dict[str, Any]]:
    """A small box-plot description relative to p10-p90.

    The admin table draws this inline rather than on a canvas: each timing row
    has its own useful range, so one shared axis would flatten most stages into
    a dot. The title carries the exact values for hover.
    """
    if summary["n"] == 0 or summary["p10"] is None or summary["p90"] is None:
        return None
    low = float(summary["p10"])
    high = float(summary["p90"])
    single = high <= low

    def position(value: Any) -> float:
        if single:
            return 50.0
        return round(
            min(100.0, max(0.0, (float(value) - low) / (high - low) * 100.0)), 1
        )

    p25 = position(summary["p25"])
    p75 = position(summary["p75"])
    title = (
        f"p10 {_duration_label(summary['p10'])} · "
        f"median {_duration_label(summary['median'])} · "
        f"p90 {_duration_label(summary['p90'])}"
    )
    return {
        "single": single,
        "box_left_pct": p25,
        "box_width_pct": round(max(0.0, p75 - p25), 1),
        "median_pct": position(summary["median"]),
        "title": title,
    }


def participant_started_at(
    participant: Mapping[str, Any],
    activity_bounds: Mapping[str, Tuple[Optional[datetime], Optional[datetime]]],
) -> Optional[datetime]:
    """The earliest sign that this participant actually began the study.

    ``study_started_at`` is now the explicit Start click and normally wins.
    The other signals stay as fallbacks: a participant who predates the welcome
    page has only the first activity, instructions completion, consent decision,
    skip or submission, and each can be missing depending on the study setup.
    The earliest one is used so a finished study never draws a completion line
    above the started line.

    ``StudyParticipant.created_at`` is deliberately not used: for a roster
    study it is the import date, which would count every invited person as
    having started on the day the roster was uploaded.
    """
    bounds = activity_bounds.get(str(participant.get("participant_id")))
    candidates = [
        participant.get("study_started_at"),
        bounds[0] if bounds else None,
        participant.get("instructions_completed_at"),
        participant.get("consent_decided_at"),
        participant.get("skipped_at"),
        participant.get("study_submitted_at"),
    ]
    moments = [moment for moment in candidates if moment is not None]
    return min(moments) if moments else None


def _cumulative_over_days(
    days: Sequence[date],
    start_date: date,
    end_date: date,
    moments: Iterable[Optional[datetime]],
) -> Tuple[List[int], List[int]]:
    """Daily and cumulative event counts for one date axis.

    Events before the window are folded into its first day so nobody silently
    disappears; events after the window (a late write) are ignored.
    """
    if not days:
        return [], []

    index_by_day = {day: index for index, day in enumerate(days)}
    daily = [0] * len(days)
    for moment in moments:
        moment_day = _as_date(moment)
        if moment_day is None or moment_day > end_date:
            continue
        index = 0 if moment_day < start_date else index_by_day.get(moment_day)
        if index is not None:
            daily[index] += 1

    cumulative: List[int] = []
    running = 0
    for count in daily:
        running += count
        cumulative.append(running)
    return daily, cumulative


def build_study_progress(
    participants: Iterable[Mapping[str, Any]],
    activity_bounds: Mapping[str, Tuple[Optional[datetime], Optional[datetime]]],
    day_participants: Mapping[int, int],
    day_labels: Iterable[Mapping[str, Any]],
    *,
    participant_count: int,
    study_start: datetime,
    study_end: datetime,
    today: datetime,
    all_completed_at: Optional[Mapping[str, datetime]] = None,
    has_external_tasks: bool = False,
) -> Dict[str, Any]:
    """Cumulative started / submitted / skipped series plus per-day coverage.

    ``day_participants`` maps a day label's ``display_order`` to the number of
    distinct participants who saved at least one activity on that day.
    """
    participant_rows = list(participants)
    participant_ids = {
        str(row.get("participant_id"))
        for row in participant_rows
        if row.get("participant_id")
    }

    start_date = _as_date(study_start)
    study_end_date = _as_date(study_end)
    today_date = _as_date(today)
    if start_date is None or today_date is None:
        end_date = None
    else:
        end_date = min(study_end_date or today_date, today_date)

    labels: List[Dict[str, Any]] = []
    for label in day_labels:
        index = label.get("index", label.get("display_order"))
        if index is None:
            continue
        numeric_index = int(index)
        labels.append(
            {
                "day_index": numeric_index,
                "name": label.get("name") or "",
                "label": label.get("display_name")
                or label.get("label")
                or label.get("name")
                or f"Day {numeric_index}",
            }
        )
    labels.sort(key=lambda entry: entry["day_index"])

    if start_date is None or end_date is None or end_date < start_date:
        day_stats = [
            {
                **label,
                "participants": int(day_participants.get(label["day_index"], 0)),
                "pct": None,
            }
            for label in labels
        ]
        return {
            "has_data": False,
            "dates": [],
            "started": [],
            "submitted": [],
            "skipped": [],
            "all_completed": [],
            "started_daily": [],
            "submitted_daily": [],
            "skipped_daily": [],
            "has_external_tasks": bool(has_external_tasks),
            "has_skipped": False,
            "total_started": 0,
            "total_submitted": 0,
            "total_skipped": 0,
            "day_stats": day_stats,
        }

    day_count = (end_date - start_date).days + 1
    days = [start_date + timedelta(days=offset) for offset in range(day_count)]

    started_moments: List[Optional[datetime]] = []
    submitted_moments: List[Optional[datetime]] = []
    skipped_moments: List[Optional[datetime]] = []
    all_completed_moments: List[Optional[datetime]] = []
    completed_by_pid = all_completed_at or {}

    for row in participant_rows:
        pid = str(row.get("participant_id"))
        started_moments.append(participant_started_at(row, activity_bounds))

        skipped_at = row.get("skipped_at")
        submitted_at = row.get("study_submitted_at")
        if skipped_at is not None:
            skipped_moments.append(skipped_at)
        elif submitted_at is not None:
            submitted_moments.append(submitted_at)
            confirmed_at = completed_by_pid.get(pid)
            if confirmed_at is not None:
                all_completed_moments.append(
                    max(submitted_at, confirmed_at)  # type: ignore[type-var]
                )

    started_daily, started = _cumulative_over_days(
        days, start_date, end_date, started_moments
    )
    submitted_daily, submitted = _cumulative_over_days(
        days, start_date, end_date, submitted_moments
    )
    skipped_daily, skipped = _cumulative_over_days(
        days, start_date, end_date, skipped_moments
    )
    _, all_completed = _cumulative_over_days(
        days, start_date, end_date, all_completed_moments
    )

    day_stats: List[Dict[str, Any]] = []
    for label in labels:
        count = int(day_participants.get(label["day_index"], 0))
        day_stats.append(
            {
                **label,
                "participants": count,
                "pct": (
                    round(count / participant_count * 100.0, 1)
                    if participant_count
                    else None
                ),
            }
        )

    total_started = int(started[-1]) if started else 0
    total_submitted = int(submitted[-1]) if submitted else 0
    total_skipped = int(skipped[-1]) if skipped else 0

    return {
        "has_data": bool(
            total_started
            or total_submitted
            or total_skipped
            or any(entry["participants"] for entry in day_stats)
        ),
        "dates": [day.isoformat() for day in days],
        "started": started,
        "submitted": submitted,
        "skipped": skipped,
        "all_completed": all_completed,
        "started_daily": started_daily,
        "submitted_daily": submitted_daily,
        "skipped_daily": skipped_daily,
        "has_external_tasks": bool(has_external_tasks),
        "has_skipped": bool(total_skipped),
        "total_started": total_started,
        "total_submitted": total_submitted,
        "total_skipped": total_skipped,
        "day_stats": day_stats,
    }


def _day_distribution(
    groups: Sequence[Mapping[str, Any]],
    day_codes: Mapping[int, int],
    label: Mapping[str, Any],
) -> Dict[str, Any]:
    values = [float(group.get("entries") or 0) for group in groups]
    summary = summarize(values)
    minutes = sum(float(group.get("minutes") or 0) for group in groups)
    entry_count = int(round(summary["total"]))
    return {
        "day_index": label["day_index"],
        "name": label["name"],
        "label": label["label"],
        "participants": summary["n"],
        "entries": entry_count,
        "minutes_total": int(round(minutes)),
        "distinct_codes": int(day_codes.get(label["day_index"], 0)),
        "mean": summary["mean"],
        "median": summary["median"],
        "min": summary["min"],
        "p10": summary["p10"],
        "p25": summary["p25"],
        "p75": summary["p75"],
        "p90": summary["p90"],
        "max": summary["max"],
        # Individual values are only useful as a strip overlay while they stay
        # readable; above that the box plot is the distribution.
        "values": sorted(int(value) for value in values)
        if len(values) <= 150
        else None,
    }


#: How a participant row is grouped on the statistics page. ``incomplete`` is
#: deliberately not called "dropped out": while a study is running, someone with
#: no close signal may still come back.
COHORT_ORDER = ("completed", "skipped", "incomplete", "not_started")
COHORT_LABELS = {
    "completed": "Completed",
    "skipped": "Skipped",
    "incomplete": "Incomplete",
    "not_started": "Not started",
}

#: Device classes used on the device breakdown, matching ``browser_insights``.
DEVICE_CLASS_ORDER = ("Phone", "Tablet", "Desktop", "Unknown")
NO_SNAPSHOT_LABEL = "No snapshot"
DEVICE_MODEL_LIMIT = 30
NEVER_LOGGED_STAGE_ORDER = ("started", "consent", "instructions", "diary")
NEVER_LOGGED_STAGE_LABELS = {
    "started": "Start only",
    "consent": "Consent",
    "instructions": "Instructions",
    "diary": "Activity page reached",
}
OUTCOME_LABELS = {
    "completed_all": "Completed",
    "completed_tasks_pending": "Diary done, tasks pending",
    "skipped_logged": "Skipped, logged activities",
    "skipped_never_logged": "Skipped, no activities",
    "incomplete_logged": "Incomplete, logged activities",
    "incomplete_never_logged": "Incomplete, no activities",
    "not_started": "Not started",
}
OUTCOME_SHORT_LABELS = {
    "completed_all": "Completed",
    "completed_tasks_pending": "Tasks pending",
    "skipped_logged": "Skipped (logged)",
    "skipped_never_logged": "Skipped (none)",
    "incomplete_logged": "Incomplete (logged)",
    "incomplete_never_logged": "Incomplete (none)",
    "not_started": "Not started",
}


def participant_cohort(
    participant: Mapping[str, Any],
    activity_bounds: Mapping[str, Tuple[Optional[datetime], Optional[datetime]]],
) -> str:
    """The cohort a participant row belongs to.

    Skipping also sets ``study_submitted_at`` (it closes the diary), so it has
    to be checked first. ``not_started`` is a roster row that never touched the
    app; ``created_at`` is the import date and is deliberately not a start.
    """
    if participant.get("skipped_at") is not None:
        return "skipped"
    if participant.get("study_submitted_at") is not None:
        return "completed"
    if participant_started_at(participant, activity_bounds) is not None:
        return "incomplete"
    return "not_started"


def outcome_key(
    participant: Mapping[str, Any],
    cohort: str,
    *,
    has_activity: bool,
    has_external_tasks: bool,
) -> str:
    """Device-outcome bucket: the cohort, refined by task state and zero activity."""
    if cohort == "completed":
        if has_external_tasks and not participant.get("all_tasks_confirmed"):
            return "completed_tasks_pending"
        return "completed_all"
    if cohort == "skipped":
        return "skipped_logged" if has_activity else "skipped_never_logged"
    if cohort == "incomplete":
        return "incomplete_logged" if has_activity else "incomplete_never_logged"
    return "not_started"


def outcome_keys(has_external_tasks: bool) -> List[str]:
    keys = ["completed_all"]
    if has_external_tasks:
        keys.append("completed_tasks_pending")
    keys.extend(
        [
            "skipped_logged",
            "skipped_never_logged",
            "incomplete_logged",
            "incomplete_never_logged",
            "not_started",
        ]
    )
    return keys


def _outcome_label(key: str, has_external_tasks: bool) -> str:
    if key == "completed_all" and has_external_tasks:
        return "Completed (diary and tasks)"
    return OUTCOME_LABELS[key]


def _outcome_short_label(key: str, has_external_tasks: bool) -> str:
    if key == "completed_all" and has_external_tasks:
        return "Completed (all)"
    return OUTCOME_SHORT_LABELS[key]


def furthest_stage(participant: Mapping[str, Any]) -> str:
    """The last flow stage a participant reached, from the timing columns."""
    if participant.get("diary_entered_at") is not None:
        return "diary"
    if (
        participant.get("instructions_completed")
        or participant.get("instructions_completed_at") is not None
        or participant.get("instructions_entered_at") is not None
    ):
        return "instructions"
    if (
        participant.get("consent_decided_at") is not None
        or participant.get("consent_entered_at") is not None
        or participant.get("consent_given") is not None
    ):
        return "consent"
    return "started"


def build_device_breakdown(
    participants: Iterable[Mapping[str, Any]],
    outcome_by_pid: Mapping[str, str],
    keys: Sequence[str],
    bounds_by_pid: Mapping[str, Tuple[Optional[datetime], Optional[datetime]]],
    activity_by_pid: Mapping[str, Any],
    *,
    has_external_tasks: bool,
    model_limit: int = DEVICE_MODEL_LIMIT,
) -> Dict[str, Any]:
    """Device class and model by participation outcome, plus where the never-logged stopped.

    Everything returned is an aggregate: no participant id and no raw user agent
    leaves this function. ``device`` on a participant row is the parsed snapshot
    (from ``browser_insights.parse_device_detail``) or ``None`` when no snapshot
    is stored; participants without a snapshot are never counted as an unknown
    device.
    """
    outcome_counts: Dict[str, Dict[str, Any]] = {
        key: {"participants": 0, "with_snapshot": 0, "classes": Counter()}
        for key in keys
    }
    model_counts: Dict[str, Counter] = {}
    model_classes: Dict[str, str] = {}
    never_logged_by_model: Dict[str, Dict[str, Any]] = {}
    snapshot_total = 0

    for row in participants:
        pid = str(row.get("participant_id"))
        key = outcome_by_pid.get(pid)
        if key not in outcome_counts:
            continue
        stats = outcome_counts[key]
        stats["participants"] += 1

        device = row.get("device")
        model_label: Optional[str] = None
        if isinstance(device, Mapping):
            stats["with_snapshot"] += 1
            snapshot_total += 1
            class_name = str(device.get("device") or "Unknown")
            if class_name not in DEVICE_CLASS_ORDER:
                class_name = "Unknown"
            stats["classes"][class_name] += 1
            model_label = str(device.get("model") or "Unknown")
            model_counts.setdefault(model_label, Counter())[key] += 1
            model_classes.setdefault(model_label, class_name)

        started = participant_started_at(row, bounds_by_pid) is not None
        if started and pid not in activity_by_pid:
            label = model_label or NO_SNAPSHOT_LABEL
            entry = never_logged_by_model.setdefault(
                label, {"participants": 0, "stages": Counter()}
            )
            entry["participants"] += 1
            entry["stages"][furthest_stage(row)] += 1

    outcomes = []
    for key in keys:
        stats = outcome_counts[key]
        with_snapshot = stats["with_snapshot"]
        outcomes.append(
            {
                "key": key,
                "label": _outcome_label(key, has_external_tasks),
                "short_label": _outcome_short_label(key, has_external_tasks),
                "participants": stats["participants"],
                "with_snapshot": with_snapshot,
                "no_snapshot": stats["participants"] - with_snapshot,
                "classes": [
                    {
                        "device": device_name,
                        "count": stats["classes"].get(device_name, 0),
                        "share": _share(
                            stats["classes"].get(device_name, 0), with_snapshot
                        ),
                    }
                    for device_name in DEVICE_CLASS_ORDER
                ],
            }
        )

    ranked_models = sorted(
        model_counts.items(),
        key=lambda item: (-sum(item[1].values()), item[0].lower()),
    )
    limited = len(ranked_models) > model_limit
    models = []
    for model_label, counts in ranked_models[:model_limit]:
        total = sum(counts.values())
        models.append(
            {
                "model": model_label,
                "device": model_classes.get(model_label, "Unknown"),
                "total": total,
                "share": _share(total, snapshot_total),
                "counts": {key: counts.get(key, 0) for key in keys},
            }
        )
    if limited:
        other_counts: Counter = Counter()
        for _, counts in ranked_models[model_limit:]:
            other_counts.update(counts)
        other_total = sum(other_counts.values())
        models.append(
            {
                "model": "Other models",
                "device": "",
                "total": other_total,
                "share": _share(other_total, snapshot_total),
                "counts": {key: other_counts.get(key, 0) for key in keys},
            }
        )

    never_rows = []
    never_total = 0
    for model_label, entry in sorted(
        never_logged_by_model.items(),
        key=lambda item: (-item[1]["participants"], item[0].lower()),
    ):
        total = int(entry["participants"])
        never_total += total
        stages = entry["stages"]
        never_rows.append(
            {
                "model": model_label,
                "participants": total,
                "reached_diary": stages.get("diary", 0),
                "reached_diary_share": _share(stages.get("diary", 0), total),
                "stages": [
                    {
                        "key": stage,
                        "label": NEVER_LOGGED_STAGE_LABELS[stage],
                        "count": stages.get(stage, 0),
                    }
                    for stage in NEVER_LOGGED_STAGE_ORDER
                ],
            }
        )

    return {
        "has_external_tasks": bool(has_external_tasks),
        "snapshots": snapshot_total,
        "classes": list(DEVICE_CLASS_ORDER),
        "outcomes": outcomes,
        "models": models,
        "models_limited": limited,
        "model_limit": model_limit,
        "never_logged": {
            "participants": never_total,
            "stages": [
                {"key": stage, "label": NEVER_LOGGED_STAGE_LABELS[stage]}
                for stage in NEVER_LOGGED_STAGE_ORDER
            ],
            "rows": never_rows,
        },
    }


def build_participation_report(
    participants: Iterable[Mapping[str, Any]],
    activity_groups: Iterable[Mapping[str, Any]],
    day_codes: Mapping[int, int],
    code_rows: Iterable[Mapping[str, Any]],
    start_minute_rows: Iterable[Tuple[int, int]],
    *,
    day_labels: Iterable[Mapping[str, Any]],
    configured_codes: int,
    distinct_used_codes: int,
    study_start: datetime,
    study_end: datetime,
    today: datetime,
    configured_activities: Optional[Iterable[Mapping[str, Any]]] = None,
    used_codes: Optional[Iterable[int]] = None,
    has_external_tasks: bool = False,
) -> Dict[str, Any]:
    """The aggregate report behind the study statistics page.

    ``activity_groups`` has one entry per (day label, participant): the number
    of saved activities, the number of distinct activity codes and the saved
    minutes. That is at most participants x study days rows, which is what keeps
    this affordable for a study of 20,000 participants.

    ``configured_activities``/``used_codes`` drive the unused-activity list, and
    ``has_external_tasks`` splits completed into all-tasks-done versus tasks
    pending. A participant row may carry a parsed ``device`` snapshot (from
    ``browser_insights.parse_device_detail``) and ``all_tasks_confirmed``.
    """
    participant_rows = list(participants)
    group_rows = list(activity_groups)

    labels: List[Dict[str, Any]] = []
    for label in day_labels:
        index = label.get("index", label.get("display_order"))
        if index is None:
            continue
        numeric_index = int(index)
        labels.append(
            {
                "day_index": numeric_index,
                "name": label.get("name") or "",
                "label": label.get("display_name")
                or label.get("label")
                or label.get("name")
                or f"Day {numeric_index}",
            }
        )
    labels.sort(key=lambda entry: entry["day_index"])

    groups_by_day: Dict[int, List[Mapping[str, Any]]] = {}
    bounds_by_pid: Dict[str, Tuple[Optional[datetime], Optional[datetime]]] = {}
    activity_by_pid: Dict[str, Dict[str, Any]] = {}
    participants_with_data = set()
    total_entries = 0
    total_minutes = 0.0
    for group in group_rows:
        day_index = int(group["day_index"])
        groups_by_day.setdefault(day_index, []).append(group)
        participants_with_data.add(str(group["participant_id"]))
        total_entries += int(group.get("entries") or 0)
        total_minutes += float(group.get("minutes") or 0)

        pid = str(group["participant_id"])
        stats = activity_by_pid.setdefault(
            pid,
            {
                "days": set(),
                "entries": 0,
                "minutes": 0.0,
                "last_at": None,
                "last_day_index": None,
            },
        )
        stats["days"].add(day_index)
        stats["entries"] += int(group.get("entries") or 0)
        stats["minutes"] += float(group.get("minutes") or 0)
        if stats["last_day_index"] is None or day_index > stats["last_day_index"]:
            stats["last_day_index"] = day_index

        first_at = group.get("first_at")
        last_at = group.get("last_at")
        if last_at is not None and (
            stats["last_at"] is None or last_at > stats["last_at"]
        ):
            stats["last_at"] = last_at
        current = bounds_by_pid.get(pid)
        if current is None:
            bounds_by_pid[pid] = (first_at, last_at)
        else:
            current_first, current_last = current
            if first_at is not None:
                current_first = (
                    first_at if current_first is None else min(current_first, first_at)
                )
            if last_at is not None:
                current_last = (
                    last_at if current_last is None else max(current_last, last_at)
                )
            bounds_by_pid[pid] = (current_first, current_last)

    days = [
        _day_distribution(groups_by_day.get(label["day_index"], []), day_codes, label)
        for label in labels
    ]
    max_entries = max((entry["entries"] for entry in days), default=0)
    for day in days:
        day["entries_pct"] = (
            round(day["entries"] / max_entries * 100.0, 1) if max_entries else 0
        )

    day_participants = {entry["day_index"]: entry["participants"] for entry in days}
    progress = build_study_progress(
        participant_rows,
        bounds_by_pid,
        day_participants,
        labels,
        participant_count=len(participant_rows),
        study_start=study_start,
        study_end=study_end,
        today=today,
    )

    started_count = 0
    first_activity_count = 0
    submitted_count = 0
    skipped_count = 0
    consented_count = 0
    instructions_count = 0
    skip_reason_counts: Dict[str, int] = {}
    for row in participant_rows:
        pid = str(row.get("participant_id"))
        if participant_started_at(row, bounds_by_pid) is not None:
            started_count += 1
        if pid in bounds_by_pid:
            first_activity_count += 1
        skipped_at = row.get("skipped_at")
        if skipped_at is not None:
            skipped_count += 1
            reason = row.get("skip_reason_code")
            if reason:
                skip_reason_counts[str(reason)] = (
                    skip_reason_counts.get(str(reason), 0) + 1
                )
        elif row.get("study_submitted_at") is not None:
            submitted_count += 1
        if row.get("consent_given") is True:
            consented_count += 1
        if row.get("instructions_completed"):
            instructions_count += 1

    rows_total = len(participant_rows)

    def funnel_entry(label: str, count: int) -> Dict[str, Any]:
        return {
            "label": label,
            "count": count,
            "pct": round(count / rows_total * 100.0, 1) if rows_total else None,
        }

    # Consent and instructions are subsets of "Started" (both are start
    # signals), so this order stays monotonic where the study collects them.
    funnel = [funnel_entry("Participant rows", rows_total)]
    if consented_count:
        funnel.append(funnel_entry("Consented", consented_count))
    if instructions_count:
        funnel.append(funnel_entry("Completed instructions", instructions_count))
    funnel.extend(
        [
            funnel_entry("Started the study", started_count),
            funnel_entry("Logged a diary activity", first_activity_count),
            funnel_entry("Submitted the diary", submitted_count),
            funnel_entry("Skipped the diary", skipped_count),
        ]
    )

    top_activities = [
        {
            "code": int(row.get("code") or 0),
            "name": row.get("name") or "",
            "entries": int(row.get("entries") or 0),
            "participants": int(row.get("participants") or 0),
            "share": (
                round(int(row.get("entries") or 0) / total_entries * 100.0, 1)
                if total_entries
                else None
            ),
        }
        for row in code_rows
    ]

    hour_counts = [0] * 24
    for minute, count in start_minute_rows:
        hour = (int(minute) % (24 * 60)) // 60
        hour_counts[hour] += int(count)
    hour_total = sum(hour_counts)
    hours = [
        {
            "hour": hour,
            "label": f"{hour:02d}:00",
            "count": count,
            "pct": round(count / hour_total * 100.0, 1) if hour_total else None,
        }
        for hour, count in enumerate(hour_counts)
    ]

    skip_reasons = [
        {
            "code": code,
            "count": count,
            "pct": round(count / skipped_count * 100.0, 1) if skipped_count else None,
        }
        for code, count in sorted(
            skip_reason_counts.items(), key=lambda item: (-item[1], item[0])
        )
    ]

    cohort_members: Dict[str, List[Mapping[str, Any]]] = {
        key: [] for key in COHORT_ORDER
    }
    cohort_by_pid: Dict[str, str] = {}
    outcome_by_pid: Dict[str, str] = {}
    device_outcome_keys = outcome_keys(has_external_tasks)
    for row in participant_rows:
        pid = str(row.get("participant_id"))
        key = participant_cohort(row, bounds_by_pid)
        cohort_members[key].append(row)
        cohort_by_pid[pid] = key
        outcome_by_pid[pid] = outcome_key(
            row,
            key,
            has_activity=pid in activity_by_pid,
            has_external_tasks=has_external_tasks,
        )

    device_report = build_device_breakdown(
        participant_rows,
        outcome_by_pid,
        device_outcome_keys,
        bounds_by_pid,
        activity_by_pid,
        has_external_tasks=has_external_tasks,
    )

    catalogue = list(configured_activities or [])
    used_code_set = {int(code) for code in (used_codes or [])}
    unused_activities: List[Dict[str, Any]] = []
    unknown_used_codes: List[int] = []
    if configured_activities is not None or used_codes is not None:
        catalogue_codes = {
            int(entry["code"])
            for entry in catalogue
            if entry.get("code") is not None
        }
        unused_activities = [
            {
                "code": int(entry["code"]),
                "name": entry.get("name") or f"Activity {int(entry['code'])}",
                "category": entry.get("category") or "",
                "timeline": entry.get("timeline") or "",
                "is_custom_input": bool(entry.get("is_custom_input")),
            }
            for entry in catalogue
            if entry.get("code") is not None
            and int(entry["code"]) not in used_code_set
        ]
        unknown_used_codes = sorted(
            code for code in used_code_set if code not in catalogue_codes
        )

    retention_counts: Dict[int, Dict[str, int]] = {
        label["day_index"]: {key: 0 for key in COHORT_ORDER} for label in labels
    }
    for group in group_rows:
        key = cohort_by_pid.get(str(group["participant_id"]))
        day_index = int(group["day_index"])
        if key and day_index in retention_counts:
            retention_counts[day_index][key] += 1

    today_date = _as_date(today)
    cohorts = []
    for key in COHORT_ORDER:
        members = cohort_members[key]
        activity = [
            activity_by_pid[str(row.get("participant_id"))]
            for row in members
            if str(row.get("participant_id")) in activity_by_pid
        ]
        days_since_values = [
            max(0, (today_date - stats["last_at"].date()).days)
            for stats in activity
            if today_date is not None and stats["last_at"] is not None
        ]
        last_day_counts: Counter = Counter(
            stats["last_day_index"]
            for stats in activity
            if stats["last_day_index"] is not None
        )
        max_last_day = max(last_day_counts.values(), default=0)
        last_day = [
            {
                "day_index": label["day_index"],
                "label": label["label"],
                "participants": last_day_counts.get(label["day_index"], 0),
                "pct": (
                    round(
                        last_day_counts.get(label["day_index"], 0)
                        / max_last_day
                        * 100.0,
                        1,
                    )
                    if max_last_day
                    else 0
                ),
            }
            for label in labels
        ]
        cohorts.append(
            {
                "key": key,
                "label": COHORT_LABELS[key],
                "participants": len(members),
                "share": (
                    round(len(members) / rows_total * 100.0, 1) if rows_total else None
                ),
                "with_data": len(activity),
                "never_logged": len(members) - len(activity),
                "entries": sum(stats["entries"] for stats in activity),
                "minutes": int(round(sum(stats["minutes"] for stats in activity))),
                "median_days_with_data": summarize(
                    [len(stats["days"]) for stats in activity]
                )["median"],
                "median_entries_per_participant": summarize(
                    [stats["entries"] for stats in activity]
                )["median"],
                "median_days_since_last_activity": summarize(days_since_values)[
                    "median"
                ],
                "last_day": last_day,
            }
        )

    cohort_retention = []
    for label in labels:
        counts = retention_counts[label["day_index"]]
        cells = []
        for key in ("completed", "skipped", "incomplete"):
            size = len(cohort_members[key])
            count = counts.get(key, 0)
            cells.append(
                {
                    "key": key,
                    "label": COHORT_LABELS[key],
                    "participants": count,
                    "pct": round(count / size * 100.0, 1) if size else None,
                }
            )
        cohort_retention.append(
            {
                "day_index": label["day_index"],
                "label": label["label"],
                "cells": cells,
            }
        )

    def timing_row(
        key: str,
        label: str,
        starts: Iterable[Optional[datetime]],
        ends: Iterable[Optional[datetime]],
        *,
        late_limit_seconds: Optional[int] = TIMING_LATE_LIMIT_SECONDS,
    ) -> Dict[str, Any]:
        values = [
            value
            for value in (
                _seconds_between(start, end)
                for start, end in zip(starts, ends)
            )
            if value is not None
        ]
        late_values: List[float] = []
        if late_limit_seconds is not None:
            late_values = [value for value in values if value > late_limit_seconds]
            values = [value for value in values if value <= late_limit_seconds]
        summary = summarize(values)
        return {
            "key": key,
            "label": label,
            "participants": summary["n"],
            "late_count": len(late_values),
            "late_limit_minutes": (
                int(round(late_limit_seconds / 60))
                if late_limit_seconds is not None
                else None
            ),
            "mean": summary["mean"],
            "median": summary["median"],
            "p90": summary["p90"],
            "mean_label": _duration_label(summary["mean"]),
            "median_label": _duration_label(summary["median"]),
            "p90_label": _duration_label(summary["p90"]),
            "spread": _timing_spread(summary),
        }

    def first_activity_of(participant: Mapping[str, Any]) -> Optional[datetime]:
        bounds = bounds_by_pid.get(str(participant.get("participant_id")))
        return bounds[0] if bounds else None

    def closed_at_of(participant: Mapping[str, Any]) -> Optional[datetime]:
        return participant.get("study_submitted_at") or participant.get("skipped_at")

    timing = [
        timing_row(
            "welcome",
            "Welcome → Start",
            (row.get("study_first_seen_at") for row in participant_rows),
            (row.get("study_started_at") for row in participant_rows),
        ),
        timing_row(
            "start_to_diary",
            "Start → Activity page",
            (row.get("study_started_at") for row in participant_rows),
            (row.get("diary_entered_at") for row in participant_rows),
        ),
        timing_row(
            "consent",
            "Consent page",
            (row.get("consent_entered_at") for row in participant_rows),
            (row.get("consent_decided_at") for row in participant_rows),
        ),
        timing_row(
            "instructions",
            "Instructions page",
            (row.get("instructions_entered_at") for row in participant_rows),
            (row.get("instructions_completed_at") for row in participant_rows),
        ),
        timing_row(
            "diary_first_activity",
            "Activity page → first activity",
            (row.get("diary_entered_at") for row in participant_rows),
            (first_activity_of(row) for row in participant_rows),
        ),
        timing_row(
            "diary_total",
            "Activity page → closed",
            (row.get("diary_entered_at") for row in participant_rows),
            (closed_at_of(row) for row in participant_rows),
            late_limit_seconds=None,
        ),
        timing_row(
            "total",
            "Start → closed",
            (row.get("study_started_at") for row in participant_rows),
            (closed_at_of(row) for row in participant_rows),
            late_limit_seconds=None,
        ),
    ]

    kpis = {
        "participant_rows": rows_total,
        "study_first_seen": sum(
            1 for row in participant_rows if row.get("study_first_seen_at") is not None
        ),
        "started": started_count,
        "first_activity": first_activity_count,
        "submitted": submitted_count,
        "skipped": skipped_count,
        "consented": consented_count,
        "instructions_completed": instructions_count,
        "total_entries": total_entries,
        "total_minutes": int(round(total_minutes)),
        "participants_with_data": len(participants_with_data),
        "distinct_used_codes": int(distinct_used_codes),
        "configured_codes": int(configured_codes),
        "days_with_data": sum(1 for entry in days if entry["participants"]),
    }

    return {
        "has_data": bool(participant_rows or group_rows),
        "has_activity_data": bool(group_rows),
        "kpis": kpis,
        "funnel": funnel,
        "days": days,
        "top_activities": top_activities,
        "hours": hours,
        "skip_reasons": skip_reasons,
        "cohorts": cohorts,
        "cohort_retention": cohort_retention,
        "devices": device_report,
        "unused_activities": unused_activities,
        "unknown_used_codes": unknown_used_codes,
        "timing": timing,
        "has_timing": any(
            row["participants"] or row["late_count"] for row in timing
        ),
        "timing_late_limit_minutes": TIMING_LATE_LIMIT_MINUTES,
        "progress": progress,
    }
