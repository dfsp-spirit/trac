"""What a participant id may look like - the single source of truth.

A participant id identifies a participant within one study and is also the
credential carried in an invitation link, so it ends up in URLs, CSV and TSV
files. Studies are independent: the same id in another study is a different
participant, and nothing links the two. The
rule lives here and nowhere else; every boundary that creates or accepts an id
(admin paste box, file upload, study config import, CLI import, participant
frontends) calls into this module instead of writing its own check.

Allowed are ASCII letters, digits, ``_`` and ``-``, between 1 and
``PARTICIPANT_ID_MAX_LENGTH`` characters. The underscore and dash are not
decoration: the roster fixtures (``diary_01``) and the admin placeholder
(``participant_001``) use them, and both are safe in a URL, in CSV and in TSV
without escaping.

The participant frontend generates 25-character random ids for open studies over
that full alphabet (about 150 bits), because the id is the participant's only
credential in a shared link. A closed study has a ``participant_id_policy``:
``alias`` (default) generates the same kind of random app key for every supplied
id, so the supplied id never reaches a URL; ``as_supplied`` uses the supplied id
as the token, and then it must follow the rule above and be unpredictable - a
short or predictable id is a guessable login.
"""

from __future__ import annotations

import re
import secrets
from typing import Any, Iterable, List, Optional, Sequence

PARTICIPANT_ID_PATTERN = r"[A-Za-z0-9_-]+"
PARTICIPANT_ID_MAX_LENGTH = 100

# Rendered into the admin UI so the hint cannot drift from the rule.
PARTICIPANT_ID_RULE_TEXT = (
    "Allowed are ASCII letters, digits, '_' and '-', "
    f"at most {PARTICIPANT_ID_MAX_LENGTH} characters."
)

# How many offending values an error message spells out before summarising.
MAX_REPORTED_INVALID_IDS = 5

_ID_RE = re.compile(PARTICIPANT_ID_PATTERN)


class InvalidParticipantIdError(ValueError):
    """One or more participant ids do not follow the shared rule."""

    def __init__(
        self, invalid: Sequence[str], *, source: str = "participant ids"
    ) -> None:
        self.invalid = list(invalid)
        super().__init__(_build_message(self.invalid, source))


def _build_message(invalid: Sequence[str], source: str) -> str:
    shown = ", ".join(
        f"'{value}' ({_problem(value)})" for value in invalid[:MAX_REPORTED_INVALID_IDS]
    )
    hidden = len(invalid) - MAX_REPORTED_INVALID_IDS
    if hidden > 0:
        shown += f" and {hidden} more"
    return f"Invalid {source}: {shown}. {PARTICIPANT_ID_RULE_TEXT}"


def _problem(value: str) -> str:
    if not value:
        return "empty"
    if len(value) > PARTICIPANT_ID_MAX_LENGTH:
        return f"longer than {PARTICIPANT_ID_MAX_LENGTH} characters"
    return "contains characters other than letters, digits, '_' and '-'"


def is_valid_participant_id(value: Any) -> bool:
    """Whether ``value`` is already a normalized, valid participant id."""
    return (
        isinstance(value, str)
        and len(value) <= PARTICIPANT_ID_MAX_LENGTH
        and _ID_RE.fullmatch(value) is not None
    )


def normalize_participant_id(raw: Any) -> Optional[str]:
    """Strip ``raw`` and return it, or None when nothing remains.

    Does not validate: callers that persist the value must use
    :func:`validate_participant_id` or :func:`normalize_participant_ids`.
    """
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    return text or None


def validate_participant_id(raw: Any, *, source: str = "participant id") -> str:
    """Return the stripped id.

    @param raw Value to check, typically from a request or a file.
    @param source What to name in the error message.
    @returns The id without surrounding whitespace.
    @raises InvalidParticipantIdError When the id breaks the rule.
    """
    text = normalize_participant_id(raw) or ""
    if not is_valid_participant_id(text):
        raise InvalidParticipantIdError([text], source=source)
    return text


def normalize_participant_ids(
    raw_ids: Iterable[Any],
    *,
    source: str = "participant ids",
    reject_blank: bool = False,
) -> List[str]:
    """Strip, validate and de-duplicate ids, keeping the first occurrence order.

    @param raw_ids Values to normalize.
    @param source What to name in the error message.
    @param reject_blank When true, an empty value is an error instead of being
        skipped. Use it for authored input (study configs), where a blank entry
        is a mistake, and not for pasted lists, where blank lines are just
        separators.
    @returns The valid ids, each appearing once.
    @raises InvalidParticipantIdError When any value breaks the rule; no value
        is returned in that case, so callers cannot partially apply a bad list.
    """
    normalized: List[str] = []
    invalid: List[str] = []
    seen: set[str] = set()

    for raw in raw_ids:
        text = normalize_participant_id(raw) or ""
        if not text:
            if reject_blank:
                invalid.append(text)
            continue
        if not is_valid_participant_id(text):
            invalid.append(text)
            continue
        if text in seen:
            continue
        seen.add(text)
        normalized.append(text)

    if invalid:
        raise InvalidParticipantIdError(invalid, source=source)
    return normalized


# --- Participant identity policy (dev_tools/plans/proxy_studies.md §7a) -----

#: The app key is a freshly generated alias; the id from study setup is kept as
#: ``supplied_participant_id``.
PARTICIPANT_ID_POLICY_ALIAS = "alias"
#: The supplied id is used directly as the app key and as the URL token.
PARTICIPANT_ID_POLICY_AS_SUPPLIED = "as_supplied"
PARTICIPANT_ID_POLICIES = (
    PARTICIPANT_ID_POLICY_ALIAS,
    PARTICIPANT_ID_POLICY_AS_SUPPLIED,
)
#: New studies default to the safe mode; a study that needs its own ids in URLs
#: sets ``as_supplied`` explicitly.
PARTICIPANT_ID_POLICY_DEFAULT = PARTICIPANT_ID_POLICY_ALIAS

