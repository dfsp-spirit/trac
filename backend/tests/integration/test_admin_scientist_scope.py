"""Integration tests for scoped scientist administration.

Requires at least two scientists configured through ``TUD_API_SCIENTISTS``
(see ``dev_tools/ci/backend_settings/.env.ci`` and
``dev_tools/local_nginx/backend_settings/.env.dev-nginx``). Run against a server
started with that configuration, e.g.::

    TUD_BASE_SCHEME=http://localhost:8001 uv run pytest tests/integration/test_admin_scientist_scope.py

The tests document the intended isolation: a scientist may fully manage the
studies she owns (or that are granted to her via the env config), and gets HTTP
403 for every other study. Super admins keep unrestricted access.
"""

import json
import os
import uuid
from pathlib import Path

import httpx
import pytest

from trac_timeuse.settings import settings


BASE_SCHEME = os.getenv("TUD_BASE_SCHEME", "http://localhost:3000")
BASE_URL = f"{BASE_SCHEME}/{settings.rootpath.strip('/')}".rstrip("/")
ADMIN_AUTH = (settings.admin_username, settings.admin_password)

SCIENTISTS = settings.scientists
SCIENTIST_A = SCIENTISTS[0] if len(SCIENTISTS) >= 1 else None
SCIENTIST_B = SCIENTISTS[1] if len(SCIENTISTS) >= 2 else None

SCIENTIST_A_AUTH = (
    (SCIENTIST_A["name"], SCIENTIST_A["password"]) if SCIENTIST_A else None
)
SCIENTIST_B_AUTH = (
    (SCIENTIST_B["name"], SCIENTIST_B["password"]) if SCIENTIST_B else None
)

requires_two_scientists = pytest.mark.skipif(
    SCIENTIST_A is None or SCIENTIST_B is None,
    reason=(
        "Needs two scientists in TUD_API_SCIENTISTS to verify cross-study isolation."
    ),
)


def _require_authenticated(response: httpx.Response, auth) -> None:
    """Fail with an actionable message when the server does not know the account.

    A 401 here means the *server* was started without the scientist configuration
    (for example an older `.env`), not that the scope logic is broken.
    """
    if response.status_code == 401:
        raise AssertionError(
            f"Server rejected credentials {auth[0]!r} (401). Make sure the running "
            "backend was started with TUD_API_SCIENTISTS including this account."
        )


def _attention_section(html: str) -> str:
    """The "Needs attention" list only, so a match cannot come from elsewhere."""
    start = html.index('class="attention-list"')
    return html[start : html.index("</ul>", start)]


def _load_activities_template() -> dict:
    backend_root = Path(__file__).resolve().parents[2]
    return json.loads(
        (backend_root / "activities_default.json").read_text(encoding="utf-8")
    )


def _embedded_study_payload(study_name_short: str) -> dict:
    """Single study definition with embedded activities (import-config / create-from-files)."""
    return {
        "name": f"Scope Test Study {study_name_short}",
        "name_short": study_name_short,
        "description": "Study created by integration tests for scientist scoping",
        "day_labels": [
            {
                "name": "monday",
                "display_order": 0,
                "display_names": {"en": "Monday"},
            }
        ],
        "study_participant_ids": [],
        "participant_id_policy": "as_supplied",
        "allow_unlisted_participants": False,
        "default_language": "en",
        "supported_languages": ["en"],
        "activities_json_data": {"en": _load_activities_template()},
        "data_collection_start": "2024-01-01T00:00:00Z",
        "data_collection_end": "2028-12-31T23:59:59Z",
    }


def _build_study_payload(study_name_short: str) -> dict:
    return {
        "mode": "create_only",
        "transaction_mode": "all_or_nothing",
        "studies": [_embedded_study_payload(study_name_short)],
    }


def _set_owners(study_name_short: str, owners) -> httpx.Response:
    with httpx.Client(timeout=60.0) as client:
        return client.patch(
            f"{BASE_URL}/api/admin/studies/{study_name_short}/owners",
            json={"owner_usernames": owners},
            auth=ADMIN_AUTH,
        )


@pytest.fixture
def scoped_studies():
    """Create one study owned by scientist A and one owned by scientist B."""
    suffix = uuid.uuid4().hex[:8]
    study_a = f"it_scope_a_{suffix}"
    study_b = f"it_scope_b_{suffix}"

    with httpx.Client(timeout=60.0) as client:
        for name_short in (study_a, study_b):
            response = client.post(
                f"{BASE_URL}/api/admin/studies/import-config",
                json=_build_study_payload(name_short),
                auth=ADMIN_AUTH,
            )
            assert response.status_code == 200, response.text
            assert response.json()["summary"]["created"] == 1, response.text

    for name_short, owner in (
        (study_a, SCIENTIST_A["name"]),
        (study_b, SCIENTIST_B["name"]),
    ):
        response = _set_owners(name_short, [owner])
        assert response.status_code == 200, response.text

    try:
        yield {
            "study_a": study_a,
            "study_b": study_b,
            "scientist_a": SCIENTIST_A["name"],
            "scientist_b": SCIENTIST_B["name"],
        }
    finally:
        with httpx.Client(timeout=60.0) as client:
            for name_short in (study_b, study_a):
                response = client.delete(
                    f"{BASE_URL}/api/admin/studies/{name_short}", auth=ADMIN_AUTH
                )
                assert response.status_code in (200, 404), response.text


