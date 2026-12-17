import hashlib
import logging
import os
from datetime import UTC, datetime

import pytest
from fastapi import HTTPException

os.environ.setdefault("TUD_DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("TUD_ALLOWED_ORIGINS", '["http://localhost:3000"]')

from sqlmodel import Session, SQLModel, create_engine
from starlette.requests import Request

from trac_timeuse import api
from trac_timeuse.api_deps.participant_context import ParticipantContext
from trac_timeuse.models import (
    Study,
    StudyExternalTask,
    StudyExternalTaskAssignment,
    StudyParticipant,
)


def _session() -> Session:
    engine = create_engine("sqlite:///:memory:")
    SQLModel.metadata.create_all(engine)
    return Session(engine)


def _study_with_assignment(
    session: Session, *, token: str = "tok-abc"
) -> tuple[Study, StudyParticipant]:
    study = Study(
        name="Pilot",
        name_short="pilot",
        allow_unlisted_participants=False,
        activities_json_url="db_blob://pilot/en",
        data_collection_start=datetime(2024, 1, 1, tzinfo=UTC),
        data_collection_end=datetime(2028, 1, 1, tzinfo=UTC),
    )
    session.add(study)
    session.commit()
    session.refresh(study)

    participant = StudyParticipant(study_id=study.id, participant_id="p1")
    session.add(participant)
    task = StudyExternalTask(
        study_id=study.id,
        task_key="lebensgewohnheiten",
        name="Lebensgewohnheiten",
        url="https://survey.example.org/f/1?token={token}&pid={participant_id}",
        confirmation_type="callback",
        tokens=[token],
    )
    session.add(task)
    session.commit()
    session.refresh(task)

    session.add(
        StudyExternalTaskAssignment(
            external_task_id=task.id,
            participant_id="p1",
            assigned_token=token,
        )
    )
    session.commit()
    return study, participant


def _request() -> Request:
    headers = [
        (b"user-agent", b"pilot-browser/1.0"),
        (b"referer", b"https://survey.example.org/f/1"),
    ]
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/studies/pilot/participants/p1/external-tasks/confirm",
        "headers": headers,
        "client": ("203.0.113.7", 5000),
        "query_string": b"",
        "scheme": "http",
        "server": ("timeuse.example.org", 443),
    }
    return Request(scope)


def _callback_lines(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        record.getMessage()
        for record in caplog.records
        if record.name == api.logger.name
        and record.getMessage().startswith("external_task_callback ")
    ]


def test_successful_callback_is_logged_without_the_raw_token(caplog):
    with _session() as session:
        study, participant = _study_with_assignment(session)
        context = ParticipantContext(
            study=study, participant_id="p1", study_participant=participant
        )

        with caplog.at_level(logging.INFO, logger=api.logger.name):
            result = api.confirm_external_task_callback(
                request=_request(),
                study_name_short=study.name_short,
                participant_id="p1",
                payload=api.ConfirmExternalTaskCallbackPayload(
                    task_key="lebensgewohnheiten", assigned_token="tok-abc"
                ),
                session=session,
                context=context,
                participant_session=None,
            )

        assert result["is_confirmed"] is True
        lines = _callback_lines(caplog)
        assert len(lines) == 1
        line = lines[0]
        assert "success=True" in line
        assert "reason=confirmed" in line
        assert "status=200" in line
        assert (
            f"token_hash={hashlib.sha256(b'tok-abc').hexdigest()}" in line
        )
        assert "tok-abc" not in line


def test_wrong_token_callback_logs_the_failure_and_stays_unconfirmed(caplog):
    with _session() as session:
        study, participant = _study_with_assignment(session)
        context = ParticipantContext(
            study=study, participant_id="p1", study_participant=participant
        )

        with caplog.at_level(logging.INFO, logger=api.logger.name):
            with pytest.raises(HTTPException) as error:
                api.confirm_external_task_callback(
                    request=_request(),
                    study_name_short=study.name_short,
                    participant_id="p1",
                    payload=api.ConfirmExternalTaskCallbackPayload(
                        task_key="lebensgewohnheiten", assigned_token="wrong-token"
                    ),
                    session=session,
                    context=context,
                    participant_session=None,
                )

        assert error.value.status_code == 404
        lines = _callback_lines(caplog)
        assert len(lines) == 1
        line = lines[0]
        assert "success=False" in line
        assert "reason=assignment_not_found" in line
        assert "status=404" in line
        assert "wrong-token" not in line
