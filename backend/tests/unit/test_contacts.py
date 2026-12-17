"""Validation of the participant-facing contact addresses (issue #193)."""

import pytest

from trac_timeuse.contacts import (
    EMAIL_MAX_LENGTH,
    is_email_address,
    normalize_email_address,
)


@pytest.mark.parametrize("value", [None, "", "   ", "\n"])
def test_blank_email_means_not_configured(value):
    assert normalize_email_address(value) is None


def test_email_is_trimmed():
    assert normalize_email_address("  study@example.org  ") == "study@example.org"


@pytest.mark.parametrize(
    "value",
    [
        "not-an-address",
        "a b@example.org",
        "user@",
        "@example.org",
        "user@example",
        "user@example.org\nBcc: other@example.org",
    ],
)
def test_invalid_email_is_rejected(value):
    with pytest.raises(ValueError):
        normalize_email_address(value)


def test_overlong_email_is_rejected():
    value = "a" * (EMAIL_MAX_LENGTH - 11) + "@example.org"
    assert len(value) > EMAIL_MAX_LENGTH
    assert is_email_address(value) is False
    with pytest.raises(ValueError):
        normalize_email_address(value)


def test_non_string_is_rejected():
    with pytest.raises(ValueError):
        normalize_email_address(42)  # type: ignore[arg-type]