@requires_two_scientists
def test_scientist_authentication_and_role_separation(scoped_studies):
    """Scientists authenticate with their own credentials; wrong secrets fail."""
    with httpx.Client(timeout=30.0) as client:
        no_auth = client.get(f"{BASE_URL}/admin")
        assert no_auth.status_code == 401

        wrong_password = client.get(
            f"{BASE_URL}/admin",
            auth=(scoped_studies["scientist_a"], "definitely-the-wrong-password"),
        )
        assert wrong_password.status_code == 401

        scientist_a = client.get(f"{BASE_URL}/admin", auth=SCIENTIST_A_AUTH)
        _require_authenticated(scientist_a, SCIENTIST_A_AUTH)
        assert scientist_a.status_code == 200

        super_admin = client.get(f"{BASE_URL}/admin", auth=ADMIN_AUTH)
        assert super_admin.status_code == 200


@requires_two_scientists
def test_scientist_can_fully_manage_owned_study_but_not_foreign_study(scoped_studies):
    study_a = scoped_studies["study_a"]
    study_b = scoped_studies["study_b"]

    with httpx.Client(timeout=60.0) as client:
        # Owned study: full access.
        owned_detail = client.get(
            f"{BASE_URL}/admin/study/{study_a}", auth=SCIENTIST_A_AUTH
        )
        _require_authenticated(owned_detail, SCIENTIST_A_AUTH)
        assert owned_detail.status_code == 200

        owned_summary = client.get(
            f"{BASE_URL}/api/admin/studies/{study_a}/available-activities-summary",
            auth=SCIENTIST_A_AUTH,
        )
        assert owned_summary.status_code == 200

        # Foreign study: denied on read, write and destructive endpoints.
        foreign_detail = client.get(
            f"{BASE_URL}/admin/study/{study_b}", auth=SCIENTIST_A_AUTH
        )
        assert foreign_detail.status_code == 403
        assert foreign_detail.json()["detail"]["code"] == "study_access_denied"

        assert (
            client.get(
                f"{BASE_URL}/api/admin/studies/{study_b}/available-activities-summary",
                auth=SCIENTIST_A_AUTH,
            ).status_code
            == 403
        )
        assert (
            client.patch(
                f"{BASE_URL}/api/admin/studies/{study_b}/pause", auth=SCIENTIST_A_AUTH
            ).status_code
            == 403
        )
        assert (
            client.delete(
                f"{BASE_URL}/api/admin/studies/{study_b}", auth=SCIENTIST_A_AUTH
            ).status_code
            == 403
        )

        # The owner of the foreign study keeps access.
        assert (
            client.get(
                f"{BASE_URL}/admin/study/{study_b}", auth=SCIENTIST_B_AUTH
            ).status_code
            == 200
        )

        # Pause/unpause round trip on the owned study still works.
        pause = client.patch(
            f"{BASE_URL}/api/admin/studies/{study_a}/pause", auth=SCIENTIST_A_AUTH
        )
        assert pause.status_code == 200, pause.text
        unpause = client.patch(
            f"{BASE_URL}/api/admin/studies/{study_a}/unpause", auth=SCIENTIST_A_AUTH
        )
        assert unpause.status_code == 200, unpause.text


@requires_two_scientists
def test_scientist_cannot_bulk_import_or_export_all_studies(scoped_studies):
    study_a = scoped_studies["study_a"]
    study_b = scoped_studies["study_b"]

    with httpx.Client(timeout=60.0) as client:
        import_response = client.post(
            f"{BASE_URL}/api/admin/studies/import-config",
            json=_build_study_payload(f"it_scope_forbidden_{uuid.uuid4().hex[:8]}"),
            auth=SCIENTIST_A_AUTH,
        )
        _require_authenticated(import_response, SCIENTIST_A_AUTH)
        assert import_response.status_code == 403
        assert import_response.json()["detail"]["code"] == "super_admin_required"

        export_all = client.get(
            f"{BASE_URL}/api/admin/export/studies-runtime-config", auth=SCIENTIST_A_AUTH
        )
        assert export_all.status_code == 403

        export_own = client.get(
            f"{BASE_URL}/api/admin/export/studies-runtime-config",
            params={"study_name": study_a},
            auth=SCIENTIST_A_AUTH,
        )
        assert export_own.status_code == 200

        export_foreign = client.get(
            f"{BASE_URL}/api/admin/export/studies-runtime-config",
            params={"study_name": study_b},
            auth=SCIENTIST_A_AUTH,
        )
        assert export_foreign.status_code == 403

        # Super admins keep full access, including the all-studies export.
        assert (
            client.get(
                f"{BASE_URL}/api/admin/export/studies-runtime-config", auth=ADMIN_AUTH
            ).status_code
            == 200
        )


