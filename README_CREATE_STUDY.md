# How to Create a Study in TRAC

This guide explains how scientists and study administrators can define and
configure a time-use study for TRAC.  It covers the two core configuration
files — `studies_config.json` and the activities file(s) — and describes all
available options.  See the [main README](https://github.com/dfsp-spirit/trac#readme)
for installation and deployment instructions.

---

## Table of Contents

- [How to Create a Study in TRAC](#how-to-create-a-study-in-trac)
  - [Quick Start](#quick-start)
  - [Configuration Overview](#configuration-overview)
    - [The Two File Types](#the-two-file-types)
    - [File Format Versions](#file-format-versions)
    - [Open vs. Invite-Only Studies](#open-vs-invite-only-studies)
    - [Languages and Internationalization](#languages-and-internationalization)
    - [Importing Your Configuration on the command line (server admin only)](#importing-your-configuration-on-the-command-line-server-admin-only)
    - [Validating and Creating Studies via the Admin Web Interface](#validating-and-creating-studies-via-the-admin-web-interface)
    - [Editing study texts in the admin interface](#editing-study-texts-in-the-admin-interface)
  - [The `studies_config.json` File](#the-studies_configjson-file)
    - [Field Reference Table](#field-reference-table)
      - [Study Identity \& Display](#study-identity--display)
      - [Participant Handling](#participant-handling)
      - [Day Configuration](#day-configuration)
      - [Languages \& Activities](#languages--activities)
      - [Study Text (Localized)](#study-text-localized)
      - [Participant names in study texts](#participant-names-in-study-texts)
      - [Study Flow Control](#study-flow-control)
      - [Diary Display](#diary-display)
      - [Data Collection Window](#data-collection-window)
      - [Inactivity Timeout Fields](#inactivity-timeout-fields)
      - [External Tasks](#external-tasks)
      - [Footer Link Fields](#footer-link-fields)
      - [Browser Identification](#browser-identification)
      - [Pre-Logged Activities (Admin)](#pre-logged-activities-admin)
    - [Inactivity Timeout](#inactivity-timeout)
    - [Runtime settings in the admin portal](#runtime-settings-in-the-admin-portal)
    - [External Tasks (External Integrations)](#external-tasks-external-integrations)
      - [External Task Fields](#external-task-fields)
      - [Token Modes — Closed vs. Open Studies](#token-modes--closed-vs-open-studies)
      - [How External Tasks Work at Runtime](#how-external-tasks-work-at-runtime)
      - [Participant Self-Confirmation (Callback Fallback)](#participant-self-confirmation-callback-fallback)
      - [Inline Questionnaires](#inline-questionnaires)
    - [HMAC-Signed Callbacks (Optional Per-Task)](#hmac-signed-callbacks-optional-per-task)
    - [Participant Invitation Links](#participant-invitation-links)
      - [Downloading invitation links for a whole study](#downloading-invitation-links-for-a-whole-study)
      - [Adding participants to a study](#adding-participants-to-a-study)
    - [Footer Links](#footer-links)
    - [Full Example](#full-example)
  - [Proxy Studies (Parent and Children)](#proxy-studies-parent-and-children)
    - [The roster](#the-roster)
    - [What a parent sees](#what-a-parent-sees)
  - [The Activities File](#the-activities-file)
    - [Structure Overview](#structure-overview)
      - [General Settings](#general-settings)
      - [Frequency option sets](#frequency-option-sets)
      - [Timeline](#timeline)
    - [Activity Field Reference](#activity-field-reference)
    - [Activity Types](#activity-types)
      - [1. Standard Activity](#1-standard-activity)
      - [2. Custom Input Activity](#2-custom-input-activity)
      - [3. Parent Activity with Children](#3-parent-activity-with-children)
      - [4. Child Activity with Custom Input](#4-child-activity-with-custom-input)
      - [5. Activity with a Frequency](#5-activity-with-a-frequency)
    - [Full Example Activities File](#full-example-activities-file)

---

## Quick Start

1. Create a `studies_config.json` file describing your study (name, languages,
   days, participants, etc.).
2. Create one or more activities files (e.g., `activities_my_study_en.json`)
   that define the timelines and activity codes for each supported language.
3. Import them into the running backend, via the admin web interface or via command line on the server:

   ```bash
   cd backend/
   uv run tud studies import --config studies_config.json
   ```

4. Give participants their invitation links:

   ```text
   https://your.domain.example.com/report/index.html?study=<name_short>&pid=<participant_id>
   ```

---

## Configuration Overview

### The Two File Types

TRAC separates study configuration into two kinds of files:

| File | Purpose |
|---|---|
| **`studies_config.json`** | Defines the **study metadata**: study name, days covered, supported languages, participant handling, consent requirements, data collection window, external tasks, and references to the activities files. |
| **Activities file(s)** (e.g., `activities_default.json`) | Defines the **timelines and activity codes**: the actual clickable activities that participants place on their daily timelines. Usually one file per supported language. |

The `studies_config.json` **references** the activities files via the
`activities_json_files` field, which maps each language code to a file name.
You can also embed activities data directly via `activities_json_data` (useful
for API-based import workflows).

### File Format Versions

Both files declare a **schema version**, an integer that tells TRAC which shape
the file has:

| File | Where | Current |
|---|---|---|
| `studies_config.json` | top level: `"schema_version": 1` | `1` |
| Activities file | `general.schema_version` | `1` |

Both keys are optional for files written before versioning existed - a file
without them is read as version `1`. You can safely omit them in hand-written
files.

What the version buys you:

- **A file from a newer TRAC is refused, not half-read.** If someone prepares a
  `studies_config.json` with a newer release and you import it on an older
  server, you get an explicit "written by a newer TRAC (schema version 2; this
  server supports 1)" message instead of silently losing fields.
- **Files stay portable between installations.** The admin runtime-config export
  writes the same key into `studies_config` and into every activities payload, so
  exported studies re-import cleanly elsewhere.

Do not repurpose `general.version` in an activities file - that field is free-form
authoring metadata and says nothing about the schema.

### Open vs. Invite-Only Studies

- **Open study** (`allow_unlisted_participants: true`): Any visitor can
  participate.  If no `pid` is given in the URL, a random ID is generated
  automatically.  You do not need to pre-list participants. Great to invite an entire mailinglist.
- **Invite-only (closed) study** (`allow_unlisted_participants: false`): Only
  participants whose IDs appear in `study_participant_ids` can access the
  study. Great to limit access to a set of participants with specific requirements on demographics, that you recruited/ filtered in an exernal tool.

Being open does not put a study on the entry page. The participant frontend
(`frontend/`) shows a list of studies to visitors who arrive without a study
in the URL; that list contains only studies that opt in with
`is_listed_publicly: true` (default `false`). Listing an invite-only study is
rejected at import time, because nobody could join it from there.

### Languages and Internationalization

Each study defines a `default_language` (a 2-letter ISO 639-1 code like `"en"`,
`"de"`, `"sv"`) and a list of `supported_languages`.  Study texts (the
instructions page texts, consent, end messages, day labels) are provided as
localized maps, e.g.:

```json
"study_text_intro": {
  "en": "Welcome to our study!",
  "de": "Willkommen zu unserer Studie!"
},
"study_text_instructions": {
  "en": "## How to fill out the diary\n\nClick an activity to select it, then click on the timeline to place it.",
  "de": "## So füllen Sie das Tagebuch aus\n\nKlicken Sie eine Aktivität an, um sie auszuwählen, und klicken Sie dann auf die Zeitleiste."
},
"study_text_instructions_title": {
  "en": "Welcome to our weekly time diary!",
  "de": "Willkommen zu unserem Wochen-Zeit-Tagebuch!"
}
```

A participant gets the entry of the language the frontend selected; if that
entry is missing, the study's `default_language` is used, then `en`.

The frontend selects the display language in this order:

1. The `lang` URL parameter (if present).
2. The participant's browser language (if supported by the study).
3. The study's `default_language`.

So `default_language` is a fallback, not a forced override: once a language is in
`supported_languages`, participants whose browser is set to it see the study in
that language. Add `lang=de` to an invitation link to open it in a fixed language.

Activity lists can also be language-specific via `activities_json_files`.

### Importing Your Configuration on the command line (server admin only)

Once your JSON files are ready, import them with the CLI:

```bash
cd backend/
uv run tud db upgrade                          # ensure schema is up to date
uv run tud studies import --config studies_config.json
```

You can also import multiple config files:

```bash
uv run tud studies import --config study_a.json --config study_b.json
```

The import command validates all configuration before applying it.  If
validation fails, the entire import is rolled back and no studies are modified.

### Validating and Creating Studies via the Admin Web Interface

In addition to the CLI, the **admin web interface** provides a graphical way to
validate and create studies:

1. Open the admin interface at `https://your.domain.example.com/<TUD_ROOTPATH>/admin`.
2. Navigate to **Study Setup**.
3. Select the `studies_config.json` file (with embedded activities data or
   activities files you upload in the same form). You can also upload a
   runtime-config export downloaded from the admin interface; the validator
   unwraps its `studies_config` envelope.
4. Click **Validate** to check the configuration without applying it. The
   interface reports schema violations, missing fields, and cross-language
   inconsistencies.
5. Review the configuration summary, confirm it, and click **Create study**.
   This flow creates exactly one new study; it does not update an existing one.

The admin interface and the CLI `tud studies import` command share the same
validation logic, so you can use whichever workflow you prefer. The web-based
validator is especially helpful during iterative configuration development
because it gives you immediate feedback without needing terminal access to the
server.

The admin upload flow also serves as a restore path for exported studies.
Because older database rows can have study texts in only some of their
supported languages, missing translations are reported there as warnings rather
than validation errors. The study is still created and the runtime falls back to
another available language. The CLI parser and the admin text editor remain
strict: authored configuration and saved edits must contain every supported
language.

If creation is blocked only because the `name_short` already exists, the review
panel offers a **Use a different short name** input. It re-runs the same
validation with only that field overridden and shows the usual rule (lowercase
letters, digits and `_`, 2-50 characters); the uploaded file is not modified.
The same rule is shown next to the rename form on the study details page, which
also gives live feedback and lets you keep the current short name while changing
the long display name.

### Editing study texts in the admin interface

Open a study and choose **Texts** in the study navigation row. The editor covers
the study description, all `study_text_*` fields, and
`inactivity_page_custom_text`. Pick a language and edit its version of each text.

If a text is configured at all, it must be filled in every supported language.
The editor marks missing translations and refuses to save until the text is
complete; this is the same rule the config parser applies. The admin upload flow
is deliberately more permissive so that legacy exports with partial translations
can be restored (see above).
Extra language entries that are not in `supported_languages` are preserved in
the database but are not shown in the editor, because the app does not render
them. The end texts (`study_text_end_*`) accept raw HTML; the other fields use
Markdown where the participant frontend renders Markdown. The editor deliberately
shows plain text only, not a rendered preview.

Editing the consent text changes what future participants see; it does not
re-consent participants who already agreed.

The admin interface also supports **exporting** the current study
configuration via `GET /api/admin/export/studies-runtime-config`, which is
useful for cloning a study setup or migrating between environments. The export
is intended to be lossless for **configuration**: it includes the collection
window, day start, inactivity settings and text, day labels and their
translations, day groups, footer links, flags, study texts, the activities
definition, who is enrolled (participant ids, or a proxy study's parent/child
roster with sealed names and the family deadline), and external-task
definitions.

It is **not a backup of research data**. Logged activities, participant progress
(consent, instructions, submitted or skipped diaries), browser identification,
UX events, sessions, messages and external-task tokens are deliberately left
out; a study has separate activity and participant exports for data, and its
token tools for credentials. Ownership (`owner_usernames`) is also excluded.
Every token group travels empty (`by_participant: {}` or `open_pool: []`), so a
restore recreates the task structure with no tokens - generate or import them on
the target. A restore always creates a **fresh** study: no answers are copied.

---

## The `studies_config.json` File

The top-level structure of `studies_config.json` is:

```json
{
  "studies": [ ... ]
}
```

The `studies` array contains one or more study objects.  Each study object
defines a single study.

### Field Reference Table

#### Study Identity & Display

| Field | Type | Required | Description |
|---|---|---|---|
| `name` | string | **Yes** | Human-readable full study name, e.g., `"Default Weekly Study for Adults"`. |
| `name_short` | string | **Yes** | Technical short name used in URLs and API calls. Must contain only lowercase letters, digits, and underscores (`[a-z0-9_]+`), 2–50 characters. Surrounding whitespace is trimmed. Example: `"default"`. |
| `description` | string or `{lang: text}` | No | Study description. Can be a plain string (legacy, treated as the default language) or a localized map. |

> **Note on study identity**: `name_short` is the study identifier and has to be
> unique — API paths, participant links, admin selectors and `tud studies import`
> all use it. The rule above (lowercase letters, digits, `_`; 2–50 characters) is
> enforced by the CLI import, the admin import and the admin *rename* action;
> because the identifier is embedded in invitation links and external-task return
> URLs, renaming it changes those URLs (the admin rename form warns about this).
> The long `name` is only a display label and **may** be duplicated:
> the admin interface still tells you when another study uses the same name (so
> copied studies stay tellable apart) but it does not block creation. Creating a
> study through the admin interface (*Study Setup* → *Full study package*)
> therefore fails only on a duplicate `name_short`, and that error names the
> existing study by `name_short` and `name` so it can be found on the overview
> page. `tud studies import` matches studies by `name_short` only: an upload
> whose `name_short` already exists *updates* that study. Note that these checks
> cover all studies, while the admin overview only lists the studies you may
> manage (studies created by a super admin or imported via CLI/config file are
> unowned and super-admin-only), so a clashing study may not show up in your
> list.

#### Participant Handling

| Field | Type | Required | Description |
|---|---|---|---|
| `study_participant_ids` | `[string]` | No | List of pre-assigned **supplied** participant IDs (for invite-only studies). Default: `[]`. |
| `participant_id_policy` | string | No | `alias` (default for a new study) or `as_supplied`. `alias` keeps the supplied id out of invitation links and server logs and uses a random 25-character app key; `as_supplied` uses the supplied id as the link token. Immutable once the study has participants. An open study must use `alias`. |
| `allow_unlisted_participants` | boolean | No | If `true`, open study — any visitor can participate. If `false`, only IDs in `study_participant_ids` are allowed. Required to be `false` when using `external_tasks`. Default: `true`. |
| `is_listed_publicly` | boolean | No | If `true`, the study appears on the entry page's study list, which visitors see when they open the diary without a study link. Only applies to open studies (`allow_unlisted_participants: true`) — listing an invite-only study is rejected. Only running, unpaused studies are listed. Default: `false`. |
| `participant_display_names` | `{pid: name}` | No | Optional label per pre-defined participant, shown to the participant and available in study texts as `{display_name}`. Only for closed studies; every key must appear in `study_participant_ids`. See below. |

##### Participant display names in the config file

```json
"study_participant_ids": ["family01_t1", "family01_t2"],
"participant_display_names": {
  "family01_t1": "Tim",
  "family01_t2": "Tom"
}
```

This is a **seed for fixtures and demo studies** (the e2e suite imports
`studies_config_new.json`, so a fixture can demonstrate the label without a
second import step). For a real study, do not put children's or participants'
names in a file that lives in the repository: upload the roster with its
`display_name` column instead (*Adding participants to a study*). The config file
is in git, and a deleted name stays in the history.

Re-running `tud studies import` applies a changed name to an existing
participant, the same way a re-uploaded roster does. Names are part of the
*runtime config export* (`/api/admin/export/studies-runtime-config`), because a
restore without them would show the wrong label; they are deliberately **not**
part of the result exports (participants or activities), so research data cannot
be associated with a person's name.

An open study (`allow_unlisted_participants: true`) has no participant list to
name, so the map must be absent or empty there. Unknown keys, invalid names and
names for open studies all fail the import with a message naming the study and
the offending value.

##### Participant IDs and the alias policy

A participant has two identities:

- `participant_id` is the **app key**: the value in invitation links, API paths,
  server logs and every operational row. Under `participant_id_policy: alias`
  (the default) it is a random 25-character string generated when the id is
  imported.
- `supplied_participant_id` is the id from study setup - the
  `study_participant_ids` list, the admin paste box or the roster upload. It is
  what a human recognises and what analysis exports carry beside the app key.

Under `alias`, the supplied id is stored but never appears in a URL. Under
`as_supplied`, the supplied id becomes the app key and therefore the invitation
link token; use that only when an integration reconstructs links from its own
ids. The choice is stored per study and cannot change once the study has
participants. An open study always uses `alias`: the browser-generated `pid`
is the app key.

**The app key in a closed study is a credential.** Whoever has the invitation
link can open that participant's diary; there is no separate password. With
`alias` that is a 25-character random value (about 150 bits). With
`as_supplied`, the supplied id must follow the URL-token rule below and should
be unpredictable: `participant_01`, `bernd` or any other short, guessable value
turns the link into a guessable login.

`supplied_participant_id` is validated loosely under `alias` (trimmed,
non-empty, at most 255 characters, no control characters), so institute ids
with spaces or punctuation are accepted. Under `as_supplied`, the stricter
URL-token rule applies: ASCII letters, digits, `_` and `-` only, at most 100
characters. The admin UI states which rule is active.

#### Day Configuration

| Field | Type | Required | Description |
|---|---|---|---|
| `day_labels` | `[object]` | **Yes** | Array of day definitions (at least one). Each entry has: `name` (machine name, e.g., `"monday"`), `display_order` (integer ≥ 0), and `display_names` (localized map, e.g., `{"en": "Monday", "de": "Montag"}`). |
| `day_groups` | `[object]` | No | Optional shortcut groups for the diary's "copy a day" dialog, e.g. "All work days" and "Weekend". Each entry has `key` (machine name, `[a-z0-9_]+`), `names` (localized label map, **must** include the study's `default_language`), and `days` (list of `day_labels` `name` values, no repeats). The app never derives groups from weekday names, so a study running a Sun-Thu week or a school week simply says so. A study without `day_groups` shows no shortcut buttons. |

#### Languages & Activities

| Field | Type | Required | Description |
|---|---|---|---|
| `default_language` | string | No | 2-letter ISO 639-1 code. Default: `"en"`. |
| `supported_languages` | `[string]` | No | List of 2-letter language codes available in the frontend. If omitted, derived from the keys of `activities_json_files` / `activities_json_data`. |
| `activities_json_files` | `{lang: filename}` | Conditional¹ | Map of language code → activities JSON file path (relative to the config file directory). |
| `activities_json_data` | `{lang: object}` | Conditional¹ | Inline activities data (the full activities JSON object), keyed by language. Use this instead of referencing external files when importing via the API. |

¹ At least one of `activities_json_files` or `activities_json_data` must be present.

#### Study Text (Localized)

All text fields are localized maps (`{lang: text}`).  If the study supports
multiple languages, every supported language should have an entry; a missing
entry falls back to the study's `default_language`, then to `en`.

The instructions page and the consent page render their texts as **Markdown**:
headings (`#`), `**bold**`, `*italic*`, bullet lists (`- `), numbered lists
(`1. `) and links (`[label](https://example.org)`) are supported.  HTML is
escaped, so `<br>`, `<b>` and friends appear as literal text — use a blank line
to start a new paragraph.  The end texts (`study_text_end_*`) are inserted as
raw HTML instead (no Markdown rendering, no escaping).

**Which heading level to use on the instructions page.** The page styles `#`,
`##` and `###` itself. Its own illustrated steps further down ("Select and Place
an Activity", "Adjust Activity Duration", …) are `##`, so a section heading in
your text looks the same as those if you use `##`:

| Markdown | Looks like | On a laptop | On a phone |
|---|---|---|---|
| `#` | the page title (blue, centred) | 32 px | 24 px |
| `##` | **the illustrated steps' headings** | **24 px** | **20 px** |
| `###` | "General Information on the Study" (grey) | 22 px | 18 px |
| `####` and deeper | *not* styled by the app — the browser's own default | ~16 px | ~15 px |

That last row is what looks inconsistent next to the illustrated steps: those
pages only define `#`–`###`, so `####`, `#####` and `######` fall back to the
browser defaults (bold, but smaller and with different spacing, and no colour
from the design). Use `##` for sections that should match the illustrated steps,
`###` for a sub-heading under one, and avoid going deeper. (The consent page has
its own title scale; this table is about the instructions page.)

| Field | Type | Required | Description |
|---|---|---|---|
| `study_text_intro` | `{lang: text}` | No | Introduction text at the top of the instructions page. Markdown. |
| `study_text_instructions_title` | `{lang: text}` | No | Title at the very top of the instructions page. Inline Markdown only (bold, italic, links) because it *is* the page heading. Falls back to a built-in localized title. |
| `study_text_instructions` | `{lang: text}` | No | Main instructions text on the instructions page, below the intro (e.g. how to fill out the diary). Markdown. |
| `study_text_end_completed` | `{lang: text}` | No | Text shown after the participant completes all days. Raw HTML. |
| `study_text_end_skipped` | `{lang: text}` | No | Text shown if the participant skipped the time-use part. Raw HTML. |
| `study_text_consent` | `{lang: text}` | No | Consent text shown on the consent page. Markdown. |
| `study_text_end_noconsent` | `{lang: text}` | No | Text shown if the participant did not give consent. Raw HTML. |
| `study_text_proxy_handoff` | `{lang: text}` | No | Page shown between two children's questionnaires in a proxy study. Markdown. Placeholders: `{previous_child}`, `{next_child}`. Falls back to a built-in localized default. |

The instructions page appears as soon as at least one of `study_text_instructions_title`, `study_text_intro` and `study_text_instructions` is set.

#### Participant names in study texts

Every study text above may reference the label the diary is filled out for with
the placeholder `{display_name}`:

```json
"study_text_intro": {
  "de": "Bitte füllen Sie das Tagebuch für {display_name} aus.",
  "en": "Please fill out the diary for {display_name}."
}
```

The value comes from the participant roster (`display_name` column, see
*Adding participants to a study*), or from `participant_display_names` in the
config file for fixtures - never from the URL, so a child's name is not written
into invitation links, server logs or browser history.

Rules worth knowing:

* The placeholder is replaced **after** the study language is chosen and
  **before** the text is rendered as Markdown. A name that passes the roster
  validation cannot introduce Markdown or HTML.
* A participant without a name keeps the literal `{display_name}` in the text.
  That is deliberate: deleting it would produce a broken sentence ("Diary for ."),
  and a visible token tells you which roster row is incomplete.
* Unknown placeholders (anything this version does not know) are left as they
  are, so a text written for a future feature does not silently lose a word.
* The name itself is not translated; only the sentence around it is.

#### Study Flow Control

| Field | Type | Required | Description |
|---|---|---|---|
| `require_consent` | boolean | No | If `true`, the participant must accept the consent text before proceeding. Default: `false`. |
| `allow_skip_timeuse` | boolean | No | If `true`, the participant can skip the time-use reporting via the menu (and, when `show_skip_option_in_review_screen` is also `true`, from the review screen) and still reach the end page. If `false`, the skip option is not displayed and they must fill out the diary to reach the end page. Default: `true`. |
| `show_skip_option_in_review_screen` | boolean | No | UI-only companion to `allow_skip_timeuse`; has no effect when that setting is `false`. When the diary is incomplete, the review notice after pressing *Submit diary* also offers the skip route (opening the normal confirmation dialog). Default: `true`. |
| `allow_diary_feedback` | boolean | No | Opt-in, default `false`. When `true`, the diary page offers a **Send feedback** entry (menu, plus a top-bar button on desktop). Messages are stored without a participant id and need at least 10 characters; the form asks a topic-specific question to get useful details. The admin **Feedback** page of the study lists them and exports them as CSV. When the study also enables `save_browser_identification`, each message carries the parsed browser, OS and device class (never the raw user agent) so technical problems can be reproduced. A submission never creates a participant row and never closes the diary. On an empty diary, a small toast offers help after a few minutes and links to the same form. Feedback rows are removed when the study is deleted. Mention the channel in the consent text when consent is required. |
| `is_paused` | boolean | No | If `true`, the study is paused and participants cannot submit new data. Default: `false`. |

#### Diary Display

| Field | Type | Required | Description |
|---|---|---|---|
| `num_recent_activities_shown` | integer | No | How many "Used recently" shortcuts the activity panel shows above the catalogue. Set to `0` to hide the section entirely and give the catalogue the room. Must be `0` or greater. Default: `5`. |
| `day_start_minutes` | integer | No | Where the reporting day begins, in minutes after midnight (`0`–`1439`). `0` runs the day from midnight to midnight; `240` is the 04:00 convention of the legacy frontend, where an entry at 01:30 still counts towards the previous day. It changes how entries are grouped into a day and how coverage is computed; the stored start and end minutes keep their real clock time. Default: `0`. |
| `time_step_minutes` | integer | No | The smallest time step participants can enter: `5`, `10`, `15`, `20`, `30` or `60`. It is what the native time picker offers, so `5` lets people type `06:15` without it snapping to `06:10`; `10` is the historical grid. The step must divide the day, otherwise midnight would be off the grid. Default: `10`. Do not raise it after data collection has started: entries stored on the old, finer grid can still be opened and saved, but not moved. |
| `min_duration_minutes` | integer | No | The shortest activity, in minutes. Must be a multiple of `time_step_minutes` and at least as large as it. This is what keeps blocks large enough to see and tap when the step is fine: a study on a 5-minute grid with a 10-minute minimum behaves exactly like the old 10-minute grid, but accepts 06:15. Default: `10`. |

> **Mobile time picker problems.** The activity form uses the phone's native
> time picker by default. If a participant's picker is broken or covered, they
> can open the menu and switch on **Enter times by typing**, which replaces the
> pickers with plain text fields (`08:30`, `8:30` or `0830`). The choice is
> stored only on that device and survives reloads. The in-app help also
> recommends opening the invitation link in a standalone browser (Chrome or
> Safari) instead of an in-app browser if something does not work; saved entries
> are kept and the same link continues the diary.

#### Data Collection Window

| Field | Type | Required | Description |
|---|---|---|---|
| `data_collection_start` | ISO 8601 datetime | **Yes** | UTC date/time when data collection begins. Example: `"2024-01-01T00:00:00Z"`. |
| `data_collection_end` | ISO 8601 datetime | **Yes** | UTC date/time when data collection ends. Example: `"2026-12-31T23:59:59Z"`. |

#### Inactivity Timeout Fields

| Field | Type | Required | Description |
|---|---|---|---|
| `inactivity_timeout_minutes` | integer | No | Minutes of user inactivity before the server-side participant session ends. **Default: `0` (off) for every study, open or closed.** Set a positive number to enable it. |
| `inactivity_page_custom_text` | `{lang: text}` | No | Optional localized message shown on the timeout page. It **replaces the whole default message** (including the built-in "open your invitation link again" hint), so include whatever the participant should do next. Plain text; must be present for every supported language when configured. |

> **Cookies are required when the timeout is enabled.** With
> `inactivity_timeout_minutes > 0`, the participant app keeps a server-side
> session in an HttpOnly cookie and protects diary, consent, instruction and
> external-task requests with it. Participants who block cookies cannot use a
> study configured this way; the app shows a "Cookies required" message instead
> of the diary. Leave the setting at `0` unless you need the timeout and are
> confident that your participants can use cookies.
>
> **Do not enable the timeout for an open study.** An open study has no personal
> invitation link: the app assigns a random id when a participant arrives. After
> a timeout that participant cannot reopen the same questionnaire, so they start
> over and the unfinished diary stays in the data. The admin overview lists this
> combination under **Needs attention**. If you must use both, explain in
> `inactivity_page_custom_text` how the participant gets back to the study.

The timeout is a privacy/UX guard, not a login: the invitation link remains the
credential. Reopening the invitation link starts a new session. The app shows a
static note above the actions on the consent and instructions pages and in the
menu, and redirects to `report/timeout.html` after the configured period of
inactivity. There is no countdown or stress indicator.

#### External Tasks

| Field | Type | Required | Description |
|---|---|---|---|
| `external_tasks` | `[object]` | No | Array of external task definitions. Works for both open and closed studies. See [External Tasks](#external-tasks-external-integrations) below. |
| `require_diary_before_external_tasks` | boolean | No | If `true`, the participant must complete the diary before accessing external tasks. Default: `false`. |

#### Footer Link Fields

| Field | Type | Required | Description |
|---|---|---|---|
| `footer_links` | `[object]` | No | Array of study-specific footer links. Each link has `title` (localized map) and `target_url` (string). A target on this server opens in the same tab; anything external opens in a new tab. There is no per-link "new tab" flag. |
| `hide_server_wide_links` | boolean | No | If `true`, hides the server-wide legal links (imprint/privacy) from the footer for this study. Displaying these is legally required in some countries, so check legislation before removing these. (Server-wide links are set by a super admin on the admin overview; `TUD_IMPRINT_URL` and `TUD_PRIVACY_URL` are the initial defaults.) Default: `false`. |

#### Study Contact

| Field | Type | Required | Description |
|---|---|---|---|
| `study_contact_email` | string | No | Email address of the study team, shown on the in-app **Contact** page (menu entry, available in every stage). Validated as a single email address. See [Study Contact Page](#study-contact-page). |
| `study_contact_note` | `{lang: text}` | No | Optional localized note under the study contact address (office hours, "mention your participant code"). Plain text; line breaks are preserved. Must exist for every supported language when configured. Editable on the study's **Texts** page like the other study texts. |

#### Browser Identification

| Field | Type | Required | Description |
|---|---|---|---|
| `save_browser_identification` | boolean | No | Opt-in, default `false`. When set to `true`, the frontend captures browser/device identification data once per participant (raw `navigator.userAgent` plus a few screen/touch signals) and the backend stores it with the participant. The admin **Study Insights** page shows the aggregate browser/OS/device distribution, parsed server-side from the stored user agent. Old snapshots can be deleted from the study's danger zone (**Delete optional data**) or with `tud data purge --datasets client_info`; turning the flag off stops new captures. |
| `save_ux_events` | boolean | No | Opt-in, default `false`. When set to `true`, the participant app reports a small fixed set of usability signals: refused saves with their validation code, searches that found nothing, searches inside the app help (with whether anything matched), and API/client errors. Apart from the folded, length-capped search terms, the rows carry no free text and they never carry a participant id; they are only read as aggregates on the admin **Study Insights** page, so the study team can see where participants get stuck. A search is reported once per settled term. This is still observation of participants - mention it in the consent text. Old rows are deleted by the study's **Delete optional data** action or `tud data purge --datasets ux_events` (retention `TUD_UX_EVENT_RETENTION_DAYS`, default 90 days). |

This setting is **off by default on purpose**: a user agent combined with screen
metrics is personal, potentially identifying data, so a study has to opt in
explicitly rather than starting to collect it unnoticed. When enabling it, also
mention it in the study consent text (`study_text_consent`) where the applicable
legislation requires it.

Captured data is exported with the research data and is intended to help assess
whether the app works for participants on different devices (see the exports
section in `README.md`). Note that it is client-supplied metadata and can be
spoofed or missing; treat it as a hint, not as verified fact.

Consent is respected: for studies with `require_consent: true`, no device data is
captured until the participant has given consent. Participants who never reach
(or refuse) the consent step are therefore absent from the capture.

When enabled, the data is stored on the study-participant association, so
participants who never logged a single activity are still covered by the
participant export.

#### Pre-Logged Activities (Admin)

| Field | Type | Required | Description |
|---|---|---|---|
| `activities_logged_by_userid` | `{userid: {day: [activity]}}` | No | Pre-populated activities for specific participants. Each activity has `timeline`, `activity_code`, `start_minutes`, `end_minutes`. |

---

### Inactivity Timeout

Each study can optionally configure an **inactivity timeout** that ends the
participant's session after a period of no user interaction. The default is
**`0` (off)** for every study, open or closed. A study must opt in explicitly.

| Field | Type | Description |
|---|---|---|
| `inactivity_timeout_minutes` | integer | Minutes of inactivity after which the server-side session ends. `0` (the default) disables it. |
| `inactivity_page_custom_text` | object | Optional localized message object (e.g. `{ "en": "...", "de": "..." }`) shown as plain text on the timeout page. It replaces the default message and its invitation hint, so state what the participant should do next. |

> **Warning: the timeout requires cookies.** When `inactivity_timeout_minutes`
> is greater than `0`, the app creates a server-side session and stores its
> token in an HttpOnly cookie. The backend rejects protected participant
> requests without that cookie. Participants who have disabled cookies cannot
> use the study. Only enable the timeout if this is acceptable for your study
> population.
>
> **Warning: open studies cannot recover from a timeout.** An open study has no
> personal invitation link, so a timed-out participant cannot resume - they
> start over and the unfinished diary remains. Keep `inactivity_timeout_minutes`
> at `0` for open studies; the admin overview flags the combination under
> *Needs attention*.

Example configuration:

```json
{
    "inactivity_timeout_minutes": 30,
    "inactivity_page_custom_text": {
        "en": "Your session has ended because you were inactive for 30 minutes. Please open your invitation link again to continue.",
        "de": "Ihre Sitzung wurde beendet, weil Sie 30 Minuten lang inaktiv waren. Bitte öffnen Sie Ihren Einladungslink erneut, um fortzufahren.",
        "sv": "Din session har avslutats eftersom du var inaktiv i 30 minuter. Öppna din inbjudningslänk igen för att fortsätta."
    }
}
```

When the timeout triggers, the frontend redirects the participant to
`report/timeout.html`. The page shows the localized custom text (or a generic
message) and asks the participant to open the invitation link again. It contains
no invitation link and no participant identifiers. The consent and instructions
pages show the same static privacy note above their actions while the timeout is
active, and so does the menu; there is deliberately no ticking countdown. The
note is the app's own text, kept outside the study's Markdown, so researchers do
not need to repeat it in their consent or instruction texts.

This is not a substitute for authentication: anyone who has the invitation link
can start a new session. The timeout protects an idle tab and rejects direct API
use after inactivity.

---

### Runtime settings in the admin portal

Admins and study owners can change these participant-facing settings without re-importing the study, on the study detail page under **Edit study → Enable editing → Participant runtime settings**:

- `require_consent`
- `allow_skip_timeuse`
- `show_skip_option_in_review_screen`
- `allow_diary_feedback`
- `num_recent_activities_shown`
- `time_step_minutes`
- `min_duration_minutes`
- `inactivity_timeout_minutes`
- `hide_server_wide_links`
- `study_contact_email` (empty clears it; the contact page then shows only the technical support contact)

Changes take effect for participants on their next page load. The backend validates the time step and minimum duration together, so changing only one of them can still be refused when the pair is invalid.

Consent has an extra rule: `require_consent` can only be **enabled** when `study_text_consent` exists for every supported language. While consent is off and a translation is missing, the checkbox stays disabled with a link to the study’s **Texts** page. If consent is already on with incomplete text (for example after restoring an older export), the page warns about the missing languages and still lets you turn consent off. Existing consent flags are not reset when consent is enabled later; participants who already agreed will not automatically see the consent page again. If a study needs formal re-consent, handle that as a separate protocol step.

Changing the time grid does not rewrite stored diary rows; the UI asks for confirmation before applying a time-grid change. Existing entries keep their stored times until edited; new entries and edits use the new grid. Enabling the inactivity timeout mid-study also means open tabs without a session will be sent to the timeout page on their next protected request.

### External Tasks (External Integrations)

Studies may include `external_tasks` entries to describe external systems
participants should visit (for example, external surveys or payment forms).

#### External Task Fields

| Field | Type | Required | Description |
|---|---|---|---|
| `task_key` | string | **Yes** | Short machine identifier. Must use only lowercase letters, numbers, and underscores (`[a-z0-9_]+`). |
| `task_type` | string | No | `"external_link"` (default) or `"inline_questionnaire"`. Inline questionnaires are answered inside TRAC; see [Inline Questionnaires](#inline-questionnaires) below. |
| `task_level` | integer | No | Positive integer defining task hierarchy. A task can only be started after all tasks with a lower `task_level` have been completed. Set all to `1` if you don't need hierarchy. Default: `1`. |
| `name` | `{lang: text}` | **Yes** | Localized display name for the task. |
| `description` | `{lang: text}` | No | Localized longer description shown next to the task name. |
| `confirmation_type` | string | No | Either `"none"` or `"callback"`. `"none"` means the task is **not** confirmed automatically: only an administrator can mark it complete manually after checking the external system. `"callback"` expects a return confirmation from the provider. Default: `"none"`. |
| `allow_self_confirmation` | boolean | No | Only valid with `confirmation_type: "callback"`. When `true`, a participant may confirm completion themselves after opening the task and waiting `self_confirmation_delay_minutes`, as a fallback if the provider callback never arrives. Recorded as `confirmation_source="self_reported"`. Default: `false`. |
| `self_confirmation_delay_minutes` | integer | No | Minutes between the task launch and the earliest allowed self-confirmation. Server-enforced; integer `0`–`1440`. Default: `5`. |
| `outbound_tokens` | `[object]` | **Yes** | Array of token group definitions. Each group has a `name` (string) and a token source — either `by_participant` (closed studies) or `open_pool` (open studies). See [Token Modes](#token-modes--closed-vs-open-studies) below. |
| `outbound_url` | string | **Yes** | URL template with placeholders. Supported placeholders: `{participant_id}`, `{study_name}`, `{task_key}`, plus all token group names (e.g., `{pay_token}`). |
| `hmac_secret_reference` | string | No | Optional name of a shared secret (configured in `.env` via `TUD_EXTERNAL_TASK_HMAC_SECRETS`) for HMAC-signed callbacks. |

#### Token Modes — Closed vs. Open Studies

External tasks support two token modes depending on the study type:

**1. `by_participant` — Closed Studies (`allow_unlisted_participants: false`)**

Tokens are pre-assigned per participant. Each participant gets a fixed, known token.
Use this when participants are known in advance and each needs a specific token.

Example:

```json
{
    "task_key": "payment_info",
    "task_level": 2,
    "name": { "de": "Bankdaten eingeben" },
    "description": { "de": "Geben Sie Ihre Bankdaten ein..." },
    "confirmation_type": "callback",
    "outbound_tokens": [
        {
            "name": "pay_token",
            "by_participant": {
                "Ey5NODuQktSHW6pSPf-FswNxD": "pay-7fKq2wZ9rT4m3x",
                "OEuBHafvixVAhZ8RVpCrMj0ga": "pay-6dHs1nV8pY2b5c"
            }
        }
    ],
    "outbound_url": "https://survey.example.org/f/153222?pid={participant_id}&study_name={study_name}&task={task_key}&token={pay_token}"
}
```

Import participant tokens via the admin panel (CSV with `pid` column and task-key columns)
or via `tud studies import --config studies_config.json`.

**2. `open_pool` — Open Studies (`allow_unlisted_participants: true`)**

Tokens are stored in a shared pool. Participants claim a token from the pool
when they first access the external task. Use this when participants are
unknown in advance and you just need a fixed number of tokens.

Example:

```json
{
    "task_key": "depression_survey",
    "task_level": 1,
    "name": { "en": "Depression Survey" },
    "confirmation_type": "callback",
    "outbound_tokens": [
        {
            "name": "survey_token",
            "open_pool": [
                "token-aaa-001",
                "token-aaa-002",
                "token-aaa-003"
            ]
        }
    ],
    "outbound_url": "https://survey.example.org/?pid={participant_id}&study={study_name}&task={task_key}&token={survey_token}"
}
```

Manage pool tokens via the admin panel:
- **Generate**: Create N random tokens per task (Admin → Participant Management → "Export pool tokens").
- **Import**: Add tokens to the pool via CSV upload (participant-less import).
- **Delete**: Remove individual pool tokens or mass-delete all pool tokens.

Task **definitions** can also be created, edited and deleted at runtime on
Admin → Studies → Details → **External tasks**. That tab is the single editor:
the participant management token tab links to it. A newly created task starts
without tokens (assign them through the CSV or pool tools above), the task key
and token placeholder name are immutable, and deleting a task also deletes its
assigned tokens and pool tokens.

#### How External Tasks Work at Runtime

**For closed studies (`by_participant`):** The participant already has a pre-assigned
token. The backend substitutes placeholders in `outbound_url` and returns the
expanded URL.

**For open studies (`open_pool`):** When a participant first accesses the external
task, the backend atomically claims a token from the pool and assigns it to that
participant. Subsequent accesses use the same assigned token. If the pool is
exhausted, the participant sees an error message.

In both cases:

1. The backend substitutes placeholders in `outbound_url` per participant and
   returns the expanded URLs in the study-config API response.
2. The participant frontend handles the flow.  When an external provider
   redirects participants back, it should send these query parameters:
   - `study`: the study short name.
   - `pid`: the participant identifier.
   - `callback_task_key`: the `task_key` of the task being confirmed.
   - `callback_token`: the token assigned to this participant for that task.
   - `hmac`: the signature, when the task uses signed callbacks.

   Example return URL:

   ```text
   https://your.domain.example.com/report/index.html?study=default&pid=Ey5NODuQktSHW6pSPf-FswNxD&callback_task_key=payment_info&callback_token=pay-7fKq2wZ9rT4m3x#/tasks
   ```

   The `#/tasks` fragment is a convenience: the app asks the server for the
   participant's stage and lands on the tasks page anyway, so a provider that
   drops everything after `#` still returns the participant to the right place.

3. On load the app POSTs a confirmation to:

   `POST /api/studies/{study_name}/participants/{participant_id}/external-tasks/confirm`

   with body `{ "task_key": "<task_key>", "assigned_token": "<token>" }`.

#### Participant Self-Confirmation (Callback Fallback)

Provider callbacks can be lost (network or server hiccups even when both sides
are configured correctly). For a task with `confirmation_type: "callback"`, the
study can opt into a participant self-confirmation fallback:

```json
{
    "task_key": "lebensgewohnheiten",
    "name": { "de": "Fragebogen zu Lebensgewohnheiten" },
    "confirmation_type": "callback",
    "allow_self_confirmation": true,
    "self_confirmation_delay_minutes": 5,
    "outbound_tokens": [ /* ... */ ],
    "outbound_url": "https://survey.example.org/f/779764?token={token}&pid={participant_id}"
}
```

How it works:

- The participant must first open the task through TRAC (the launch endpoint
  records `launched_at`). Self-confirmation is unavailable before that.
- The **server** enforces the delay from the last launch, the diary lock and
  task-level locks. Editing the browser or calling the API early does not bypass
  them.
- On the tasks page, once the delay has elapsed, the participant sees an
  explicit checkbox ("I have completed this task") and a confirmation button.
- The confirmation is stored with `confirmation_source="self_reported"` and
  `confirmed_by=None`. It is **not** the same as a provider callback.
- If the provider callback arrives later, it is authoritative: the source is
  upgraded to `"callback"` (the log says `confirmed_after_self_report`), while
  the original completion timestamp stays.
- Administrators can undo a self-reported confirmation from the participant
  detail page (never a provider callback). Self-reported completions remain
  visible in the export and should still be checked before payment or other
  downstream decisions.
- `allow_self_confirmation: true` is rejected when `confirmation_type` is
  `"none"`; `"none"` continues to mean **manual admin approval only**.
- Runtime exports include both new fields for backup/restore round trips.

#### Inline Questionnaires

An inline questionnaire is a follow-up task answered **inside TRAC**, with no
external site or provider tokens. It is meant for short, linear questionnaires
(feedback, simple demographics): one page, ordered sections, one submission per
participant, after the diary like any other task. For long surveys, skip logic,
randomisation, panels or other advanced features, use an external task pointing
at a survey tool instead.

Set `task_type` to `"inline_questionnaire"` and define the questions in
`sections`. Each section may carry a localized `title` and must contain at least
one question:

```json
{
  "task_key": "short_feedback",
  "task_type": "inline_questionnaire",
  "name": { "de": "Kurze Rückfragen" },
  "description": { "de": "Ein paar Fragen nach dem Tagebuch." },
  "task_level": 1,
  "sections": [
    {
      "title": { "de": "Zu Ihrer Person" },
      "questions": [
        {
          "question_key": "age",
          "type": "number",
          "text": { "de": "Ihr Alter" },
          "required": true,
          "min": 18,
          "max": 120
        },
        {
          "question_key": "education",
          "type": "single_choice",
          "text": { "de": "Höchster Bildungsabschluss" },
          "required": true,
          "options": [
            { "key": "school", "label": { "de": "Schule" } },
            { "key": "university", "label": { "de": "Hochschule" } }
          ]
        }
      ]
    },
    {
      "title": { "de": "Rückmeldung" },
      "questions": [
        {
          "question_key": "clarity",
          "type": "scale_5",
          "text": { "de": "Die Anleitung war verständlich" },
          "required": true,
          "labels": {
            "1": { "de": "stimme gar nicht zu" },
            "5": { "de": "stimme voll zu" }
          }
        },
        {
          "question_key": "improve",
          "type": "text",
          "text": { "de": "Was sollten wir verbessern?" },
          "required": false,
          "max_length": 500
        }
      ]
    }
  ]
}
```

Supported question types:

- `scale_5` — integer answer from 1 to 5, optional localized `labels` keyed `"1"`
  to `"5"`.
- `single_choice` — one option; `options` is a non-empty list of
  `{ "key": "<lowercase_key>", "label": {lang: text} }`.
- `number` — whole number, optional `min` / `max`.
- `text` — free text, optional `max_length` (default `2000`, maximum `5000`).

Every question needs a `question_key` (lowercase letters, numbers, underscores),
unique across the whole task; it becomes the answer/export identifier. Sections
are visual groups only — there is no branching, pagination or section-level
validation.

Rules and behaviour:

- Inline tasks are ordered and gated with `task_level` and
  `require_diary_before_external_tasks` exactly like external tasks. In a proxy
  study the task belongs to the parent, like other tasks.
- Inline tasks do **not** accept `outbound_url`, `outbound_tokens`,
  `callback_token_name`, `hmac_secret_reference`, `confirmation_type`,
  `allow_self_confirmation` or `self_confirmation_delay_minutes`. Each
  participant gets an internal assignment token generated automatically and
  never shown in the participant payload or admin token tools.
- Answers are validated server-side on submit; unknown question keys, missing
  required answers, wrong types and out-of-range values are rejected. A second
  submission is refused. Administrators can undo an inline submission from the
  participant detail page; this deletes the stored answers.
- Each response stores the answers plus a snapshot/hash of the question
  definition at submission time, so editing wording later does not silently
  reinterpret old answers.
- The participant export adds one column per answered question:
  `participant_task_<task_key>_answer_<question_key>`. Completion timestamps and
  `confirmation_source="inline"` appear in the existing task columns. Runtime
  config exports include the inline definition and round-trip on import.

---

### HMAC-Signed Callbacks (Optional Per-Task)

To prevent participants from forging callback confirmations, individual
external tasks can opt into **HMAC-signed return URLs**.  This requires
a shared secret between TRAC and the remote system's backend.

**Configuration**

1. Add the shared secret to `.env`:

   ```
   TUD_EXTERNAL_TASK_HMAC_SECRETS='{"survey_hub_v1":"a1b2c3d4e5f6..."}'
   ```

   Generate a secret with `python3 -c "import secrets; print(secrets.token_hex(32))"`.

2. Reference it in the task definition in `studies_config.json`:

   ```json
   {
     "task_key": "depression_survey",
     "hmac_secret_reference": "survey_hub_v1"
   }
   ```

**Remote system contract**

After the participant completes the task, the remote system must compute:

```
message    = "study_name|participant_id|task_key|assigned_token"
signature  = HMAC-SHA256(shared_secret, message) → hex string
```

And append `&hmac={signature}` to the redirect URL.  TRAC verifies the
signature before accepting the callback.

**Security properties**

- Without HMAC a participant who knows their own token can self-confirm.
- With HMAC the return URL must be signed by someone who knows the secret —
  i.e. the remote system's backend, not the browser.
- Different `hmac_secret_reference` values for different remote systems ensure
  a compromise of one system cannot affect tasks on another.
- If `hmac_secret_reference` is absent, the original token-only flow is used
  (backward compatible).

---

### Participant Invitation Links

TRAC identifies participants primarily through the `pid` URL parameter together
with the target study in `study`.  A minimal invitation link:

```text
https://your.domain.example.com/report/index.html?study=default&pid=PARTICIPANT_ID
```

All invitation URL parameters:

| Parameter | Required | Description |
|---|---|---|
| `study` | Yes | The study short name (`name_short` in `studies_config.json`). |
| `pid` | Yes¹ | The participant identifier. For invite-only studies this must match a pre-assigned participant; for an open study an ID that does not exist yet creates a participant record. It must follow the participant ID format (ASCII letters, digits, `_`, `-`; at most 100 characters). |
| `lang` | No | Language override as an ISO 639-1 two-letter code (e.g., `en`, `de`, `sv`). |
| `return_url` | No | A fully URL-encoded absolute URL to which the participant is offered to return after completing the study. |

¹ `pid` is required for invite-only studies.  For open studies
(`allow_unlisted_participants: true`) a missing `pid` is replaced with a fresh
25-character random ID automatically. See [Participant ID
format](#participant-id-format) for why the ID has to be unguessable.

Examples:

```text
# Select study and participant
https://your.domain.example.com/report/index.html?study=default&pid=Ey5NODuQktSHW6pSPf-FswNxD

# Also force the language shown in the frontend
https://your.domain.example.com/report/index.html?study=default&pid=Ey5NODuQktSHW6pSPf-FswNxD&lang=sv

# Return to an external system after completion
https://your.domain.example.com/report/index.html?study=default&pid=Ey5NODuQktSHW6pSPf-FswNxD&return_url=https%3A%2F%2Fexample.org%2Ffinish%3Ftoken%3Dabc123
```

#### Downloading invitation links for a whole study

You do not have to assemble the list by hand. Open **Participant Management** in
the admin panel, select the study and press **Invitation links: CSV** (or
**TSV** for a tab-separated download). The number in the label counts the links
in the file: in a proxy study it is the number of parents, because a child's id
is not a credential and never gets a link. The download has one row per invitee
and three columns:

| Column | Content |
|---|---|
| `supplied_participant_id` | The id from study setup, the one a human recognises. |
| `participant_id` | The app key; under `alias` this is the random alias, under `as_supplied` it equals the supplied id. |
| `invitation_link` | A ready-to-send link for that participant. |

Links point into the participant frontend (`TUD_FRONTEND_URL`, for example
`.../index.html?study=<name_short>&pid=<participant_id>`). The supplied id is
therefore never part of a link.

Because a `pid` link is what grants a participant access to a closed study, the
file is generated on demand, marked non-cacheable, and the download is written to
the admin audit log. Share it only through a private channel.

#### Adding participants to a study

**Participant Management** offers two ways to get participants into a study:

- **Paste IDs**: type or paste them into the box, separated by new lines, commas,
  semicolons or spaces.
- **Upload a file**: upload a CSV or TSV with a header line. Two columns are
  read: `pid` (or `supplied_id`) and `display_name` (optional, the label shown
  to that participant, e.g. a child's name; available to study texts as
  `{display_name}`). The id column carries the **supplied** id; the app assigns
  `participant_id` according to the study's `participant_id_policy`. Any other
  column is ignored (and counted in the result), so
  a roster exported from another tool can be uploaded as-is. Tab, semicolon and
  comma are detected from the content, so German Excel exports work without
  conversion. Use **Validate file** to see the counts without writing anything.

  Re-uploading a roster updates `display_name` for participants that already
  exist, so a corrected file is the way to fix a typo. Activity data is never
  touched.

  A display name may contain any Unicode letters (`ä ö ü ß Å æ ø ł ż é ç ñ ő ș ı`
  and any other script), `-`, `'`, `’`, `.`, digits and single spaces, is at most
  50 characters long, and must start with a letter or digit. Newlines, tabs,
  invisible/format characters and markup characters are rejected - an invalid
  name rejects the whole file, like an invalid `pid`.

Both report how many participants were added, how many already existed, and how
many rows were duplicates. A single invalid ID rejects the whole file - an
invitation list silently missing an invitee would be worse than an error.

The participant table shows the app key and the supplied id next to the name.
Its filter box matches the name and the app key, so "Tim" finds the row without
knowing the alias. The separate **Find by supplied ID** form is a POST that
resolves the id server-side and redirects to the alias-filtered page, so a
supplied id never appears in a URL or an access log.

The endpoint is `POST /api/admin/studies/<name_short>/import-participants`
(multipart `file`, optional `?dry_run=true`).

---

### Footer Links

Each study can define optional footer links that appear alongside (or instead
of) the server-wide legal links:

```json
"footer_links": [
  {
    "title": {
      "en": "Study Information",
      "de": "Studieninformation"
    },
    "target_url": "https://example.com/study-info"
  }
]
```

A `target_url` on this server opens in the same tab; an external URL opens in a
new tab and says so in its accessible name. Use the study's own `title` map to
label the link in each language.

Set `hide_server_wide_links: true` to hide the server-wide imprint and privacy
links for this study.

The server-wide pair cannot be overridden per study, only hidden. To check what
this deployment actually points at, see **Legal links** at the bottom of the
admin Overview page (`/admin`).

---

### Study Contact Page

The app has a built-in **Contact** entry in the menu (available in every stage,
not only the diary). It is a page rendered by the app, not a link to your
website, so participants always find an address without relying on the consent
page. It shows two contacts when both are configured:

- **Study team** - `study_contact_email` from this config, with the optional
  `study_contact_note` under it.
- **Technical support** - the deployment-wide support contact, set by a super
  admin on the admin Overview page (**Legal links and support contact**; the
  environment variable `TUD_SUPPORT_CONTACT` is only the initial default). It
  may be an email address or an absolute http(s) URL.

If in doubt, the page tells participants that writing to both (CC) is fine. If
only one contact is configured, only that section is shown; if both use the
same address, they are shown as one shared section. A study with neither gets
no menu entry at all.

```json
"study_contact_email": "study-xyz@example.org",
"study_contact_note": {
  "en": "Write in English or Swedish, Mon-Fri. Please mention your participant code.",
  "sv": "Skriv på engelska eller svenska, mån-fre. Ange gärna din deltagarkod."
}
```

`study_contact_email` is set in the study config at creation and can be changed
later without re-importing the study on the study detail page under **Edit
study → Enable editing → Participant runtime settings**. `study_contact_note`
is edited on the study's **Texts** page.

Please also name the study contact in your consent text and instructions. The
contact page is the always-available fallback; it does not replace the contact
information in the approved study texts, and it is not injected into them
automatically. A `footer_links` entry titled "Contact" is no longer needed now
that the built-in page exists.

---

### Full Example

Below is a complete, fully-featured study configuration based on the `"default"`
study from the test data.  It demonstrates all major features: multilingual
support, consent, inactivity timeout, footer links, and the data collection
window.

```json
{
  "studies": [
    {
      "name": "Default Weekly Study for Adults",
      "name_short": "default",
      "description": {
        "en": "Default Study for Adults, filled out by themselves",
        "sv": "Standardstudie för vuxna, ifylld av deltagarna själva",
        "de": "Standardstudie für Erwachsene, ausgefüllt von den Teilnehmern selbst"
      },
      "day_labels": [
        {
          "name": "monday",
          "display_order": 0,
          "display_names": {
            "en": "Monday",
            "sv": "Måndag",
            "de": "Montag"
          }
        },
        {
          "name": "tuesday",
          "display_order": 1,
          "display_names": {
            "en": "Tuesday",
            "sv": "Tisdag",
            "de": "Dienstag"
          }
        },
        {
          "name": "wednesday",
          "display_order": 2,
          "display_names": {
            "en": "Wednesday",
            "sv": "Onsdag",
            "de": "Mittwoch"
          }
        },
        {
          "name": "thursday",
          "display_order": 3,
          "display_names": {
            "en": "Thursday",
            "sv": "Torsdag",
            "de": "Donnerstag"
          }
        },
        {
          "name": "friday",
          "display_order": 4,
          "display_names": {
            "en": "Friday",
            "sv": "Fredag",
            "de": "Freitag"
          }
        },
        {
          "name": "saturday",
          "display_order": 5,
          "display_names": {
            "en": "Saturday",
            "sv": "Lördag",
            "de": "Samstag"
          }
        },
        {
          "name": "sunday",
          "display_order": 6,
          "display_names": {
            "en": "Sunday",
            "sv": "Söndag",
            "de": "Sonntag"
          }
        }
      ],
      "day_groups": [
        {
          "key": "workdays",
          "names": {
            "en": "All work days",
            "sv": "Alla arbetsdagar",
            "de": "Alle Werktage"
          },
          "days": ["monday", "tuesday", "wednesday", "thursday", "friday"]
        },
        {
          "key": "weekend",
          "names": {
            "en": "Weekend",
            "sv": "Helg",
            "de": "Wochenende"
          },
          "days": ["saturday", "sunday"]
        }
      ],
      "study_text_intro": {
        "en": "This is our time use study for adults. Please reconstruct a typical week of your daily activities.",
        "sv": "Detta är vår tidsanvändningsstudie för vuxna. Vänligen återskapa en typisk vecka av dina dagliga aktiviteter.",
        "de": "Dies ist unsere Zeitnutzungsstudie für Erwachsene. Bitte rekonstruieren Sie eine typische Woche Ihrer täglichen Aktivitäten."
      },
      "study_text_end_completed": {
        "en": "Thanks for filling out this study. Your efforts will contribute to valuable research.",
        "sv": "Tack för att du fyllde i denna studie. Dina insatser kommer att bidra till värdefull forskning.",
        "de": "Vielen Dank für das Ausfüllen dieser Studie. Ihre Beiträge werden zu wertvoller Forschung beitragen."
      },
      "study_text_end_skipped": {
        "en": "You skipped the time reporting part. If you provided some information, we will try to use it. Thank you!",
        "sv": "Du hoppade över att fylla i tidsanvändningsdelen av studien. Om du har lämnat viss information kommer vi att försöka använda den. Tack!",
        "de": "Sie haben den Teil zur Zeitberichterstattung übersprungen. Wenn Sie einige Angaben gemacht haben, werden wir versuchen, diese zu verwenden. Vielen Dank!"
      },
      "require_consent": true,
      "is_paused": false,
      "study_text_consent": {
        "en": "By continuing, you agree that:\n- your answers are collected for scientific time use research\n- the data may be analyzed in aggregated form\n- you can stop at any time before submitting",
        "sv": "Genom att fortsätta godkänner du att:\n- dina svar samlas in för vetenskaplig tidsanvändningsforskning\n- uppgifterna kan analyseras i samlad form\n- du kan avbryta när som helst innan du skickar in",
        "de": "Wenn Sie fortfahren, stimmen Sie zu, dass:\n- Ihre Antworten für wissenschaftliche Forschung zur Zeitnutzung erhoben werden\n- die Daten in zusammengefasster Form ausgewertet werden können\n- Sie jederzeit vor dem Absenden abbrechen können"
      },
      "study_text_end_noconsent": {
        "en": "You did not give consent and your data will not be used in this study.",
        "sv": "Du gav inte ditt samtycke och dina data kommer inte att användas i denna studie.",
        "de": "Sie haben keine Einwilligung gegeben und Ihre Daten werden in dieser Studie nicht verwendet."
      },
      "study_participant_ids": [],
      "allow_unlisted_participants": true,
      "is_listed_publicly": true,
      "default_language": "sv",
      "supported_languages": ["en", "sv", "de"],
      "activities_json_files": {
        "en": "activities_ki_adults_en.json",
        "sv": "activities_ki_adults_sv.json",
        "de": "activities_ki_adults_de.json"
      },
      "data_collection_start": "2024-01-01T00:00:00Z",
      "data_collection_end": "2026-12-31T23:59:59Z",
      "inactivity_timeout_minutes": 30,
      "inactivity_page_custom_text": {
        "en": "Your session has ended because you were inactive for 30 minutes. Please use your invitation link to continue.",
        "de": "Ihre Sitzung wurde beendet, weil Sie 30 Minuten lang inaktiv waren. Bitte verwenden Sie Ihren Einladungslink, um fortzufahren.",
        "sv": "Din session har avslutats eftersom du var inaktiv i 30 minuter. Vänligen använd din inbjudningslänk för att fortsätta."
      },
      "study_contact_email": "study-xyz@example.org",
      "study_contact_note": {
        "en": "Write in English or German, Mon-Fri.",
        "sv": "Skriv på engelska eller tyska, mån-fre.",
        "de": "Schreiben Sie auf Englisch oder Deutsch, Mo-Fr."
      },
      "footer_links": [
        {
          "title": {
            "en": "Study Information",
            "sv": "Studieinformation",
            "de": "Studieninformation"
          },
          "target_url": "https://example.com/study-info"
        }
      ]
    }
  ]
}
```

---

## Proxy Studies (Parent and Children)

A proxy study is filled in by someone else: a parent completes one questionnaire
per child. It is a different kind of study, not a setting on a normal one.

```json
{
  "name": "Twin study",
  "name_short": "twins_2027",
  "report_mode": "proxy",
  "allow_unlisted_participants": false,
  "is_listed_publicly": false,
  "day_labels": [ ... 7 days ... ],
  "study_participant_ids": [],
  "activities_json_files": {"en": "activities_ki_9yearolds_en.json"},
  "data_collection_start": "2027-05-01T00:00:00Z",
  "data_collection_end": "2027-12-31T23:59:59Z"
}
```

Rules the config parser enforces:

* a proxy study is **always closed** (`allow_unlisted_participants: false`) and
  never listed publicly - there is no way in without an invitation link;
* it **cannot list participants** in the configuration file
  (`study_participant_ids: []`), because parents and children only come from the
  roster upload;
* `report_mode` cannot be changed once the study has participants.

### The roster

The KI supplies the roster as a CSV/TSV file in **plain text**, in one of two
layouts. Both are uploaded under *Admin → Study → Participants* and both write
the same families, so they can be mixed across uploads and a corrected file can
be re-uploaded at any time.

**Long format** (*Upload long format proxy roster*, one parent-child pair per row):

```
parent_id,subject_id,subject_name,latest_possible_submission_at
```

**Twins short format** (*Upload twins (short format proxy roster)*, one parent
and two twins per row) - the layout of the institute that always recruits twins:

```
parent_uid	twin1_uid	twin1_firstname	twin2_uid	twin2_firstname	latest_possible_submission_date
```

`twin1` is the first questionnaire and `twin2` the second. A family with one
child, or with more than two, cannot be expressed in the short format and has to
use the long format. Extra columns are ignored and reported in both layouts.

The import is whole-file or nothing, supports a dry run, and can be repeated:
re-uploading updates names and the deadline and unlinks children that left the
file without deleting their data. The deadline must be an ISO 8601 instant
(`2027-06-01T12:00:00+02:00`, or `...Z`); a value without an offset is read as
UTC. A bare date (`2027-06-01`) is also accepted in both layouts and means the
last second of that day in UTC (`2027-06-01T23:59:59Z`), because a KI states a
cut-off as the child's last day.

The child's name and the deadline are **encrypted by the server before they are
stored**, so neither is readable in the database, in a dump or in a backup. There
is nothing to encrypt before uploading, and the file never has to leave the
institute in a sealed form. Each sealed value is bound to the participant it
belongs to, so a value copied onto another participant's row fails to decrypt
instead of showing the wrong child's name.

For demos and manual QA, `backend/testdata/proxy/` holds ready-made roster
examples and `backend/studies_config_proxy_demo.json` a demo study.

The backend needs `TUD_FIELD_ENCRYPTION_KEYS` configured before a roster upload
can succeed: that is the key the values are sealed with at rest. Set it in
`backend/.env` (`.env.example` carries a shared development key) and restart the
backend. If the key is missing or malformed, the request answers `503` with a
message naming the variable instead of a generic server error. If it is present
but wrong for the stored data, the request also answers `503` rather than serving
a page without a name or letting a write past a deadline it cannot read.
`GET /api/admin/diagnostics/encryption` (shown on the admin *Tools* page) reports
whether the configured key can read the stored names **and deadlines**, and names
the participants that failed.

### What a parent sees

One invitation link, no child in it. Before starting, the welcome page names
**how many children** the parent will fill in and lists them **in the order they
will be filled in**. The app then shows the
first child whose questionnaire is not finished. Submitting one child opens a
between-children page: it names the finished child and the next one, says the
previous diary is submitted and cannot be changed, and offers either to use the
previous child's entries as a starting point or to start with an empty diary.
Only after the last child does the family reach the thank-you page. Skipping
closes every still-unfinished child at once. The deadline is a hard stop: nothing
can be saved, submitted or skipped afterwards.

Copying is controlled by `allow_template_copy` (default `true`). Turning it off
removes only the copy button; the between-children page stays. Its text is
configurable with `study_text_proxy_handoff` (see the study texts table), with
`{previous_child}` and `{next_child}` placeholders; an empty value uses the
built-in localized default, which presents the copy as a **starting point to
adapt**, not as a finished diary: the copied week is complete by construction, so
the diary page asks the parent to adapt it instead of offering the submit action,
and the review requires an explicit acknowledgement before it can be sent. The
review title names the child ("Check the diary for Tim"). None of this stores
provenance: the acknowledgement lives in the open page, and a copied diary is
still indistinguishable from a filled-in one afterwards.

## The Activities File

### Structure Overview

An activities file defines what participants can select and place on their
daily timelines.  The top-level structure is:

```json
{
  "general": { ... },
  "timeline": {
    "primary": { ... }
  }
}
```

#### General Settings

The `general` section is authoring metadata. The participant app does not read it,
so it changes nothing at runtime; it is stored with the activities definition and
kept so files written by the legacy authoring tool still import. The one field
that affects parsing is `schema_version`.

| Field | Type | Description |
|---|---|---|
| `experimentID` | string | Free-form identifier; by convention the study `name_short`. Not validated against the study. |
| `app_name` | string | Free-form name of the authoring app. |
| `version` | string | Free-form version of the authoring app. Not the file format version - that is `schema_version`. |
| `author` | string | Free-form author name. |
| `language` | string | 2-letter language code this file is written for. Informational; the study decides the languages it serves. |
| `instructions` | boolean | Accepted for compatibility with the legacy format and ignored. |
| `fallbackToCSV` | boolean | Accepted for compatibility with the legacy format and ignored. |
| `schema_version` | integer | Format version of the activities file. The current version is `2`; a file without the key is read as version 1. Version 2 added `frequency_option_sets`, and a version 1 file that carries frequency data is refused by name rather than misread. |

#### Frequency option sets

`frequency_option_sets` is an optional top-level object next to `general` and
`timeline`. It holds the "how often" answers an activity can offer, so several
activities share one definition instead of repeating it:

```json
{
  "general": { "language": "en", "schema_version": 3 },
  "frequency_option_sets": {
    "less_than_weekly": [
      { "key": "bi-weekly", "label": "Every two weeks" },
      { "key": "monthly", "label": "Monthly" }
    ]
  },
  "timeline": { "...": "..." }
}
```

Each activity that offers these answers names the set with
`"frequency": "less_than_weekly"`. The set does not change what is stored: the
app saves the chosen `key` with the entry, and the row shows the matching
`label`.

Rules the importer enforces:

- A set must be a non-empty list; `key` and `label` must be non-empty, and keys
  must be unique within the set.
- An activity that names a set that does not exist is refused, with the
  activity's name and code.
- The list is no longer written inside an activity. A file that still carries
  `frequency_options` on an activity is refused by name — move the list up into
  `frequency_option_sets` and reference it.
- In a multilingual study, every language of an activity that offers options
  must offer the **same keys in the same order**; only the labels are
  translated. Name the set the same way in all language files.

#### Timeline

The `timeline` object contains the study's timeline. Define it as `"primary"`.
The participant app shows one timeline per study; a legacy config that still
carries a second timeline is served with only the resolved one.

The timeline has:

| Field | Type | Required | Description |
|---|---|---|---|
| `name` | string | **Yes** | Human-readable timeline name, e.g., `"Main Activity"`. |
| `description` | string | No | Optional description. |
| `mode` | string | **Yes** | Either `"single-choice"` (only one activity per time slot) or `"multiple-choice"` (multiple overlapping activities allowed). |
| `min_coverage` | integer | No | Minimum number of minutes the participant must cover on this timeline (0–1440). `0` means no minimum. |
| `max_overlap` | integer | No | How many activities may cover the same minute on this timeline (1–10). Default: `2`. This is what allows parallel activities in a `"multiple-choice"` timeline: the third overlapping entry is refused with the `overlap.limit_reached` validation code. |
| `categories` | `[object]` | **Yes** | Array of activity categories. |

Each **category** has:

| Field | Type | Required | Description |
|---|---|---|---|
| `name` | string | **Yes** | Category display name, e.g., `"Work / Study"`. |
| `color` | string | No | Optional CSS color for the category header. |
| `activities` | `[object]` | **Yes** | Array of activity items in this category. |

---

### Activity Field Reference

Each activity item in a category can have these fields:

| Field | Type | Required | Description |
|---|---|---|---|
| `name` | string | **Yes** | Display name of the activity, e.g., `"Sleeping"`. |
| `code` | integer | **Yes** | Unique numeric activity code. Must be unique across **all** timelines in the file. |
| `search_terms` | `[string]` | No | Extra **search phrases**. The activity search also matches them, so a participant can reach the row by the words they would actually type. They never replace the row's title: the phrase that caused a match is shown on the row's hint line when it is the only reason the row appears. Optional and empty by default. See [Search terms: what they are for](#search-terms-what-they-are-for). |
| `color` | string | No | CSS color for the timeline bar, e.g., `"#A8D8EA"`. |
| `examples` | string | No | Examples shown in the UI to help participants understand the activity, e.g., `"Eating, drinking, personal care"`. |
| `is_custom_input` | boolean | No | If `true`, the participant can type a free-text custom description for this activity. Default: `false`. |
| `custom_input_question` | string | No | Prompt shown as the label of the free-text field, e.g. `"What is your job?"`. Only allowed together with `is_custom_input: true`. When omitted, the client uses its localized generic question ("What did you do?"). Because each language has its own activities file, write the question in that language's file — no separate i18n map is needed. |
| `frequency` | string | No | Name of an entry in the file's `frequency_option_sets`. The activity then offers those answers ("every two weeks", "monthly", …) as an optional field in the form, and the chosen key is stored with the entry. Omit it for activities that happen weekly. |
| `childItems` | `[object]` | No | Array of child activities. When a parent activity is selected, the participant can optionally choose a more specific child activity. Child items use the same fields as parent activities (except they cannot have their own `childItems`). A child is titled by its `name`, and `search_terms` on a child make that child reachable on its own; `examples` on a child are not searched. |

> **Note on activity codes**: Activity codes must be unique across all
> timelines within a single activities file.  For multilingual studies, the
> **same codes must appear in all language variants** — only the
> human-readable fields (`name`, `search_terms`, `examples`, etc.) should differ
> between languages.

#### Search terms: what they are for

`search_terms` is a list of extra phrases that the activity search matches. The
row keeps its `name`; a matched phrase is only shown as a short hint on that row,
and only when it is the sole reason the row matched (`Matched “…”`, in the
participant's language), so the match never looks accidental. The field therefore
exists to make a row findable by words the name cannot offer. Two situations make
it worth setting:

* **The phrase a person actually types.** The search is a plain substring match
  on case- and accent-folded text, so punctuation in the name breaks it.
  `"Walking: outdoors alone"` cannot be found by typing `walking outdoors`,
  because the colon sits between the two words. The term
  `"walking outdoors alone"` makes it findable.
* **Words that are not in the name at all.** A participant looking for
  `"Social Media"` types `tiktok` or `whatsapp`; somebody who forgot what they did
  types `weiß nicht mehr` rather than `"Vergessen / Nicht angegeben"`.

```json
{
  "name": "Social Media",
  "code": 1210,
  "search_terms": ["instagram", "tiktok", "whatsapp"]
}
```

Guidance:

* Write the terms in the language of that activities file. Each language has its
  own file, and a German term in the English file is unreachable for the people
  it is meant for.
* Put in the words a participant would type, not a shortened copy of the name. A
  term identical to the name is **rejected**: it matches exactly where the name
  already matches, and it hides the entries that do work.
* Two or three terms is usually enough; most activities need none. In the shipped
  demonstration catalogues, two activities per file carry terms as worked
  examples, so you can see the shape without inventing one.

How the results are ordered: a row whose visible `name` matches always sorts
above a row that matched only a search term, which in turn sorts above a row that
matched only its `examples` or its category. So an alias can never push a row
with an obvious title down the list.

Two limits are worth knowing:

* A term on a **child** activity makes that child findable, and the child is
  offered as its own row (that is the row a participant reports). Terms on a child
  do not make the parent match.
* Only the phrase that matched is shown, never the whole list, and a row whose
  visible `name` also matches is explained by that name and keeps its usual hint.
  Terms never reach the stored diary, the data exports or the admin pages: a
  diary entry records the activity `name` as it was when saved. Only a
  configuration export carries them, because that is a copy of the activities file
  itself.

Upgrading an older file: schema version 3 renamed `label` (a single string) to
`search_terms` (a list) and removed `short` and `vshort`, which no client ever
rendered. A file that still carries one of those keys is refused with a message
naming the replacement, rather than silently losing what was in it.

---

### Activity Types

TRAC supports four kinds of activities:

#### 1. Standard Activity

The most basic activity — a name, code, and color:

```json
{
  "name": "Sleeping",
  "code": 1101,
  "color": "#A8D8EA",
  "childItems": []
}
```

#### 2. Custom Input Activity

Like a standard activity, but the participant can also type a free-text
description to specify details:

```json
{
  "name": "Paid Work (please specify job)",
  "examples": "Including work from home",
  "code": 1120,
  "search_terms": ["job", "office"],
  "color": "#FFB6C1",
  "is_custom_input": true,
  "custom_input_question": "What is your job?",
  "childItems": []
}
```

The `custom_input_question` is optional. Without it the form asks the
localized generic question; with it, the field above the free-text input asks
for exactly what this activity needs. It is not a translation key: put the
English question in `activities_…_en.json`, the German one in the German file,
and so on.

#### 3. Parent Activity with Children

A parent activity that presents sub-options when selected:

```json
{
  "name": "Travelling",
  "code": 1110,
  "color": "#98FB98",
  "childItems": [
    {
      "name": "Travelling: walking",
      "code": 1111,
      "search_terms": ["on foot"],
      "color": "#98FB98"
    },
    {
      "name": "Travelling: cycle",
      "code": 1112,
      "search_terms": ["bicycle", "bike"],
      "color": "#90EE90"
    }
  ]
}
```

#### 4. Child Activity with Custom Input

A child item that also allows free-text input:

```json
{
  "name": "Console Gaming, alone (please specify game)",
  "code": 1221,
  "examples": "Playstation, Xbox, Nintendo Switch, etc",
  "color": "#FFA500",
  "is_custom_input": true,
  "custom_input_question": "Which game?"
}
```

A child row may name its own `custom_input_question` exactly like a parent
activity; this is the case the field is designed for, because the child — not
the parent — is the row whose text is stored.

#### 5. Activity with a Frequency

An activity that some participants do less often than every week can offer the
answers for that. Define the list once in `frequency_option_sets` and reference
it:

```json
{
  "name": "Leisure / hobby (please specify)",
  "code": 1144,
  "color": "#DDA0DD",
  "is_custom_input": true,
  "frequency": "less_than_weekly"
}
```

The form only asks the question for activities that name a set, so the extra
field never appears for the ordinary weekly activities. Leave the question at
its default ("Every week") and nothing is stored.

---

### Full Example Activities File

Below is a minimal but technically valid activities file that demonstrates all
four activity types on a single `primary` timeline. You can use this as a
starting template for your own study.

```json
{
  "general": {
    "experimentID": "example_study",
    "app_name": "TRAC Time-Use Diary",
    "version": "1.0.0",
    "author": "Your Name",
    "language": "en",
    "instructions": true,
    "fallbackToCSV": true
  },
  "timeline": {
    "primary": {
      "name": "Main Activity",
      "description": "What were you mainly doing?",
      "mode": "single-choice",
      "min_coverage": 10,
      "categories": [
        {
          "name": "Rest & Personal Care",
          "activities": [
            {
              "name": "Sleeping",
              "code": 100,
              "color": "#A8D8EA",
              "childItems": []
            },
            {
              "name": "Personal Care (please specify)",
              "code": 101,
              "color": "#87CEEB",
              "is_custom_input": true,
              "childItems": []
            }
          ]
        },
        {
          "name": "Travel",
          "activities": [
            {
              "name": "Travelling",
              "code": 200,
              "color": "#98FB98",
              "childItems": [
                {
                  "name": "Travelling: walking",
                  "code": 201,
                  "color": "#98FB98"
                },
                {
                  "name": "Travelling: by car",
                  "code": 202,
                  "color": "#90EE90"
                },
                {
                  "name": "Travelling: other (please specify)",
                  "code": 203,
                  "color": "#7CFC00",
                  "is_custom_input": true
                }
              ]
            }
          ]
        },
        {
          "name": "Work & Education",
          "activities": [
            {
              "name": "Paid Work (please specify job)",
              "code": 300,
              "color": "#FFB6C1",
              "is_custom_input": true,
              "childItems": []
            },
            {
              "name": "Studying",
              "code": 301,
              "color": "#FFA07A",
              "childItems": [
                {
                  "name": "Attending lectures",
                  "code": 302,
                  "color": "#FFA07A"
                },
                {
                  "name": "Self-study",
                  "code": 303,
                  "color": "#FFDAB9"
                }
              ]
            }
          ]
        },
        {
          "name": "Other",
          "activities": [
            {
              "name": "Other Activity (please specify)",
              "code": 999,
              "color": "#C0C0C0",
              "is_custom_input": true,
              "childItems": []
            },
            {
              "name": "Forgot / Unspecified",
              "code": 998,
              "color": "#C0C0C0",
              "childItems": []
            }
          ]
        }
      ]
    }
  }
}
```

> **Tip**: Use the admin web interface (see
> [Validating and Creating Studies via the Admin Web Interface](#validating-and-creating-studies-via-the-admin-web-interface))
> to validate your activities file together with your studies config before
> deploying to participants.
