import os

import httpx
import pytest

from trac_timeuse.settings import settings


BASE_SCHEME = os.getenv("TUD_BASE_SCHEME", "http://localhost:3000")
BASE_URL = f"{BASE_SCHEME}/{settings.rootpath.strip('/')}".rstrip("/")


@pytest.mark.asyncio
async def test_activities_config_requires_participant_for_restricted_study():
    """Ensure that requesting activities-config for a restricted study without
    a participant_id returns a 400 error, and succeeds when a valid pid is provided.
    """
    study_name_short = "adult_pilot_de2"
    # First participant of the study; fixture ids are opaque on purpose
    # (see backend/studies_config.json).
    participant_id = "Ey5NODuQktSHW6pSPf-FswNxD"
    async with httpx.AsyncClient() as client:
        # 1) Request WITHOUT participant_id -> should be rejected (400)
        resp_no_pid = await client.get(
            f"{BASE_URL}/api/studies/{study_name_short}/activities-config"
        )
        assert (
            resp_no_pid.status_code == 400
        ), f"Expected 400 when requesting activities-config without participant_id for restricted study, got {resp_no_pid.status_code}: {resp_no_pid.text}"

        # Response body should include a helpful message
        try:
            payload = resp_no_pid.json()
        except Exception:
            payload = {"detail": resp_no_pid.text}

        assert (
            "participant" in str(payload.get("detail", "")).lower()
            or "participant_id" in str(payload.get("detail", "")).lower()
        )

        # 2) Request WITH a valid participant_id -> should succeed (200)
        resp_with_pid = await client.get(
            f"{BASE_URL}/api/studies/{study_name_short}/activities-config",
            params={"participant_id": participant_id},
        )
        assert (
            resp_with_pid.status_code == 200
        ), f"Expected 200 when requesting activities-config with valid participant_id, got {resp_with_pid.status_code}: {resp_with_pid.text}"


@pytest.mark.asyncio
async def test_the_served_catalogue_carries_search_terms_per_language():
    """The demo study shows what a search term is for, in each language.

    Checking it through the API rather than the file proves the field survives
    import, storage and serialization; a term the client never receives is not a
    term. The 'default' study is the multilingual demo, so each language has to
    carry its own words - an English term in the German file would be
    unreachable for the participants it is meant for.
    """
    expected = {
        "de": (1249, ["weiß nicht mehr", "keine angabe"]),
        "en": (1249, ["do not remember", "no answer"]),
        "sv": (1249, ["minns inte", "inget svar"]),
    }

    async with httpx.AsyncClient(timeout=30.0) as client:
        for language, (code, terms) in expected.items():
            response = await client.get(
                f"{BASE_URL}/api/studies/default/activities-config",
                params={"lang": language},
            )
            assert response.status_code == 200, response.text
            catalogue = response.json()

            activities = [
                activity
                for timeline in catalogue["timeline"].values()
                for category in timeline["categories"]
                for activity in category["activities"]
            ]
            by_code = {activity["code"]: activity for activity in activities}
            assert code in by_code, f"default/{language} has no activity {code}"
            assert by_code[code]["search_terms"] == terms, f"default/{language}"

            # The field is a list of hidden phrases, never a rendered title: the
            # row keeps the name the participant sees.
            assert by_code[code]["name"] != by_code[code]["search_terms"][0]