@requires_two_scientists
def test_admin_tools_logs_are_super_admin_only(scoped_studies):
    with httpx.Client(timeout=60.0) as client:
        super_page = client.get(f"{BASE_URL}/admin/tools", auth=ADMIN_AUTH)
        assert super_page.status_code == 200, super_page.text
        assert "Application event log" in super_page.text
        assert "Admin audit log" in super_page.text

        scientist_page = client.get(f"{BASE_URL}/admin/tools", auth=SCIENTIST_A_AUTH)
        _require_authenticated(scientist_page, SCIENTIST_A_AUTH)
        assert scientist_page.status_code == 200, scientist_page.text
        assert "Application event log" not in scientist_page.text
        assert "Admin audit log" not in scientist_page.text
        assert "log-tail" not in scientist_page.text


@requires_two_scientists
def test_participant_management_page_is_scoped(scoped_studies):
    study_a = scoped_studies["study_a"]
    study_b = scoped_studies["study_b"]

    with httpx.Client(timeout=60.0) as client:
        own_page = client.get(
            f"{BASE_URL}/admin/participant-management",
            params={"study_name_short": study_a},
            auth=SCIENTIST_A_AUTH,
        )
        _require_authenticated(own_page, SCIENTIST_A_AUTH)
        assert own_page.status_code == 200

        foreign_page = client.get(
            f"{BASE_URL}/admin/participant-management",
            params={"study_name_short": study_b},
            auth=SCIENTIST_A_AUTH,
        )
        assert foreign_page.status_code == 403


@requires_two_scientists
def test_admin_studies_page_lists_only_accessible_studies(scoped_studies):
    study_a = scoped_studies["study_a"]
    study_b = scoped_studies["study_b"]

    with httpx.Client(timeout=60.0) as client:
        scientist_studies = client.get(
            f"{BASE_URL}/admin/studies", auth=SCIENTIST_A_AUTH
        )
        _require_authenticated(scientist_studies, SCIENTIST_A_AUTH)
        assert scientist_studies.status_code == 200
        body = scientist_studies.text
        assert study_a in body
        assert study_b not in body

        admin_studies = client.get(f"{BASE_URL}/admin/studies", auth=ADMIN_AUTH)
        assert admin_studies.status_code == 200
        assert study_a in admin_studies.text
        assert study_b in admin_studies.text

        # The dashboard must not leak a foreign study either, even though the
        # study list no longer lives there.
        scientist_overview = client.get(f"{BASE_URL}/admin", auth=SCIENTIST_A_AUTH)
        assert scientist_overview.status_code == 200
        assert study_b not in scientist_overview.text


@requires_two_scientists
def test_admin_directory_is_rendered_for_super_admins_only():
    """The "Admin users" section names every account, and only for a super admin."""
    backup_names = settings.backup_names

    with httpx.Client(timeout=60.0) as client:
        super_admin = client.get(f"{BASE_URL}/admin", auth=ADMIN_AUTH)
        assert super_admin.status_code == 200
        body = super_admin.text

        assert "Admin users" in body
        assert ADMIN_AUTH[0] in body
        for scientist in SCIENTISTS:
            assert scientist["name"] in body
        # A backup account appears on the page only in this section, so it proves
        # the section is actually rendered (and not just its heading).
        for name in backup_names:
            assert name in body
        # Credentials are never rendered.
        assert ADMIN_AUTH[1] not in body
        for scientist in SCIENTISTS:
            assert scientist["password"] not in body

        scientist_overview = client.get(f"{BASE_URL}/admin", auth=SCIENTIST_A_AUTH)
        _require_authenticated(scientist_overview, SCIENTIST_A_AUTH)
        assert scientist_overview.status_code == 200
        # Absent, not merely hidden: a scientist gets no heading, rows or badges.
        assert "Admin users" not in scientist_overview.text
        assert "All studies, extraction endpoints only" not in scientist_overview.text
        for name in backup_names:
            assert name not in scientist_overview.text


