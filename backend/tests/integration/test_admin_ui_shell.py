"""The admin pages share one layout, one stylesheet and one script.

Every admin page extends ``templates/admin_base.html``; the visual definition and
the small JS helpers live in ``static/admin.css`` / ``static/admin.js``. This
guards the arrangement so a page cannot quietly grow its own copy again:

* no page may carry an inline ``<style>`` block,
* every page links the shared stylesheet and script,
* the shared navigation is rendered on every page,
* the static files are actually served,
* the pages can be served under a strict Content-Security-Policy: no inline
  event handlers, no ``style="..."`` attributes, and every inline ``<script>``
  carries the per-response nonce the app also sends in its own CSP header.

Requires a running backend (see ``./test_backend_integration.sh``).
"""

import html
import os
import re

import httpx
import pytest

from trac_timeuse.settings import settings

BASE_SCHEME = os.getenv("TUD_BASE_SCHEME", "http://localhost:3000")
BASE_URL = f"{BASE_SCHEME}/{settings.rootpath.strip('/')}".rstrip("/")
ADMIN_AUTH = (settings.admin_username, settings.admin_password)

ADMIN_PAGES = [
    "/admin",
    "/admin/studies",
    "/admin/study/default",
    "/admin/study/default/statistics",
    "/admin/study/default/texts",
    "/admin/participant-management",
    # One participant page renders the same shell as the rest; the fixture
    # participant comes from studies_config.json (closed adult_pilot_de2).
    "/admin/participant?study_name_short=adult_pilot_de2"
    "&participant_id=5iKk0ZhDDo0yy0BYh1bybiFSb",
    "/admin/file-validation",
    "/admin/ux-signals",
    "/admin/tools",
]


@pytest.mark.asyncio
@pytest.mark.parametrize("page_path", ADMIN_PAGES)
async def test_admin_page_uses_the_shared_shell(page_path):
    async with httpx.AsyncClient(timeout=60.0) as client:
        response = await client.get(f"{BASE_URL}{page_path}", auth=ADMIN_AUTH)

    assert response.status_code == 200, response.text
    body = response.text

    assert "/static/tokens.css" in body
    assert "/static/admin.css" in body
    assert "/static/admin.js" in body
    # The server-provided ASGI root path reaches the templates and every link
    # built from it; the app itself no longer sets root_path.
    assert f'data-root-path="{settings.rootpath}"' in body
    assert f'href="{settings.rootpath}/admin/studies"' in body
    # One stylesheet, no per-page <style> block.
    assert "<style" not in body

    # Shared navigation: the same entries on every page.
    for label in (
        "Overview",
        "Studies",
        "Participant Management",
        "Study Setup",
        "Study Insights",
        "Tools",
    ):
        assert f">{label}</a>" in body.replace("\n", ""), label


@pytest.mark.asyncio
async def test_the_open_study_stays_one_click_away():
    """Every page that knows the open study renders it in the second nav row.

    Switching between Study Details, Texts, Participants and Study Insights for
    the *same* study is the common admin loop, so the row never drops one of them -
    and the page you are on is the one marked active.
    """
    pages = (
        "/admin/study/default",
        "/admin/study/default/texts",
        "/admin/participant-management?study_name_short=default",
        "/admin/ux-signals?study_name_short=default",
    )
    async with httpx.AsyncClient(timeout=60.0) as client:
        for page_path in pages:
            response = await client.get(f"{BASE_URL}{page_path}", auth=ADMIN_AUTH)
            assert response.status_code == 200, page_path
            row = response.text.split('aria-label="Selected study"', 1)[1].split(
                "</nav>", 1
            )[0]
            for label in (
                "Study Details",
                "Statistics",
                "Texts",
                "Participants",
                "Study Insights",
            ):
                assert f">{label}</a>" in row.replace("\n", ""), (page_path, label)
            assert "study_name_short=default" in row, page_path

        response = await client.get(
            f"{BASE_URL}/admin/ux-signals?study_name_short=default", auth=ADMIN_AUTH
        )
        row = response.text.split('aria-label="Selected study"', 1)[1].split(
            "</nav>", 1
        )[0]
        position = row.index("ux-signals?study_name_short=default")
        assert " active" in row[max(0, position - 160) : position], (
            "the Study Insights link of the open study should be the active one"
        )


