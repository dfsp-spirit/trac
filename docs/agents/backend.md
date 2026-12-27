# Backend Agent Documentation

## Tech Stack & Runtime
- FastAPI backend under `backend/src/trac_timeuse/`.
- Project tooling managed via `uv` in `backend/pyproject.toml`.
- Typical local test command base: `cd backend && uv run pytest`.

## Deployment Shape
- Backend often served behind Nginx/reverse proxy under nested path prefixes.
- The ASGI server owns `root_path`: `TUD_ROOTPATH` is passed by
  `TracUvicornWorker` in `deployment/gunicorn_conf.py` (or `--root-path` for
  plain uvicorn), and the reverse proxy strips the prefix before forwarding.
  The app must not set `root_path` on `FastAPI()`. Keep both sides consistent.

## Admin & Security
- Admin portal templates are under `backend/src/trac_timeuse/templates/`.
- **One layout, one stylesheet, one script:** every admin page does {% raw %}`{% extends "admin_base.html" %}`{% endraw %} and sets {% raw %}`{% block nav %}{{ admin_nav('<page-id>', study) }}{% endblock %}`{% endraw %} from `templates/partials/admin_nav.html`. Styling lives in `static/admin.css` and shared JS helpers (`switchTab`, `adminFetch`, `setStatus`, `copyToClipboard`) in `static/admin.js`; both are mounted at `/static`. Pages must not carry their own `<style>` block - add the rule to `admin.css` behind a page-specific class instead, so the admin area keeps one look. `tests/integration/test_admin_ui_shell.py` enforces this. The base template also renders the running release in a shared footer (`TRAC version …`), fed by the `trac_version` Jinja global so no page has to pass it.
- **Shared brand layer:** `static/tokens.css` is a generated copy of `frontend/src/styles/tokens.css` (colour, type, spacing, radii, shadows) and is loaded before `admin.css`, so the portal and the participant app read as one product. Never edit the backend copy: change the source and run `npm run sync:admin-tokens` in `frontend/`; `tests/unit/admin_tokens_sync.test.js` fails on drift. Component styles and the semantic status colours stay in `admin.css`, which maps its legacy names (`--surface`, `--text`, `--muted`, `--border`) onto the tokens. Use `.text-ok` / `.text-warn` / `.text-danger` instead of inline colours, and `class="num"` on numeric `th`/`td` so counts align.
- **Mobile layout:** the portal is desktop-first but has to stay usable on a phone, so all phone rules live in the single `@media (max-width: 768px)` block in `admin.css`. Use `class="table-container"` around every `<table>` (it owns the horizontal scroll and its edge shadow; a bare table inside `.study-section` is clipped by its `overflow: hidden`), `class="col-md-hide"` on `th`/`td` pairs for columns that only matter on a desktop (the value must remain reachable on the corresponding detail page), and `class="table-sticky-first"` when the first column identifies the row. Do not shrink form fields with inline `min-width`; give them a class and drop the minimum in the mobile block, because inline styles win over the stylesheet.
- **Wide tables get a column menu:** a table whose width comes from study content (one token column per external task, one per day label) cannot be sized in the template, and `col-md-hide` only helps on phones. Put `data-col-menu="<stable key>"` on the `.table-container`; `admin.js` then builds a `<details>` "Columns" toolbar from the header texts and remembers the hidden set per key in `localStorage`. Columns are matched by header label, so inserting one does not shift a saved selection. Mark the identifying column and the action column with `data-col-fixed` so they never become the ones that vanish (the sticky first column would break too). Nothing else is needed in the template; `tests/integration/test_admin_ui_shell.py` checks the widest tables keep the attribute.
- **Strict CSP, no inline handlers or styles:** admin pages must stay free of
  `onclick=`-style attributes and `style="..."` attributes, and every inline
  `<script>` block must carry `nonce="{% raw %}{{ request.state.csp_nonce }}{% endraw %}"`. The app
  sets the policy for those pages itself (`api.add_csp_nonce`, `ADMIN_CSP`) and
  nginx deliberately sends none for `/admin`, so one policy exists and it
  carries the nonce. Wire page behaviour in the page's nonced script block or in
  `static/admin.js` (delegated listeners; tab buttons use `data-tab="<panel id>"`,
  data-driven widths use `data-fill-pct`). `tests/integration/test_admin_ui_shell.py`
  fails on a regression, including a duplicate `class` attribute (the second one
  is ignored by the browser, which silently breaks a selector).
