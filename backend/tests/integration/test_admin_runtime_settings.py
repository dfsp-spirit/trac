"""Admin runtime study settings: partial updates and invariants."""

import os
import uuid
from typing import Optional

import httpx
import pytest
from sqlmodel import Session, select

from trac_timeuse.database import engine
from trac_timeuse.models import Study
from trac_timeuse.settings import settings

BASE_SCHEME = os.getenv("TUD_BASE_SCHEME", "http://localhost:3000")
BASE_URL = f"{BASE_SCHEME}/{settings.rootpath.strip('/')}".rstrip("/")
ADMIN_AUTH = (settings.admin_username, settings.admin_password)


def _minimal_activities_payload(language: str = "en") -> dict:
    return {
        "general": {"app_name": "TRAC", "version": "1.0", "language": language},
        "timeline": {
            "primary": {
                "name": "Primary",
                "description": "",
                "mode": "single-choice",
                "min_coverage": 0,
                "categories": [
                    {
                        "name": "General",
                        "activities": [
                            {
                                "name": "Activity 100",
                                "code": 100,
                                "search_terms": ["alias-100"],
                                "color": "#000000",
                                "childItems": [],
                            }
                        ],
                    }
                ],
            }
        },
    }


def _study_payload(
    name_short: str,
    *,
    consent_text: Optional[dict] = None,
) -> dict:
    study = {
        "name": f"Runtime Settings Study {name_short}",
        "name_short": name_short,
        "description": "Integration test for admin runtime settings",
        "day_labels": [
            {
                "name": "monday",
                "display_order": 0,
                "display_names": {"en": "Monday", "sv": "Måndag"},
            }
        ],
        "study_participant_ids": [],
        "allow_unlisted_participants": True,
        "default_language": "en",
        "supported_languages": ["en", "sv"],
        "activities_json_data": {
            "en": _minimal_activities_payload("en"),
            "sv": _minimal_activities_payload("sv"),
        },
        "data_collection_start": "2024-01-01T00:00:00Z",
        "data_collection_end": "2028-12-31T23:59:59Z",
        "require_consent": False,
        "allow_skip_timeuse": False,
        "num_recent_activities_shown": 5,
        "time_step_minutes": 10,
        "min_duration_minutes": 10,
        "inactivity_timeout_minutes": 0,
        "hide_server_wide_links": False,
    }
    if consent_text is not None:
        study["study_text_consent"] = consent_text
    return {
        "mode": "create_only",
        "transaction_mode": "all_or_nothing",
        "studies": [study],
    }


