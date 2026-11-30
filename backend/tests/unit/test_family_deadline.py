"""The family deadline as it is stored: sealed, and never guessed at.

Decision 27 encrypts the deadline at rest, and decision 25 forbids degrading a
page when a sealed value cannot be read. Together they mean one thing has to hold
on every write: either the deadline is known and enforced, or the request fails.
A request that silently proceeds because the value could not be read would accept
data after a family's hard stop.
"""

import os
from datetime import UTC, datetime

import pytest

os.environ.setdefault("TUD_DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("TUD_ALLOWED_ORIGINS", '["http://localhost:3000"]')

from o_timeusediary_backend import encrypted_fields as ef  # noqa: E402
from o_timeusediary_backend.api_deps.diary_access import (  # noqa: E402
    family_deadline,
)
from o_timeusediary_backend.models import StudyParticipant  # noqa: E402
from o_timeusediary_backend.proxy_families import ProxyFamily  # noqa: E402

TEST_KEY = "dHJhYy11bml0LXRlc3Qta2V5LTMyYnl0ZXMtcGFkISE="
OTHER_KEY = "b3RoZXItdW5pdC10ZXN0LWtleS0zMmJ5dGVzISEhISE="
DEADLINE = datetime(2027, 6, 1, 10, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def key(monkeypatch):
    monkeypatch.setenv(ef.KEY_ENV, TEST_KEY)


def _family(parent_id: str, token, child_id: str = "c1") -> ProxyFamily:
    parent = StudyParticipant(
        study_id=1,
        participant_id=parent_id,
        proxy_deadline_at_encrypted=token,
    )
    child = StudyParticipant(
        study_id=1, participant_id=child_id, proxy_participant_id=parent_id
    )
    return ProxyFamily(
        credential_participant_id=parent_id,
        parent=parent,
        children=[child],
        active=child,
    )


def test_a_sealed_deadline_is_read_back_as_the_same_instant():
    token = ef.encrypt_text(DEADLINE.isoformat(), aad="p1")

    assert family_deadline(_family("p1", token)) == DEADLINE


def test_no_deadline_means_no_cut_off():
    assert family_deadline(_family("p1", None)) is None
    assert family_deadline(None) is None


def test_a_deadline_moved_to_another_family_is_not_trusted():
    """A token copied onto the wrong parent row must fail, not grant extra time."""
    token = ef.encrypt_text(DEADLINE.isoformat(), aad="p1")

    with pytest.raises(ef.DecryptionError):
        family_deadline(_family("p2", token))


def test_a_deadline_written_with_another_key_is_not_trusted(monkeypatch):
    token = ef.encrypt_text(DEADLINE.isoformat(), aad="p1")
    monkeypatch.setenv(ef.KEY_ENV, OTHER_KEY)

    with pytest.raises(ef.DecryptionError):
        family_deadline(_family("p1", token))