- Admin routes rely on HTTP Basic Auth and environment-driven credentials.
- Request validation and constrained response models are required.
- **HTML escaping:** admin pages are opened by authenticated administrators, so anything request- or store-controlled that reaches an HTML response must be escaped. Render a Jinja template (autoescaping is on) or escape explicitly with `html.escape()` - never interpolate values into HTML with an f-string (`HTMLResponse(content=f"...")`), and never add `|safe` to a template. `tests/unit/test_html_escaping_guards.py` fails on both shapes; `tests/integration/test_admin_html_escaping.py` verifies the behaviour of the admin study pages.
- **Scientist data exports:** `/api/admin/export/{study}/activities` is ordered by participant, `DayLabel.display_order`, then `start_minutes`, and every row carries `day_label_index` plus the two derived columns `start_minutes_since_diary_start` / `end_minutes_since_diary_start` (from `coverage.to_study_relative_minutes`): minutes since the start of the day label with display order 0, so the axis continues across days (day 0 22:00 -> 1320, 04:00 on day 1 -> 1440) instead of restarting every day. They are computed on read - never stored and never authoritative - and are part of the base record, not of the optional metadata columns; `study_day_start_minutes` (metadata only) documents the axis origin. CSV picks the columns up from the record keys, so a new derived field must be added to the shared `record` dict, not to `export_csv`.
- **Invitation-link export:** `/api/admin/studies/{s}/export-invitation-links` returns one row per participant with exactly `pid,invitation_link` - no participant data, consent state or external-task tokens, because those belong to exports with a different audience. Links point into the participant frontend; reuse `_build_frontend_study_join_url` rather than formatting URLs again. A `pid` link is a participant credential, so the response sets `Cache-Control: no-store` and the download is audited. It passes explicit rows to `tabular_export()` and not `export_csv()`, which sorts column names and would put the link before the `pid`.
- **Participant app health:** `frontend_health.py` fetches `TUD_FRONTEND_URL` (index, entry script, `js/config.js` against `config-manifest.json`, one locale) with a short timeout and an in-process cache. It never raises and distinguishes `broken`/`warning` from `unchecked` (the server could not reach its own public URL), so hairpin NAT does not raise false alarms. The dashboard shows it in **Needs attention** for super admins only; **Admin Tools → Participant app** always runs it and lists every file; `tud doctor` runs the same check for deploy/CI. `frontend_config.py` backs `tud frontend-config --check/--write`, which compares/repairs a deployed `js/config.js` without evaluating JavaScript (the file is flat by design).
- **Application event log:** `logging_config.py` attaches a rotating file handler to the `trac_timeuse` package logger only (not the root logger, so web-server access logs and third-party loggers stay out). The path is `TUD_APP_LOG_FILE`, defaulting to `app.log` next to `TUD_ADMIN_AUDIT_LOG_FILE`; rotation uses `TUD_APP_LOG_MAX_BYTES` / `TUD_APP_LOG_BACKUP_COUNT`. Setup is best-effort: an unwritable path logs a warning instead of failing startup. `/admin/tools` shows the last 100 lines (`read_log_tail`) of the application event log and the admin audit log to super admins only; scientists do not receive the lines or the file paths. Both file handlers use `SafeLogFormatter` and `read_log_tail` sanitizes every displayed line, so control characters, newlines, bidi overrides and terminal escapes cannot forge log lines; the templates HTML-escape the rest. Failed admin authentication logs only `account=known|unknown`, never the attacker-supplied username.
- **Participant ids:** `participant_ids.py` is the only place that defines what an id may look like (`[A-Za-z0-9_-]+`, at most 100 characters). Never write a second regex or a local `strip()` loop: import `normalize_participant_ids` (bulk input) or `validate_participant_id` (single value) and let it raise. `api_deps/participant_identity.py` wraps the rule into a 400 with the offending value, because the global validation handler deliberately reduces pydantic errors to "Invalid request data". Enforced in the paste box, `/import-participants`, the token imports, the study-config import (`_validate_import_study_payload`, the CLI model `CfgFileStudy`), and every participant-facing route, so an open study cannot store an arbitrary string from a URL.
- **Study texts:** `study_texts.py` owns the editable text registry (`STUDY_TEXT_FIELD_SPECS`), the per-language completeness rules, canonicalization of the legacy string `description`, and the content-hash revision used by the admin editor. The CLI parser (`CfgFileStudy`), the admin upload/import path (`_validate_import_study_payload`) and the text PATCH endpoint must all call `validate_study_text_values`; do not add a fourth text policy. The editor is the **Texts** page per study (`templates/admin_study_texts.html` + `static/admin_study_texts.js`), and its field list comes from `study_text_specs_payload()`. The CLI and editor keep `require_complete_translations=True`; the admin upload/create helpers pass `False` because they also restore exports of legacy rows with partial maps. In that mode missing translations become `text_warnings` (surfaced as `text_translation_warning`) instead of errors.
- **Runtime config export is a *configuration* contract, not a data backup:** treat its outer envelope (`{studies_config, activities, ...}`) as stable. The admin file-validation upload accepts that envelope and unwraps it; the inner `studies_config` is the bare importable shape. `tests/integration/test_admin_export_import_roundtrip.py::test_runtime_export_is_lossless_for_every_backup_field` exports, imports with only `name`/`name_short` changed, exports again and asserts full equality. When adding a backup-relevant `Study` field, add it to `export_runtime_studies_config` and to that kitchen-sink test.
  - Included: study settings/texts, day labels and groups, activities definitions, **enrolment structure** (self-report ids + display names, or a proxy `proxy_roster` with sealed child names and the family deadline) and external-task *definitions*.
  - Excluded on purpose: logged activities, participant progress (consent, instructions, submitted/skipped diaries), browser identification, UX events, sessions, messages, `owner_usernames`, ids/timestamps, and **all external-task tokens and assignments**. Do not read `StudyExternalTask.tokens` or the assignment rows into the payload.
  - Tokens: every token group is exported with an empty value (`by_participant: {}` for a closed study, `open_pool: []` for an open one) via `_export_outbound_token_groups`. The parser accepts an empty map/pool as "no tokens yet", but still refuses a *partial* `by_participant` map. On import `get_external_task_callback_tokens` returns no tokens, so no assignments are created - the target generates or imports tokens again. `tests/integration/test_proxy_studies.py::test_proxy_config_roundtrip_restores_the_family_but_no_answers_or_tokens` pins this (export must not change when answers or tokens are added; a proxy task must round-trip).
  - A restore creates a **fresh** study: the roster exists, but no diary state is copied.
- **Study `name_short`:** `study_names.py` is the only place that defines the technical study identifier (`[a-z0-9_]{2,50}`, trimmed). It is enforced in `CfgFileStudy` (CLI/config), in `_validate_import_study_payload` (which normalizes the payload in place, covering `import-config` and the file-validation create flow) and in `rename_study` via `api_deps/study_identity.py`. Do not re-derive it: the admin rename form and the file-validation clash resolver render the same rule text and pattern from this module. Note it is *not* the pid rule - pids allow `-` and mixed case, study names must not, so a value that is a valid pid can still be an invalid `name_short`. The file-validation flow accepts `study_name_short_override`; it is applied after the uploaded study is selected and overrides only `name_short`, so the rest of the file remains authoritative.
- **Roster upload:** `POST /api/admin/studies/{s}/import-participants` reads a CSV/TSV file, uses only the `pid` column (case-insensitive header match; other columns are reported as ignored) and rejects the whole file when one id is invalid. `tabular_files.parse_delimited_upload` detects tab/semicolon/comma from the header line, tolerates a UTF-8 BOM and CRLF, and is the place to extend if another delimited format appears. Assignment itself goes through `apply_participant_assignment`, shared with `assign-participants`, so counts cannot drift between paste and upload; `dry_run=true` reports the counts without writing. For a proxy study the endpoint switches to the long-format parent/child roster (below); `assign-participants` is refused there because the parent/child link can only come from the file, and the external-token importer may only target existing parent rows.
- **Download formats:** every admin table download takes `?format=csv` (default) or `?format=tsv`, typed as `ExportFormat` so FastAPI rejects anything else and documents the values. `tabular_export()` owns the dialect: delimiter, media type (`text/csv` / `text/tab-separated-values`), filename extension and the `X-Export-Schema-Version` header. Add a format to `EXPORT_DIALECTS` rather than branching on it at a call site, and never hard-code `text/csv` or a `.csv` filename in a route.
- **Participant page pagination:** `/admin/participant-management` pages in SQL. `q` becomes a LIKE-escaped `ilike` on the participant id, `diary_status` filters by `completed`, `skipped`, `in_progress` (started without a close) or `not_started` (no activity, consent or instructions), `user_type` (proxy studies only) filters `parent` (an id some child names) or `child` (carries a `proxy_participant_id`), `page`/`per_page` become `LIMIT`/`OFFSET`, an out-of-range `page` clamps to the last page, and the order is `COALESCE(last activity, created_at) DESC, participant_id` so the most recently active rows come first and pages never overlap or skip tied rows. External-task assignments, participant records, activity counts, min-coverage day counts and the last-activity timestamp are loaded only for the visible page - in a fixed number of queries, never one per row (`_get_days_meeting_min_coverage_bulk`). The table also carries the per-participant join links (`?pid=...`) into the frontend. In a proxy study it gains a **User type** column (`parent`/`child`, from `role_for` and one distinct parent-id query so a parent whose children are on another page is still a parent), and the invitation-link count next to the CSV/TSV buttons counts the file's invitees (every row except a child), not the roster. A row that is not a child has no diary of its own, so Last activity, Activity Count and Days Complete render NA there rather than a misleading "-" or 0.
- **One participant roster:** this table is the only *roster*, and it stays narrow on purpose (no name or consent-timestamp column). Every row links to `/admin/participant?study_name_short=..&participant_id=..`, the single-participant view that carries the long tail: consent revision, per-day status, task tokens, browser snapshot, sessions and a proxy family's children. That page takes the study as a query parameter, so it calls `ensure_can_access_study` explicitly like `admin_participant_management` does. The study detail page shows aggregate counters (total / in progress / submitted / skipped / consent denied) plus a link here; it must not grow a second roster or a second copy of the join links.
- **Reset data vs Remove user:** they are different operations and the row offers both. `DELETE …/participants/{pid}/data` ("Reset data") clears *participation state* only - consent decision and revision, instructions, submitted/skipped flag and reason, diary rows, external-task confirmations, the browser snapshot and the server sessions - so the participant looks like they never opened their link, while the roster row, its ids/name, its assigned tokens and the study configuration stay. `DELETE …/participants/{pid}` ("Remove user") deletes the row plus every participant-scoped table: `activities`, `study_external_task_assignments` and `participant_sessions` (there is deliberately no DB cascade, so the endpoint deletes them itself). A token value that still sits in `study_external_tasks.tokens`/`config.outbound_tokens` is part of the study configuration and survives a user deletion; purge it with "Delete task tokens" when that matters. In a proxy study a parent may only be removed together with all of its children.
- **Deleting a study:** `study_cleanup.delete_study_data(session, name_short)` is the single cascade implementation (activities, participants, config blobs, available catalog + i18n, external tasks + assignments, timelines, day labels, the study row). Both `DELETE /api/admin/studies/{s}` and `tud studies delete <name_short>` call it and own the commit; a second deletion path would leave orphaned catalog rows behind. The CLI asks for confirmation unless `--yes` is passed (and refuses on a non-interactive stdin) and reports the affected participant/activity counts with `--dry-run`. `tud studies delete-all` uses the same cascade per study: without `--yes-all` it only prints how many studies (and participants/activities) it would delete; with it, every study is committed one by one so a single failure is reported and the remaining studies are still attempted.
- **A study whose stored activities config cannot be read:** the detail page validates the payload (`api_deps/available_activities.py`) before rendering. A `ValidationError` there is caught in the route and rendered by `templates/admin_study_config_error.html` (with the field/message list and the fix: re-import the study), instead of falling through to the global validation handler's opaque 422. That page may delete the study, but only through `POST /admin/study/{name_short}/delete`, which compares the submitted `confirm_name_short` on the server (the browser-side check alone is not a guard) and then calls the same `delete_study_data` cascade. Never make that button reachable without the typed name: the page appears exactly when an upgrade exposed a data-format problem, and a modal "yes" would destroy a study someone only wanted to inspect.
- **Result CSVs are built once:** `build_study_activity_export_rows` and `build_study_participant_export_rows` in `api.py` own the export columns. The two `GET /api/admin/export/...` endpoints and `tud studies export-results-csv` all call them, so a column added for science appears in the portal download and the CLI file alike. Do not rebuild the row dicts in the CLI.

