"""Assigning the two participant identities (``proxy_studies.md`` §7a).

``study_participants`` stores an app key (``participant_id``) and, under the
``alias`` policy, the id the study setup supplied. Every entry path that creates
a participant - proxy roster, self-report upload, config seeding and the admin
paste box - goes through :class:`ParticipantIdentityMap`, so the policy cannot
drift between them.

The map is also what makes re-uploads idempotent: a supplied id that already
has a row resolves to that row's app key, so the alias (and every invitation
link and AAD-bound ciphertext built on it) survives a corrected file.
"""

from __future__ import annotations

from typing import Dict, Optional

from sqlmodel import Session, select

from .models import Study, StudyParticipant
from .participant_ids import (
    PARTICIPANT_ID_POLICY_AS_SUPPLIED,
    PARTICIPANT_ID_POLICIES,
    generate_unique_participant_alias,
)


class ParticipantIdentityError(ValueError):
    """The requested identity assignment cannot be applied."""


def validate_participant_id_policy(value: str, *, study_name_short: str) -> str:
    """Return ``value`` when it is a known policy, or raise."""
    if value not in PARTICIPANT_ID_POLICIES:
        raise ParticipantIdentityError(
            f"Study '{study_name_short}': participant_id_policy must be one of "
            f"{list(PARTICIPANT_ID_POLICIES)}, got '{value}'."
        )
    return value


def study_has_participants(session: Session, study: Study) -> bool:
    """Whether any participant row exists for ``study``."""
    return (
        session.exec(
            select(StudyParticipant.id)
            .where(StudyParticipant.study_id == study.id)
            .limit(1)
        ).first()
        is not None
    )


def ensure_policy_can_change(
    session: Session, study: Study, requested_policy: str
) -> None:
    """Refuse a policy change once the study has participants.

    Flipping it would invalidate every mailed link and, under ``alias``, orphan
    AAD-bound ciphertext. A manual database edit is the unsupported escape
    hatch and has to re-encrypt as well.
    """
    if requested_policy == study.participant_id_policy:
        return
    if study_has_participants(session, study):
        raise ParticipantIdentityError(
            f"Study '{study.name_short}': participant_id_policy cannot change "
            f"from '{study.participant_id_policy}' to '{requested_policy}' "
            "because the study already has participants."
        )


class ParticipantIdentityMap:
    """Resolve supplied ids to app keys for one study, in one batch.

    Loads the existing rows once, then hands out aliases for supplied ids that
    are new to this import. Reserved aliases are tracked, so asking twice for
    the same supplied id in one batch returns the same app key.
    """

    def __init__(self, session: Session, study: Study) -> None:
        self.study = study
        self.policy = study.participant_id_policy
        rows = session.exec(
            select(StudyParticipant)
            .where(StudyParticipant.study_id == study.id)
            .order_by(StudyParticipant.id)
        ).all()
        self.rows_by_supplied: Dict[str, StudyParticipant] = {
            row.supplied_participant_id: row
            for row in rows
            if row.supplied_participant_id
        }
        self.rows_by_participant: Dict[str, StudyParticipant] = {
            row.participant_id: row for row in rows
        }
        self._used = set(self.rows_by_participant)
        self._reserved: Dict[str, str] = {}

    def existing_row(self, supplied_id: str) -> Optional[StudyParticipant]:
        row = self.rows_by_supplied.get(supplied_id)
        if row is not None:
            return row
        # Test fixtures and rows created before migration 0030 may have only
        # the app key. If it equals the supplied id, adopt it instead of
        # creating a second row for the same person.
        legacy = self.rows_by_participant.get(supplied_id)
        if legacy is not None and legacy.supplied_participant_id is None:
            legacy.supplied_participant_id = supplied_id
            self.rows_by_supplied[supplied_id] = legacy
            return legacy
        return None

    def participant_id_for(self, supplied_id: str) -> str:
        """Return the app key for ``supplied_id``, reserving one when new."""
        existing = self.rows_by_supplied.get(supplied_id)
        if existing is not None:
            return existing.participant_id
        reserved = self._reserved.get(supplied_id)
        if reserved is not None:
            return reserved

        if self.policy == PARTICIPANT_ID_POLICY_AS_SUPPLIED:
            candidate = supplied_id
            if candidate in self._used:
                raise ParticipantIdentityError(
                    f"Study '{self.study.name_short}': supplied id "
                    f"'{supplied_id}' would collide with an existing "
                    "participant id under the as_supplied policy."
                )
        else:
            candidate = generate_unique_participant_alias(self._used)

        self._used.add(candidate)
        self._reserved[supplied_id] = candidate
        return candidate

    def reserve_participant_id(self, supplied_id: str, participant_id: str) -> str:
        """Reserve an explicit app key from a runtime-config backup."""
        existing = self.rows_by_supplied.get(supplied_id)
        if existing is not None and existing.participant_id != participant_id:
            raise ParticipantIdentityError(
                f"Study '{self.study.name_short}': supplied id "
                f"'{supplied_id}' is already bound to another app key."
            )
        reserved = self._reserved.get(supplied_id)
        if reserved is not None and reserved != participant_id:
            raise ParticipantIdentityError(
                f"Study '{self.study.name_short}': supplied id "
                f"'{supplied_id}' is bound to two app keys in the import."
            )
        if participant_id in self._used and reserved is None:
            raise ParticipantIdentityError(
                f"Study '{self.study.name_short}': app key '{participant_id}' "
                "is used twice in the import."
            )
        self._used.add(participant_id)
        self._reserved[supplied_id] = participant_id
        return participant_id

    def register_row(self, row: StudyParticipant) -> None:
        """Record a row added during the batch so later lookups see it."""
        if row.supplied_participant_id:
            self.rows_by_supplied[row.supplied_participant_id] = row
        self.rows_by_participant[row.participant_id] = row
        self._used.add(row.participant_id)
