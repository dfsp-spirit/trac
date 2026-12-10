"""Integration tests for the optional participant feedback channel (issue #186).

Feedback is opt-in per study and deliberately unlinked: the route carries the
participant id, but no participant row is created and no id is stored with the
message. The admin page renders the participant-authored text escaped.
"""

import json
import os
import re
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
    return json.loads(
        (backend_root / "activities_default.json").read_text(encoding="utf-8")
    )


@pytest.fixture
def created_studies_for_cleanup():
    created = []
    yield created
    if not created:
        return
    with httpx.Client(timeout=60.0) as client:
        for study_name_short in reversed(list(dict.fromkeys(created))):
            response = client.delete(
                f"{BASE_URL}/api/admin/studies/{study_name_short}", auth=ADMIN_AUTH
            )
            if response.status_code not in (200, 404):
                raise AssertionError(
                    f"Unexpected cleanup status for '{study_name_short}': "
                    f"{response.status_code}"
                )


async def _import_study(
    client: httpx.AsyncClient,
    study_name_short: str,
    *,
    allow_diary_feedback: bool = True,
    save_browser_identification: bool = False,
) -> None:
    study = {
        "name": f"Feedback Test Study {study_name_short}",
        "name_short": study_name_short,
        "description": "Integration test for participant feedback",
        "day_labels": [
            {"name": "day_1", "display_order": 0, "display_names": {"en": "Day 1"}}
        ],
        "study_participant_ids": [],
        "allow_unlisted_participants": True,
        "default_language": "en",
        "supported_languages": ["en"],
        "activities_json_data": {"en": _load_activities_template()},
        "data_collection_start": "2024-01-01T00:00:00Z",
        "data_collection_end": "2028-12-31T23:59:59Z",
        "allow_diary_feedback": allow_diary_feedback,
        "save_browser_identification": save_browser_identification,
    }
    response = await client.post(
        f"{BASE_URL}/api/admin/studies/import-config",
        json={
            "mode": "create_only",
            "transaction_mode": "all_or_nothing",
            "studies": [study],
        },
        auth=ADMIN_AUTH,
    )
    assert response.status_code == 200, response.text
    summary = response.json()["summary"]
    assert summary["created"] == 1, summary
    assert summary["failed"] == 0, response.json()


async def _submit(
    client: httpx.AsyncClient,
    study_name_short: str,
    participant_id: str,
    **overrides,
) -> httpx.Response:
    body = {
        "client_uuid": str(uuid.uuid4()),
        "source": "menu",
        "stage": "diary",
        "viewport_class": "phone",
        "language": "en",
        "app_version": "test",
    }
    body.update(overrides)
    return await client.post(
        f"{BASE_URL}/api/studies/{study_name_short}/participants/{participant_id}"
        "/feedback",
        json=body,
    )


@pytest.mark.asyncio
async def test_feedback_is_stored_idempotently_and_shown_in_the_admin(
    created_studies_for_cleanup,
):
    study_name_short = f"it_feedback_{uuid.uuid4().hex[:8]}"
    participant_id = f"it_feedback_p_{uuid.uuid4().hex[:6]}"
    client_uuid = str(uuid.uuid4())
    message = "The activity list was hard to find on my phone."
    created_studies_for_cleanup.append(study_name_short)

    async with httpx.AsyncClient(timeout=30.0) as client:
        await _import_study(client, study_name_short)

        config = await client.get(
            f"{BASE_URL}/api/studies/{study_name_short}/study-config",
            params={"participant_id": participant_id, "lang": "en"},
        )
        assert config.status_code == 200, config.text
        assert config.json()["allow_diary_feedback"] is True

        first = await _submit(
            client,
            study_name_short,
            participant_id,
            client_uuid=client_uuid,
            message=message,
            category="did_not_understand",
        )
        assert first.status_code == 200, first.text
        assert first.json() == {"saved": True, "duplicate": False}

        again = await _submit(
            client,
            study_name_short,
            participant_id,
            client_uuid=client_uuid,
            message=message,
            category="did_not_understand",
        )
        assert again.status_code == 200, again.text
        assert again.json() == {"saved": True, "duplicate": True}

        page = await client.get(
            f"{BASE_URL}/admin/study/{study_name_short}/feedback",
            auth=ADMIN_AUTH,
        )
        assert page.status_code == 200, page.text
        assert message in page.text
        assert page.text.count(message) == 1

        # The route names a participant, but the submission must not create a
        # participant row: an open study would otherwise gain a roster entry for
        # someone who only sent feedback.
        detail = await client.get(
            f"{BASE_URL}/admin/study/{study_name_short}", auth=ADMIN_AUTH
        )
        assert detail.status_code == 200, detail.text
        match = re.search(
            r"stat-value\">(\d+)</div><div class=\"stat-label\">Participants",
            detail.text,
        )
        assert match is not None, detail.text
        assert match.group(1) == "0"

        export = await client.get(
            f"{BASE_URL}/admin/study/{study_name_short}/feedback/export.csv",
            auth=ADMIN_AUTH,
        )
        assert export.status_code == 200, export.text
        assert "message" in export.text.splitlines()[0]
        assert message in export.text