### Admin roles and study scope
- Three roles exist: **super admins** (`TUD_API_ADMIN_USERNAME`/`TUD_API_ADMIN_PASSWORD`, all studies), **scientists** (`TUD_API_SCIENTISTS`, only studies they own plus env-granted ones), and **backup accounts** (`TUD_API_BACKUP_USERS`, read-only and server-wide, restricted to the three `/api/admin/{studies,participants,activities}` extraction endpoints).
- `require_admin_identity` (not study scope) is what denies backup accounts: study scope only fires for paths containing a study name, so a backup account would otherwise reach the admin overview, the file-validation tools and study creation. Keep the denial in that one dependency - never re-implement it per route.
- **Never** let a backup account become a study owner (`AdminIdentity.can_access_study` returns False for the role) and never accept a `studies` list in `TUD_API_BACKUP_USERS`; both would create a false sense of restriction (`validate_auth_configuration()` rejects the username overlaps at startup).
- All authentication, identity and study-scope logic lives in `api_deps/admin_auth.py`. Admin routes depend on `verify_admin` (returns the username for logging) or `require_admin_identity` / `require_super_admin`.
- Study scope is enforced **centrally** in `require_admin_identity`: for admin paths containing a study name (see `_STUDY_SCOPED_PATH_PATTERNS`) the study is looked up and HTTP 403 is returned when a scientist may not manage it. New study-scoped admin routes are therefore protected automatically - do not add per-route access checks, and do not bypass the dependency.
- Routes that identify their study outside the URL path (query parameter or body) must check explicitly with `ensure_can_access_study` / `ensure_study_scope` (see `admin_participant_management` and `export_runtime_studies_config`).
- Study ownership is stored in `Study.owner_usernames` (JSON list of scientist usernames, `NULL` = super-admin-only). Studies created by a scientist get that scientist as owner (`_create_study_from_import_payload`).
- Owner management endpoints: `PATCH /api/admin/studies/{s}/owners` (replace the list; used for "make unowned") and `POST`/`DELETE /api/admin/studies/{s}/owners/{username}` (per-owner, idempotent, one audit entry per change). `DELETE` intentionally does not require a configured scientist, so stale entries can be cleaned up; scientists cannot remove themselves.
- The owner UI is the "Study Owners" block in the danger zone of the study detail page (inside the locked `edit-section-body`; `toggleEditSection()` re-renders it so the self-lock survives unlocking). JS entry points: `addStudyOwner`, `removeStudyOwner`, `makeStudyUnowned`. Super admins cannot be owners (they already have full access), so only the configured scientists are offered.
- The admin overview ends with an **Admin Users** section (`admin_directory.py`, super admins only): every account from the three env lists plus what each scientist manages (owned ∪ granted). It also reports *stale owners* - study owner entries naming an account that is no longer a configured scientist - because only a super admin can clean those up. The view model is built **only** when `identity.is_super_admin` and the template block is wrapped in {% raw %}`{% if admin_directory %}`{% endraw %}, so a scientist's page has no markup and no data at all; passwords never leave `settings`.
- **Overview vs Studies:** `/admin` is the dashboard (statistics, server message, cumulative completion chart, "needs attention", recent activities, exports); `/admin/studies` is the full study list with client-side search and status filter. Both build their rows through `_build_studies_data()`, so counts and status cannot drift between the two pages. The completion chart comes from `_build_completion_progress()` over one joined `StudyParticipant` → `Study` query (one cumulative line per study plus the total) and is scoped to the caller's studies, so scientists see their own without a second query. The **Needs attention** block is not super-admin-only: its items come from the same scoped study list (`_build_study_attention()`), so a scientist sees paused/ending/timeout/guessable-id issues of the studies she manages and never a foreign study's.
- The overview **ends** with a **Legal links** section for both roles: the deployment's imprint/privacy links (or "not configured"). Super admins edit them inline and the change takes effect without a restart; scientists see the current values read-only. They are deliberately not per study - a study can only hide them (`hide_server_wide_links`) or add its own `footer_links`, so there is no study tab for them. The values live in the single-row `server_settings` table.
- "Needs attention" also carries one deployment item: `_encryption_attention_detail()` returns a warning when a **proxy** study the caller can see exists and `TUD_FIELD_ENCRYPTION_KEYS` is missing or unusable. A deployment with no proxy study is not warned, because the key is optional then; the item links to `/admin/tools`, where the encryption check can be run.
- The same block carries one **super-admin-only** security item, `_auth_failure_attention()`: failed admin logins from the last 24 hours and last 7 days, each split into attempts that named a configured account and unknown names. It reads `admin_auth_failure_buckets` (per-minute totals, no username or address) through `admin_auth_events.failed_login_summary()`; `resolve_admin_identity()` records the failures and `purge_expired_admin_auth_failures()` drops buckets past retention. The row appears when either kind reaches `TUD_ADMIN_AUTH_FAILURE_KNOWN_THRESHOLD` / `TUD_ADMIN_AUTH_FAILURE_UNKNOWN_THRESHOLD` in either window, and scientists never see it. It exists because the audit file is unreachable for admins without shell access; blocking is left to the deployment's edge.
- `tests/integration/test_admin_scientist_scope.py` contains an exhaustive endpoint matrix that fails when a study-scoped route is added without protection.
- See README.md, section "Study ownership and scientist accounts", for the user-facing behaviour and the explicit non-goals of this isolation.

