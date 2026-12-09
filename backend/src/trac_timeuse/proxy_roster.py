"""The KI's parent/child roster: read it, check it, apply it.

A proxy study has no way to add participants one by one - every participant is
either a parent or a child, and the link between them can only come from this
file (``dev_tools/plans/proxy_studies.md`` §6). The primary file is long-format,
one row per child:

    parent_id, subject_id, subject_name, latest_possible_submission_at

The twins short format (:func:`parse_twins_roster`) carries the same data with
both twins of one family on one row, for the institute that always recruits
twins: ``parent_uid, twin1_uid, twin1_firstname, twin2_uid, twin2_firstname,
latest_possible_submission_date``. Both layouts produce the same families and
are written by :func:`apply_proxy_roster`.

The names and the deadline arrive **in plain text** (decision 26,
2026-11-30); this module validates them with the app's own rules and seals them
for storage, so no plaintext name and no plaintext birth-derived date ever
reaches the database. A row that fails validation is an error for the whole
file, never a silently dropped child: the roster is a mailing list, and a
missing child means a family that cannot finish.

Nothing is deleted by an import. A child that disappears from a new upload is
unlinked (its link is cleared, its diary stays) and reported, because deleting
research data is an explicit admin action and not a side effect of fixing a typo.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Dict, List, Optional, Tuple

from sqlmodel import Session, select

from .display_names import InvalidDisplayNameError, validate_display_name
from .encrypted_fields import DecryptionError, decrypt_text, encrypt_text
from .models import Study, StudyParticipant
from .participant_identity import ParticipantIdentityMap
from .participant_ids import (
    InvalidSuppliedParticipantIdError,
    validate_supplied_participant_id,
)
from .utils import coerce_utc_aware
from .tabular_files import ParsedDelimitedFile, find_header

PARENT_COLUMN = "parent_id"
SUBJECT_COLUMN = "subject_id"
NAME_COLUMN = "subject_name"
DEADLINE_COLUMN = "latest_possible_submission_at"

#: The twins short format, one row per parent and the two twins, is the
#: institute's own layout: a file they export drops in unchanged.
TWINS_PARENT_COLUMN = "parent_uid"
TWINS_FIRST_ID_COLUMN = "twin1_uid"
TWINS_FIRST_NAME_COLUMN = "twin1_firstname"
TWINS_SECOND_ID_COLUMN = "twin2_uid"
TWINS_SECOND_NAME_COLUMN = "twin2_firstname"
TWINS_DEADLINE_COLUMN = "latest_possible_submission_date"

#: Every column of the twins format, in file order; the import report names them.
TWINS_COLUMNS: Tuple[str, ...] = (
    TWINS_PARENT_COLUMN,
    TWINS_FIRST_ID_COLUMN,
    TWINS_FIRST_NAME_COLUMN,
    TWINS_SECOND_ID_COLUMN,
    TWINS_SECOND_NAME_COLUMN,
    TWINS_DEADLINE_COLUMN,
)

#: How many offending lines an error message spells out before summarising.
MAX_REPORTED_ERRORS = 5

#: A deadline cell that names only a day; see :func:`_read_deadline`.
DATE_ONLY_DEADLINE = re.compile(r"\d{4}-\d{2}-\d{2}")


class ProxyRosterError(ValueError):
    """The roster cannot be applied as a whole.

    The message lists the first few offending lines and never contains a
    decrypted name or a token.
    """


@dataclass(frozen=True)
class RosterChild:
    #: The id from the institute's file. Stored as ``supplied_participant_id``;
    #: the app key is assigned in :func:`apply_proxy_roster`.
    supplied_participant_id: str
    #: The child's name, validated. Sealed in :func:`apply_proxy_roster`, where
    #: the child's app key (the AAD) is known.
    display_name: Optional[str]


@dataclass(frozen=True)
class RosterFamily:
    supplied_parent_id: str
    #: The deadline as parsed, for the window checks and the change comparison.
    deadline_at: Optional[datetime]
    children: List[RosterChild]


def parse_proxy_roster(
    parsed: ParsedDelimitedFile, study: Study
) -> Tuple[List[RosterFamily], List[str]]:
    """Validate a whole roster file.

    @param parsed The uploaded table, already decoded and split into rows.
    @param study The proxy study the roster belongs to (for the window check).
    @returns ``(families, warnings)`` - warnings are things an admin should see
        but that do not stop the import (a deadline in the past).
    @raises ProxyRosterError When any line is unusable. Nothing is returned in
        that case, so a bad file cannot be half-applied.
    """
    parent_header = find_header(parsed.headers, PARENT_COLUMN)
    subject_header = find_header(parsed.headers, SUBJECT_COLUMN)
    name_header = find_header(parsed.headers, NAME_COLUMN)
    deadline_header = find_header(parsed.headers, DEADLINE_COLUMN)

    errors: List[str] = []
    warnings: List[str] = []
    families: Dict[str, dict] = {}
    order: List[str] = []
    seen_children: set[str] = set()
    parent_ids: set[str] = set()

    for line_number, row in parsed.rows:
        parent_id = _read_id(
            row, parent_header, line_number, errors, study=study
        )
        subject_id = _read_id(
            row, subject_header, line_number, errors, study=study
        )
        if parent_id is None or subject_id is None:
            continue

        if parent_id == subject_id:
            errors.append(
                f"Line {line_number}: '{parent_id}' cannot be its own parent."
            )
            continue
        if subject_id in seen_children:
            errors.append(
                f"Line {line_number}: child '{subject_id}' appears more than once."
            )
            continue
        seen_children.add(subject_id)

        name = _read_name(row.get(name_header, ""), line_number, errors)
        deadline = _read_deadline(row.get(deadline_header, ""), line_number, errors)
        if deadline is False:
            continue

        family = families.get(parent_id)
        if family is None:
            family = {"deadline": deadline, "children": []}
            families[parent_id] = family
            order.append(parent_id)
            parent_ids.add(parent_id)
        elif family["deadline"] != deadline:
            errors.append(
                f"Line {line_number}: parent '{parent_id}' has two different "
                "deadlines in this file."
            )
            continue

        family["children"].append(
            RosterChild(
                supplied_participant_id=subject_id,
                display_name=name,
            )
        )

    # A parent in one row must not be a child in another.
    both = sorted(parent_ids & seen_children)
    if both:
        errors.append(
            "These ids are a parent in one row and a child in another: "
            + ", ".join(f"'{value}'" for value in both)
        )

    if errors:
        raise ProxyRosterError(_summarize(errors))

    result: List[RosterFamily] = []
    for parent_id in order:
        family = families[parent_id]
        deadline = family["deadline"]
        _check_deadline_window(study, parent_id, deadline, warnings)
        result.append(
            RosterFamily(
                supplied_parent_id=parent_id,
                deadline_at=deadline,
                children=family["children"],
            )
        )
    return result, warnings


def parse_twins_roster(
    parsed: ParsedDelimitedFile, study: Study
) -> Tuple[List[RosterFamily], List[str]]:
    """Validate a twins short-format roster: one row per parent and two twins.

    Same contract as :func:`parse_proxy_roster` - whole file or nothing - for the
    institute's own layout, which puts both twins of a family on one row:
    ``parent_uid``, ``twin1_uid``, ``twin1_firstname``, ``twin2_uid``,
    ``twin2_firstname`` and ``latest_possible_submission_date``. Row order is
    questionnaire order, twin 1 before twin 2.

    A family with more (or fewer) than two children cannot be expressed here and
    is refused by name rather than silently dropped; the long format covers it.

    @param parsed The uploaded table, already decoded and split into rows.
    @param study The proxy study the roster belongs to (for the window check).
    @returns ``(families, warnings)``, like :func:`parse_proxy_roster`.
    @raises ProxyRosterError When any line is unusable.
    """
    parent_header = find_header(parsed.headers, TWINS_PARENT_COLUMN)
    first_id_header = find_header(parsed.headers, TWINS_FIRST_ID_COLUMN)
    first_name_header = find_header(parsed.headers, TWINS_FIRST_NAME_COLUMN)
    second_id_header = find_header(parsed.headers, TWINS_SECOND_ID_COLUMN)
    second_name_header = find_header(parsed.headers, TWINS_SECOND_NAME_COLUMN)
    deadline_header = find_header(parsed.headers, TWINS_DEADLINE_COLUMN)

    errors: List[str] = []
    warnings: List[str] = []
    families: List[RosterFamily] = []
    seen_parents: set[str] = set()
    seen_children: set[str] = set()

    for line_number, row in parsed.rows:
        first_cell = (row.get(first_id_header) or "").strip()
        second_cell = (row.get(second_id_header) or "").strip()
        if not first_cell or not second_cell:
            errors.append(
                f"Line {line_number}: both twin ids are required. The short "
                "format cannot express a family with one child; upload that "
                "family in the long format."
            )
            continue

        parent_id = _read_id(row, parent_header, line_number, errors, study=study)
        first_id = _read_id(row, first_id_header, line_number, errors, study=study)
        second_id = _read_id(row, second_id_header, line_number, errors, study=study)
        if parent_id is None or first_id is None or second_id is None:
            continue

        if parent_id in (first_id, second_id):
            errors.append(
                f"Line {line_number}: '{parent_id}' cannot be its own parent."
            )
            continue
        if first_id == second_id:
            errors.append(
                f"Line {line_number}: twin '{first_id}' is listed twice in one row."
            )
            continue
        if parent_id in seen_parents:
            errors.append(
                f"Line {line_number}: parent '{parent_id}' appears more than once. "
                "The short format has one row per family; use the long format "
                "for a family with more than two children."
            )
            continue
        duplicate = next(
            (
                child_id
                for child_id in (first_id, second_id)
                if child_id in seen_children
            ),
            None,
        )
        if duplicate is not None:
            errors.append(
                f"Line {line_number}: child '{duplicate}' appears more than once."
            )
            continue
        seen_parents.add(parent_id)
        seen_children.update((first_id, second_id))

        first_name = _read_name(
            row.get(first_name_header, ""), line_number, errors
        )
        second_name = _read_name(
            row.get(second_name_header, ""), line_number, errors
        )
        deadline = _read_deadline(row.get(deadline_header, ""), line_number, errors)
        if deadline is False:
            continue

        families.append(
            RosterFamily(
                supplied_parent_id=parent_id,
                deadline_at=deadline,
                children=[
                    RosterChild(
                        supplied_participant_id=first_id, display_name=first_name
                    ),
                    RosterChild(
                        supplied_participant_id=second_id, display_name=second_name
                    ),
                ],
            )
        )

    both = sorted(seen_parents & seen_children)
    if both:
        errors.append(
            "These ids are a parent in one row and a child in another: "
            + ", ".join(f"'{value}'" for value in both)
        )

    if errors:
        raise ProxyRosterError(_summarize(errors))

    for family in families:
        _check_deadline_window(
            study, family.supplied_parent_id, family.deadline_at, warnings
        )
    return families, warnings


def apply_proxy_roster(
    session: Session,
    study: Study,
    families: List[RosterFamily],
    *,
    dry_run: bool = False,
) -> Dict[str, int]:
    """Write the roster: parent rows, child rows and their links.

    Idempotent by construction: rows are looked up by
    ``(study, supplied_participant_id)`` and updated, so re-uploading a
    corrected file is how a typo is fixed and an existing alias survives.
    Sealing happens here, not in :func:`parse_proxy_roster`, because the AAD is
    the participant's app key - an alias under the default policy.

    @returns Counts so the admin sees what happened.
    """
    summary = {
        "families": len(families),
        "parents_created": 0,
        "children_created": 0,
        "children_updated": 0,
        "children_unlinked": 0,
    }
    identities = ParticipantIdentityMap(session, study)

    for family in families:
        supplied_parent_id = family.supplied_parent_id
        parent_participant_id = identities.participant_id_for(supplied_parent_id)
        deadline_encoded = (
            encrypt_text(family.deadline_at.isoformat(), aad=parent_participant_id)
            if family.deadline_at is not None
            else None
        )
        parent = identities.existing_row(supplied_parent_id)
        if parent is None:
            summary["parents_created"] += 1
            parent = StudyParticipant(
                study_id=study.id,
                participant_id=parent_participant_id,
                supplied_participant_id=supplied_parent_id,
                proxy_deadline_at_encrypted=deadline_encoded,
            )
            identities.register_row(parent)
            if not dry_run:
                session.add(parent)
                # The child rows point at the parent through the composite FK,
                # so the parent has to exist before they are written.
                session.flush()
        elif _stored_deadline(parent) != family.deadline_at and not dry_run:
            # Compared on the decrypted instant, not on the token: a re-encrypted
            # value differs every time, so comparing ciphertext would rewrite the
            # row on every upload and report a change that did not happen.
            parent.proxy_deadline_at_encrypted = deadline_encoded
            session.add(parent)

        kept: set[str] = set()
        for child in family.children:
            child_participant_id = identities.participant_id_for(
                child.supplied_participant_id
            )
            kept.add(child_participant_id)
            name_encoded = (
                encrypt_text(child.display_name, aad=child_participant_id)
                if child.display_name
                else None
            )
            existing = identities.existing_row(child.supplied_participant_id)
            if existing is None:
                summary["children_created"] += 1
                row = StudyParticipant(
                    study_id=study.id,
                    participant_id=child_participant_id,
                    supplied_participant_id=child.supplied_participant_id,
                    proxy_participant_id=parent_participant_id,
                    subject_name_encrypted=name_encoded,
                    display_name=None,
                )
                identities.register_row(row)
                if dry_run:
                    continue
                session.add(row)
                continue

            stored_name = _stored_name(existing)
            name_changed = stored_name != child.display_name
            link_changed = existing.proxy_participant_id != parent_participant_id
            if name_changed or link_changed:
                summary["children_updated"] += 1
            if not dry_run and (name_changed or link_changed):
                existing.proxy_participant_id = parent_participant_id
                if name_changed:
                    existing.subject_name_encrypted = name_encoded
                session.add(existing)

        # A child that left the file keeps its row and its diary; only the link
        # goes, so the family does not silently keep filling in a questionnaire
        # that the KI withdrew.
        for orphan in _children_of(session, study, parent_participant_id):
            if orphan.participant_id in kept:
                continue
            summary["children_unlinked"] += 1
            if not dry_run:
                orphan.proxy_participant_id = None
                session.add(orphan)

    return summary


def _summarize(errors: List[str]) -> str:
    shown = "; ".join(errors[:MAX_REPORTED_ERRORS])
    hidden = len(errors) - MAX_REPORTED_ERRORS
    if hidden > 0:
        shown += f"; and {hidden} more"
    return f"Nothing was imported. {shown}"


def _read_id(
    row: Dict[str, str],
    header: str,
    line_number: int,
    errors: List[str],
    *,
    study: Study,
) -> Optional[str]:
    try:
        return validate_supplied_participant_id(
            row.get(header, ""),
            policy=study.participant_id_policy,
            source=f"line {line_number} {header}",
        )
    except InvalidSuppliedParticipantIdError as error:
        errors.append(f"Line {line_number}: {error}")
        return None


def _read_name(raw: str, line_number: int, errors: List[str]) -> Optional[str]:
    """Validate the plaintext name; the sealed form is built once the row is known."""
    cell = (raw or "").strip()
    if not cell:
        return None
    try:
        return validate_display_name(cell, source=f"line {line_number} name")
    except InvalidDisplayNameError as error:
        errors.append(f"Line {line_number}: {error}")
        return None


def _read_deadline(raw: str, line_number: int, errors: List[str]):
    """Return the instant, None when empty, or False when the cell is unusable.

    Two shapes are accepted: a full ISO 8601 instant, and a bare ``YYYY-MM-DD``
    date. The date is how a KI usually states a cut-off ("the child is 18 on
    that day"), so it means the end of that day, not its midnight: the last
    second of the date in UTC.
    """
    cell = (raw or "").strip()
    if not cell:
        return None
    if DATE_ONLY_DEADLINE.fullmatch(cell):
        try:
            day = date.fromisoformat(cell)
        except ValueError:
            pass
        else:
            return datetime(
                day.year, day.month, day.day, 23, 59, 59, tzinfo=timezone.utc
            )
    try:
        parsed = datetime.fromisoformat(cell)
    except ValueError:
        errors.append(
            f"Line {line_number}: the deadline is not an ISO 8601 instant "
            "('2026-10-27T14:30:00+02:00') or a date ('2026-10-27')."
        )
        return False
    if parsed.tzinfo is None:
        # App-wide convention, same as data_collection_start/end: no offset means
        # UTC, never local time.
        return parsed.replace(tzinfo=timezone.utc)
    return parsed


def _check_deadline_window(
    study: Study, parent_id: str, deadline: Optional[datetime], warnings: List[str]
) -> None:
    if deadline is None:
        return
    if deadline > coerce_utc_aware(study.data_collection_end):
        warnings.append(
            f"Parent '{parent_id}': the deadline is after the study's "
            "data_collection_end, so the family cannot use the extra time."
        )
    if deadline <= datetime.now(timezone.utc):
        warnings.append(f"Parent '{parent_id}': the deadline is already in the past.")


def _stored_deadline(parent: StudyParticipant) -> Optional[datetime]:
    """The parent's deadline, decrypted, or None when there is none.

    An unreadable token means the stored value cannot be compared, so it is
    treated as "different" and the upload rewrites it - the next upload is how a
    lost key is repaired, and refusing to import would block that repair.
    """
    token = parent.proxy_deadline_at_encrypted
    if not token:
        return None
    try:
        plaintext = decrypt_text(token, aad=parent.participant_id)
    except DecryptionError:
        return None
    if not plaintext:
        return None
    try:
        parsed = datetime.fromisoformat(plaintext)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _stored_name(participant: StudyParticipant) -> Optional[str]:
    """The child's name, decrypted, or None when it is empty/unreadable."""
    token = participant.subject_name_encrypted
    if not token:
        return participant.display_name
    try:
        return decrypt_text(token, aad=participant.participant_id)
    except DecryptionError:
        return None


def _children_of(
    session: Session, study: Study, parent_id: str
) -> List[StudyParticipant]:
    return list(
        session.exec(
            select(StudyParticipant).where(
                StudyParticipant.study_id == study.id,
                StudyParticipant.proxy_participant_id == parent_id,
            )
        ).all()
    )
