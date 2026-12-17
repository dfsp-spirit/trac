"""The study contact settings in the participant study-config payload (issue #193)."""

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


def _load_activities_template() -> dict:
    backend_root = Path(__file__).resolve().parents[2]
    activities_file = backend_root / "activities_default.json"
    return json.loads(activities_file.read_text(encoding="utf-8"))


@pytest.fixture
def created_studies_for_cleanup():
    created_studies = []
    yield created_studies

    if not created_studies:
        return

    unique_names = list(dict.fromkeys(created_studies))
    with httpx.Client(timeout=60.0) as client:
        for study_name_short in reversed(unique_names):
            delete_response = client.delete(
                f"{BASE_URL}/api/admin/studies/{study_name_short}",
                auth=ADMIN_AUTH,
            )
            if delete_response.status_code not in (200, 404):
                raise AssertionError(
                    f"Unexpected cleanup status for study '{study_name_short}': "
                    f"{delete_response.status_code}"
                )


def _study_payload(study_name_short: str, **overrides) -> dict:
    activities_en = _load_activities_template()
    activities_en.setdefault("general", {})["language"] = "en"
    activities_sv = json.loads(json.dumps(activities_en))
    activities_sv["general"]["language"] = "sv"
    payload = {
        "name": f"Contact Test Study {study_name_short}",
        "name_short": study_name_short,
        "description": "Integration test for study contact settings",
        "day_labels": [
            {
                "name": "monday",
                "display_order": 0,
                "display_names": {"en": "Monday", "sv": "Måndag"},
            },
        ],
        "study_participant_ids": [],
        "allow_unlisted_participants": True,
        "default_language": "en",
        "supported_languages": ["en", "sv"],
        "activities_json_data": {"en": activities_en, "sv": activities_sv},
        "study_text_intro": {"en": "Intro", "sv": "Intro"},
        "study_text_end_completed": {"en": "Done", "sv": "Klar"},
        "study_text_end_skipped": {"en": "Skipped", "sv": "Hoppade över"},
        "data_collection_start": "2024-01-01T00:00:00Z",
        "data_collection_end": "2028-12-31T23:59:59Z",
    }
    payload.update(overrides)
    return payload


async def _import_study(client: httpx.AsyncClient, payload: dict) -> httpx.Response:
    return await client.post(
        f"{BASE_URL}/api/admin/studies/import-config",
        json={
            "mode": "create_only",
            "transaction_mode": "all_or_nothing",
            "studies": [payload],
        },
        auth=ADMIN_AUTH,
    )


@pytest.mark.asyncio
async def test_study_config_carries_the_contact_and_the_localized_note(
    created_studies_for_cleanup,
):
    study_name_short = f"it_contact_{uuid.uuid4().hex[:8]}"
    created_studies_for_cleanup.append(study_name_short)

    async with httpx.AsyncClient(timeout=30.0) as client:
        import_response = await _import_study(
            client,
            _study_payload(
                study_name_short,
                study_contact_email="  study@example.org  ",
                study_contact_note={
                    "en": "Mention your participant code.",
                    "sv": "Ange din deltagarkod.",
                },
            ),
        )
        assert import_response.status_code == 200, import_response.text
        assert import_response.json()["summary"]["created"] == 1, import_response.text

        for language, expected_note in (
            ("en", "Mention your participant code."),
            ("sv", "Ange din deltagarkod."),
        ):
            response = await client.get(
                f"{BASE_URL}/api/studies/{study_name_short}/study-config?lang={language}"
            )
            assert response.status_code == 200, response.text
            data = response.json()
            assert data["study_contact_email"] == "study@example.org"
            assert data["study_contact_note"] == expected_note
            support = data["support_contact"]
            assert support is None or (
                isinstance(support, str)
                and (
                    support.startswith(("http://", "https://"))
                    or "@" in support
                )
            ), f"support_contact should be null, an email or a URL, got {support!r}"


@pytest.mark.asyncio
async def test_study_without_contact_sends_nulls(created_studies_for_cleanup):
    study_name_short = f"it_contact_{uuid.uuid4().hex[:8]}"
    created_studies_for_cleanup.append(study_name_short)

    async with httpx.AsyncClient(timeout=30.0) as client:
        import_response = await _import_study(
            client, _study_payload(study_name_short)
        )
        assert import_response.status_code == 200, import_response.text
        assert import_response.json()["summary"]["created"] == 1, import_response.text

        response = await client.get(
            f"{BASE_URL}/api/studies/{study_name_short}/study-config?lang=en"
        )

    assert response.status_code == 200, response.text
    data = response.json()
    assert "study_contact_email" in data
    assert data["study_contact_email"] is None
    assert data["study_contact_note"] is None


@pytest.mark.asyncio
async def test_invalid_study_contact_email_is_rejected_on_import(
    created_studies_for_cleanup,
):
    study_name_short = f"it_contact_{uuid.uuid4().hex[:8]}"
    created_studies_for_cleanup.append(study_name_short)

    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await _import_study(
            client,
            _study_payload(
                study_name_short, study_contact_email="not-an-address"
            ),
        )

    assert response.status_code == 422, response.text