@requires_two_scientists
def test_owner_management_rules(scoped_studies):
    study_a = scoped_studies["study_a"]

    with httpx.Client(timeout=60.0) as client:
        # An owner may add another scientist as co-owner.
        add_co_owner = client.patch(
            f"{BASE_URL}/api/admin/studies/{study_a}/owners",
            json={"owner_usernames": [SCIENTIST_A["name"], SCIENTIST_B["name"]]},
            auth=SCIENTIST_A_AUTH,
        )
        assert add_co_owner.status_code == 200, add_co_owner.text
        assert sorted(add_co_owner.json()["owner_usernames"]) == sorted(
            [SCIENTIST_A["name"], SCIENTIST_B["name"]]
        )

        # The co-owner now has access.
        assert (
            client.get(
                f"{BASE_URL}/admin/study/{study_a}", auth=SCIENTIST_B_AUTH
            ).status_code
            == 200
        )

        # Scientists cannot remove themselves.
        self_removal = client.patch(
            f"{BASE_URL}/api/admin/studies/{study_a}/owners",
            json={"owner_usernames": [SCIENTIST_A["name"]]},
            auth=SCIENTIST_B_AUTH,
        )
        assert self_removal.status_code == 403
        assert self_removal.json()["detail"]["code"] == "cannot_remove_self"

        # Unknown scientists are rejected.
        unknown = client.patch(
            f"{BASE_URL}/api/admin/studies/{study_a}/owners",
            json={
                "owner_usernames": [SCIENTIST_A["name"], "not_a_configured_scientist"]
            },
            auth=SCIENTIST_A_AUTH,
        )
        assert unknown.status_code == 400
        assert unknown.json()["detail"]["code"] == "unknown_scientist"

        # A super admin can remove the co-owner again.
        remove_co_owner = client.patch(
            f"{BASE_URL}/api/admin/studies/{study_a}/owners",
            json={"owner_usernames": [SCIENTIST_A["name"]]},
            auth=ADMIN_AUTH,
        )
        assert remove_co_owner.status_code == 200, remove_co_owner.text
        assert (
            client.get(
                f"{BASE_URL}/admin/study/{study_a}", auth=SCIENTIST_B_AUTH
            ).status_code
            == 403
        )

        # A super admin can also make a study unowned (super admins only).
        unowned = client.patch(
            f"{BASE_URL}/api/admin/studies/{study_a}/owners",
            json={"owner_usernames": []},
            auth=ADMIN_AUTH,
        )
        assert unowned.status_code == 200, unowned.text
        assert unowned.json()["owner_usernames"] == []
        assert (
            client.get(
                f"{BASE_URL}/admin/study/{study_a}", auth=SCIENTIST_A_AUTH
            ).status_code
            == 403
        )
        assert (
            client.get(f"{BASE_URL}/admin/study/{study_a}", auth=ADMIN_AUTH).status_code
            == 200
        )

        # Restore the owner so the fixture cleanup keeps working as expected.
        restored = _set_owners(study_a, [SCIENTIST_A["name"]])
        assert restored.status_code == 200, restored.text


@requires_two_scientists
def test_single_owner_add_and_remove_endpoints(scoped_studies):
    """Per-owner endpoints: idempotent, self-lock aware, immediate effect."""
    study_a = scoped_studies["study_a"]
    scientist_a = SCIENTIST_A["name"]
    scientist_b = SCIENTIST_B["name"]
    owners_url = f"{BASE_URL}/api/admin/studies/{study_a}/owners"

    with httpx.Client(timeout=60.0) as client:
        # Adding a configured scientist grants access immediately.
        added = client.post(f"{owners_url}/{scientist_b}", auth=SCIENTIST_A_AUTH)
        assert added.status_code == 200, added.text
        assert added.json()["changed"] is True
        assert added.json()["owner_usernames"] == [scientist_a, scientist_b]
        assert (
            client.get(
                f"{BASE_URL}/admin/study/{study_a}", auth=SCIENTIST_B_AUTH
            ).status_code
            == 200
        )

        # Adding an existing owner is a no-op, not an error.
        added_again = client.post(f"{owners_url}/{scientist_b}", auth=SCIENTIST_A_AUTH)
        assert added_again.status_code == 200, added_again.text
        assert added_again.json()["changed"] is False
        assert added_again.json()["owner_usernames"] == [scientist_a, scientist_b]

        # Only configured scientists can be added.
        unknown = client.post(
            f"{owners_url}/not_a_configured_scientist", auth=SCIENTIST_A_AUTH
        )
        assert unknown.status_code == 400
        assert unknown.json()["detail"]["code"] == "unknown_scientist"

        # Scientists cannot remove themselves, even while they still have a co-owner.
        self_removal = client.delete(
            f"{owners_url}/{scientist_a}", auth=SCIENTIST_A_AUTH
        )
        assert self_removal.status_code == 403
        assert self_removal.json()["detail"]["code"] == "cannot_remove_self"

        # They can remove a co-owner, which revokes access immediately.
        removed = client.delete(f"{owners_url}/{scientist_b}", auth=SCIENTIST_A_AUTH)
        assert removed.status_code == 200, removed.text
        assert removed.json()["changed"] is True
        assert removed.json()["owner_usernames"] == [scientist_a]
        assert (
            client.get(
                f"{BASE_URL}/admin/study/{study_a}", auth=SCIENTIST_B_AUTH
            ).status_code
            == 403
        )

        # Removing somebody who is not an owner is a no-op, not an error.
        removed_again = client.delete(
            f"{owners_url}/{scientist_b}", auth=SCIENTIST_A_AUTH
        )
        assert removed_again.status_code == 200, removed_again.text
        assert removed_again.json()["changed"] is False
        assert removed_again.json()["owner_usernames"] == [scientist_a]

        # A super admin can also remove an entry that is no longer a configured
        # scientist (left behind after removing an account from the env config).
        stale = client.delete(
            f"{owners_url}/removed_from_env_long_ago", auth=ADMIN_AUTH
        )
        assert stale.status_code == 200, stale.text
        assert stale.json()["changed"] is False


