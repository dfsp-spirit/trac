"""Age-based deletion of the opt-in auxiliary datasets."""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, func, select

os.environ.setdefault("TUD_DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("TUD_ALLOWED_ORIGINS", '["http://localhost:3000"]')

from trac_timeuse.data_retention import (  # noqa: E402
    AUXILIARY_DATASETS,
    purge_auxiliary_data,
    purge_ux_events,
)
from trac_timeuse.models import Study, StudyParticipant, UxEvent  # noqa: E402

NOW = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
OLD = NOW - timedelta(days=40)
RECENT = NOW - timedelta(days=5)


@pytest.fixture
def session():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)
    with Session(engine) as open_session:
        yield open_session


def _study(session: Session, name_short: str = "retention") -> Study:
    study = Study(
        name=f"Study {name_short}",
        name_short=name_short,
        allow_unlisted_participants=False,
        activities_json_url=f"db_blob://{name_short}/en",
        data_collection_start=datetime(2024, 1, 1, tzinfo=UTC),
        data_collection_end=datetime(2028, 1, 1, tzinfo=UTC),
    )
    session.add(study)
    session.commit()
    session.refresh(study)
    return study


def _ux_event(session: Session, study: Study, received_at: datetime) -> UxEvent:
    event = UxEvent(
        study_id=study.id,
        load_id="load-1",
        name="session.started",
        occurred_at=received_at,
        received_at=received_at,
    )
    session.add(event)
    session.commit()
    return event


def _participant(
    session: Session,
    study: Study,
    participant_id: str,
    captured_at: datetime | None,
    client_info: dict | None = None,
) -> StudyParticipant:
    row = StudyParticipant(
        study_id=study.id,
        participant_id=participant_id,
        client_info=client_info if client_info is not None else {"user_agent": "UA"},
        client_info_captured_at=captured_at,
    )
    session.add(row)
    session.commit()
    session.refresh(row)
    return row


def test_dry_run_counts_without_changing_anything(session):
    study = _study(session)
    _ux_event(session, study, OLD)
    _ux_event(session, study, RECENT)
    _participant(session, study, "old", OLD)
    _participant(session, study, "recent", RECENT)

    summary = purge_auxiliary_data(
        session,
        study=study,
        datasets=AUXILIARY_DATASETS,
        older_than_days=30,
        dry_run=True,
        now=NOW,
    )

    assert summary["dry_run"] is True
    assert summary["ux_events"] == {"matched": 1, "deleted": 0}
    assert summary["client_info"] == {"matched": 1, "cleared": 0}
    assert session.exec(select(func.count()).select_from(UxEvent)).one() == 2
    recent = session.exec(
        select(StudyParticipant).where(StudyParticipant.participant_id == "recent")
    ).one()
    assert recent.client_info is not None


def test_real_run_deletes_only_old_rows_of_the_selected_study(session):
    study = _study(session, "study_a")
    other = _study(session, "study_b")
    _ux_event(session, study, OLD)
    _ux_event(session, study, RECENT)
    _ux_event(session, other, OLD)
    old_participant = _participant(session, study, "old", OLD)
    recent_participant = _participant(session, study, "recent", RECENT)
    other_participant = _participant(session, other, "other", OLD)

    summary = purge_auxiliary_data(
        session,
        study=study,
        datasets=AUXILIARY_DATASETS,
        older_than_days=30,
        dry_run=False,
        now=NOW,
    )

    assert summary["ux_events"] == {"matched": 1, "deleted": 1}
    assert summary["client_info"] == {"matched": 1, "cleared": 1}

    session.expire_all()
    study_events = session.exec(
        select(UxEvent).where(UxEvent.study_id == study.id)
    ).all()
    assert [event.received_at.replace(tzinfo=UTC) for event in study_events] == [RECENT]
    assert (
        session.exec(
            select(func.count())
            .select_from(UxEvent)
            .where(UxEvent.study_id == other.id)
        ).one()
        == 1
    )

    old_row = session.get(StudyParticipant, old_participant.id)
    assert old_row.client_info is None
    assert old_row.client_info_captured_at is None
    recent_row = session.get(StudyParticipant, recent_participant.id)
    assert recent_row.client_info is not None
    assert recent_row.client_info_captured_at is not None
    other_row = session.get(StudyParticipant, other_participant.id)
    assert other_row.client_info is not None


def test_the_cutoff_is_exclusive(session):
    study = _study(session)
    cutoff = NOW - timedelta(days=30)
    _ux_event(session, study, cutoff)
    _ux_event(session, study, cutoff - timedelta(seconds=1))

    summary = purge_auxiliary_data(
        session,
        study=study,
        datasets=["ux_events"],
        older_than_days=30,
        dry_run=False,
        now=NOW,
    )

    assert summary["ux_events"] == {"matched": 1, "deleted": 1}
    remaining = session.exec(select(UxEvent)).all()
    assert len(remaining) == 1
    assert remaining[0].received_at.replace(tzinfo=UTC) == cutoff


def test_rows_without_a_capture_timestamp_are_left_alone(session):
    study = _study(session)
    _participant(session, study, "no-timestamp", None)

    summary = purge_auxiliary_data(
        session,
        study=study,
        datasets=["client_info"],
        older_than_days=30,
        dry_run=False,
        now=NOW,
    )

    assert summary["client_info"] == {"matched": 0, "cleared": 0}
    row = session.exec(
        select(StudyParticipant).where(
            StudyParticipant.participant_id == "no-timestamp"
        )
    ).one()
    assert row.client_info is not None


@pytest.mark.parametrize(
    "datasets, days",
    [
        (["ux_events"], 0),
        (["ux_events"], -5),
        ([], 30),
        (["unknown"], 30),
        (["ux_events", "unknown"], 30),
    ],
)
def test_invalid_requests_are_rejected(session, datasets, days):
    study = _study(session)
    with pytest.raises(ValueError):
        purge_auxiliary_data(
            session,
            study=study,
            datasets=datasets,
            older_than_days=days,
            dry_run=True,
            now=NOW,
        )


def test_the_global_ux_purge_covers_every_study(session):
    study_a = _study(session, "study_a")
    study_b = _study(session, "study_b")
    _ux_event(session, study_a, OLD)
    _ux_event(session, study_b, OLD)
    _ux_event(session, study_b, RECENT)

    result = purge_ux_events(
        session, study_id=None, older_than_days=30, dry_run=False, now=NOW
    )

    assert result.matched == 2
    assert result.affected == 2
    remaining = session.exec(select(UxEvent)).all()
    assert [event.received_at.replace(tzinfo=UTC) for event in remaining] == [RECENT]