- **Study Statistics:** `/admin/study/{name_short}/statistics` is the lifetime participation view for one study (study navigation → *Statistics*, and a link on the detail Progress tab). `_build_study_statistics()` runs two grouped queries — participant rows, and activities grouped by `(day_label, participant)` — plus small aggregates for day code counts, top activities, start-minute counts and the configured catalogue size, then hands the rows to `study_stats.build_participation_report()`. The pure module owns the quantiles, funnel, cumulative series, hour bucketing and the **cohort breakdown** (`completed` = submitted, `skipped` = opted out, `incomplete` = started without a close signal, `not_started` = roster row that never touched the app), including per-cohort medians, participation by study day and the last day incomplete participants reached. The page also has a **device breakdown** (`devices`): the per-participant browser snapshot (`study_participants.client_info`) is parsed at render time with `browser_insights.parse_device_detail()` into device class and a model label (iPhone/Samsung/Android phone/...; Chrome's reduced Android UA has no model), and aggregated by participation outcome — completed split into diary-and-tasks done versus diary done with tasks pending when the study has external tasks, skipped and incomplete each split into logged activities versus none, and not started. The never-logged table shows the furthest stage reached by device model (`started`/`consent`/`instructions`/`diary` from the timing columns); UX validation refusals stay unlinked and are not split by device. A second block lists **unused activities**: configured catalogue codes with no saved rows (plus saved codes absent from the current catalogue). The page is aggregate-only and must never render a participant id or a raw user agent; activity names in the top and unused tables can contain a custom entry's own words and are therefore research data, not anonymised signal data. The study-detail chart uses the same module's `build_study_progress()`; it now counts completion from `study_submitted_at` (skips separately) and starts from the earliest of first saved activity, instructions completion and consent decision. Cohort labels link to the participant roster with the matching `diary_status` filter (see below).
## Participant identity (alias vs supplied)

A participant row has `participant_id` (the app key: URLs, API paths, logs,
sessions, activities and AAD binding) and `supplied_participant_id` (what the
study setup supplied: config list, admin paste box or roster upload).
`studies.participant_id_policy` decides how the first is produced:

- `alias` (default for a new study): `identity.generate_unique_participant_alias`
  creates 25 random characters; the supplied id is stored separately and never
  appears in a URL.
- `as_supplied`: the supplied id is the app key and the URL token.

All four identity entry points go through
`participant_identity.ParticipantIdentityMap`, so re-uploading matches on
`supplied_participant_id` and keeps the alias (and the links and AAD-bound
ciphertext built on it). The policy is immutable once any participant exists
(`ensure_policy_can_change`); an open study must use `alias`. Analysis exports
carry both columns, the invitation CSV carries supplied id, app key and link, and
the runtime-config backup carries the policy plus the alias mapping.

The admin "Find by supplied ID" form is a POST that resolves the id server-side
and redirects to `?participant=<alias>`, so the supplied id never reaches a URL,
browser history or access log.

## Participant diary API (incremental)

`backend/src/trac_timeuse/api_diary.py` is the participant-facing write
path. It replaces "delete the whole day, insert a snapshot" with one row per
activity, addressed by `client_uuid`.

| Method | Path (under `/api/studies/{study}/participants/{participant}`) | Purpose |
| --- | --- | --- |
| `GET` | `/diary` | Days, per-day coverage, activities and limits in one request |
| `POST` | `/activities` | Create one activity on one or more days (`day_label_indexes`) |
| `PATCH` | `/activities/{client_uuid}` | Change one row |
| `DELETE` | `/activities/{client_uuid}` | Remove one row |
| `DELETE` | `/activity-groups/{group_id}` | Remove every row one create produced |
| `POST` | `/day-copies` | Copy one day onto one or more other days (overwrite) |
| `POST` | `/diary/submit` | Lock the diary; idempotent |

Rules that must not drift:

- **Row identity** is `"<client_uuid>:<day_index>"`, so a retried create finds its
  own rows instead of duplicating them.
- **Coverage** comes from `coverage.py` only. The submit gate, the admin progress
  view and `GET /diary` all call it, so the day rail cannot promise something the
  gate then rejects.
- **Read order is stated, never inherited.** `GET /diary` lists activities by
  `DayLabel.display_order`, then `start_minutes`, then row id
  (`_activity_rows`). An unordered `SELECT` returns whatever the backend
  prefers, which is how MariaDB and PostgreSQL came to disagree.
- **Access** is decided once, in `api_deps/diary_access.py`: open studies create
  the participant row on first write, and a submitted diary is readable but not
  writable (`study_already_submitted`).
- **`POST /diary/submit` sits under `/diary`**, not on the participant root, so
  it does not shadow the other participant routes.
- Errors carry a machine-readable `detail.code` (`overlap.limit_reached`,
  `activity.duplicate`, `day.ends_at_midnight`, `days.incomplete`, ...); the
  frontend maps those codes to translations and never parses message text.
- **`POST /day-copies` overwrites**: a target day's own rows are deleted first.
  Every target gets its own outcome (`copied`, or `skipped` with a code), all of
  them land in one transaction and share one `group_id`, and the response carries
  the replaced rows so the client can offer an undo that restores them (D9). The
  last day still refuses a row that runs past its end (`day.ends_at_midnight`),
  and a neighbour's cross-midnight tail counts towards `max_overlap` like any
  other row. The day window test is day-relative, so a 23:00-01:00 entry is
  intra-day for a study whose day starts at 04:00.

## Study flow: welcome, start and timing

The stage resolver in `stages.py` now has a `welcome` stage before consent,
instructions and the diary. It is entered only when the participant row has no
start signal, and it sits after the terminal checks (declined, submitted) and
after availability, so a paused or finished study still explains itself instead
of showing an introduction.

- **Start state:** `POST .../study/start` is idempotent, sets
  `study_started_at` once (and `study_first_seen_at` as a fallback), creates the
  row for an open study and returns the next stage. Reopening the invitation
  link therefore never shows the welcome page again, on any device.
- **Timing anchors:** migration 0038 adds `study_first_seen_at`,
  `study_started_at`, `consent_entered_at`, `instructions_entered_at` and
  `diary_entered_at` to `study_participants`. `POST .../stage/entered` records
  the first render of one stage; later repeats are no-ops and a later page is
  refused before Start. Family-level pages are stored on the parent row in a
  proxy study; `diary_entered_at` is stored on the active child.
- **Existing data:** 0038 backfills `study_started_at` from the earliest
  existing signal (consent, instructions, first activity, submission, skip) so
  upgrading never sends an active participant back to welcome. The page-entry
  timestamps stay NULL for those rows; timing averages only use rows with both
  anchors, never fabricated zeros. `participant_has_started()` also falls back
  to any consent/instruction/submission/skip signal if a data migration is
  missed.
- **Reporting:** the statistics page derives elapsed (not active) time between
  stage anchors: welcome → start, start → Activity page, consent page,
  instructions page, Activity page → first activity, Activity page → close, and
  start → close. Onboarding and page rows over 30 minutes are counted as later
  returns and excluded from the summary/spread, since leaving and returning is
  not time spent on that page; whole-diary rows keep their full elapsed time.
  Each row carries a compact p10-p90 box-plot description for the admin table.
  The raw timestamps are also exposed in the participant export and detail page.
  `participant_started_at()` and the roster's "In progress" state include
  `study_started_at`.
- **Reset:** `DELETE .../participants/{pid}/data` clears all five timing fields,
  so a reset participant sees the welcome page again.

## Participant-facing links (imprint, data protection, study pages)

`GET /api/studies/{study}/study-config` is the only place the participant UI
learns which pages it may link, so no deployment value has to live in a served
JavaScript file:

| Field | Source | Shown |
| --- | --- | --- |
| `imprint_url` | `server_settings.imprint_url` (fallback: `TUD_IMPRINT_URL`) | menu, desktop footer |
| `privacy_url` | `server_settings.privacy_url` (fallback: `TUD_PRIVACY_URL`) | menu, desktop footer |
| `footer_links` | `studies.footer_links` (per study) | menu only |
| `hide_server_wide_links` | `studies.hide_server_wide_links` (per study) | hides the two deployment links |
| `study_contact_email` / `study_contact_note` | `studies.study_contact_email` (also a runtime setting) / `studies.study_contact_note` (per study) | in-app contact page |
| `support_contact` | `server_settings.support_contact` (fallback: `TUD_SUPPORT_CONTACT`) | in-app contact page |

- Both links are optional; empty or whitespace-only means "not configured"
  and the field is `null`. Until a super admin saves the editor on the admin
  overview, `TUD_IMPRINT_URL` / `TUD_PRIVACY_URL` are the defaults; once the
  `server_settings` row exists it is authoritative, including an empty field
  (see `server_settings.py`). A study with no links at all produces no footer
  and no menu section.
- `hide_server_wide_links` hides the deployment pair for that study only; the
  study's own `footer_links` are unaffected.
- Do not add a second source for these URLs: `study-config` is the only place the
  participant app learns them.

## Participant inactivity sessions (opt-in)

`studies.inactivity_timeout_minutes` defaults to **0 (off)** for every study.
When it is greater than zero, participant data routes require a server-side
session; with the default 0 they behave exactly as before.

- **Storage / migration:** `participant_sessions` (0024) stores the study,
  participant id, SHA-256 of the cookie token, `created_at`, `last_seen_at` and
  `ended_at`. The raw token exists only in the browser cookie.
- **Cookie:** `trac_session`, `HttpOnly`, `SameSite=Lax`, `Secure` when the
  frontend URL is HTTPS, path-scoped to
  `.../participants/<pid>/`. Cookies are required: participants who block them
  cannot use a timed study. This is documented for study authors.
- **Endpoints:** `api_session.py` provides `POST .../session` (start/resume on a
  page load; replaces an expired cookie), `POST .../session/touch` (refresh from
  user activity; 401 when already expired), `GET .../session`, and
  `DELETE .../session`.
- **Enforcement:** `api_deps/participant_session.py` wraps `get_participant_context`
  and is used by `get_readable_diary_context` (and therefore all diary writes),
  consent, instructions, client-info, and external-task launch/confirm. It is
  deliberately absent from `study-config`, `activities-config`, the public study
  list and `ux-events`, so the app can bootstrap and telemetry cannot keep a
  session alive.
- **Errors:** 401 with `detail.code` `session.required`, `session.expired` or
  `session.invalid`. The frontend redirects to the timeout page for all three.
- **Sliding window:** valid protected requests refresh `last_seen_at` (throttled
  to 5 s); `/session/touch` refreshes it from non-API activity. Expiry is
  `now >= last_seen_at + timeout`, so exactly the configured duration counts as
  expired.
- **Cleanup:** participant removal, participant data reset, all-participant-data
  deletion and study deletion remove the corresponding session rows.
- **Not authentication:** the invitation link remains the credential. Reopening
  it starts a new session; the timeout protects an idle tab and rejects direct
  API use after inactivity. It does not prove who is at the keyboard.
- **Open studies:** `allow_unlisted_participants` + a timeout greater than 0 is
  a trap - an open study hands out a throwaway id, so there is no invitation
  link to reopen and the participant must start over while the unfinished diary
  stays. `_build_study_attention` reports it as `kind: "timeout"` on the
  overview ("Timeout on open study", suggesting 0) and may accompany a
  collection-state reason. The default stays 0 (off) for every study.

## Admin runtime settings

`PATCH /api/admin/studies/{study_name_short}/runtime-settings` changes the
participant-facing behaviour without re-importing the study:

`require_consent`, `allow_skip_timeuse`, `show_skip_option_in_review_screen`,
`num_recent_activities_shown`,
`time_step_minutes`, `min_duration_minutes`, `inactivity_timeout_minutes`,
`hide_server_wide_links`, `save_ux_events`, `save_browser_identification`.

Turning either collection flag off stops new data immediately; already stored
data is kept until it is purged. The admin page warns when a collection setting
changes, because the new value applies on the next participant page load.

- The request is partial (`model_dump(exclude_unset=True, exclude_none=True)`);
  omitted fields stay unchanged. Unknown fields are rejected.
- The merged `time_step_minutes`/`min_duration_minutes` pair is validated with
  `timing.validate_timing_settings`, so sending only one of them cannot bypass
  the step/minimum rules.
- Enabling consent (`false → true`) requires a non-empty
  `study_text_consent` entry for every language from
  `_get_study_blob_languages(...) or [study.default_language]`. The error carries
  `code: "consent_text_incomplete"` and `missing_languages`. The shared
  `study_texts.missing_consent_languages` helper is also used by the study
  detail page and the Texts editor; while consent is required, the editor cannot
  clear the text.
- Existing consent flags are intentionally not reset. Enabling consent later
  only routes participants whose `consent_given` is not true through the consent
  page; documented in `README_CREATE_STUDY.md`.
- The response returns `changed` and the effective `settings`; every changed
  field is audit-logged. No schema migration is involved.
- The admin study-detail page renders the form inside the existing locked edit
  section and saves only changed fields.

## Browser/device identification (`save_browser_identification`)

Opt-in per study, **off by default**. The participant UI reports the device through
`POST /api/studies/{s}/participants/{pid}/client-info`; the endpoint ignores the
call entirely when the study has the flag off (it answers `saved: false`).

- **Storage:** one prefixed column pair on `study_participants`, migrated by 0011:
  `client_info` (JSON) and `client_info_captured_at`. The blob holds the client
  signals plus the server-owned `schema_version`, `user_agent`,
  `capture_count` and `first_captured_at`, so no second column can disagree with
  it. There is exactly **one** user agent: the `User-Agent` header when present
  (nothing in the page can rewrite it in flight), the reported value as fallback.
- **Whitelist:** `CLIENT_INFO_CLIENT_KEYS` decides what a client may store
  (`platform`, `language`, `timezone`, `screen`, `viewport`,
  `device_pixel_ratio`, `max_touch_points`). Anything else is dropped, which is
  what removed the client-side `ua-parser-js` snapshot — parsing rules improve,
  so the raw values are stored and interpreted later.
- **Idempotent by design:** the app has no device storage (D33) and posts on
  every load. An unchanged snapshot is not a capture: the endpoint returns
  `unchanged: true` and leaves `capture_count`/`first_captured_at` alone.
- **Exports:** only the participant export carries it (`client_*` columns, 15 of
  them, plus `client_info_json`), and only when the study collects it — a study
  with the flag off produces no `client_*` columns at all, rather than a block of
  nulls. The activities export carries none of it: the values are per
  participant, so join on `participant_id`. `only_with_client_info=true` is a 400
  on a study that does not collect the data.
- **Reading it:** `/admin/ux-signals` → *Browsers & devices* tab, aggregated per
  study and window by `browser_insights.py` and
  `…/export.csv?dataset=browsers`; the study **Statistics** page also splits the
  snapshots by participation outcome (see *Study Statistics* above). The user
  agent is parsed at read time with `ua-parser`, so improved parsing rules apply
  retroactively; `parse_device_detail()` adds a model label and uses
  `max_touch_points` to classify an iPadOS desktop user agent as a tablet. The
  denominator is the number of participants with a latest snapshot, not page
  loads, and the page renders no participant id and no raw user agent. The
  window filters on
  `client_info_captured_at`, which only moves when the snapshot changes; a
  returning participant on the same device is therefore not a new capture.
  Historical snapshots stay visible after the flag is turned off until retention
  or an explicit purge removes them.
- **Retention:** `POST /api/admin/studies/{s}/auxiliary-data/purge` (or
  `tud data purge`) clears `client_info`/`client_info_captured_at` older than
  the chosen age while keeping the participant row. Clearing is durable only
  while `save_browser_identification` is off: the client posts on every load, so
  a returning participant stores a fresh snapshot. The flag is toggleable through
  the runtime settings. `DELETE …/participants/{pid}/data` (reset) also clears
  the snapshot for one participant.

## Usability signals (`save_ux_events`)

Opt-in per study, **off by default**, and unlinked by design: these rows exist to
answer "where do participants get stuck?" without observing *who* got stuck.

- **Endpoint:** `POST /api/studies/{s}/ux-events` — study-scoped, so there is no
  participant id in the path, body or storage. A study with the flag off answers
  `accepted: 0, reason: ux_events_disabled` and stores nothing.
- **Storage:** one `ux_events` table, migrated by 0016:
  `study_id`, `load_id`, `name`, `occurred_at`, `received_at`, `language`,
  `app_version`, `props` (JSON). `load_id` is a random UUID for one page load,
  kept in memory by the client, and only used for `COUNT(DISTINCT load_id)`; no
  view renders it. There is no participant id, IP, user agent, referrer or
  cookie in the table.
- **Vocabulary:** `ux_events.py` holds the complete catalogue (`EVENT_PROPS`)
  and the closed value sets (`ENUM_PROPS`). Ten events cover what the database
  cannot see: `session.started`, `activity.form.opened`/`.closed`,
  `diary.blocked` (validation refusals with their machine code),
  `search.no_result`, `help.searched` (the folded, capped search term inside the
  app help plus whether anything matched), `help.opened` and
  `instructions.opened` (read-only reopens, with their entry point), `api.error`
  (5xx and unmapped failures) and `client.error`. A coded 4xx is reported as a
  refusal, not as an error, so the two tables stay disjoint.
- **Filtering:** unknown event names are dropped, properties are filtered to the
  event's allow-list, enumerated properties refuse free text, boolean slots
  (`is_custom_input`, `had_child_choice`, `matched`) refuse strings, `api.error`
  routes are rewritten so `/participants/<pid>/` becomes `/participants/:pid`,
  and the search term is folded and capped at 48 characters. Caps: 20 events per batch,
  32 KB body, 512 B of properties per event, 200 events per load per hour
  (in-memory, per worker).
- **Consent:** the client only reports when the study flag is on *and* — for a
  consent-requiring study — the participant consented (the same rule as
  `save_browser_identification`, D38). The server cannot check consent, because
  it never learns who is asking; that is the price of the rows staying
  unlinkable, and it belongs in the consent text.
- **Reading it:** `/admin/ux-signals` (the *Study Insights* page; aggregates per
  study and window) and
  `/admin/ux-signals/export.csv?study_name_short=…&dataset=queries|blocked|…`.
  The "searches that found nothing" table is the alias shortlist for
  `activities_*.json`. Its headline KPI is the bounded share of instrumented
  loads with at least one failed search; the per-100-load figure counts events,
  so one load can contribute several and the number may exceed 100. Current
  clients debounce the search and report one settled term per attempt. The
  **Help searches** table (export dataset `help_searches`) groups what
  participants typed into the app help search, with search/load counts and a
  split into matched and no-match rows; the no-match rows are the backlog for
  new FAQ entries or clearer instructions.
- **Retention:** `TUD_UX_EVENT_RETENTION_DAYS` (default 90). Per study:
  `POST /api/admin/studies/{s}/auxiliary-data/purge` (the study detail page has
  a "Delete optional data" action with a preview); server-wide:
  `tud data purge`, which `deployment/trac_timeuse_retention.{service,timer}.template`
  runs daily. The same action can clear browser/device snapshots; the two
  datasets are selected independently.

## Skipping the diary (`allow_skip_timeuse`)

Opt-in per study (**off by default**: a diary-only study never offers it).
Participants who cannot fill the diary - typically because it is one part of a
longer protocol - can close it from the menu:

- **Review route:** `show_skip_option_in_review_screen` (default `true`) is a
  UI-only companion (migration 0042) that also offers skipping in the review
  screen's incomplete-submit notice. It has no effect unless
  `allow_skip_timeuse` is true; the endpoint below still checks
  `allow_skip_timeuse` alone and is the only authorisation gate.
- **Endpoint:** `POST /api/studies/{s}/participants/{pid}/diary/skip`, body
  `{reason_code?, reason_note?}` (both optional). 400 when the study does not
  allow it (`diary.skip_not_allowed`) or the code is unknown
  (`diary.unknown_skip_reason`); idempotent once closed.
- **Storage:** `study_submitted_at` is set, so every existing lock, the admin
  completion view and the exports keep working, plus `skipped_at`,
  `skip_reason_code` and `skip_note` (migration 0015). The partial diary is kept.
- **Stage:** `resolve_placement` returns `done` with `done_reason="skipped"`; the
  client then renders the study's `study_text_end_skipped`.
- **External tasks:** a skip closes the diary but is **not** a filled diary. A
  study with `require_diary_before_external_tasks` keeps its tasks closed for a
  skipper - enforced both by the stage machine and by
  `_is_external_tasks_locked_by_diary_requirement`. Without that flag the
  participant continues to the tasks, which is the case the option exists for.
  `study-config` reports the gate per task as `locked_reason` (`diary` or
  `task_level`, `null` when open) next to `task_level`, so a client renders the
  lock instead of guessing from an empty `continuation_url`. Level locks come
  from `_build_participant_external_task_unlock_map` and nowhere else.
  The same payload carries `launched_at` (migration 0034), written by the launch
  redirect. A callback task that was launched but not confirmed is rendered as
  "awaiting confirmation"; it stays a hint for the participant, never a
  confirmation. `is_confirmed` is changed by the provider's callback, by an admin
  manual completion, or - only for a callback task with
  `allow_self_confirmation=true` - by the participant self-confirm endpoint. The
  payload also carries `allow_self_confirmation`,
  `self_confirmation_delay_minutes` and `self_confirmation_available_at` (null
  until launched or when self-confirmation is disallowed).
- **External-task return URL:** `_build_external_task_expected_return_url_template`
  builds the one shape: `{TUD_FRONTEND_URL}/index.html?study=...&pid={participant_id}&callback_task_key=...&callback_token={assigned_token}#/tasks`.
  The `#/tasks` fragment is optional; the client reads the query string and then
  settles on the server-reported stage. It is shown in the admin study card;
  reuse it rather than formatting a return URL again, and remember the HMAC
  message itself does not depend on the URL shape.
- **External-task callback logging:** launch and confirmation attempts both emit
  one `external_task_*` INFO line (to journald via gunicorn) with study, task,
  participant, `token_hash` (never the raw token), `success`, `reason`, HTTP
  status, request id, source IP, user agent and referer. Callback reasons include
  `confirmed`, `already_confirmed`, `confirmed_after_manual`,
  `confirmed_after_self_report`, `assignment_not_found`,
  `diary_not_completed`, `task_locked`, `participant_not_authorized` and the
  HMAC failures. Self-confirmation attempts emit `external_task_self_confirm`
  with reasons such as `self_confirmed`, `already_confirmed`,
  `self_confirmation_not_allowed`, `not_launched`,
  `self_confirmation_too_early` and `confirmation_required`. Pair it with
  `token_hash` from the launch line or with nginx's access log (which records the full query
  string of the return page load) when investigating a participant who says
  they returned. A failed redemption keeps the callback parameters in the URL;
  pressing Refresh on the tasks page retries the confirmation before re-reading
  the stage.