@requires_two_scientists
def test_scientist_creates_study_owned_by_creator(scoped_studies):
    """A scientist can create a study through the file-validation flow and owns it."""
    created_short = f"it_scope_created_{uuid.uuid4().hex[:8]}"
    studies_config_bytes = json.dumps(
        {"studies": [_embedded_study_payload(created_short)]}
    ).encode("utf-8")

    with httpx.Client(timeout=60.0) as client:
        create_response = client.post(
            f"{BASE_URL}/api/admin/studies/create-from-files",
            auth=SCIENTIST_A_AUTH,
            data={"mode": "full_study_embedded"},
            files=[
                (
                    "studies_config_file",
                    ("studies_config.json", studies_config_bytes, "application/json"),
                )
            ],
        )
        _require_authenticated(create_response, SCIENTIST_A_AUTH)
        assert create_response.status_code == 200, create_response.text
        create_payload = create_response.json()
        assert create_payload["ok"] is True, create_payload
        assert create_payload["summary"]["study_name_short"] == created_short

        try:
            # The creator is the owner and can fully use the new study.
            detail = client.get(
                f"{BASE_URL}/admin/study/{created_short}", auth=SCIENTIST_A_AUTH
            )
            assert detail.status_code == 200, detail.text
            assert SCIENTIST_A["name"] in detail.text

            pause = client.patch(
                f"{BASE_URL}/api/admin/studies/{created_short}/pause",
                auth=SCIENTIST_A_AUTH,
            )
            assert pause.status_code == 200, pause.text

            # The other scientist cannot see or reach it.
            assert (
                client.get(
                    f"{BASE_URL}/admin/study/{created_short}", auth=SCIENTIST_B_AUTH
                ).status_code
                == 403
            )
            assert (
                created_short
                not in client.get(f"{BASE_URL}/admin", auth=SCIENTIST_B_AUTH).text
            )
            assert (
                created_short
                in client.get(f"{BASE_URL}/admin", auth=SCIENTIST_A_AUTH).text
            )

            # The creator can delete what she created.
            delete_response = client.delete(
                f"{BASE_URL}/api/admin/studies/{created_short}",
                auth=SCIENTIST_A_AUTH,
            )
            assert delete_response.status_code == 200, delete_response.text
            assert (
                client.get(
                    f"{BASE_URL}/admin/study/{created_short}", auth=SCIENTIST_A_AUTH
                ).status_code
                == 404
            )
        finally:
            # Idempotent cleanup if the test failed before deleting the study.
            client.delete(
                f"{BASE_URL}/api/admin/studies/{created_short}", auth=ADMIN_AUTH
            )


@requires_two_scientists
def test_scientist_manages_participants_in_own_study(scoped_studies):
    """A scientist can assign and remove participants in her own study."""
    study_a = scoped_studies["study_a"]
    participant_ids = [f"it_scope_p_{uuid.uuid4().hex[:8]}" for _ in range(2)]

    with httpx.Client(timeout=60.0) as client:
        assign = client.post(
            f"{BASE_URL}/api/admin/studies/{study_a}/assign-participants",
            json={"participant_ids": participant_ids, "must_be_new": True},
            auth=SCIENTIST_A_AUTH,
        )
        _require_authenticated(assign, SCIENTIST_A_AUTH)
        assert assign.status_code == 200, assign.text
        summary = assign.json()["summary"]
        assert summary["assigned"] == 2
        assert summary["total_after_assignment"] == 2

        # Both show up on the participant-management page for her study.
        with_participants = client.get(
            f"{BASE_URL}/admin/participant-management",
            params={"study_name_short": study_a},
            auth=SCIENTIST_A_AUTH,
        )
        assert with_participants.status_code == 200
        for participant_id in participant_ids:
            assert participant_id in with_participants.text

        # She can remove a participant from her own study.
        remove = client.delete(
            f"{BASE_URL}/api/admin/studies/{study_a}/participants/{participant_ids[0]}",
            auth=SCIENTIST_A_AUTH,
        )
        assert remove.status_code == 200, remove.text

        after_remove = client.get(
            f"{BASE_URL}/admin/participant-management",
            params={"study_name_short": study_a},
            auth=SCIENTIST_A_AUTH,
        )
        assert participant_ids[0] not in after_remove.text
        assert participant_ids[1] in after_remove.text