#: How long a generated alias is. Same alphabet and length as the browser
#: generator in ``frontend/src/js/domain/participantId.js``: 25 characters over
#: 64 symbols is about 150 bits, enough that a closed-study link cannot be
#: guessed by walking the id space.
PARTICIPANT_ALIAS_LENGTH = 25
PARTICIPANT_ALIAS_ALPHABET = (
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-"
)

#: A supplied id is data, not a URL token. Under ``alias`` it only has to be
#: storable and recognisable: trimmed, non-empty, bounded, and free of control
#: characters. Under ``as_supplied`` it *is* the URL token, so the full rule
#: above applies instead.
SUPPLIED_PARTICIPANT_ID_MAX_LENGTH = 255

_CONTROL_CHARACTER_RE = re.compile(r"[\x00-\x1f\x7f]")


class InvalidSuppliedParticipantIdError(ValueError):
    """One or more supplied ids do not follow the active policy's rule."""

    def __init__(
        self,
        invalid: Sequence[str],
        *,
        source: str = "supplied ids",
        strict: bool = False,
    ) -> None:
        self.invalid = list(invalid)
        message = (
            _build_message(self.invalid, source)
            if strict
            else _build_supplied_message(self.invalid, source)
        )
        super().__init__(message)


def _build_supplied_message(invalid: Sequence[str], source: str) -> str:
    shown = ", ".join(
        f"'{value}' ({_supplied_problem(value)})"
        for value in invalid[:MAX_REPORTED_INVALID_IDS]
    )
    hidden = len(invalid) - MAX_REPORTED_INVALID_IDS
    if hidden > 0:
        shown += f" and {hidden} more"
    return (
        f"Invalid {source}: {shown}. Supplied ids are trimmed, must not be "
        f"empty, are at most {SUPPLIED_PARTICIPANT_ID_MAX_LENGTH} characters "
        "and must not contain control characters."
    )


def _supplied_problem(value: str) -> str:
    if not value:
        return "empty"
    if len(value) > SUPPLIED_PARTICIPANT_ID_MAX_LENGTH:
        return f"longer than {SUPPLIED_PARTICIPANT_ID_MAX_LENGTH} characters"
    return "contains a control character"


def normalize_supplied_participant_id(raw: Any) -> Optional[str]:
    """Strip ``raw`` and return it, or None when nothing remains."""
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    return text or None


def validate_supplied_participant_id(
    raw: Any,
    *,
    policy: str,
    source: str = "supplied participant id",
) -> str:
    """Return the stripped supplied id, checked against ``policy``.

    @param raw The id from a roster, config or paste box.
    @param policy ``alias`` or ``as_supplied``.
    @param source What to name in the error message.
    @returns The id without surrounding whitespace.
    @raises InvalidSuppliedParticipantIdError When the value breaks the rule.
    """
    text = normalize_supplied_participant_id(raw) or ""
    if policy == PARTICIPANT_ID_POLICY_AS_SUPPLIED:
        if not is_valid_participant_id(text):
            raise InvalidSuppliedParticipantIdError(
                [text], source=source, strict=True
            )
        return text
    if not text or len(text) > SUPPLIED_PARTICIPANT_ID_MAX_LENGTH:
        raise InvalidSuppliedParticipantIdError([text], source=source)
    if _CONTROL_CHARACTER_RE.search(text):
        raise InvalidSuppliedParticipantIdError([text], source=source)
    return text


def normalize_supplied_participant_ids(
    raw_ids: Iterable[Any],
    *,
    policy: str,
    source: str = "supplied ids",
    reject_blank: bool = False,
) -> List[str]:
    """Strip, validate against ``policy`` and de-duplicate supplied ids.

    Mirrors :func:`normalize_participant_ids`, including the all-or-nothing
    behaviour: any invalid value raises, so a bad file cannot be half-applied.
    """
    normalized: List[str] = []
    invalid: List[str] = []
    seen: set[str] = set()

    for raw in raw_ids:
        text = normalize_supplied_participant_id(raw) or ""
        if not text:
            if reject_blank:
                invalid.append(text)
            continue
        try:
            text = validate_supplied_participant_id(
                text, policy=policy, source=source
            )
        except InvalidSuppliedParticipantIdError:
            invalid.append(text)
            continue
        if text in seen:
            continue
        seen.add(text)
        normalized.append(text)

    if invalid:
        raise InvalidSuppliedParticipantIdError(invalid, source=source)
    return normalized


def generate_participant_alias() -> str:
    """Return a fresh random alias for a participant row.

    Uses ``secrets`` (a CSPRNG). The caller is responsible for uniqueness within
    the study; :func:`generate_unique_participant_alias` does that check.
    """
    return "".join(
        secrets.choice(PARTICIPANT_ALIAS_ALPHABET)
        for _ in range(PARTICIPANT_ALIAS_LENGTH)
    )


def generate_unique_participant_alias(used: set[str]) -> str:
    """Return an alias not in ``used`` and add it to that set.

    ``used`` is normally the study's existing ``participant_id`` values plus the
    aliases allocated earlier in the same batch. A collision is astronomically
    unlikely (150 bits), but retrying is cheaper than a failed import.
    """
    for _ in range(10):
        candidate = generate_participant_alias()
        if candidate not in used:
            used.add(candidate)
            return candidate
    raise RuntimeError(
        "Could not generate a unique participant alias after 10 attempts; "
        "the random source may be broken."
    )