- **Manual external-task completion:** when a provider callback never reaches the
  server, an administrator can advance the participant from the participant detail
  page. `POST /api/admin/studies/{s}/participants/{pid}/external-tasks/{task_key}/confirm`
  (and `/confirm-all`) set `is_confirmed` directly, deliberately bypassing the
  diary and task-level locks the participant-facing flow enforces; the stage
  machine then derives the next stage as usual. Every write is audited and records
  `confirmation_source="admin"`, `confirmed_by` (the admin username) and an
  optional `confirmation_note` (migration 0039). A later provider callback
  upgrades the source to `"callback"` and keeps `confirmed_by` as an audit trace.
  `/unconfirm` reopens only manual or self-reported confirmations; a provider
  confirmation is never cleared from the admin portal. The participant export
  carries `participant_task_<key>_confirmation_source` and `_confirmed_by` next
  to the completion timestamp.
- **Participant self-confirmation fallback:** for callback tasks that opt in on
  the study (or in the admin task editor), `POST
  /api/studies/{s}/participants/{pid}/external-tasks/{task_key}/self-confirm`
  with `{ "confirmed": true }` marks the assignment complete with
  `confirmation_source="self_reported"`, `confirmed_by=None`. The server
  enforces the opt-in, diary/task-level locks, a recorded launch and the
  configured delay (`self_confirmation_delay_minutes`, 0-1440, default 5);
  `confirmation_type="none"` can never opt in because `none` stays manual admin
  approval only. A late provider callback upgrades `self_reported` to
  `callback` (log reason `confirmed_after_self_report`) and preserves the
  original completion timestamp. Both fields travel in runtime exports.