@pytest.mark.asyncio
async def test_admin_static_assets_are_served():
    async with httpx.AsyncClient(timeout=60.0) as client:
        stylesheet = await client.get(f"{BASE_URL}/static/admin.css")
        tokens = await client.get(f"{BASE_URL}/static/tokens.css")
        script = await client.get(f"{BASE_URL}/static/admin.js")

    assert stylesheet.status_code == 200
    assert "text/css" in stylesheet.headers["content-type"]
    assert "text/css" in tokens.headers["content-type"]
    assert "--border-strong" in stylesheet.text
    # The admin maps its palette onto the shared brand layer.
    assert "--font-sans" in tokens.text

    assert script.status_code == 200
    assert "javascript" in script.headers["content-type"]
    assert "switchTab" in script.text


@pytest.mark.asyncio
async def test_overview_has_the_server_wide_completion_section():
    """Super admins get the all-studies finished-participant chart or its empty state."""
    async with httpx.AsyncClient(timeout=60.0) as client:
        response = await client.get(f"{BASE_URL}/admin", auth=ADMIN_AUTH)

    assert response.status_code == 200, response.text
    body = response.text
    # Keep this in sync with the wheel-smoke-test page marker.
    assert "Admin Overview" in body
    assert "Finished participants over time" in body
    assert (
        'id="serverCompletionChart"' in body or "No finished participants yet." in body
    )


@pytest.mark.asyncio
async def test_overview_shows_the_server_wide_legal_links():
    """The legal pages are deployment-wide; only super admins get the editor."""
    async with httpx.AsyncClient(timeout=60.0) as client:
        admin = await client.get(f"{BASE_URL}/admin", auth=ADMIN_AUTH)
        assert admin.status_code == 200, admin.text
        admin_body = admin.text

        assert "Legal links" in admin_body
        assert "data-legal-links-form" in admin_body
        assert "TUD_IMPRINT_URL" in admin_body
        assert "TUD_PRIVACY_URL" in admin_body
        assert "/static/admin_legal_links.js" in admin_body
        # The CI settings configure both; they are pre-filled in the editor.
        assert "aesthetics.mpg.de/en/imprint.html" in admin_body
        assert "aesthetics.mpg.de/en/data-protection-information.html" in admin_body

        if settings.scientists:
            first = settings.scientists[0]
            scientist = await client.get(
                f"{BASE_URL}/admin", auth=(first["name"], first["password"])
            )
            assert scientist.status_code == 200, scientist.text
            scientist_body = scientist.text

            assert "Legal links" in scientist_body
            # Scientists see the current values but cannot edit them.
            assert "data-legal-links-form" not in scientist_body
            assert "aesthetics.mpg.de/en/imprint.html" in scientist_body
            assert "aesthetics.mpg.de/en/data-protection-information.html" in scientist_body


@pytest.mark.asyncio
async def test_file_validation_page_has_a_single_create_flow():
    """The old modes 3 and 4 are merged: one upload, auto-detection, then review."""
    async with httpx.AsyncClient(timeout=60.0) as client:
        response = await client.get(
            f"{BASE_URL}/admin/file-validation", auth=ADMIN_AUTH
        )

    assert response.status_code == 200, response.text
    body = response.text

    for element_id in (
        "studyForm",
        "studiesConfigFile",
        "validateStudyBtn",
        "validationResult",
        "reviewPanel",
        "reviewConfirmed",
        "createStudyBtn",
        "nameShortFix",
        "newNameShort",
        "applyNameShortBtn",
        "nameShortFixStatus",
        "successPanel",
        "activityChecks",
        "activitiesFileSuggestions",
    ):
        assert f'id="{element_id}"' in body, element_id

    # Resolving a name_short clash in place shows the same rule the server uses.
    visible_body = html.unescape(body)
    assert (
        "Use lowercase letters (a-z), digits (0-9) and '_', 2 to 50 characters."
        in visible_body
    )
    assert 'pattern="[a-z0-9_]{2,50}"' in body
    assert 'maxlength="50"' in body

    # The second full-study mode form is gone; only the activity-only checks remain.
    assert 'data-mode="full_study"' not in body
    assert 'data-mode="full_study_embedded"' not in body


@pytest.mark.asyncio
async def test_participant_page_is_grouped_into_tabs():
    async with httpx.AsyncClient(timeout=60.0) as client:
        response = await client.get(
            f"{BASE_URL}/admin/participant-management",
            params={"study_name_short": "default"},
            auth=ADMIN_AUTH,
        )

    assert response.status_code == 200, response.text
    body = response.text

    assert "data-tab-group" in body
    for panel_id in ("pm-participants", "pm-tokens", "pm-danger"):
        assert f'id="{panel_id}"' in body, panel_id
    # Dropout analysis: the roster can be narrowed by diary state and shows the
    # last activity beside the join date.
    assert 'name="diary_status"' in body
    for status in ("completed", "skipped", "in_progress", "not_started"):
        assert f'value="{status}"' in body, status
    assert '<th class="col-md-hide">Last activity</th>' in body
    # Destructive actions live in the danger panel, not next to "Add participants".
    danger_start = body.index('id="pm-danger"')
    assert "Delete users (and their data and tokens)" in body[danger_start:]


