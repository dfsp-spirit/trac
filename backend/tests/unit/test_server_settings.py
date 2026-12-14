"""The DB-backed deployment settings and their environment fallback.

The links used to come only from the environment. They now have a single-row
table so a super admin can change them without a restart; the environment stays
the default until the first save. These tests pin the rule that makes both
behaviours coexist: no row means "use the environment", a row means "the admin
decided, including the decision to have no link".
"""

import pytest

from trac_timeuse.models import ServerSettings
from trac_timeuse.server_settings import (
    LEGAL_LINK_MAX_LENGTH,
    ServerSettingsValidationError,
    normalize_legal_link,
    normalize_support_contact,
    resolve_legal_links,
    resolve_support_contact,
)


@pytest.mark.parametrize("value", [None, "", "   ", "\n"])
def test_blank_means_not_configured(value):
    assert normalize_legal_link(value, "imprint_url") is None


def test_surrounding_whitespace_is_trimmed():
    assert (
        normalize_legal_link("  https://example.org/imprint  ", "imprint_url")
        == "https://example.org/imprint"
    )


@pytest.mark.parametrize(
    "value",
    [
        "javascript:alert(1)",
        "data:text/html,<script>alert(1)</script>",
        "ftp://example.org/imprint",
        "example.org/imprint",
        "//example.org/imprint",
        "https://",
    ],
)
def test_non_http_or_relative_urls_are_rejected(value):
    with pytest.raises(ServerSettingsValidationError):
        normalize_legal_link(value, "imprint_url")


def test_overlong_url_is_rejected():
    value = "https://example.org/" + "a" * LEGAL_LINK_MAX_LENGTH
    with pytest.raises(ServerSettingsValidationError):
        normalize_legal_link(value, "imprint_url")


def test_absent_row_falls_back_to_the_environment():
    assert resolve_legal_links(
        None,
        env_imprint="https://env.example/imprint",
        env_privacy="https://env.example/privacy",
    ) == ("https://env.example/imprint", "https://env.example/privacy")


def test_absent_row_without_environment_means_no_links():
    assert resolve_legal_links(
        None, env_imprint=None, env_privacy=None
    ) == (None, None)


def test_saved_row_overrides_the_environment():
    row = ServerSettings(
        imprint_url="https://db.example/imprint",
        privacy_url="https://db.example/privacy",
    )

    assert resolve_legal_links(
        row,
        env_imprint="https://env.example/imprint",
        env_privacy="https://env.example/privacy",
    ) == ("https://db.example/imprint", "https://db.example/privacy")


def test_saved_empty_field_clears_the_environment_default():
    """An admin who removes a link must not get the env value back."""
    row = ServerSettings(imprint_url=None, privacy_url="https://db.example/privacy")

    assert resolve_legal_links(
        row,
        env_imprint="https://env.example/imprint",
        env_privacy="https://env.example/privacy",
    ) == (None, "https://db.example/privacy")


@pytest.mark.parametrize(
    "value",
    ["support@example.org", "https://helpdesk.example.org/trac"],
)
def test_support_contact_accepts_an_email_or_an_http_url(value):
    assert normalize_support_contact(f"  {value}  ") == value


@pytest.mark.parametrize("value", [None, "", "   "])
def test_blank_support_contact_means_not_configured(value):
    assert normalize_support_contact(value) is None


@pytest.mark.parametrize(
    "value",
    [
        "not-an-address",
        "ftp://example.org/help",
        "javascript:alert(1)",
        "helpdesk.example.org",
        "https://",
    ],
)
def test_invalid_support_contact_is_rejected(value):
    with pytest.raises(ServerSettingsValidationError):
        normalize_support_contact(value)


def test_support_contact_falls_back_to_the_environment_without_a_row():
    assert (
        resolve_support_contact(None, env_support="support@env.example")
        == "support@env.example"
    )
    assert resolve_support_contact(None, env_support=None) is None


def test_saved_support_contact_overrides_the_environment():
    row = ServerSettings(support_contact="support@db.example")
    assert (
        resolve_support_contact(row, env_support="support@env.example")
        == "support@db.example"
    )


def test_saved_empty_support_contact_clears_the_environment_default():
    row = ServerSettings(support_contact=None)
    assert resolve_support_contact(row, env_support="support@env.example") is None
