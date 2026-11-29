import os

os.environ.setdefault("TUD_DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("TUD_ALLOWED_ORIGINS", '["http://localhost:3000"]')

from datetime import UTC, datetime

from sqlmodel import Session, SQLModel, create_engine, select

from o_timeusediary_backend import api
from o_timeusediary_backend.models import (
    Study,
    StudyExternalTask,
    StudyExternalTaskAssignment,
)


def _session() -> Session:
    engine = create_engine("sqlite:///:memory:")
    SQLModel.metadata.create_all(engine)
    return Session(engine)


def _study_with_task(
    session: Session, tokens: list[str]
) -> tuple[Study, StudyExternalTask]:
    study = Study(
        name="Proxy",
        name_short="proxy",
        report_mode="proxy",
        allow_unlisted_participants=False,
        activities_json_url="db_blob://proxy/en",
        data_collection_start=datetime(2024, 1, 1, tzinfo=UTC),
        data_collection_end=datetime(2028, 1, 1, tzinfo=UTC),
    )
    session.add(study)
    session.commit()
    session.refresh(study)
    task = StudyExternalTask(
        study_id=study.id,
        task_key="survey",
        name="Survey",
        url="https://example.org/s",
        confirmation_type="callback",
        tokens=tokens,
    )
    session.add(task)
    session.commit()
    session.refresh(task)
    return study, task


def _assignment(
    session: Session, task_id: int, participant_id: str
) -> StudyExternalTaskAssignment | None:
    return session.exec(
        select(StudyExternalTaskAssignment).where(
            StudyExternalTaskAssignment.external_task_id == task_id,
            StudyExternalTaskAssignment.participant_id == participant_id,
        )
    ).first()


def test_proxy_reseed_assigns_only_the_requested_parent():
    with _session() as session:
        study, task = _study_with_task(session, ["tok-p1", "tok-p2"])
        session.add(
            StudyExternalTaskAssignment(
                external_task_id=task.id,
                participant_id="p1",
                assigned_token="tok-p1",
            )
        )
        session.commit()

        created = api._ensure_external_task_assignments_for_participant(
            session, study, "p2"
        )
        session.commit()

        assert created == 1
        assert _assignment(session, task.id, "p1").assigned_token == "tok-p1"
        assert _assignment(session, task.id, "p2").assigned_token == "tok-p2"


def test_proxy_reseed_is_idempotent():
    with _session() as session:
        study, task = _study_with_task(session, ["tok-p1", "tok-p2"])

        first = api._ensure_external_task_assignments_for_participant(
            session, study, "p1"
        )
        session.commit()
        second = api._ensure_external_task_assignments_for_participant(
            session, study, "p1"
        )
        session.commit()

        assert first == 1
        assert second == 0
        assert _assignment(session, task.id, "p1").assigned_token == "tok-p1"


def test_proxy_reseed_never_steals_an_assigned_token():
    """A partial pool leaves the parent without an assignment, not with p1's."""
    with _session() as session:
        study, task = _study_with_task(session, ["tok-p1"])
        session.add(
            StudyExternalTaskAssignment(
                external_task_id=task.id,
                participant_id="p1",
                assigned_token="tok-p1",
            )
        )
        session.commit()

        created = api._ensure_external_task_assignments_for_participant(
            session, study, "p2"
        )
        session.commit()

        assert created == 0
        assert _assignment(session, task.id, "p2") is None
        assert _assignment(session, task.id, "p1").assigned_token == "tok-p1"