@pytest.mark.asyncio
async def test_wide_tables_offer_a_column_menu():
    """A table whose width comes from study content must be able to shed columns.

    The roster grows a column per external task and the studies table carries
    eleven, so neither can be sized in the template. ``data-col-menu`` lets
    ``admin.js`` build the "Columns" toolbar from the header texts - which is
    also why it works for the dynamic token columns - and ``data-col-fixed``
    keeps the identifying and action columns out of it.
    """
    async with httpx.AsyncClient(timeout=60.0) as client:
        roster = await client.get(
            f"{BASE_URL}/admin/participant-management",
            params={"study_name_short": "adult_pilot_de2"},
            auth=ADMIN_AUTH,
        )
        studies = await client.get(f"{BASE_URL}/admin/studies", auth=ADMIN_AUTH)

    for response, menu_key in (
        (roster, "participant-roster"),
        (studies, "studies"),
    ):
        assert response.status_code == 200, response.text
        assert f'data-col-menu="{menu_key}"' in response.text, menu_key
        assert "data-col-fixed" in response.text, menu_key

    # The roster hides the token columns it may have, never the id or the actions.
    assert "<th data-col-fixed>Participant ID</th>" in roster.text
    assert "<th data-col-fixed>Action</th>" in roster.text
    # Actions sit beside the sticky participant id, before the dynamic token
    # columns, so they stay reachable without scrolling past long tokens.
    assert re.search(
        r"<th data-col-fixed>Participant ID</th>\s*<th data-col-fixed>Action</th>",
        roster.text,
    )


@pytest.mark.asyncio
async def test_study_detail_page_separates_configuration_from_status():
    """Configuration and collected data are read for different reasons.

    The page therefore groups them into two tab groups - "View study
    configuration" (setup: timelines, participants, external tasks, day labels,
    cfg activities) and "Status" (collected data: progress, logged activities) -
    and keeps the destructive sections at the bottom, below the exports.
    """
    async with httpx.AsyncClient(timeout=60.0) as client:
        response = await client.get(f"{BASE_URL}/admin/study/default", auth=ADMIN_AUTH)

    assert response.status_code == 200, response.text
    body = response.text

    assert body.count("data-tab-group") == 2

    config_start = body.index("<h2>View study configuration</h2>")
    status_start = body.index("<h2>Status</h2>")
    export_start = body.index("<h2>Export study data</h2>")
    edit_start = body.index('class="edit-section"')
    assert config_start < status_start < export_start < edit_start

    config_section = body[config_start:status_start]
    status_section = body[status_start:export_start]

    # A tab names its panel in data-tab (no inline onclick: the pages run under
    # a strict CSP, and admin.js delegates the clicks).
    for tab_id in (
        "timelines-default",
        "participants-default",
        "externaltasks-default",
        "daylabels-default",
        "daygroups-default",
        "cfgactivities-default",
    ):
        assert f'data-tab="{tab_id}"' in config_section, tab_id
    for tab_id in ("progress-default", "activities-default"):
        assert f'data-tab="{tab_id}"' in status_section, tab_id

    # The panels moved with their tabs.
    for panel_id in (
        "timelines-default",
        "participants-default",
        "externaltasks-default",
        "daylabels-default",
        "daygroups-default",
        "cfgactivities-default",
    ):
        assert f'id="{panel_id}"' in config_section, panel_id
    for panel_id in ("progress-default", "activities-default"):
        assert f'id="{panel_id}"' in status_section, panel_id

    # Day groups from the config file (the copy-day shortcuts) are visible next
    # to the day labels they reference.
    daygroups_start = config_section.index('id="daygroups-default"')
    daygroups_end = config_section.index("<!-- Cfg Activities -->", daygroups_start)
    daygroups_panel = config_section[daygroups_start:daygroups_end]
    assert "Day groups (2)" in config_section
    assert "<code>workdays</code>" in daygroups_panel
    assert "All work days" in daygroups_panel
    assert "Alle Werktage" in daygroups_panel
    assert "monday <span" in daygroups_panel
    assert "(Måndag)" in daygroups_panel
    assert "<code>weekend</code>" in daygroups_panel

    # Exactly one panel per group is visible on load.
    assert config_section.count('class="tab-panel active"') == 1
    assert status_section.count('class="tab-panel active"') == 1

    # The export buttons are grouped by what the download is for.
    export_section = body[export_start:edit_start]
    for heading, explanation in (
        ("Scientific results", "The activities logged by users"),
        ("Participant state", "Information like completion state, by participant"),
        ("Study configuration on server", "Backup of the study <em>setup</em>"),
    ):
        assert f"<h3>{heading}</h3>" in export_section, heading
        assert explanation in export_section, heading

    # The download must never look like a data backup.
    assert "no logged activities" in export_section
    assert "no external task tokens" in export_section
    assert "Study config JSON (no data)" in export_section

    # Participants are summarized here and managed in one paginated table, so
    # the page must not grow a second roster again.
    assert "participant-card" not in body
    assert "/admin/participant-management?study_name_short=default" in body

    # The rename form shows the shared name_short rule and gives live feedback.
    visible_body = html.unescape(body)
    assert 'class="study-rename-short-input"' in body
    assert 'id="rename-short-rule-' in body
    assert 'id="rename-short-feedback-' in body
    assert 'maxlength="50"' in body
    assert 'pattern="[a-z0-9_]{2,50}"' in body
    assert "It must not be used by another study." in visible_body