- **Export:** the participant export gains `participant_skipped_at`,
  `participant_skip_reason_code` and `participant_skip_note`, but only for studies
  that allow skipping. `study_submitted_at` alone cannot tell a skipped diary
  from a filled one; `participant_diary_completed_at` (coverage-based) stays empty
  for a skipper.

## Participant feedback (`allow_diary_feedback`, issue #186)

Opt-in per study (**off by default**). When enabled, the diary page offers a
**Send feedback** entry (menu on every surface, a top-bar button on desktop).

- **Endpoint:** `POST /api/studies/{s}/participants/{pid}/feedback`, body
  `{client_uuid, message?, category?, source, stage?, viewport_class?, language?,
  app_version?}`. 403 when the study did not opt in
  (`feedback_not_allowed`); 400 for an empty submission, an unknown category or
  a non-UUID `client_uuid`; 429 after five submissions per credential per worker.
  It deliberately does **not** check the collection window: a problem at the
  deadline is still worth reporting.
- **Storage:** `study_feedback` (migration 0036). Rows are unlinked: no
  participant id, IP, user agent or cookie. The message must be at least
  `MIN_FEEDBACK_MESSAGE_CHARS` (10) after trimming - a topic alone says nothing.
  When the study also collects browser identification, the endpoint adds the
  parsed browser/version/OS/device class from the stored snapshot
  (`browser_insights.parse_snapshot`, family row in a proxy study): that is what
  makes a technical report actionable, while the raw user agent stays out. The route validates the credential
  and buckets the diary context (`0`, `1to5`, `6to20`, `gt20` entries), then drops
  the id. `client_uuid` is unique per study, so a retry after a lost response is
  idempotent. Feedback never creates a participant row and never closes the
  diary; do not call `ensure_study_participant_row` here.