@requires_two_scientists
def test_scientist_deletes_own_study(scoped_studies):
    """Deleting a study she owns works for a scientist and removes it everywhere."""
    study_a = scoped_studies["study_a"]
    study_b = scoped_studies["study_b"]

    with httpx.Client(timeout=60.0) as client:
        assert (
            client.get(
                f"{BASE_URL}/admin/study/{study_a}", auth=SCIENTIST_A_AUTH
            ).status_code
            == 200
        )

        delete_response = client.delete(
            f"{BASE_URL}/api/admin/studies/{study_a}", auth=SCIENTIST_A_AUTH
        )
        _require_authenticated(delete_response, SCIENTIST_A_AUTH)
        assert delete_response.status_code == 200, delete_response.text
        assert delete_response.json()["study_name_short"] == study_a

        # Gone for everyone, and no longer listed in her overview.
        assert (
            client.get(
                f"{BASE_URL}/admin/study/{study_a}", auth=SCIENTIST_A_AUTH
            ).status_code
            == 404
        )
        assert (
            client.get(f"{BASE_URL}/admin/study/{study_a}", auth=ADMIN_AUTH).status_code
            == 404
        )
        overview = client.get(f"{BASE_URL}/admin", auth=SCIENTIST_A_AUTH)
        assert overview.status_code == 200
        assert study_a not in overview.text
        assert study_b not in overview.text


@requires_two_scientists
def test_env_granted_study_is_accessible_without_ownership(scoped_studies):
    """A study granted through TUD_API_SCIENTISTS 'studies' is accessible to that scientist only."""
    granted_study = "default"
    if granted_study not in SCIENTIST_A.get("studies", []):
        pytest.skip(
            f"'{granted_study}' is not granted to {SCIENTIST_A['name']} "
            "in TUD_API_SCIENTISTS."
        )

    with httpx.Client(timeout=60.0) as client:
        detail = client.get(
            f"{BASE_URL}/admin/study/{granted_study}", auth=SCIENTIST_A_AUTH
        )
        _require_authenticated(detail, SCIENTIST_A_AUTH)
        assert detail.status_code == 200

        assert (
            client.get(
                f"{BASE_URL}/api/admin/studies/{granted_study}/available-activities-summary",
                auth=SCIENTIST_A_AUTH,
            ).status_code
            == 200
        )

        # Read-only usage without ownership: exports work for the granted study,
        # but granting is not ownership, so nothing else changes for other studies.
        export = client.get(
            f"{BASE_URL}/api/admin/export/studies-runtime-config",
            params={"study_name": granted_study},
            auth=SCIENTIST_A_AUTH,
        )
        assert export.status_code == 200, export.text

        # The grant is per scientist: the other scientist still has no access.
        assert (
            client.get(
                f"{BASE_URL}/admin/study/{granted_study}", auth=SCIENTIST_B_AUTH
            ).status_code
            == 403
        )


@requires_two_scientists
def test_overview_completion_chart_is_scoped_to_the_caller(scoped_studies):
    """Scientists get the chart for their studies; super admins get all of them."""
    with httpx.Client(timeout=60.0) as client:
        scientist_response = client.get(f"{BASE_URL}/admin", auth=SCIENTIST_A_AUTH)
        _require_authenticated(scientist_response, SCIENTIST_A_AUTH)
        assert scientist_response.status_code == 200
        assert "Finished participants over time" in scientist_response.text
        assert "across your studies" in scientist_response.text

        admin_response = client.get(f"{BASE_URL}/admin", auth=ADMIN_AUTH)
        assert admin_response.status_code == 200
        assert "Finished participants over time" in admin_response.text
        assert "across all studies" in admin_response.text


@requires_two_scientists
def test_overview_needs_attention_is_scoped_to_the_caller(scoped_studies):
    """Both roles see the issues of the studies they may access, and no others.

    Scientists were added to this block so they notice problems with their own
    studies; a paused foreign study must stay invisible to them.
    """
    study_a = scoped_studies["study_a"]
    study_b = scoped_studies["study_b"]

    with httpx.Client(timeout=60.0) as client:
        for name_short in (study_a, study_b):
            pause = client.patch(
                f"{BASE_URL}/api/admin/studies/{name_short}/pause", auth=ADMIN_AUTH
            )
            assert pause.status_code == 200, pause.text

        scientist_page = client.get(f"{BASE_URL}/admin", auth=SCIENTIST_A_AUTH)
        _require_authenticated(scientist_page, SCIENTIST_A_AUTH)
        assert scientist_page.status_code == 200
        assert "Needs attention" in scientist_page.text

        scientist_attention = _attention_section(scientist_page.text)
        own_item_start = scientist_attention.index(f"/admin/study/{study_a}")
        own_item_end = scientist_attention.index("</li>", own_item_start)
        assert "Paused" in scientist_attention[own_item_start:own_item_end]
        assert study_b not in scientist_attention

        admin_attention = _attention_section(
            client.get(f"{BASE_URL}/admin", auth=ADMIN_AUTH).text
        )
        assert f"/admin/study/{study_a}" in admin_attention
        assert f"/admin/study/{study_b}" in admin_attention


