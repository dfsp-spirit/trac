"""Assigning app keys to supplied ids, and the policy immutability rule."""

import os
from datetime import UTC, datetime

import pytest
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

os.environ.setdefault("TUD_DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("TUD_ALLOWED_ORIGINS", '["http://localhost:3000"]')

from o_timeusediary_backend.models import Study, StudyParticipant  # noqa: E402
from o_timeusediary_backend.participant_identity import (  # noqa: E402
    ParticipantIdentityError,
    ParticipantIdentityMap,
    ensure_policy_can_change,
)
from o_timeusediary_backend.participant_ids import (  # noqa: E402
    PARTICIPANT_ALIAS_LENGTH,
    PARTICIPANT_ID_POLICY_ALIAS,
    PARTICIPANT_ID_POLICY_AS_SUPPLIED,
)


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


def _study(session, policy, name_short="identity"):
    study = Study(
        name="Identity Study",
        name_short=name_short,
        participant_id_policy=policy,
        activities_json_url=f"db_blob://{name_short}/en",
        data_collection_start=datetime(2024, 1, 1, tzinfo=UTC),
        data_collection_end=datetime(2028, 1, 1, tzinfo=UTC),
    )
    session.add(study)
    session.commit()
    session.refresh(study)
    return study


def test_alias_policy_generates_a_random_app_key(session):
    study = _study(session, PARTICIPANT_ID_POLICY_ALIAS)
    identities = ParticipantIdentityMap(session, study)

    participant_id = identities.participant_id_for("institute-1")

    assert participant_id != "institute-1"
    assert len(participant_id) == PARTICIPANT_ALIAS_LENGTH
    # Asking again in the same batch returns the reserved key.
    assert identities.participant_id_for("institute-1") == participant_id


def test_as_supplied_uses_the_supplied_id(session):
    study = _study(session, PARTICIPANT_ID_POLICY_AS_SUPPLIED)
    identities = ParticipantIdentityMap(session, study)

    assert identities.participant_id_for("institute-1") == "institute-1"


def test_an_existing_row_is_reused_by_supplied_id(session):
    study = _study(session, PARTICIPANT_ID_POLICY_ALIAS)
    session.add(
        StudyParticipant(
            study_id=study.id,
            participant_id="stable_alias",
            supplied_participant_id="institute-1",
        )
    )
    session.commit()

    identities = ParticipantIdentityMap(session, study)
    assert identities.participant_id_for("institute-1") == "stable_alias"


def test_a_legacy_row_without_a_supplied_id_is_adopted(session):
    study = _study(session, PARTICIPANT_ID_POLICY_AS_SUPPLIED)
    session.add(StudyParticipant(study_id=study.id, participant_id="old_row"))
    session.commit()

    identities = ParticipantIdentityMap(session, study)
    row = identities.existing_row("old_row")

    assert row is not None
    assert row.supplied_participant_id == "old_row"


def test_reserve_refuses_a_key_used_twice_in_the_import(session):
    study = _study(session, PARTICIPANT_ID_POLICY_ALIAS)
    identities = ParticipantIdentityMap(session, study)
    identities.reserve_participant_id("a", "alias_1")

    with pytest.raises(ParticipantIdentityError):
        identities.reserve_participant_id("b", "alias_1")


def test_policy_cannot_change_once_a_participant_exists(session):
    study = _study(session, PARTICIPANT_ID_POLICY_AS_SUPPLIED)
    ensure_policy_can_change(session, study, PARTICIPANT_ID_POLICY_ALIAS)

    session.add(StudyParticipant(study_id=study.id, participant_id="p1"))
    session.commit()

    with pytest.raises(ParticipantIdentityError):
        ensure_policy_can_change(session, study, PARTICIPANT_ID_POLICY_ALIAS)