- **Rules:** the closed category/source/stage vocabulary lives in
  `feedback.py`; the text is trimmed and control characters are dropped, but line
  breaks survive. Do not log the message text.
- **Admin:** `/admin/study/{name_short}/feedback` (owner-scoped) lists the latest
  200 rows and links a CSV export. The message is participant-authored free text
  and must stay escaped in the template. Deleting the study deletes its feedback
  rows explicitly in `study_cleanup.py`; there is no age-based purge yet.

## Banner messages (issue #153)

Two messages exist, each with exactly one row and each switched on/off manually
(`is_active` is the whole "schedule"; there is no start/end time):

- **server message** - `server_message`, a singleton row (`id = 1`, no
  autoincrement). Audience is `participants`, `admins` or `both`.
- **study message** - `study_messages`, one row per study (unique `study_id`),
  read by that study's participants.

`messages.py` owns the rules; do not read the tables directly from a route:
`resolve` (`localized_message_text`), `message_key` (the opaque dismissal key),
`active_*` (the `is_active` + audience filter) and the upserts that bump
`revision` only when something actually changed. An active message with no text
is rejected (400).

- `GET /api/messages?study_name_short=&lang=` - unauthenticated participant
  payload `{server: {text, key} | null, study: ...}`. Unknown study = no study
  message, not a 404: a banner is never worth an error page. It also serves the
  entry page, where no study is known.