async def _import_study(client: httpx.AsyncClient, payload: dict) -> str:
    response = await client.post(
        f"{BASE_URL}/api/admin/studies/import-config",
        json=payload,
        auth=ADMIN_AUTH,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["summary"]["created"] == 1, body
    return payload["studies"][0]["name_short"]


async def _delete_study(client: httpx.AsyncClient, name_short: str) -> None:
    response = await client.delete(
        f"{BASE_URL}/api/admin/studies/{name_short}",
        auth=ADMIN_AUTH,
    )
    assert response.status_code in {200, 404}


@pytest.mark.asyncio
async def test_runtime_settings_partial_update_keeps_other_fields():
    name_short = f"it_runtime_{uuid.uuid4().hex[:8]}"

    async with httpx.AsyncClient() as client:
        await _import_study(client, _study_payload(name_short))
        url = f"{BASE_URL}/api/admin/studies/{name_short}/runtime-settings"

        response = await client.patch(
            url,
            json={
                "num_recent_activities_shown": 0,
                "time_step_minutes": 15,
                "min_duration_minutes": 30,
                "allow_skip_timeuse": True,
                "hide_server_wide_links": True,
            },
            auth=ADMIN_AUTH,
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["changed"] == [
            "allow_skip_timeuse",
            "num_recent_activities_shown",
            "time_step_minutes",
            "min_duration_minutes",
            "hide_server_wide_links",
        ]
        assert body["settings"]["num_recent_activities_shown"] == 0
        assert body["settings"]["time_step_minutes"] == 15
        assert body["settings"]["min_duration_minutes"] == 30
        assert body["settings"]["allow_skip_timeuse"] is True
        assert body["settings"]["hide_server_wide_links"] is True

        partial = await client.patch(
            url,
            json={"allow_skip_timeuse": False},
            auth=ADMIN_AUTH,
        )
        assert partial.status_code == 200, partial.text
        settings_after = partial.json()["settings"]
        assert settings_after["allow_skip_timeuse"] is False
        assert settings_after["num_recent_activities_shown"] == 0
        assert settings_after["time_step_minutes"] == 15
        assert settings_after["min_duration_minutes"] == 30
        assert settings_after["hide_server_wide_links"] is True

        export = await client.get(
            f"{BASE_URL}/api/admin/export/studies-runtime-config",
            params={"study_name": name_short},
            auth=ADMIN_AUTH,
        )
        assert export.status_code == 200, export.text
        exported = export.json()["studies_config"]["studies"][0]
        assert exported["num_recent_activities_shown"] == 0
        assert exported["time_step_minutes"] == 15
        assert exported["min_duration_minutes"] == 30
        assert exported["hide_server_wide_links"] is True

        await _delete_study(client, name_short)


@pytest.mark.asyncio
async def test_runtime_settings_can_disable_the_review_skip_option():
    name_short = f"it_runtime_{uuid.uuid4().hex[:8]}"

    async with httpx.AsyncClient() as client:
        await _import_study(client, _study_payload(name_short))
        url = f"{BASE_URL}/api/admin/studies/{name_short}/runtime-settings"

        exported = await client.get(
            f"{BASE_URL}/api/admin/export/studies-runtime-config",
            params={"study_name": name_short},
            auth=ADMIN_AUTH,
        )
        assert exported.status_code == 200, exported.text
        assert (
            exported.json()["studies_config"]["studies"][0][
                "show_skip_option_in_review_screen"
            ]
            is True
        )

        response = await client.patch(
            url,
            json={
                "allow_skip_timeuse": True,
                "show_skip_option_in_review_screen": False,
            },
            auth=ADMIN_AUTH,
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["changed"] == [
            "allow_skip_timeuse",
            "show_skip_option_in_review_screen",
        ]
        assert body["settings"]["show_skip_option_in_review_screen"] is False

        await _delete_study(client, name_short)


@pytest.mark.asyncio
async def test_runtime_settings_validates_the_merged_timing_pair():
    name_short = f"it_runtime_{uuid.uuid4().hex[:8]}"

    async with httpx.AsyncClient() as client:
        await _import_study(client, _study_payload(name_short))
        url = f"{BASE_URL}/api/admin/studies/{name_short}/runtime-settings"

        invalid = await client.patch(
            url,
            json={"time_step_minutes": 15},
            auth=ADMIN_AUTH,
        )
        assert invalid.status_code == 400
        assert "at least time_step_minutes" in invalid.json()["detail"]

        valid = await client.patch(
            url,
            json={"time_step_minutes": 15, "min_duration_minutes": 30},
            auth=ADMIN_AUTH,
        )
        assert valid.status_code == 200, valid.text
        assert valid.json()["settings"]["time_step_minutes"] == 15
        assert valid.json()["settings"]["min_duration_minutes"] == 30

        await _delete_study(client, name_short)


@pytest.mark.asyncio
async def test_consent_activation_requires_text_for_every_supported_language():
    name_short = f"it_runtime_{uuid.uuid4().hex[:8]}"

    async with httpx.AsyncClient() as client:
        await _import_study(client, _study_payload(name_short))
        settings_url = f"{BASE_URL}/api/admin/studies/{name_short}/runtime-settings"

        # The bulk import path requires complete translations, so seed the
        # partial legacy state directly to exercise the activation guard.
        with Session(engine) as db:
            study = db.exec(select(Study).where(Study.name_short == name_short)).first()
            assert study is not None
            study.study_text_consent = {"en": "Consent EN"}
            db.add(study)
            db.commit()

        blocked = await client.patch(
            settings_url,
            json={"require_consent": True},
            auth=ADMIN_AUTH,
        )
        assert blocked.status_code == 400, blocked.text
        detail = blocked.json()["detail"]
        assert detail["code"] == "consent_text_incomplete"
        assert detail["missing_languages"] == ["sv"]

        # Unrelated edits must still work while the consent text is incomplete.
        unrelated = await client.patch(
            settings_url,
            json={"allow_skip_timeuse": True},
            auth=ADMIN_AUTH,
        )
        assert unrelated.status_code == 200, unrelated.text
        assert unrelated.json()["settings"]["require_consent"] is False

        texts = await client.get(
            f"{BASE_URL}/api/admin/studies/{name_short}/texts",
            auth=ADMIN_AUTH,
        )
        assert texts.status_code == 200, texts.text
        revision = texts.json()["revision"]
        added = await client.patch(
            f"{BASE_URL}/api/admin/studies/{name_short}/texts",
            json={
                "revision": revision,
                "values": {
                    "study_text_consent": {
                        "en": "Consent EN",
                        "sv": "Samtycke SV",
                    }
                },
            },
            auth=ADMIN_AUTH,
        )
        assert added.status_code == 200, added.text

        enabled = await client.patch(
            settings_url,
            json={"require_consent": True},
            auth=ADMIN_AUTH,
        )
        assert enabled.status_code == 200, enabled.text
        assert enabled.json()["settings"]["require_consent"] is True

        # While consent is required, the texts editor must not clear the text.
        texts = await client.get(
            f"{BASE_URL}/api/admin/studies/{name_short}/texts",
            auth=ADMIN_AUTH,
        )
        revision = texts.json()["revision"]
        cleared = await client.patch(
            f"{BASE_URL}/api/admin/studies/{name_short}/texts",
            json={"revision": revision, "values": {"study_text_consent": None}},
            auth=ADMIN_AUTH,
        )
        assert cleared.status_code == 400, cleared.text
        assert "requires consent" in cleared.json()["detail"]

        disabled = await client.patch(
            settings_url,
            json={"require_consent": False},
            auth=ADMIN_AUTH,
        )
        assert disabled.status_code == 200, disabled.text

        texts = await client.get(
            f"{BASE_URL}/api/admin/studies/{name_short}/texts",
            auth=ADMIN_AUTH,
        )
        revision = texts.json()["revision"]
        cleared = await client.patch(
            f"{BASE_URL}/api/admin/studies/{name_short}/texts",
            json={"revision": revision, "values": {"study_text_consent": None}},
            auth=ADMIN_AUTH,
        )
        assert cleared.status_code == 200, cleared.text

        await _delete_study(client, name_short)


@pytest.mark.asyncio
async def test_runtime_settings_rejects_unknown_and_negative_values():
    name_short = f"it_runtime_{uuid.uuid4().hex[:8]}"

    async with httpx.AsyncClient() as client:
        await _import_study(client, _study_payload(name_short))
        url = f"{BASE_URL}/api/admin/studies/{name_short}/runtime-settings"

        unknown = await client.patch(
            url,
            json={"not_a_setting": 1},
            auth=ADMIN_AUTH,
        )
        assert unknown.status_code == 422

        negative = await client.patch(
            url,
            json={"num_recent_activities_shown": -1},
            auth=ADMIN_AUTH,
        )
        assert negative.status_code == 422

        empty = await client.patch(url, json={}, auth=ADMIN_AUTH)
        assert empty.status_code == 400

        await _delete_study(client, name_short)


@pytest.mark.asyncio
async def test_runtime_settings_can_toggle_template_copy():
    name_short = f"it_runtime_{uuid.uuid4().hex[:8]}"

    async with httpx.AsyncClient() as client:
        await _import_study(client, _study_payload(name_short))
        url = f"{BASE_URL}/api/admin/studies/{name_short}/runtime-settings"

        response = await client.patch(
            url,
            json={"allow_template_copy": False},
            auth=ADMIN_AUTH,
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["changed"] == ["allow_template_copy"]
        assert body["settings"]["allow_template_copy"] is False

        export = await client.get(
            f"{BASE_URL}/api/admin/export/studies-runtime-config",
            params={"study_name": name_short},
            auth=ADMIN_AUTH,
        )
        assert export.status_code == 200, export.text
        exported = export.json()["studies_config"]["studies"][0]
        assert exported["allow_template_copy"] is False

        await _delete_study(client, name_short)


def _attention_section(html: str) -> str:
    """The rendered "needs attention" list, without the rest of the dashboard.

    The seeded fixture studies may legitimately raise the same warning, so a
    page-wide substring check cannot prove that *this* study was listed.
    """
    start = html.index('class="attention-list"')
    return html[start : html.index("</ul>", start)]


@pytest.mark.asyncio
async def test_overview_warns_about_a_timeout_in_an_open_study():
    """Open participation has no invitation link to reopen after a timeout."""
    name_short = f"it_runtime_open_timeout_{uuid.uuid4().hex[:8]}"

    async with httpx.AsyncClient() as client:
        # `_study_payload` is an open study with the timeout off.
        await _import_study(client, _study_payload(name_short))
        url = f"{BASE_URL}/api/admin/studies/{name_short}/runtime-settings"

        on = await client.patch(
            url,
            json={"inactivity_timeout_minutes": 10},
            auth=ADMIN_AUTH,
        )
        assert on.status_code == 200, on.text

        page = await client.get(f"{BASE_URL}/admin", auth=ADMIN_AUTH)
        assert page.status_code == 200, page.text
        attention = _attention_section(page.text)
        assert "Timeout on open study" in attention
        assert "Set the inactivity timeout to 0" in attention
        assert f"/admin/study/{name_short}" in attention

        off = await client.patch(
            url,
            json={"inactivity_timeout_minutes": 0},
            auth=ADMIN_AUTH,
        )
        assert off.status_code == 200, off.text

        page = await client.get(f"{BASE_URL}/admin", auth=ADMIN_AUTH)
        assert f"/admin/study/{name_short}" not in _attention_section(page.text)

        await _delete_study(client, name_short)


@pytest.mark.asyncio
async def test_runtime_settings_can_toggle_auxiliary_data_collection():
    name_short = f"it_runtime_aux_{uuid.uuid4().hex[:8]}"

    async with httpx.AsyncClient() as client:
        try:
            await _import_study(client, _study_payload(name_short))
            url = f"{BASE_URL}/api/admin/studies/{name_short}/runtime-settings"

            enabled = await client.patch(
                url,
                json={
                    "save_ux_events": True,
                    "save_browser_identification": True,
                },
                auth=ADMIN_AUTH,
            )
            assert enabled.status_code == 200, enabled.text
            settings_payload = enabled.json()["settings"]
            assert settings_payload["save_ux_events"] is True
            assert settings_payload["save_browser_identification"] is True

            with Session(engine) as db:
                study = db.exec(
                    select(Study).where(Study.name_short == name_short)
                ).one()
                assert study.save_ux_events is True
                assert study.save_browser_identification is True

            # Disabling one flag must leave the other alone.
            disabled = await client.patch(
                url,
                json={"save_ux_events": False},
                auth=ADMIN_AUTH,
            )
            assert disabled.status_code == 200, disabled.text
            assert disabled.json()["settings"]["save_ux_events"] is False
            assert (
                disabled.json()["settings"]["save_browser_identification"] is True
            )
            with Session(engine) as db:
                study = db.exec(
                    select(Study).where(Study.name_short == name_short)
                ).one()
                assert study.save_ux_events is False
                assert study.save_browser_identification is True
        finally:
            await _delete_study(client, name_short)


@pytest.mark.asyncio
async def test_study_contact_email_is_editable_at_runtime():
    name_short = f"it_runtime_{uuid.uuid4().hex[:8]}"

    async with httpx.AsyncClient() as client:
        await _import_study(client, _study_payload(name_short))
        url = f"{BASE_URL}/api/admin/studies/{name_short}/runtime-settings"
        config_url = f"{BASE_URL}/api/studies/{name_short}/study-config?lang=en"

        saved = await client.patch(
            url,
            json={"study_contact_email": "  study@example.org  "},
            auth=ADMIN_AUTH,
        )
        assert saved.status_code == 200, saved.text
        assert saved.json()["changed"] == ["study_contact_email"]
        assert saved.json()["settings"]["study_contact_email"] == "study@example.org"

        config = await client.get(config_url)
        assert config.status_code == 200, config.text
        assert config.json()["study_contact_email"] == "study@example.org"

        # An empty string clears the address; the contact page then falls back
        # to the deployment's technical support contact only.
        cleared = await client.patch(
            url,
            json={"study_contact_email": ""},
            auth=ADMIN_AUTH,
        )
        assert cleared.status_code == 200, cleared.text
        assert cleared.json()["settings"]["study_contact_email"] is None
        config_after = await client.get(config_url)
        assert config_after.json()["study_contact_email"] is None

        await _delete_study(client, name_short)


@pytest.mark.asyncio
async def test_study_contact_email_is_validated_at_runtime():
    name_short = f"it_runtime_{uuid.uuid4().hex[:8]}"

    async with httpx.AsyncClient() as client:
        await _import_study(client, _study_payload(name_short))
        url = f"{BASE_URL}/api/admin/studies/{name_short}/runtime-settings"

        rejected = await client.patch(
            url,
            json={"study_contact_email": "not-an-address"},
            auth=ADMIN_AUTH,
        )
        assert rejected.status_code == 400, rejected.text
        assert "study_contact_email" in rejected.json()["detail"]

        await _delete_study(client, name_short)