@pytest.mark.asyncio
async def test_the_device_summary_rides_along_only_when_the_study_collects_it(
    created_studies_for_cleanup,
):
    collecting = f"it_feedback_{uuid.uuid4().hex[:8]}"
    plain = f"it_feedback_{uuid.uuid4().hex[:8]}"
    created_studies_for_cleanup.extend([collecting, plain])
    android_pid = f"it_feedback_t_{uuid.uuid4().hex[:6]}"
    plain_pid = f"it_feedback_u_{uuid.uuid4().hex[:6]}"
    message = "The activity list did not open on my phone."
    # The endpoint stores the request's own User-Agent header, so the header is
    # what the app would have sent.
    android_ua = (
        "Mozilla/5.0 (Linux; Android 14; Pixel 7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/141.0.0.0 Mobile Safari/537.36"
    )

    async with httpx.AsyncClient(timeout=30.0) as client:
        await _import_study(client, collecting, save_browser_identification=True)
        await _import_study(client, plain)

        # The snapshot the app sends on every load; the server stores it on the
        # participant row and the feedback endpoint summarises it from there.
        captured = await client.post(
            f"{BASE_URL}/api/studies/{collecting}/participants/{android_pid}/client-info",
            headers={"User-Agent": android_ua},
            json={"client_info": {"language": "en"}},
        )
        assert captured.status_code == 200, captured.text

        first = await _submit(
            client, collecting, android_pid, message=message
        )
        assert first.status_code == 200, first.text

        second = await _submit(client, plain, plain_pid, message=message)
        assert second.status_code == 200, second.text

        export = await client.get(
            f"{BASE_URL}/admin/study/{collecting}/feedback/export.csv",
            auth=ADMIN_AUTH,
        )
        assert export.status_code == 200, export.text
        header = export.text.splitlines()[0]
        assert "client_browser" in header
        row = next(line for line in export.text.splitlines() if message in line)
        assert "Chrome" in row
        assert "Android" in row
        assert "Phone" in row

        # The study that does not collect device data gets no summary: the row
        # stays exactly as unlinked as before.
        plain_export = await client.get(
            f"{BASE_URL}/admin/study/{plain}/feedback/export.csv",
            auth=ADMIN_AUTH,
        )
        assert plain_export.status_code == 200, plain_export.text
        plain_row = next(
            line for line in plain_export.text.splitlines() if message in line
        )
        assert "Chrome" not in plain_row


@pytest.mark.asyncio
async def test_feedback_text_is_escaped_on_the_admin_page(
    created_studies_for_cleanup,
):
    study_name_short = f"it_feedback_{uuid.uuid4().hex[:8]}"
    participant_id = f"it_feedback_q_{uuid.uuid4().hex[:6]}"
    created_studies_for_cleanup.append(study_name_short)

    async with httpx.AsyncClient(timeout=30.0) as client:
        await _import_study(client, study_name_short)
        response = await _submit(
            client,
            study_name_short,
            participant_id,
            message="<b>nick</b> & hello\nsecond line",
        )
        assert response.status_code == 200, response.text

        page = await client.get(
            f"{BASE_URL}/admin/study/{study_name_short}/feedback",
            auth=ADMIN_AUTH,
        )
        assert page.status_code == 200, page.text
        assert "&lt;b&gt;nick&lt;/b&gt; &amp; hello" in page.text
        assert "<b>nick</b>" not in page.text


@pytest.mark.asyncio
async def test_a_study_without_the_option_refuses_feedback(
    created_studies_for_cleanup,
):
    study_name_short = f"it_feedback_{uuid.uuid4().hex[:8]}"
    participant_id = f"it_feedback_r_{uuid.uuid4().hex[:6]}"
    created_studies_for_cleanup.append(study_name_short)

    async with httpx.AsyncClient(timeout=30.0) as client:
        await _import_study(
            client, study_name_short, allow_diary_feedback=False
        )

        response = await _submit(
            client, study_name_short, participant_id, message="hello"
        )
        assert response.status_code == 403, response.text
        assert response.json()["detail"]["code"] == "feedback_not_allowed"

        config = await client.get(
            f"{BASE_URL}/api/studies/{study_name_short}/study-config",
            params={"participant_id": participant_id, "lang": "en"},
        )
        assert config.status_code == 200, config.text
        assert config.json()["allow_diary_feedback"] is False


@pytest.mark.asyncio
async def test_a_too_short_or_unknown_submission_is_refused(
    created_studies_for_cleanup,
):
    study_name_short = f"it_feedback_{uuid.uuid4().hex[:8]}"
    participant_id = f"it_feedback_s_{uuid.uuid4().hex[:6]}"
    created_studies_for_cleanup.append(study_name_short)

    async with httpx.AsyncClient(timeout=30.0) as client:
        await _import_study(client, study_name_short)

        empty = await _submit(client, study_name_short, participant_id)
        assert empty.status_code == 400, empty.text
        assert empty.json()["detail"]["code"] == "feedback.too_short"
        assert empty.json()["detail"]["min_chars"] == 10

        short = await _submit(
            client, study_name_short, participant_id, message="too short"
        )
        assert short.status_code == 400, short.text
        assert short.json()["detail"]["code"] == "feedback.too_short"

        unknown = await _submit(
            client,
            study_name_short,
            participant_id,
            message="hi",
            category="not-a-category",
        )
        assert unknown.status_code == 400, unknown.text
        assert unknown.json()["detail"]["code"] == "feedback.unknown_category"

        bad_uuid = await _submit(
            client,
            study_name_short,
            participant_id,
            client_uuid="not-a-uuid",
            message="hi",
        )
        assert bad_uuid.status_code == 400, bad_uuid.text
        assert bad_uuid.json()["detail"]["code"] == "feedback.invalid_uuid"
