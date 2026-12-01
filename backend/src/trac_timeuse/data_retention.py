"""Retention of the opt-in auxiliary datasets.

Two datasets are collected only when a study opts in, and neither is research
data:

* **UX signals** (``ux_events``) -- unlinked usability rows (refused saves,
  empty searches, client errors). They carry no participant id by design.
* **Browser/device snapshots** (``study_participants.client_info``) -- one blob
  per participant, written by the participant client.

Both need an age-based deletion path; deleting the participant, the diary or
the study is far too coarse. This module is the single implementation used by
the admin endpoint and the CLI, so both apply the same cutoff and the same
validation.

Deletion never touches diary rows, participant associations, consent or study
configuration. Clearing a browser snapshot keeps the participant row; only the
two ``client_info*`` columns become NULL.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Dict, Iterable, List, Optional, Sequence

from sqlalchemy import delete, func, update
from sqlmodel import Session, select

from .models import Study, StudyParticipant, UxEvent
from .utils import utc_now

DATASET_UX_EVENTS = "ux_events"
DATASET_CLIENT_INFO = "client_info"
AUXILIARY_DATASETS: tuple[str, ...] = (DATASET_UX_EVENTS, DATASET_CLIENT_INFO)


@dataclass(frozen=True)
class DatasetPurgeResult:
    """What a dry run matched and what a real run changed."""

    matched: int
    affected: int


def _normalize_datasets(datasets: Iterable[str]) -> List[str]:
    """Validate and de-duplicate the requested dataset names."""
    requested: List[str] = []
    for dataset in datasets:
        name = (dataset or "").strip().lower()
        if name and name not in requested:
            requested.append(name)
    if not requested:
        raise ValueError("At least one dataset must be selected.")
    unknown = sorted(set(requested) - set(AUXILIARY_DATASETS))
    if unknown:
        raise ValueError(
            f"Unknown dataset(s): {', '.join(unknown)}. "
            f"Use: {', '.join(AUXILIARY_DATASETS)}."
        )
    return requested


def _study_conditions(column, study_id: Optional[int]):
    conditions = []
    if study_id is not None:
        conditions.append(column == study_id)
    return conditions


def _purge_ux_events(
    session: Session,
    *,
    cutoff: datetime,
    study_id: Optional[int],
    dry_run: bool,
) -> DatasetPurgeResult:
    conditions = [
        UxEvent.received_at < cutoff,
        *_study_conditions(UxEvent.study_id, study_id),
    ]
    matched = int(
        session.exec(select(func.count()).select_from(UxEvent).where(*conditions)).one()
        or 0
    )
    if dry_run or matched == 0:
        return DatasetPurgeResult(matched=matched, affected=0)

    result = session.exec(
        delete(UxEvent).where(*conditions).execution_options(synchronize_session=False)
    )
    affected = int(result.rowcount or 0)
    return DatasetPurgeResult(matched=matched, affected=affected)


def _purge_client_info(
    session: Session,
    *,
    cutoff: datetime,
    study_id: Optional[int],
    dry_run: bool,
) -> DatasetPurgeResult:
    # A row without a capture timestamp cannot be proven recent; it is left
    # alone rather than deleted on a guess. The write path always sets both.
    conditions = [
        StudyParticipant.client_info.is_not(None),
        StudyParticipant.client_info_captured_at.is_not(None),
        StudyParticipant.client_info_captured_at < cutoff,
        *_study_conditions(StudyParticipant.study_id, study_id),
    ]
    matched = int(
        session.exec(
            select(func.count()).select_from(StudyParticipant).where(*conditions)
        ).one()
        or 0
    )
    if dry_run or matched == 0:
        return DatasetPurgeResult(matched=matched, affected=0)

    result = session.exec(
        update(StudyParticipant)
        .where(*conditions)
        .values(client_info=None, client_info_captured_at=None)
        .execution_options(synchronize_session=False)
    )
    affected = int(result.rowcount or 0)
    return DatasetPurgeResult(matched=matched, affected=affected)


def purge_auxiliary_data(
    session: Session,
    *,
    study: Study,
    datasets: Sequence[str],
    older_than_days: int,
    dry_run: bool = True,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Delete opted-in auxiliary data older than ``older_than_days``.

    The caller owns the session; a real run is committed here (and only here)
    when at least one dataset was requested.

    @param session Database session.
    @param study Study whose data is purged (never another study's rows).
    @param datasets Subset of ``AUXILIARY_DATASETS``.
    @param older_than_days Retention window; must be at least one day.
    @param dry_run When true, only count what a real run would affect.
    @param now Reference time, injectable for tests; defaults to UTC now.
    @returns A summary with the cutoff and per-dataset counts.
    @raises ValueError When the window or a dataset name is invalid.
    """
    if older_than_days < 1:
        raise ValueError("The retention window must be a positive number of days.")
    requested = _normalize_datasets(datasets)
    reference = now or utc_now()
    cutoff = reference - timedelta(days=older_than_days)

    summary: Dict[str, Any] = {
        "study_name_short": study.name_short,
        "older_than_days": older_than_days,
        "cutoff": cutoff.isoformat(),
        "dry_run": dry_run,
    }

    if DATASET_UX_EVENTS in requested:
        result = _purge_ux_events(
            session, cutoff=cutoff, study_id=study.id, dry_run=dry_run
        )
        summary[DATASET_UX_EVENTS] = {
            "matched": result.matched,
            "deleted": result.affected,
        }

    if DATASET_CLIENT_INFO in requested:
        result = _purge_client_info(
            session, cutoff=cutoff, study_id=study.id, dry_run=dry_run
        )
        summary[DATASET_CLIENT_INFO] = {
            "matched": result.matched,
            "cleared": result.affected,
        }

    if not dry_run:
        session.commit()

    return summary


def purge_ux_events(
    session: Session,
    *,
    study_id: Optional[int],
    older_than_days: int,
    dry_run: bool = True,
    now: Optional[datetime] = None,
) -> DatasetPurgeResult:
    """Age-based UX-event deletion for the server-wide CLI command.

    Unlike :func:`purge_auxiliary_data` this is scoped by event age and an
    optional study, not by browser snapshots. It commits a real run.
    """
    if older_than_days < 1:
        raise ValueError("The retention window must be a positive number of days.")
    reference = now or utc_now()
    cutoff = reference - timedelta(days=older_than_days)
    result = _purge_ux_events(
        session, cutoff=cutoff, study_id=study_id, dry_run=dry_run
    )
    if not dry_run:
        session.commit()
    return result