@requires_two_scientists
def test_single_study_export_contains_only_that_study(scoped_studies):
    """The per-study runtime config export never leaks data of other studies."""
    study_a = scoped_studies["study_a"]
    study_b = scoped_studies["study_b"]

    with httpx.Client(timeout=60.0) as client:
        response = client.get(
            f"{BASE_URL}/api/admin/export/studies-runtime-config",
            params={"study_name": study_a},
            auth=SCIENTIST_A_AUTH,
        )
        _require_authenticated(response, SCIENTIST_A_AUTH)
        assert response.status_code == 200, response.text

        payload = response.json()
        exported_names = [
            study["name_short"] for study in payload["studies_config"]["studies"]
        ]
        assert exported_names == [study_a]
        assert list(payload["activities"].keys()) == [study_a]
        assert study_b not in json.dumps(payload)


# Every admin route whose path contains a study short name must deny a scientist
# without access. Adding a new study-scoped route without protection makes this
# matrix fail, which is the point: it is an exhaustive guard.
STUDY_SCOPED_ADMIN_ENDPOINTS = [
    ("GET", "/admin/study/{study}", None),
    ("GET", "/admin/study/{study}/statistics", None),
    ("GET", "/admin/study/{study}/texts", None),
    ("GET", "/api/admin/studies/{study}/texts", None),
    (
        "PATCH",
        "/api/admin/studies/{study}/texts",
        {"revision": "stale", "values": {}},
    ),
    ("GET", "/api/admin/studies/{study}/available-activities-summary", None),
    (
        "PATCH",
        "/api/admin/studies/{study}/collection-window",
        {"data_collection_start": None},
    ),
    (
        "PATCH",
        "/api/admin/studies/{study}/runtime-settings",
        {"allow_skip_timeuse": False},
    ),
    ("PATCH", "/api/admin/studies/{study}/pause", None),
    ("PATCH", "/api/admin/studies/{study}/unpause", None),
    ("PATCH", "/api/admin/studies/{study}/rename", {"name_short": "{study}"}),
    ("PATCH", "/api/admin/studies/{study}/owners", {"owner_usernames": []}),
    ("POST", "/api/admin/studies/{study}/owners/{username}", None),
    ("DELETE", "/api/admin/studies/{study}/owners/{username}", None),
    ("POST", "/api/admin/studies/{study}/import-external-tokens", "upload"),
    ("POST", "/api/admin/studies/{study}/import-participants", "upload"),
    ("POST", "/api/admin/studies/{study}/import-pool-tokens", "upload"),
    ("POST", "/api/admin/studies/{study}/generate-tokens", None),
    (
        "POST",
        "/api/admin/studies/{study}/external-tasks/{task_key}/pool/add-tokens",
        {"tokens": ["abc"], "token_group_name": "pool"},
    ),
    (
        "POST",
        "/api/admin/studies/{study}/external-tasks/{task_key}/pool/generate",
        {"count": 1, "token_group_name": "pool"},
    ),
    (
        "GET",
        "/api/admin/studies/{study}/external-tasks/{task_key}/pool/status",
        None,
    ),
    ("GET", "/api/admin/studies/{study}/export-tokens", None),
    ("POST", "/api/admin/studies/{study}/generate-pool-tokens", None),
    ("GET", "/api/admin/studies/{study}/export-pool-tokens", None),
    ("POST", "/api/admin/studies/{study}/assign-participants", {"participant_ids": []}),
    (
        "DELETE",
        "/api/admin/studies/{study}/participants/{participant_id}",
        None,
    ),
    ("POST", "/api/admin/studies/{study}/delete-participants", {"participant_ids": []}),
    (
        "DELETE",
        "/api/admin/studies/{study}/participants/{participant_id}/data",
        None,
    ),
    (
        "POST",
        "/api/admin/studies/{study}/participants/{participant_id}/external-tasks/reseed",
        None,
    ),
    (
        "POST",
        "/api/admin/studies/{study}/participants/{participant_id}/external-tasks/{task_key}/confirm",
        {},
    ),
    (
        "POST",
        "/api/admin/studies/{study}/participants/{participant_id}/external-tasks/confirm-all",
        {},
    ),
    (
        "POST",
        "/api/admin/studies/{study}/participants/{participant_id}/external-tasks/{task_key}/unconfirm",
        None,
    ),
    (
        "POST",
        "/api/admin/studies/{study}/delete-tokens/by-pid/preview",
        {"task_key": "missing_task", "participant_ids": []},
    ),
    (
        "POST",
        "/api/admin/studies/{study}/delete-tokens/by-token/preview",
        {"task_key": "missing_task", "tokens": []},
    ),
    (
        "POST",
        "/api/admin/studies/{study}/delete-tokens/by-pid/commit",
        {"task_key": "missing_task", "participant_ids": []},
    ),
    (
        "POST",
        "/api/admin/studies/{study}/delete-tokens/by-token/commit",
        {"task_key": "missing_task", "tokens": []},
    ),
    ("POST", "/api/admin/studies/{study}/delete-all-tokens/assigned", None),
    ("POST", "/api/admin/studies/{study}/delete-all-tokens/pool", None),
    ("DELETE", "/api/admin/studies/{study}/participant-data", None),
    ("DELETE", "/api/admin/studies/{study}", None),
    ("GET", "/api/admin/export/{study}/activities", None),
]


