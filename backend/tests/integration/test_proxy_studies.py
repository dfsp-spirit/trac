"""Proxy studies end to end: the roster, the sequence and the refusals.

These are the acceptance scenarios from
``dev_tools/plans/proxy_studies_implementation.md`` §7. They need a running
backend (``./test_backend_integration.sh``) and the field-encryption key set, and
they create everything through the real admin and participant endpoints - the
roster upload is the only way a proxy study gets participants, so using it is
part of what is under test.
"""

import csv
import io
import json
import os
import re
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from trac_timeuse.settings import settings

BASE_SCHEME = os.getenv("TUD_BASE_SCHEME", "http://localhost:3000")
BASE_URL = f"{BASE_SCHEME}/{settings.rootpath.strip('/')}".rstrip("/")
ADMIN_AUTH = (settings.admin_username, settings.admin_password)


def _downloaded_text(response) -> str:
    """Admin downloads are BOM-prefixed for Excel; decode past the mark."""
    return response.content.decode("utf-8-sig")


def _activities_payload() -> dict:
    return {
        "general": {"app_name": "TRAC", "version": "1.0", "language": "en"},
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


def _external_task() -> dict:
    """One callback task with no tokens yet: a proxy roster supplies the pids."""
    return {
        "task_key": "survey",
        "task_level": 1,
        "name": {"en": "Fill in the survey"},
        "description": {"en": "One short survey."},
        "confirmation_type": "callback",
        "outbound_tokens": [{"name": "survey_token", "by_participant": {}}],
        "outbound_url": "https://example.org/s?token={survey_token}",
    }


def _study_config(
    name_short: str,
    *,
    require_diary_before_external_tasks: bool = False,
    external_tasks: list[dict] | None = None,
    allow_template_copy: bool = True,
    study_text_proxy_handoff: dict | None = None,
    require_consent: bool = False,
    study_text_instructions: dict | None = None,
) -> dict:
    study = {
        "name": f"Proxy {name_short}",
        "name_short": name_short,
        "report_mode": "proxy",
        "allow_unlisted_participants": False,
        "is_listed_publicly": False,
        "allow_skip_timeuse": True,
        "allow_template_copy": allow_template_copy,
        "require_consent": require_consent,
        "default_language": "en",
        "supported_languages": ["en"],
        "day_labels": [
            {
                "name": "day1",
                "display_order": 0,
                "display_names": {"en": "Day 1"},
            }
        ],
        "participant_id_policy": "as_supplied",
        "study_participant_ids": [],
        "activities_json_data": {"en": _activities_payload()},
        "data_collection_start": "2024-01-01T00:00:00Z",
        "data_collection_end": "2030-12-31T23:59:59Z",
        "require_diary_before_external_tasks": require_diary_before_external_tasks,
    }
    if external_tasks is not None:
        study["external_tasks"] = external_tasks
    if study_text_proxy_handoff is not None:
        study["study_text_proxy_handoff"] = study_text_proxy_handoff
    if study_text_instructions is not None:
        study["study_text_instructions"] = study_text_instructions
    if require_consent:
        study["study_text_consent"] = {"en": "I agree to take part."}
    return {"studies": [study]}


async def _create_proxy_study(
    client: httpx.AsyncClient,
    *,
    require_diary_before_external_tasks: bool = False,
    external_tasks: list[dict] | None = None,
    allow_template_copy: bool = True,
    study_text_proxy_handoff: dict | None = None,
    require_consent: bool = False,
    study_text_instructions: dict | None = None,
) -> str:
    name_short = f"it_proxy_{uuid.uuid4().hex[:8]}"
    response = await client.post(
        f"{BASE_URL}/api/admin/studies/create-from-files",
        auth=ADMIN_AUTH,
        data={"mode": "full_study_embedded"},
        files={
            "studies_config_file": (
                "studies_config.json",
                json.dumps(
                    _study_config(
                        name_short,
                        require_diary_before_external_tasks=require_diary_before_external_tasks,
                        external_tasks=external_tasks,
                        allow_template_copy=allow_template_copy,
                        study_text_proxy_handoff=study_text_proxy_handoff,
                        require_consent=require_consent,
                        study_text_instructions=study_text_instructions,
                    )
                ).encode("utf-8"),
                "application/json",
            )
        },
    )
    assert response.status_code == 200, response.text
    return name_short


def _roster(parent: str, children: list[tuple[str, str]], deadline: str) -> bytes:
    """A roster file as the institute sends it: plain text (decision 26)."""
    lines = ["parent_id,subject_id,subject_name,latest_possible_submission_at"]
    for child_id, name in children:
        lines.append(",".join([parent, child_id, name, deadline]))
    return ("\n".join(lines) + "\n").encode("utf-8")


def _twins_roster(
    parent: str, twins: list[tuple[str, str]], deadline: str
) -> bytes:
    """A twins short-format row: one parent and both twins, tab-separated."""
    lines = [
        "parent_uid\ttwin1_uid\ttwin1_firstname\ttwin2_uid\ttwin2_firstname"
        "\tlatest_possible_submission_date"
    ]
    (first_id, first_name), (second_id, second_name) = twins
    lines.append(
        "\t".join([parent, first_id, first_name, second_id, second_name, deadline])
    )
    return ("\n".join(lines) + "\n").encode("utf-8")


async def _upload_twins_roster(
    client: httpx.AsyncClient, study: str, content: bytes
) -> httpx.Response:
    return await client.post(
        f"{BASE_URL}/api/admin/studies/{study}/import-twins-roster",
        auth=ADMIN_AUTH,
        files={"file": ("twins.tsv", content, "text/tab-separated-values")},
    )


def _self_study_config(name_short: str) -> dict:
    """A self-report study, for the twins endpoint's proxy-only refusal."""
    return {
        "studies": [
            {
                "name": f"Self {name_short}",
                "name_short": name_short,
                "participant_id_policy": "as_supplied",
                "allow_unlisted_participants": False,
                "default_language": "en",
                "supported_languages": ["en"],
                "day_labels": [
                    {
                        "name": "day1",
                        "display_order": 0,
                        "display_names": {"en": "Day 1"},
                    }
                ],
                "study_participant_ids": [],
                "activities_json_data": {"en": _activities_payload()},
                "data_collection_start": "2024-01-01T00:00:00Z",
                "data_collection_end": "2030-12-31T23:59:59Z",
            }
        ]
    }


async def _upload_roster(
    client: httpx.AsyncClient, study: str, content: bytes
) -> httpx.Response:
    return await client.post(
        f"{BASE_URL}/api/admin/studies/{study}/import-participants",
        auth=ADMIN_AUTH,
        files={"file": ("roster.csv", content, "text/csv")},
    )


async def _study_config_payload(
    client: httpx.AsyncClient, study: str, participant_id: str
) -> httpx.Response:
    return await client.get(
        f"{BASE_URL}/api/studies/{study}/study-config",
        params={"participant_id": participant_id},
    )


async def _fill_one_day(client: httpx.AsyncClient, study: str, parent: str) -> None:
    """Give the active child's questionnaire one entry, so it can be submitted.

    The study has a single day label and a coverage requirement, so submitting
    without an entry is refused - exactly as for a self-report participant.
    """
    response = await client.post(
        f"{BASE_URL}/api/studies/{study}/participants/{parent}/activities",
        json={
            "items": [
                {
                    "activity_code": 100,
                    "activity_name": "Activity 100",
                    "start_minutes": 600,
                    "end_minutes": 660,
                    "day_label_indexes": [0],
                }
            ]
        },
    )
    assert response.status_code == 201, response.text


def _deadline() -> str:
    return (datetime.now(UTC) + timedelta(days=30)).isoformat()


async def _finish_family(
    client: httpx.AsyncClient, study: str, parent: str = "p1", *, children: int
) -> httpx.Response:
    """Submit one filled day for each child, in roster order."""
    response: httpx.Response | None = None
    for _ in range(children):
        await _fill_one_day(client, study, parent)
        response = await client.post(
            f"{BASE_URL}/api/studies/{study}/participants/{parent}/diary/submit"
        )
        assert response.status_code == 200, response.text
    assert response is not None
    return response


async def _import_tokens(
    client: httpx.AsyncClient,
    study: str,
    task_key: str,
    tokens: dict[str, str],
) -> httpx.Response:
    body = "pid," + task_key + "\n"
    body += "\n".join(f"{pid},{token}" for pid, token in tokens.items()) + "\n"
    return await client.post(
        f"{BASE_URL}/api/admin/studies/{study}/import-external-tokens",
        auth=ADMIN_AUTH,
        files={"file": ("tokens.csv", body.encode("utf-8"), "text/csv")},
    )


async def _export_token_rows(
    client: httpx.AsyncClient, study: str
) -> dict[str, dict[str, str]]:
    response = await client.get(
        f"{BASE_URL}/api/admin/studies/{study}/export-tokens",
        params={"format": "csv"},
        auth=ADMIN_AUTH,
    )
    assert response.status_code == 200, response.text
    return {row["pid"]: row for row in csv.DictReader(io.StringIO(_downloaded_text(response)))}


def _only_task(payload: dict) -> dict:
    tasks = payload.get("external_tasks") or []
    assert len(tasks) == 1, tasks
    return tasks[0]


@pytest.mark.asyncio
async def test_roster_import_creates_families_and_refuses_child_credentials():
    async with httpx.AsyncClient() as client:
        study = await _create_proxy_study(client)
        upload = await _upload_roster(
            client,
            study,
            _roster("p1", [("c1", "Ada"), ("c2", "Bo")], _deadline()),
        )
        assert upload.status_code == 200, upload.text
        summary = upload.json()["summary"]
        assert summary["families"] == 1
        assert summary["children_created"] == 2

        # The parent sees the first child's name.
        parent_view = await _study_config_payload(client, study, "p1")
        assert parent_view.status_code == 200, parent_view.text
        payload = parent_view.json()
        assert payload["participant_display_name"] == "Ada"
        assert payload["proxy"]["active"]["participant_id"] == "c1"
        assert payload["proxy"]["active"]["index"] == 1
        assert payload["proxy"]["total"] == 2

        # A child's id is not a credential (the acceptance criterion).
        for path in ("study-config", "activities-config"):
            refused = await client.get(
                f"{BASE_URL}/api/studies/{study}/{path}",
                params={"participant_id": "c1"},
            )
            assert refused.status_code == 403, (path, refused.text)
            assert refused.json()["detail"]["code"] == "proxy_not_allowed"

        refused_diary = await client.get(
            f"{BASE_URL}/api/studies/{study}/participants/c1/diary"
        )
        assert refused_diary.status_code == 403


@pytest.mark.asyncio
async def test_a_twins_roster_imports_one_family_with_two_children():
    async with httpx.AsyncClient() as client:
        study = await _create_proxy_study(client)
        upload = await _upload_twins_roster(
            client,
            study,
            _twins_roster("p1", [("c1", "Ada"), ("c2", "Bo")], "2030-01-01"),
        )
        assert upload.status_code == 200, upload.text
        body = upload.json()
        assert body["layout"] == "twins"
        assert body["summary"]["families"] == 1
        assert body["summary"]["children_created"] == 2

        payload = (await _study_config_payload(client, study, "p1")).json()
        assert payload["participant_display_name"] == "Ada"
        assert payload["proxy"]["active"]["participant_id"] == "c1"
        assert payload["proxy"]["total"] == 2


@pytest.mark.asyncio
async def test_a_twins_roster_is_only_for_proxy_studies():
    name_short = f"it_self_{uuid.uuid4().hex[:8]}"
    async with httpx.AsyncClient() as client:
        created = await client.post(
            f"{BASE_URL}/api/admin/studies/create-from-files",
            auth=ADMIN_AUTH,
            data={"mode": "full_study_embedded"},
            files={
                "studies_config_file": (
                    "studies_config.json",
                    json.dumps(_self_study_config(name_short)).encode("utf-8"),
                    "application/json",
                )
            },
        )
        assert created.status_code == 200, created.text

        refused = await _upload_twins_roster(
            client,
            name_short,
            _twins_roster("p1", [("c1", "Ada"), ("c2", "Bo")], "2030-01-01"),
        )
        assert refused.status_code == 400, refused.text
        assert "only for proxy studies" in refused.json()["detail"]


async def _start_family(client: httpx.AsyncClient, study: str, credential: str = "p1") -> None:
    response = await client.post(
        f"{BASE_URL}/api/studies/{study}/participants/{credential}/study/start"
    )
    assert response.status_code == 200, response.text


@pytest.mark.asyncio
async def test_submitting_one_child_moves_the_family_to_the_next():
    async with httpx.AsyncClient() as client:
        study = await _create_proxy_study(client)
        await _upload_roster(
            client,
            study,
            _roster("p1", [("c1", "Ada"), ("c2", "Bo")], _deadline()),
        )

        await _start_family(client, study)
        await _fill_one_day(client, study, "p1")
        first = await client.post(
            f"{BASE_URL}/api/studies/{study}/participants/p1/diary/submit"
        )
        assert first.status_code == 200, first.text
        assert first.json()["stage"] == "diary"

        after = (await _study_config_payload(client, study, "p1")).json()
        assert after["proxy"]["active"]["participant_id"] == "c2"
        assert after["participant_display_name"] == "Bo"

        await _fill_one_day(client, study, "p1")
        second = await client.post(
            f"{BASE_URL}/api/studies/{study}/participants/p1/diary/submit"
        )
        assert second.status_code == 200, second.text
        assert second.json()["stage"] == "done"


@pytest.mark.asyncio
async def test_skipping_closes_every_unfinished_child():
    async with httpx.AsyncClient() as client:
        study = await _create_proxy_study(client)
        await _upload_roster(
            client,
            study,
            _roster("p1", [("c1", "Ada"), ("c2", "Bo")], _deadline()),
        )
        await _fill_one_day(client, study, "p1")
        await client.post(
            f"{BASE_URL}/api/studies/{study}/participants/p1/diary/submit"
        )

        skipped = await client.post(
            f"{BASE_URL}/api/studies/{study}/participants/p1/diary/skip",
            json={"reason_code": "no_time_and_effort"},
        )
        assert skipped.status_code == 200, skipped.text
        assert skipped.json()["skipped_children"] == ["c2"]
        assert skipped.json()["stage"] == "done"

        export = await client.get(
            f"{BASE_URL}/api/admin/export/{study}/participants",
            params={"format": "json"},
            auth=ADMIN_AUTH,
        )
        assert export.status_code == 200, export.text
        roles = {
            row["participant_id"]: row["participant_role"]
            for row in export.json()["data"]
        }
        assert roles == {"p1": "parent", "c1": "child", "c2": "child"}


@pytest.mark.asyncio
async def test_a_passed_deadline_stops_every_write():
    async with httpx.AsyncClient() as client:
        study = await _create_proxy_study(client)
        deadline = (datetime.now(UTC) - timedelta(minutes=1)).isoformat()
        await _upload_roster(client, study, _roster("p1", [("c1", "Ada")], deadline))

        save = await client.post(
            f"{BASE_URL}/api/studies/{study}/participants/p1/activities",
            json={
                "items": [
                    {
                        "activity_code": 100,
                        "activity_name": "Activity 100",
                        "start_minutes": 600,
                        "end_minutes": 660,
                        "day_label_indexes": [0],
                    }
                ]
            },
        )
        assert save.status_code == 403, save.text
        assert save.json()["detail"]["code"] == "deadline_passed"

        submit = await client.post(
            f"{BASE_URL}/api/studies/{study}/participants/p1/diary/submit"
        )
        assert submit.status_code == 403


@pytest.mark.asyncio
async def test_template_copy_needs_an_empty_target_and_a_finished_sibling():
    async with httpx.AsyncClient() as client:
        study = await _create_proxy_study(client)
        await _upload_roster(
            client,
            study,
            _roster("p1", [("c1", "Ada"), ("c2", "Bo")], _deadline()),
        )

        # Nothing to copy from yet.
        too_early = await client.post(
            f"{BASE_URL}/api/studies/{study}/participants/p1/template-copy"
        )
        assert too_early.status_code == 400

        await _fill_one_day(client, study, "p1")
        await client.post(
            f"{BASE_URL}/api/studies/{study}/participants/p1/diary/submit"
        )

        copied = await client.post(
            f"{BASE_URL}/api/studies/{study}/participants/p1/template-copy"
        )
        assert copied.status_code == 201, copied.text
        assert copied.json()["copied"] == 1
        assert copied.json()["source_participant_id"] == "c1"

        again = await client.post(
            f"{BASE_URL}/api/studies/{study}/participants/p1/template-copy"
        )
        assert again.status_code == 400, "a non-empty target must be refused"


@pytest.mark.asyncio
async def test_invitation_links_never_include_a_child():
    async with httpx.AsyncClient() as client:
        study = await _create_proxy_study(client)
        await _upload_roster(
            client,
            study,
            _roster("p1", [("c1", "Ada"), ("c2", "Bo")], _deadline()),
        )

        links = await client.get(
            f"{BASE_URL}/api/admin/studies/{study}/export-invitation-links",
            auth=ADMIN_AUTH,
        )
        assert links.status_code == 200, links.text
        assert "pid=p1" in links.text
        assert "pid=c1" not in links.text
        assert "pid=c2" not in links.text


@pytest.mark.asyncio
async def test_encryption_diagnostics_report_a_readable_key():
    async with httpx.AsyncClient() as client:
        study = await _create_proxy_study(client)
        await _upload_roster(client, study, _roster("p1", [("c1", "Ada")], _deadline()))

        response = await client.get(
            f"{BASE_URL}/api/admin/diagnostics/encryption", auth=ADMIN_AUTH
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["status"] == "ok"
        assert body["failed"] == 0
        # Both sealed columns are sampled (name and deadline): a broken deadline
        # token blocks every write of that family, so it cannot be skipped here.
        assert body["checked"] >= 2
        assert "Ada" not in response.text


@pytest.mark.asyncio
async def test_participant_management_marks_parents_and_uses_the_roster_help():
    async with httpx.AsyncClient() as client:
        study = await _create_proxy_study(client)
        upload = await _upload_roster(
            client,
            study,
            _roster("p1", [("c1", "Ada"), ("c2", "Bo")], _deadline()),
        )
        assert upload.status_code == 200, upload.text

        page = await client.get(
            f"{BASE_URL}/admin/participant-management",
            params={"study_name_short": study},
            auth=ADMIN_AUTH,
        )
        assert page.status_code == 200, page.text
        body = page.text

        # No one-by-one box; the roster is the only route in, in both layouts.
        assert "Add participants to study" not in body
        assert "Upload long format proxy roster" in body
        assert "Upload twins (short format proxy roster)" in body
        assert "parent_id" in body
        assert "subject_name" in body
        assert "latest_possible_submission_at" in body
        assert "twin1_firstname" in body
        assert "twin2_firstname" in body
        assert "latest_possible_submission_date" in body

        # The page states that this is a proxy study, between the study picker
        # and the tabs; the dropdown label alone is easy to miss.
        assert "This is a <strong>proxy study</strong>" in body
        note = body.index('class="study-mode-note"')
        assert body.index('id="loadParticipantsBtn"') < note
        assert note < body.index('id="pm-participants"')
        assert "This is a <strong>self-report study</strong>" not in body

        # Only the parent gets a join button; children say "via parent".
        assert f"index.html?study={study}&amp;pid=p1" in body
        assert f"index.html?study={study}&amp;pid=c1" not in body
        assert "via parent" in body

        # Invitation links are credentials for parents, not for the children a
        # parent fills in: the count matches the export (1), not the roster (3).
        assert "Invitation links (1):" in body
        assert "Invitation links (3):" not in body

        # The roster says who is who, in the same parent/child vocabulary as
        # the rest of the admin interface.
        assert re.search(r"<th>\s*User type\s*</th>", body)
        assert len(re.findall(r"<td>\s*Parent\s*</td>", body)) == 1
        assert len(re.findall(r"<td>\s*Child\s*</td>", body)) == 2

        # A parent has no diary of its own, so its diary cells (last activity,
        # activity count, days complete) say NA instead of a 0 or "-" that
        # would look like "did nothing" beside a child.
        assert len(re.findall(r">NA</span>", body)) == 3
        # Each child keeps its own numbers (no activity saved yet, so 0).
        assert len(re.findall(r"<td>\s*0\s*</td>", body)) == 2

        # The extra column is in the header and in every row: a conditional
        # cell that the header forgot would shift the whole table.
        roster = body[body.index('class="table-sticky-first"') :]
        roster = roster[: roster.index("</table>")]
        header_cells = len(re.findall(r"<th\b[^>]*>", roster))
        body_rows = [
            row for row in re.findall(r"<tr>(.*?)</tr>", roster, flags=re.S)
            if "<td" in row
        ]
        assert body_rows
        assert {len(re.findall(r"<td\b", row)) for row in body_rows} == {
            header_cells
        }

        # The roster stays narrow: the decrypted child name moved to the
        # participant details page, which shows the family both ways round.
        assert "Ada" not in body

        # The role filter narrows the roster to one side of the family, and
        # every filter the page offers is also shown in the form.
        assert 'id="participantUserType"' in body
        assert "All user types" in body
        children_only = await client.get(
            f"{BASE_URL}/admin/participant-management",
            params={"study_name_short": study, "user_type": "child"},
            auth=ADMIN_AUTH,
        )
        assert children_only.status_code == 200, children_only.text
        assert f"Participants in study {study} (2)" in children_only.text
        assert len(re.findall(r"<td>\s*Child\s*</td>", children_only.text)) == 2
        assert len(re.findall(r"<td>\s*Parent\s*</td>", children_only.text)) == 0
        assert re.search(r'<option value="child"\s+selected>', children_only.text)
        # The download count is the file (parents), never the filtered table.
        assert "Invitation links (1):" in children_only.text

        parents_only = await client.get(
            f"{BASE_URL}/admin/participant-management",
            params={"study_name_short": study, "user_type": "parent"},
            auth=ADMIN_AUTH,
        )
        assert parents_only.status_code == 200, parents_only.text
        assert f"Participants in study {study} (1)" in parents_only.text
        assert len(re.findall(r"<td>\s*Parent\s*</td>", parents_only.text)) == 1
        assert len(re.findall(r"<td>\s*Child\s*</td>", parents_only.text)) == 0
        assert re.search(r'<option value="parent"\s+selected>', parents_only.text)

        child_details = await client.get(
            f"{BASE_URL}/admin/participant",
            params={"study_name_short": study, "participant_id": "c1"},
            auth=ADMIN_AUTH,
        )
        assert child_details.status_code == 200, child_details.text
        assert "Ada" in child_details.text
        # A child never signs in, so it has no invitation link of its own.
        assert "Open invitation link" not in child_details.text

        parent_details = await client.get(
            f"{BASE_URL}/admin/participant",
            params={"study_name_short": study, "participant_id": "p1"},
            auth=ADMIN_AUTH,
        )
        assert parent_details.status_code == 200, parent_details.text
        assert "Children in this family" in parent_details.text
        assert "Ada" in parent_details.text
        assert "Open invitation link" in parent_details.text

        # The danger zone explains who owns task tokens and how to remove a
        # whole family without orphaning a child.
        assert "task tokens belong to parents" in body
        assert "select a parent together with all of its children" in body


@pytest.mark.asyncio
async def test_proxy_studies_refuse_one_by_one_participant_adds():
    async with httpx.AsyncClient() as client:
        study = await _create_proxy_study(client)

        assigned = await client.post(
            f"{BASE_URL}/api/admin/studies/{study}/assign-participants",
            json={"participant_ids": ["p1"]},
            auth=ADMIN_AUTH,
        )
        assert assigned.status_code == 400, assigned.text
        assert "roster" in assigned.json()["detail"].lower()

        # A self-report roster uploaded to a proxy study is refused for the
        # missing required column, not silently half-imported.
        wrong_format = await client.post(
            f"{BASE_URL}/api/admin/studies/{study}/import-participants",
            files={"file": ("self.csv", b"pid,display_name\np1,Ada\n", "text/csv")},
            auth=ADMIN_AUTH,
        )
        assert wrong_format.status_code == 400, wrong_format.text
        assert "parent_id" in wrong_format.json()["detail"]


@pytest.mark.asyncio
async def test_removing_a_proxy_parent_is_refused_until_the_children_are_gone():
    """The schema has no cascade; the API turns that into a clear 409, not a 500."""
    async with httpx.AsyncClient() as client:
        study = await _create_proxy_study(client)
        upload = await _upload_roster(
            client,
            study,
            _roster("p1", [("c1", "Ada"), ("c2", "Bo")], _deadline()),
        )
        assert upload.status_code == 200, upload.text

        page = await client.get(
            f"{BASE_URL}/admin/participant-management",
            params={"study_name_short": study},
            auth=ADMIN_AUTH,
        )
        assert page.status_code == 200, page.text
        # The parent's Remove button is replaced by the reason; children keep it.
        assert "Parent of 2 children" in page.text
        assert "Remove user" in page.text

        single = await client.delete(
            f"{BASE_URL}/api/admin/studies/{study}/participants/p1",
            auth=ADMIN_AUTH,
        )
        assert single.status_code == 409, single.text
        assert "parent of 2 children" in single.json()["detail"].lower()

        bulk = await client.post(
            f"{BASE_URL}/api/admin/studies/{study}/delete-participants",
            json={"participant_ids": ["p1"]},
            auth=ADMIN_AUTH,
        )
        assert bulk.status_code == 409, bulk.text
        detail = bulk.json()["detail"]
        assert "unselected children" in detail.lower()
        assert "c1" in detail and "c2" in detail

        # Removing the children first is allowed; then the parent has no
        # dependents and can go too.
        for child in ("c1", "c2"):
            response = await client.delete(
                f"{BASE_URL}/api/admin/studies/{study}/participants/{child}",
                auth=ADMIN_AUTH,
            )
            assert response.status_code == 200, response.text

        parent = await client.delete(
            f"{BASE_URL}/api/admin/studies/{study}/participants/p1",
            auth=ADMIN_AUTH,
        )
        assert parent.status_code == 200, parent.text


@pytest.mark.asyncio
async def test_a_proxy_family_can_be_deleted_in_one_bulk_request():
    """Selecting a parent and all its children removes the family atomically."""
    async with httpx.AsyncClient() as client:
        study = await _create_proxy_study(client)
        await _upload_roster(
            client,
            study,
            _roster("p1", [("c1", "Ada"), ("c2", "Bo")], _deadline()),
        )

        # A parent with one unselected child is refused and nothing is deleted.
        refused = await client.post(
            f"{BASE_URL}/api/admin/studies/{study}/delete-participants",
            json={"participant_ids": ["p1", "c1"]},
            auth=ADMIN_AUTH,
        )
        assert refused.status_code == 409, refused.text
        assert "c2" in refused.json()["detail"]

        still_there = await client.get(
            f"{BASE_URL}/api/admin/export/{study}/participants",
            params={"format": "json"},
            auth=ADMIN_AUTH,
        )
        assert still_there.status_code == 200, still_there.text
        assert len(still_there.json()["data"]) == 3

        # Children go before the parent, so the self-referential FK never
        # rejects the parent in the same request.
        deleted = await client.post(
            f"{BASE_URL}/api/admin/studies/{study}/delete-participants",
            json={"participant_ids": ["p1", "c1", "c2"]},
            auth=ADMIN_AUTH,
        )
        assert deleted.status_code == 200, deleted.text
        assert deleted.json()["deleted_participants"] == 3

        gone = await client.get(
            f"{BASE_URL}/api/admin/export/{study}/participants",
            params={"format": "json"},
            auth=ADMIN_AUTH,
        )
        assert gone.status_code == 404, gone.text
        assert "No participants found" in gone.json()["detail"]


@pytest.mark.asyncio
async def test_proxy_external_tasks_belong_to_the_parent():
    async with httpx.AsyncClient() as client:
        study = await _create_proxy_study(client, external_tasks=[_external_task()])
        await _upload_roster(
            client,
            study,
            _roster("p1", [("c1", "Ada"), ("c2", "Bo")], _deadline()),
        )
        imported = await _import_tokens(client, study, "survey", {"p1": "tok-1"})
        assert imported.status_code == 200, imported.text
        assert imported.json()["summary"]["assignments_created"] == 1

        finished = await _finish_family(client, study, children=2)
        assert finished.json()["stage"] == "tasks", finished.text

        payload = (await _study_config_payload(client, study, "p1")).json()
        assert payload["stage"] == "tasks"
        task = _only_task(payload)
        assert task["task_key"] == "survey"
        assert task["assigned_token"] == "tok-1"
        assert task["locked_reason"] is None
        # The launch URL belongs to the parent, never to the active child.
        assert (
            "/participants/p1/external-tasks/survey/launch" in task["continuation_url"]
        )
        assert "/participants/c1/" not in task["continuation_url"]
        assert "/participants/c2/" not in task["continuation_url"]

        # A child id still cannot read the task list.
        child_view = await _study_config_payload(client, study, "c1")
        assert child_view.status_code == 403, child_view.text

        launch = await client.get(
            BASE_SCHEME + task["continuation_url"],
            follow_redirects=False,
        )
        assert launch.status_code == 307, launch.text
        assert launch.headers["location"].startswith(
            "https://example.org/s?token=tok-1"
        )

        confirm = await client.post(
            f"{BASE_URL}/api/studies/{study}/participants/p1/external-tasks/confirm",
            json={"task_key": "survey", "assigned_token": "tok-1"},
        )
        assert confirm.status_code == 200, confirm.text
        assert confirm.json()["is_confirmed"] is True

        after = (await _study_config_payload(client, study, "p1")).json()
        assert after["stage"] == "done"
        assert _only_task(after)["is_confirmed"] is True

        # The admin token tools explain that parents own the tasks.
        page = await client.get(
            f"{BASE_URL}/admin/participant-management",
            params={"study_name_short": study},
            auth=ADMIN_AUTH,
        )
        assert page.status_code == 200, page.text
        assert "Generate missing tokens for parents" in page.text
        assert "one set of task tokens per parent" in page.text


@pytest.mark.asyncio
async def test_proxy_diary_requirement_gates_tasks_until_every_child_finishes():
    async with httpx.AsyncClient() as client:
        study = await _create_proxy_study(
            client,
            require_diary_before_external_tasks=True,
            external_tasks=[_external_task()],
        )
        await _upload_roster(
            client,
            study,
            _roster("p1", [("c1", "Ada"), ("c2", "Bo")], _deadline()),
        )
        await _import_tokens(client, study, "survey", {"p1": "tok-1"})

        assert (
            await _study_config_payload(client, study, "p1")
        ).json()["stage"] == "welcome"
        await _start_family(client, study)
        payload = (await _study_config_payload(client, study, "p1")).json()
        assert payload["stage"] == "diary"
        task = _only_task(payload)
        assert task["locked_reason"] == "diary"
        assert task["continuation_url"] == ""

        # Neither path may open the task while any child is unfinished.
        confirm = await client.post(
            f"{BASE_URL}/api/studies/{study}/participants/p1/external-tasks/confirm",
            json={"task_key": "survey", "assigned_token": "tok-1"},
        )
        assert confirm.status_code == 409, confirm.text
        launch = await client.get(
            f"{BASE_URL}/api/studies/{study}/participants/p1/external-tasks/survey/launch",
            params={"assigned_token": "tok-1"},
            follow_redirects=False,
        )
        assert launch.status_code == 409, launch.text

        # One finished child is not enough: the family is still working.
        await _fill_one_day(client, study, "p1")
        first = await client.post(
            f"{BASE_URL}/api/studies/{study}/participants/p1/diary/submit"
        )
        assert first.status_code == 200, first.text
        assert first.json()["stage"] == "diary"
        confirm = await client.post(
            f"{BASE_URL}/api/studies/{study}/participants/p1/external-tasks/confirm",
            json={"task_key": "survey", "assigned_token": "tok-1"},
        )
        assert confirm.status_code == 409, confirm.text

        # The last child unlocks the parent's task.
        await _fill_one_day(client, study, "p1")
        last = await client.post(
            f"{BASE_URL}/api/studies/{study}/participants/p1/diary/submit"
        )
        assert last.status_code == 200, last.text
        assert last.json()["stage"] == "tasks"

        payload = (await _study_config_payload(client, study, "p1")).json()
        task = _only_task(payload)
        assert task["locked_reason"] is None
        assert task["continuation_url"]

        confirm = await client.post(
            f"{BASE_URL}/api/studies/{study}/participants/p1/external-tasks/confirm",
            json={"task_key": "survey", "assigned_token": "tok-1"},
        )
        assert confirm.status_code == 200, confirm.text


@pytest.mark.asyncio
async def test_a_fully_skipped_proxy_family_keeps_tasks_locked():
    async with httpx.AsyncClient() as client:
        study = await _create_proxy_study(
            client,
            require_diary_before_external_tasks=True,
            external_tasks=[_external_task()],
        )
        await _upload_roster(client, study, _roster("p1", [("c1", "Ada")], _deadline()))
        await _import_tokens(client, study, "survey", {"p1": "tok-1"})

        skipped = await client.post(
            f"{BASE_URL}/api/studies/{study}/participants/p1/diary/skip",
            json={"reason_code": "no_time_and_effort"},
        )
        assert skipped.status_code == 200, skipped.text
        assert skipped.json()["stage"] == "done"

        payload = (await _study_config_payload(client, study, "p1")).json()
        assert payload["stage"] == "done"
        assert payload["done_reason"] == "skipped"
        task = _only_task(payload)
        assert task["locked_reason"] == "diary"
        assert task["continuation_url"] == ""

        confirm = await client.post(
            f"{BASE_URL}/api/studies/{study}/participants/p1/external-tasks/confirm",
            json={"task_key": "survey", "assigned_token": "tok-1"},
        )
        assert confirm.status_code == 409, confirm.text
        launch = await client.get(
            f"{BASE_URL}/api/studies/{study}/participants/p1/external-tasks/survey/launch",
            params={"assigned_token": "tok-1"},
            follow_redirects=False,
        )
        assert launch.status_code == 409, launch.text


@pytest.mark.asyncio
async def test_generate_tokens_only_targets_proxy_parents():
    async with httpx.AsyncClient() as client:
        study = await _create_proxy_study(client, external_tasks=[_external_task()])
        await _upload_roster(
            client,
            study,
            _roster("p1", [("c1", "Ada"), ("c2", "Bo")], _deadline()),
        )

        generated = await client.post(
            f"{BASE_URL}/api/admin/studies/{study}/generate-tokens",
            auth=ADMIN_AUTH,
        )
        assert generated.status_code == 200, generated.text
        summary = generated.json()["summary"]
        assert summary["participants_in_study"] == 1
        assert summary["tokens_generated"] == 1

        rows = await _export_token_rows(client, study)
        assert set(rows) == {"p1"}
        assert rows["p1"]["survey"]

        finished = await _finish_family(client, study, children=2)
        assert finished.json()["stage"] == "tasks"
        payload = (await _study_config_payload(client, study, "p1")).json()
        task = _only_task(payload)
        assert task["assigned_token"] == rows["p1"]["survey"]


@pytest.mark.asyncio
async def test_reseed_refuses_a_proxy_child():
    async with httpx.AsyncClient() as client:
        study = await _create_proxy_study(client, external_tasks=[_external_task()])
        await _upload_roster(client, study, _roster("p1", [("c1", "Ada")], _deadline()))

        refused = await client.post(
            f"{BASE_URL}/api/admin/studies/{study}/participants/c1/external-tasks/reseed",
            auth=ADMIN_AUTH,
        )
        assert refused.status_code == 400, refused.text
        assert "child" in refused.json()["detail"].lower()

        allowed = await client.post(
            f"{BASE_URL}/api/admin/studies/{study}/participants/p1/external-tasks/reseed",
            auth=ADMIN_AUTH,
        )
        assert allowed.status_code == 200, allowed.text
        assert allowed.json()["assignment_count"] == 0


@pytest.mark.asyncio
async def test_proxy_handoff_payload_names_the_previous_child_and_offers_copy():
    async with httpx.AsyncClient() as client:
        study = await _create_proxy_study(client)
        await _upload_roster(
            client,
            study,
            _roster("p1", [("c1", "Ada"), ("c2", "Bo")], _deadline()),
        )

        first = (await _study_config_payload(client, study, "p1")).json()
        assert first["allow_template_copy"] is True
        assert first["proxy"]["active"]["participant_id"] == "c1"
        assert first["proxy"]["active"]["has_entries"] is False
        assert first["proxy"]["previous_child"] is None
        assert first["proxy"]["copy_source"] is None

        await _fill_one_day(client, study, "p1")
        submitted = await client.post(
            f"{BASE_URL}/api/studies/{study}/participants/p1/diary/submit"
        )
        assert submitted.status_code == 200, submitted.text

        second = (await _study_config_payload(client, study, "p1")).json()
        assert second["proxy"]["active"]["participant_id"] == "c2"
        assert second["proxy"]["active"]["has_entries"] is False
        assert second["proxy"]["finished_count"] == 1
        assert second["proxy"]["previous_child"]["participant_id"] == "c1"
        assert second["proxy"]["previous_child"]["display_name"] == "Ada"
        assert second["proxy"]["copy_source"]["participant_id"] == "c1"
        assert second["proxy"]["copy_source"]["display_name"] == "Ada"


@pytest.mark.asyncio
async def test_study_config_lists_the_children_in_roster_order_for_the_welcome_page():
    async with httpx.AsyncClient() as client:
        study = await _create_proxy_study(client)
        await _upload_roster(
            client,
            study,
            _roster("p1", [("c1", "Ada"), ("c2", "Bo")], _deadline()),
        )

        payload = (await _study_config_payload(client, study, "p1")).json()
        assert payload["stage"] == "welcome"
        children = payload["proxy"]["children"]
        # Roster order, names only - no ids a client could act with.
        assert children == [
            {"display_name": "Ada", "index": 1},
            {"display_name": "Bo", "index": 2},
        ]


@pytest.mark.asyncio
async def test_proxy_handoff_copy_can_be_disabled():
    async with httpx.AsyncClient() as client:
        study = await _create_proxy_study(client, allow_template_copy=False)
        await _upload_roster(
            client,
            study,
            _roster("p1", [("c1", "Ada"), ("c2", "Bo")], _deadline()),
        )
        await _fill_one_day(client, study, "p1")
        submitted = await client.post(
            f"{BASE_URL}/api/studies/{study}/participants/p1/diary/submit"
        )
        assert submitted.status_code == 200, submitted.text

        payload = (await _study_config_payload(client, study, "p1")).json()
        assert payload["allow_template_copy"] is False
        assert payload["proxy"]["previous_child"]["participant_id"] == "c1"
        assert payload["proxy"]["copy_source"] is None

        copy = await client.post(
            f"{BASE_URL}/api/studies/{study}/participants/p1/template-copy"
        )
        assert copy.status_code == 403, copy.text
        assert copy.json()["detail"]["code"] == "template_copy.disabled"


@pytest.mark.asyncio
async def test_proxy_handoff_text_is_sent_and_exported():
    async with httpx.AsyncClient() as client:
        text = "Between {previous_child} and {next_child}."
        study = await _create_proxy_study(
            client, study_text_proxy_handoff={"en": text}
        )
        await _upload_roster(
            client, study, _roster("p1", [("c1", "Ada")], _deadline())
        )

        payload = (await _study_config_payload(client, study, "p1")).json()
        assert payload["study_text_proxy_handoff"] == text

        export = await client.get(
            f"{BASE_URL}/api/admin/export/studies-runtime-config",
            params={"study_name": study},
            auth=ADMIN_AUTH,
        )
        assert export.status_code == 200, export.text
        exported = export.json()["studies_config"]["studies"][0]
        assert exported["study_text_proxy_handoff"] == {"en": text}
        assert exported["allow_template_copy"] is True


async def _export_study_config(client: httpx.AsyncClient, study: str) -> dict:
    response = await client.get(
        f"{BASE_URL}/api/admin/export/studies-runtime-config",
        params={"study_name": study, "mode": "embedded_json"},
        auth=ADMIN_AUTH,
    )
    assert response.status_code == 200, response.text
    return response.json()["studies_config"]["studies"][0]


@pytest.mark.asyncio
async def test_proxy_config_roundtrip_restores_the_family_but_no_answers_or_tokens():
    """Export/import a proxy study: configuration yes, data and tokens no.

    The runtime-config export is a setup backup. A restore has to rebuild the
    family (parents, children, sealed names, deadline) and every study setting,
    but it must not carry the answers or the task tokens - and adding either to
    the source must leave the exported configuration unchanged.
    """
    async with httpx.AsyncClient(timeout=60.0) as client:
        source = await _create_proxy_study(client, external_tasks=[_external_task()])
        clone = ""
        try:
            await _upload_roster(
                client,
                source,
                _roster("p1", [("c1", "Ada"), ("c2", "Bo")], _deadline()),
            )

            export_before = await _export_study_config(client, source)

            # One finished child adds an answered questionnaire; a generated
            # token adds a credential. Neither is configuration.
            await _fill_one_day(client, source, "p1")
            submitted = await client.post(
                f"{BASE_URL}/api/studies/{source}/participants/p1/diary/submit"
            )
            assert submitted.status_code == 200, submitted.text
            generated = await client.post(
                f"{BASE_URL}/api/admin/studies/{source}/generate-tokens",
                auth=ADMIN_AUTH,
            )
            assert generated.status_code == 200, generated.text
            assert generated.json()["summary"]["tokens_generated"] == 1

            exported = await _export_study_config(client, source)
            assert exported == export_before, (
                "the config export must not change when answers or tokens are added"
            )

            assert exported["report_mode"] == "proxy"
            assert exported["study_participant_ids"] == []
            family = exported["proxy_roster"][0]
            assert family["parent_id"] == "p1"
            # The deadline travels sealed (decision 27): a plaintext copy in a
            # file that is copied around would undo encrypting it at rest.
            assert family["deadline_at_encrypted"].startswith("v1.")
            sealed = [child["subject_name_encrypted"] for child in family["children"]]
            assert [child["participant_id"] for child in family["children"]] == [
                "c1",
                "c2",
            ]
            assert all(value.startswith("v1.") for value in sealed)
            assert exported["external_tasks"][0]["outbound_tokens"] == [
                {"name": "survey_token", "by_participant": {}}
            ]

            clone = f"it_proxy_cfg_{uuid.uuid4().hex[:8]}"
            import_payload = dict(exported)
            import_payload["name_short"] = clone
            import_payload["name"] = f"Proxy {clone}"
            imported = await client.post(
                f"{BASE_URL}/api/admin/studies/import-config",
                auth=ADMIN_AUTH,
                json={
                    "mode": "create_only",
                    "transaction_mode": "all_or_nothing",
                    "studies": [import_payload],
                },
            )
            assert imported.status_code == 200, imported.text
            assert imported.json()["summary"]["created"] == 1

            clone_export = await _export_study_config(client, clone)
            for key in (
                "proxy_roster",
                "report_mode",
                "allow_template_copy",
                "study_text_proxy_handoff",
                "study_participant_ids",
                "external_tasks",
            ):
                assert clone_export[key] == exported[key], key

            # A restore is a fresh study: the first child is active and nothing
            # is finished, even though the source had one submitted child.
            clone_config = (
                await _study_config_payload(client, clone, "p1")
            ).json()
            assert clone_config["proxy"]["active"]["participant_id"] == "c1"
            assert clone_config["proxy"]["active"]["display_name"] == "Ada"
            assert clone_config["proxy"]["active"]["has_entries"] is False
            assert clone_config["proxy"]["finished_count"] == 0

            # No token survived the restore: generating one starts from scratch.
            clone_tokens = await client.post(
                f"{BASE_URL}/api/admin/studies/{clone}/generate-tokens",
                auth=ADMIN_AUTH,
            )
            assert clone_tokens.status_code == 200, clone_tokens.text
            assert clone_tokens.json()["summary"]["tokens_generated"] == 1
            assert clone_tokens.json()["summary"]["tokens_skipped_existing"] == 0
        finally:
            for name in (source, clone):
                if name:
                    await client.delete(
                        f"{BASE_URL}/api/admin/studies/{name}", auth=ADMIN_AUTH
                    )


@pytest.mark.asyncio
async def test_family_consent_and_instructions_reach_both_exports():
    """Consent and instructions live on the parent, the diary rows on children."""
    async with httpx.AsyncClient() as client:
        study = await _create_proxy_study(
            client,
            require_consent=True,
            study_text_instructions={"en": "Please fill in one day."},
        )
        try:
            upload = await _upload_roster(
                client,
                study,
                _roster("p1", [("c1", "Ada"), ("c2", "Bo")], _deadline()),
            )
            assert upload.status_code == 200, upload.text

            consent = await client.post(
                f"{BASE_URL}/api/studies/{study}/participants/p1/consent",
                json={"consent_given": True},
            )
            assert consent.status_code == 200, consent.text
            revision = consent.json()["consent_text_revision"]
            assert revision

            instructions = await client.post(
                f"{BASE_URL}/api/studies/{study}/participants/p1/instructions/complete",
                json={"completed": True},
            )
            assert instructions.status_code == 200, instructions.text

            await _finish_family(client, study, children=2)

            participants = await client.get(
                f"{BASE_URL}/api/admin/export/{study}/participants",
                params={"format": "json"},
                auth=ADMIN_AUTH,
            )
            assert participants.status_code == 200, participants.text
            by_id = {row["participant_id"]: row for row in participants.json()["data"]}
            assert set(by_id) == {"p1", "c1", "c2"}
            assert by_id["p1"]["participant_role"] == "parent"
            assert by_id["p1"]["proxy_participant_id"] is None
            for child in ("c1", "c2"):
                row = by_id[child]
                assert row["participant_role"] == "child"
                assert row["proxy_participant_id"] == "p1"
                # Family-level state is read from the parent, never the child.
                assert row["participant_consent_given"] is True
                assert row["participant_consent_text_revision"] == revision
                assert row["participant_instructions_completed"] is True
                assert row["participant_instructions_completed_at"]

            activities = await client.get(
                f"{BASE_URL}/api/admin/export/{study}/activities",
                params={"format": "json"},
                auth=ADMIN_AUTH,
            )
            assert activities.status_code == 200, activities.text
            rows = activities.json()["data"]
            assert rows
            for row in rows:
                assert row["participant_role"] == "child"
                assert row["participant_consent_given"] is True
                assert row["participant_consent_text_revision"] == revision
                assert row["participant_instructions_completed_at"]
        finally:
            await client.delete(
                f"{BASE_URL}/api/admin/studies/{study}", auth=ADMIN_AUTH
            )


@pytest.mark.asyncio
async def test_extraction_reports_proxy_parents_through_their_family():
    """`submitted` and `submitted_after` must use the derived family state."""
    async with httpx.AsyncClient() as client:
        study = await _create_proxy_study(client)
        try:
            upload = await _upload_roster(
                client,
                study,
                _roster("p1", [("c1", "Ada"), ("c2", "Bo")], _deadline()),
            )
            assert upload.status_code == 200, upload.text
            # MariaDB DATETIME keeps whole seconds, so the watermark must
            # too; otherwise the truncated submission timestamp can be
            # just below a microsecond-precision cutoff.
            before = datetime.now(UTC).replace(microsecond=0)

            # One child finished: the family is not done, so neither is the parent.
            await _fill_one_day(client, study, "p1")
            submit = await client.post(
                f"{BASE_URL}/api/studies/{study}/participants/p1/diary/submit"
            )
            assert submit.status_code == 200, submit.text

            unfinished = await client.get(
                f"{BASE_URL}/api/admin/participants",
                params={"study": study, "submitted": "false"},
                auth=ADMIN_AUTH,
            )
            assert unfinished.status_code == 200, unfinished.text
            assert {row["participant_id"] for row in unfinished.json()["data"]} == {
                "p1",
                "c2",
            }

            # Finish the second child: the parent now counts as submitted.
            await _fill_one_day(client, study, "p1")
            submit = await client.post(
                f"{BASE_URL}/api/studies/{study}/participants/p1/diary/submit"
            )
            assert submit.status_code == 200, submit.text

            finished = await client.get(
                f"{BASE_URL}/api/admin/participants",
                params={"study": study, "submitted": "true"},
                auth=ADMIN_AUTH,
            )
            assert finished.status_code == 200, finished.text
            by_id = {row["participant_id"]: row for row in finished.json()["data"]}
            assert set(by_id) == {"p1", "c1", "c2"}
            assert by_id["p1"]["study_submitted_at"] is None
            assert by_id["p1"]["effective_submitted_at"]
            for row in by_id.values():
                assert row["submitted"] is True
                assert row["effective_submitted_at"]

            none_left = await client.get(
                f"{BASE_URL}/api/admin/participants",
                params={"study": study, "submitted": "false"},
                auth=ADMIN_AUTH,
            )
            assert none_left.status_code == 200, none_left.text
            assert none_left.json()["data"] == []

            since_before = await client.get(
                f"{BASE_URL}/api/admin/participants",
                params={
                    "study": study,
                    "submitted": "true",
                    "submitted_after": before.isoformat(),
                },
                auth=ADMIN_AUTH,
            )
            assert since_before.status_code == 200, since_before.text
            assert len(since_before.json()["data"]) == 3

            since_later = await client.get(
                f"{BASE_URL}/api/admin/participants",
                params={
                    "study": study,
                    "submitted": "true",
                    "submitted_after": (before + timedelta(days=1)).isoformat(),
                },
                auth=ADMIN_AUTH,
            )
            assert since_later.status_code == 200, since_later.text
            assert since_later.json()["data"] == []
        finally:
            await client.delete(
                f"{BASE_URL}/api/admin/studies/{study}", auth=ADMIN_AUTH
            )