INLINE_HANDLER_RE = re.compile(
    r"\son(?:click|change|submit|input|keydown|keyup|load|error|focus|blur|mouseover|mouseout)="
)
INLINE_STYLE_RE = re.compile(r"\sstyle=")
SCRIPT_TAG_RE = re.compile(r"<script[^>]*>", re.IGNORECASE)
NONCE_IN_HEADER_RE = re.compile(r"'nonce-([^']+)'")


@pytest.mark.asyncio
@pytest.mark.parametrize("page_path", ADMIN_PAGES)
async def test_admin_pages_run_under_a_strict_content_security_policy(page_path):
    """The admin portal is the page that can read every study.

    A strict policy is only possible without ``'unsafe-inline'``, so the markup
    must carry no inline event handler and no ``style="..."`` attribute, and
    every inline ``<script>`` must authenticate itself with the nonce that the
    same response announces in its ``Content-Security-Policy`` header. Data
    blocks (``type="application/json"``) are not executed and need no nonce.
    """
    async with httpx.AsyncClient(timeout=60.0) as client:
        response = await client.get(f"{BASE_URL}{page_path}", auth=ADMIN_AUTH)

    assert response.status_code == 200, response.text
    body = response.text

    assert not INLINE_HANDLER_RE.findall(body), (
        "an inline event handler needs 'unsafe-inline'; "
        "wire it in /static/admin.js or the page script instead"
    )
    assert not INLINE_STYLE_RE.findall(body), (
        'a style="..." attribute needs \'unsafe-inline\'; use a class in '
        "admin.css, or a data attribute applied by admin.js"
    )

    # A duplicate attribute is silent and poisonous: the browser keeps the first
    # `class` and ignores the second, so a selector built on it never matches.
    for tag in re.findall(r"<[a-zA-Z][^>]*>", body, re.S):
        assert len(re.findall(r"\sclass=", tag)) <= 1, f"duplicate class attribute: {tag[:120]}"

    policy = response.headers.get("content-security-policy", "")
    assert "script-src" in policy, "the admin page must send its own CSP header"
    assert "'unsafe-inline'" not in policy
    nonce_match = NONCE_IN_HEADER_RE.search(policy)
    assert nonce_match, policy
    nonce = nonce_match.group(1)

    for tag in SCRIPT_TAG_RE.findall(body):
        if "src=" in tag or "application/json" in tag:
            continue
        assert f'nonce="{nonce}"' in tag, f"inline script without the response nonce: {tag}"


@pytest.mark.asyncio
async def test_study_detail_exposes_auxiliary_collection_and_retention_controls():
    """The opt-in datasets can be toggled and purged from the same page."""
    async with httpx.AsyncClient(timeout=60.0) as client:
        response = await client.get(f"{BASE_URL}/admin/study/default", auth=ADMIN_AUTH)

    assert response.status_code == 200, response.text
    body = response.text
    for element_id in (
        "runtime-save-ux-",
        "runtime-save-client-info-",
        "purgeAuxDataModal",
        "purge-dataset-ux",
        "purge-dataset-client-info",
        "purge-older-than-days",
        "purgeAuxDataPreviewBtn",
        "purgeAuxDataConfirmBtn",
    ):
        assert element_id in body, element_id
    assert "Delete optional data" in body
    assert "save_ux_events" in body and "save_browser_identification" in body
    warning = "Turning this on may require privacy consent and ethics approval."
    assert body.count(warning) == 2
