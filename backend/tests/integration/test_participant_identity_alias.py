"""The alias policy: links, admin lookup and runtime-config fidelity."""

import csv
import io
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


@pytest.fixture
def created_studies_for_cleanup():
    created: list[str] = []
    yield created

    if not created:
        return

    with httpx.Client(timeout=60.0) as client:
        for name_short in reversed(list(dict.fromkeys(created))):
            response = client.delete(
                f"{BASE_URL}/api/admin/studies/{name_short}", auth=ADMIN_AUTH
            )
            if response.status_code not in (200, 404):
                raise AssertionError(
                    f"Unexpected cleanup status for '{name_short}': "
                    f"{response.status_code}"
                )


def _activities_payload() -> dict:
    backend_root = Path(__file__).resolve().parents[2]
    return json.loads(
        (backend_root / "activities_default.json").read_text(encoding="utf-8")
    )


def _study_payload(
    name_short: str,
    supplied_ids: list[str],
    *,
    external_task: bool = False,
) -> dict:
    study = {
        "mode": "create_only",
        "transaction_mode": "all_or_nothing",
        "studies": [
            {
                "name": f"Alias Study {name_short}",
                "name_short": name_short,
                "description": "Integration test for the alias policy",
                "day_labels": [
                    {
                        "name": "monday",
                        "display_order": 0,
                        "display_names": {"en": "Monday"},
                    }
                ],
                "study_participant_ids": supplied_ids,
                "participant_id_policy": "alias",
                "allow_unlisted_participants": False,
                "default_language": "en",
                "supported_languages": ["en"],
                "activities_json_data": {"en": _activities_payload()},
                "data_collection_start": "2024-01-01T00:00:00Z",
                "data_collection_end": "2028-12-31T23:59:59Z",
            }
        ],
    }
    if external_task:
        study["studies"][0]["external_tasks"] = [
            {
                "task_key": "payment",
                "name": {"en": "Payment Survey"},
                "description": {"en": "Complete payment handoff."},
                "outbound_url": (
                    "https://example.org/payment?pid={participant_id}"
                    "&study={study_name}&task={task_key}&survey_token={survey_token}"
                ),
                "confirmation_type": "none",
                "outbound_tokens": [
                    {
                        "name": "survey_token",
                        "by_participant": {
                            supplied_id: f"tok-{supplied_id}"
                            for supplied_id in supplied_ids
                        },
                    }
                ],
            }
        ]
    return study


async def _create_study(client, name_short, supplied_ids, *, external_task=False):
    response = await client.post(
        f"{BASE_URL}/api/admin/studies/import-config",
        json=_study_payload(
            name_short, supplied_ids, external_task=external_task
        ),
        auth=ADMIN_AUTH,
    )
    assert response.status_code == 200, response.text


async def _export(client, name_short):
    response = await client.get(
        f"{BASE_URL}/api/admin/export/studies-runtime-config",
        params={"study_name": name_short, "mode": "embedded_json"},
        auth=ADMIN_AUTH,
    )
    assert response.status_code == 200, response.text
    return response.json()["studies_config"]["studies"][0]


@pytest.mark.asyncio
async def test_invitation_links_use_aliases_and_keep_supplied_ids_out(
    created_studies_for_cleanup,
):
    study = f"it_alias_inv_{uuid.uuid4().hex[:8]}"
    supplied_ids = ["person_a", "person_b"]

    async with httpx.AsyncClient(timeout=60.0) as client:
        await _create_study(client, study, supplied_ids)
        created_studies_for_cleanup.append(study)

        export = await _export(client, study)
        identities = export["participant_identities"]
        assert set(identities) == set(supplied_ids)
        assert all(alias != supplied for supplied, alias in identities.items())

        response = await client.get(
            f"{BASE_URL}/api/admin/studies/{study}/export-invitation-links",
            auth=ADMIN_AUTH,
        )

    assert response.status_code == 200, response.text
    rows = list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))
    assert rows[0] == [
        "supplied_participant_id",
        "participant_id",
        "invitation_link",
    ]
    by_supplied = {row[0]: row for row in rows[1:]}
    assert set(by_supplied) == set(supplied_ids)
    for supplied_id, row in by_supplied.items():
        assert row[1] == identities[supplied_id]
        assert identities[supplied_id] in row[2]
        assert supplied_id not in row[2]


@pytest.mark.asyncio
async def test_admin_supplied_id_lookup_redirects_to_the_alias(
    created_studies_for_cleanup,
):
    study = f"it_alias_lookup_{uuid.uuid4().hex[:8]}"
    supplied_id = "person_lookup"

    async with httpx.AsyncClient(timeout=60.0) as client:
        await _create_study(client, study, [supplied_id])
        created_studies_for_cleanup.append(study)
        alias = (await _export(client, study))["participant_identities"][supplied_id]

        response = await client.post(
            f"{BASE_URL}/admin/participant-management/lookup",
            data={"study_name_short": study, "supplied_participant_id": supplied_id},
            auth=ADMIN_AUTH,
            follow_redirects=False,
        )
        redirect_target = response.headers.get("location", "")
        page = await client.get(
            str(response.url.join(redirect_target)), auth=ADMIN_AUTH
        )

    assert response.status_code == 303
    assert f"participant={alias}" in redirect_target
    assert supplied_id not in redirect_target
    assert page.status_code == 200, page.text
    assert alias in page.text
    assert supplied_id in page.text


@pytest.mark.asyncio
async def test_runtime_config_roundtrip_preserves_the_alias_mapping(
    created_studies_for_cleanup,
):
    study = f"it_alias_rt_{uuid.uuid4().hex[:8]}"
    supplied_ids = ["person_a", "person_b"]

    async with httpx.AsyncClient(timeout=60.0) as client:
        await _create_study(client, study, supplied_ids, external_task=True)
        created_studies_for_cleanup.append(study)
        exported = await _export(client, study)

        clone = f"{study}_copy"
        clone_payload = dict(exported)
        clone_payload["name_short"] = clone
        clone_payload["name"] = f"Alias Study {clone}"
        imported = await client.post(
            f"{BASE_URL}/api/admin/studies/import-config",
            auth=ADMIN_AUTH,
            json={
                "mode": "create_only",
                "transaction_mode": "all_or_nothing",
                "studies": [clone_payload],
            },
        )
        assert imported.status_code == 200, imported.text
        created_studies_for_cleanup.append(clone)

        clone_export = await _export(client, clone)

    assert clone_export["participant_id_policy"] == "alias"
    assert clone_export["participant_identities"] == exported["participant_identities"]
    assert (
        clone_export["external_tasks"][0]["outbound_tokens"][0]["by_participant"]
        == exported["external_tasks"][0]["outbound_tokens"][0]["by_participant"]
    )
    assert set(clone_export["study_participant_ids"]) == set(supplied_ids)
