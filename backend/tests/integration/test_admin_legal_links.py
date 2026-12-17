"""The super admin's legal-links editor and its effect on participants.

Requires a running backend (see ``./test_backend_integration.sh``). The links
are deployment state, so every test restores the values it found - a leftover
imprint link would follow the next test run around.
"""

import os

import httpx
import pytest

from trac_timeuse.settings import settings

BASE_SCHEME = os.getenv("TUD_BASE_SCHEME", "http://localhost:3000")
BASE_URL = f"{BASE_SCHEME}/{settings.rootpath.strip('/')}".rstrip("/")
ADMIN_AUTH = (settings.admin_username, settings.admin_password)
LEGAL_LINKS_URL = f"{BASE_URL}/api/admin/settings/legal-links"
STUDY_CONFIG_URL = f"{BASE_URL}/api/studies/default/study-config"

SCIENTIST = settings.scientists[0] if settings.scientists else None
SCIENTIST_AUTH = (SCIENTIST["name"], SCIENTIST["password"]) if SCIENTIST else None

requires_scientist = pytest.mark.skipif(
    SCIENTIST_AUTH is None,
    reason="Needs a scientist in TUD_API_SCIENTISTS to verify the role gate.",
)


@pytest.fixture
def legal_links_client():
    """Yields a client and restores the effective links afterwards."""
    with httpx.Client(timeout=30.0) as client:
        original = client.get(LEGAL_LINKS_URL, auth=ADMIN_AUTH)
        assert original.status_code == 200, original.text
        try:
            yield client
        finally:
            client.put(
                LEGAL_LINKS_URL,
                json=original.json(),
                auth=ADMIN_AUTH,
            )


@requires_scientist
def test_only_a_super_admin_may_read_or_change_the_links(legal_links_client):
    client = legal_links_client

    read = client.get(LEGAL_LINKS_URL, auth=SCIENTIST_AUTH)
    assert read.status_code == 403, read.text

    write = client.put(
        LEGAL_LINKS_URL,
        json={"imprint_url": "https://example.org/imprint", "privacy_url": None},
        auth=SCIENTIST_AUTH,
    )
    assert write.status_code == 403, write.text


def test_saved_links_reach_participants_immediately(legal_links_client):
    client = legal_links_client

    saved = client.put(
        LEGAL_LINKS_URL,
        json={
            "imprint_url": "  https://example.org/imprint  ",
            "privacy_url": "https://example.org/privacy",
            "support_contact": "support@example.org",
        },
        auth=ADMIN_AUTH,
    )
    assert saved.status_code == 200, saved.text
    assert saved.json() == {
        "imprint_url": "https://example.org/imprint",
        "privacy_url": "https://example.org/privacy",
        "support_contact": "support@example.org",
    }

    config = client.get(STUDY_CONFIG_URL)
    assert config.status_code == 200, config.text
    assert config.json()["imprint_url"] == "https://example.org/imprint"
    assert config.json()["privacy_url"] == "https://example.org/privacy"
    assert config.json()["support_contact"] == "support@example.org"


def test_support_contact_accepts_a_helpdesk_url_and_can_be_cleared(legal_links_client):
    client = legal_links_client

    saved = client.put(
        LEGAL_LINKS_URL,
        json={
            "imprint_url": "https://example.org/imprint",
            "privacy_url": None,
            "support_contact": "https://helpdesk.example.org/trac",
        },
        auth=ADMIN_AUTH,
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["support_contact"] == "https://helpdesk.example.org/trac"
    assert client.get(STUDY_CONFIG_URL).json()["support_contact"] == (
        "https://helpdesk.example.org/trac"
    )

    cleared = client.put(
        LEGAL_LINKS_URL,
        json={"imprint_url": "https://example.org/imprint", "support_contact": ""},
        auth=ADMIN_AUTH,
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["support_contact"] is None
    assert client.get(STUDY_CONFIG_URL).json()["support_contact"] is None


@pytest.mark.parametrize("value", ["not-an-address", "ftp://example.org/help"])
def test_invalid_support_contact_is_rejected(legal_links_client, value):
    response = legal_links_client.put(
        LEGAL_LINKS_URL,
        json={"imprint_url": None, "support_contact": value},
        auth=ADMIN_AUTH,
    )
    assert response.status_code == 400, response.text


def test_empty_value_removes_a_link(legal_links_client):
    client = legal_links_client

    saved = client.put(
        LEGAL_LINKS_URL,
        json={"imprint_url": "", "privacy_url": "https://example.org/privacy"},
        auth=ADMIN_AUTH,
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["imprint_url"] is None

    config = client.get(STUDY_CONFIG_URL)
    assert config.json()["imprint_url"] is None


@pytest.mark.parametrize(
    "value",
    ["javascript:alert(1)", "not-a-url", "ftp://example.org/imprint"],
)
def test_invalid_urls_are_rejected(legal_links_client, value):
    response = legal_links_client.put(
        LEGAL_LINKS_URL,
        json={"imprint_url": value, "privacy_url": None},
        auth=ADMIN_AUTH,
    )
    assert response.status_code == 400, response.text