@requires_two_scientists
@pytest.mark.parametrize(
    "method, path_template, json_body",
    STUDY_SCOPED_ADMIN_ENDPOINTS,
    ids=[f"{method} {path}" for method, path, _ in STUDY_SCOPED_ADMIN_ENDPOINTS],
)
def test_every_study_scoped_endpoint_denies_foreign_scientist(
    scoped_studies, method, path_template, json_body
):
    path = (
        path_template.replace("{study}", scoped_studies["study_b"])
        .replace("{task_key}", "missing_task")
        .replace("{participant_id}", "missing_participant")
        # A configured scientist's own name: so a 403 can only come from the
        # study-scope check (and not from the unknown-scientist validation).
        .replace("{username}", scoped_studies["scientist_a"])
    )

    request_kwargs = {"auth": SCIENTIST_A_AUTH}
    if json_body == "upload":
        request_kwargs["files"] = {"file": ("tokens.csv", b"pid\n", "text/csv")}
    elif json_body is not None:
        request_kwargs["json"] = {
            key: (
                value.replace("{study}", scoped_studies["study_b"])
                if isinstance(value, str)
                else value
            )
            for key, value in json_body.items()
        }

    with httpx.Client(timeout=60.0) as client:
        response = client.request(method, f"{BASE_URL}{path}", **request_kwargs)

    _require_authenticated(response, SCIENTIST_A_AUTH)
    assert response.status_code == 403, (
        f"{method} {path} returned {response.status_code} instead of 403 for a "
        f"scientist without access to the study: {response.text[:300]}"
    )


@requires_two_scientists
def test_scientist_cannot_export_a_foreign_studys_participant_data(scoped_studies):
    """The participant export carries identities and device data.

    It is the one study-scoped admin path without the study name in a matched
    dependency pattern, so this pins the scope check for it.
    """
    study_a = scoped_studies["study_a"]
    study_b = scoped_studies["study_b"]

    with httpx.Client(timeout=60.0) as client:
        for study in (study_a, study_b):
            assigned = client.post(
                f"{BASE_URL}/api/admin/studies/{study}/assign-participants",
                json={"participant_ids": [f"it_scope_p_{uuid.uuid4().hex[:8]}"]},
                auth=ADMIN_AUTH,
            )
            assert assigned.status_code == 200, assigned.text

        own_export = client.get(
            f"{BASE_URL}/api/admin/export/{study_a}/participants",
            params={"format": "json"},
            auth=SCIENTIST_A_AUTH,
        )
        _require_authenticated(own_export, SCIENTIST_A_AUTH)
        assert own_export.status_code == 200, own_export.text

        foreign_export = client.get(
            f"{BASE_URL}/api/admin/export/{study_b}/participants",
            params={"format": "json"},
            auth=SCIENTIST_A_AUTH,
        )
        assert foreign_export.status_code == 403, foreign_export.text
        assert foreign_export.json()["detail"]["code"] == "study_access_denied"

        # The super admin keeps access to both.
        assert (
            client.get(
                f"{BASE_URL}/api/admin/export/{study_b}/participants",
                params={"format": "json"},
                auth=ADMIN_AUTH,
            ).status_code
            == 200
        )


@requires_two_scientists
def test_scientist_cannot_purge_a_foreign_studys_auxiliary_data(scoped_studies):
    study_a = scoped_studies["study_a"]
    study_b = scoped_studies["study_b"]

    with httpx.Client(timeout=60.0) as client:
        own = client.post(
            f"{BASE_URL}/api/admin/studies/{study_a}/auxiliary-data/purge",
            json={
                "datasets": ["ux_events", "client_info"],
                "older_than_days": 30,
                "dry_run": True,
            },
            auth=SCIENTIST_A_AUTH,
        )
        _require_authenticated(own, SCIENTIST_A_AUTH)
        assert own.status_code == 200, own.text

        foreign = client.post(
            f"{BASE_URL}/api/admin/studies/{study_b}/auxiliary-data/purge",
            json={
                "datasets": ["ux_events", "client_info"],
                "older_than_days": 30,
                "dry_run": True,
            },
            auth=SCIENTIST_A_AUTH,
        )
        assert foreign.status_code == 403, foreign.text
        assert foreign.json()["detail"]["code"] == "study_access_denied"