- `GET /api/admin/messages` - the server message for audience `admins`; read by
  `admin.js`, which injects the dismissible banner on every admin page.
- `GET|PUT /api/admin/messages/server` - `require_super_admin`.
- `GET|PUT /api/admin/studies/{name}/message` - study-scoped automatically
  through `_STUDY_SCOPED_PATH_PATTERNS`; super admins pass everywhere. Last
  write wins (one field, no revision conflict).

The admin UI is the `Message` page per study (`admin_message.html`) and a card on
the overview for super admins; both are plain `<textarea data-message-language>`
markup driven by `static/admin_messages.js`. Texts are rendered as plain text
(`white-space: pre-line`), never as HTML.

## The study's time grid (`time_step_minutes`, `min_duration_minutes`)
- Both live on `Study` (migration `0023_add_time_grid`), are part of
  `studies_config.json`, the admin import payload and the runtime-config export,
  and travel in the daily diary payload (`diary.study.*`) next to
  `day_start_minutes`.
- The rules are in `timing.py`: the step is one of 5/10/15/20/30/60 (multiples
  of five that divide 1440, so a midnight end stays on the grid) and the minimum
  must be a multiple of the step. The config parser and the admin import model
  both call `validate_timing_settings`, so the two entry points cannot accept
  different grids.
- **The backend does not validate data against them.** It stores the integer
  minutes a client sends (it always has; there is no server-side rounding or
  step check). The participant client enforces the grid and the minimum, and the
  only reason it can do that safely is the client-side exemption for unchanged
  times (see `docs/agents/frontend.md`).

## Proxy studies (parent/child)

A study has a `report_mode`: `self` (the participant fills in their own diary) or
`proxy` (a parent fills in one questionnaire per child). A proxy study is always
closed and gets its participants from the KI's long-format roster upload, which
is the only writer of the parent/child link.

**Participant management.** The one-by-one "Add participants" box is hidden for
proxy studies. Two roster uploads write the same families: the long format
(`parent_id`, `subject_id`, `subject_name`, `latest_possible_submission_at`, one
row per child) and the twins short format (`parent_uid`, `twin1_uid`,
`twin1_firstname`, `twin2_uid`, `twin2_firstname`,
`latest_possible_submission_date`, one row per family with both twins, via
`import-twins-roster`). All columns are plain text, extra columns are reported as
ignored, and `assign-participants` refuses the study. The deadline cell accepts
an ISO 8601 instant (no offset means UTC) or a bare `YYYY-MM-DD` date, which is
read as `23:59:59` UTC of that day. Only parent rows get a join link:
a child id is not a credential (`roles_for` / `proxy_participant_id`), so the
table shows "via parent" for children. Child names are decrypted with
`display_names.participant_display_name`, the same reader as the exports.

**Removing a parent.** The self-referential FK has no `ON DELETE` action on
purpose, so deleting a parent on its own is refused (HTTP 409) rather than
cascading or orphaning; the table replaces its Remove button with "Parent of N
children". The bulk delete endpoint can remove a parent together with all of its
children in one request (it deletes the children first), and refuses a parent
with an unselected child, listing the missing ids. Otherwise remove the children
first, or re-import the roster to change the family.

**Two identities per request.** The id in the URL is the *credential* (the
parent); the row the diary belongs to is the *subject* (the active child). The
server derives the subject from the roster and the children's completion state -
the client never sends it. `ParticipantContext` carries both
(`credential`, `participant_id`, `family`), sessions are keyed by the credential,
and consent/instructions are written to the parent's row.

**Enforcement lives in three places**, because three code paths resolve a
participant id: `api_deps/participant_context.py` (the diary and session routers,
and through `require_participant_session` also consent, instructions,
client-info, skip, submit and the external-task endpoints), and the inline checks
in `study-config` and `activities-config`. A child's id is refused everywhere
(`proxy_not_allowed`); the rules themselves live in `proxy_families.py`.

**Sequence.** A family is finished when every child has `study_submitted_at`
(submitted or skipped). `stages.stage_for_family` turns that into the parent's
stage using the same stage values and client routes as a self-report study;
welcome/Start is family-level and appears once, before the first child's diary.

**Between children.** `study-config` sends `proxy.children` (every child in
roster order as `{index, display_name}` - names only, no ids), and while a child
is open `proxy.active.has_entries`, `proxy.previous_child` (the last finished
sibling, named even when it has nothing to copy) and `proxy.copy_source` (that
sibling only when it has entries and `allow_template_copy` is on). The client shows a full between-children page
for an empty next child; the server stage stays `diary`. Copying goes through
`POST /template-copy`, which uses the same last-finished source and refuses when
`allow_template_copy` is off (`template_copy.disabled`). The page text is
`study_text_proxy_handoff` with `{previous_child}` and `{next_child}`
placeholders, or the frontend's localized default. `allow_template_copy` is a
study boolean (default true) and a runtime setting; turning it off removes only
the copy button, never the page.

**External tasks.** Tasks belong to the parent, not to a child: `study-config`,
launch and confirm use the parent's `study_external_task_assignments`, so there
is one task set per parent. `_is_external_tasks_locked_for_family` applies the
`require_diary_before_external_tasks` rule to the family - tasks open once every
child is finished, and a family that skipped everything stays locked, exactly
as `stage_for_family` decides. The admin token importer, generator, export and
reseed paths filter to parent rows (`proxy_participant_id IS NULL`), so a child
can never receive an assignment. A proxy study is always closed and cannot
declare `study_participant_ids`, so a task in the study file has an empty
`by_participant` group; import or generate the parent tokens after the roster
upload.

**Deadline.** `proxy_deadline_at_encrypted` on the parent row narrows the study
window: `diary_access.family_deadline` decrypts it, `study_availability(study,
family=...)` returns `deadline_passed`, and `ensure_before_deadline` refuses
saves, submits and skips. It is never compared in SQL — a ciphertext cannot be —
which is why it is read in Python for the one check per write.

**Encryption.** Two values are sealed: the child's name
(`study_participants.subject_name_encrypted`) and the family deadline
(`proxy_deadline_at_encrypted`), both AES-256-GCM with the `v1.` prefix and the
key from `TUD_FIELD_ENCRYPTION_KEYS` (first key encrypts, all keys decrypt).
Every token is bound to its row's `participant_id` as associated data, so a
token moved between participants fails to decrypt instead of revealing another
child's name. The roster arrives in plain text and the server does the sealing;
`display_names.participant_display_name()` and `diary_access.family_deadline()`
are the only readers, so plaintext exists only where it is needed. A missing or
malformed key answers `503` with the variable to set, and an unreadable value
answers `503` too rather than degrading a page or letting a write past an
unknown deadline (both are app-level handlers, so no request repeats them).
`GET /api/admin/diagnostics/encryption` answers "can this deployment still read
what it wrote?" for names and deadlines without printing either. The runtime
config backup carries both as ciphertext, bound to participant ids the same
payload also carries, so a restore needs the key but no re-encryption.
The design record is `dev_tools/plans/proxy_studies.md`.
