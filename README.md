# TRAC -- Time-Use Research Activity Collector


[![DOI](https://zenodo.org/badge/1093465883.svg)](https://doi.org/10.5281/zenodo.19594929)
[![Backend Unit Tests](https://github.com/dfsp-spirit/trac/actions/workflows/backend_unit_tests.yml/badge.svg)](https://github.com/dfsp-spirit/trac/actions/workflows/backend_unit_tests.yml)
[![Backend Integration Tests](https://github.com/dfsp-spirit/trac/actions/workflows/backend_integration_tests.yml/badge.svg)](https://github.com/dfsp-spirit/trac/actions/workflows/backend_integration_tests.yml)
[![Frontend Tests](https://github.com/dfsp-spirit/trac/actions/workflows/frontend_unit_tests.yml/badge.svg)](https://github.com/dfsp-spirit/trac/actions/workflows/frontend_unit_tests.yml)
[![E2E Tests](https://github.com/dfsp-spirit/trac/actions/workflows/frontend_e2e.yml/badge.svg)](https://github.com/dfsp-spirit/trac/actions/workflows/frontend_e2e.yml)


TRAC is a web-based data collection software for time-use research: users can report what they did during one or more days by selecting activities and placing them on one a timeline.

TRAC comes with excellent support for mobile clients and a modern, calendar-like user experience (UX) that will instantly feel familiar to your participants.

Technically, TRAC consists of a light-weight backend (Python/FastAPI + a Database) and a frontend written in Javascript.


![TRAC](./trac.png?raw=true "TRAC user interface on a desktop browser")

TRAC support parallel activities, internationalisation (i18n), a wide array of browsers, has great accessibility, and a convenient, web-based administration interface for scientists, and full API support for power users or automation.

When using the software in this repo for academical research, please cite it using this [DOI](https://doi.org/10.5281/zenodo.19594929).


## Documentation

All guides are plain Markdown in this repository, and the same pages are published at
<https://dfsp-spirit.github.io/trac/docs/>.

| You want to | Read |
|---|---|
| **Deploy TRAC** (database, backend, web server, TLS) | [Installation Instructions](#installation-instructions) below, then the operations runbook in [deployment/README.md](deployment/README.md) |
| **Design a study** (`studies_config.json`, activities, day labels, external tasks, proxy studies) | [How to Create a Study](README_CREATE_STUDY.md) |
| **Harden and tune a deployment** (TLS, CORS, compression, caching, rate limits) | [Security](#security) and [Delivery settings](#delivery-settings-compression-http2-caching-rate-limits) below |
| **Extract collected data into another system** | [Backup and extraction API](docs/backup-api.md) |
| **Contribute or run the dev stack** | [README_DEVELOPMENT.md](README_DEVELOPMENT.md), then [docs/agents/](docs/agents/) for architecture notes by domain |
| **Look up an HTTP endpoint** | the running backend's API reference at `<TUD_ROOTPATH>/docs`, or the `openapi.json` attached to each release |

The API reference is generated from the running backend, so it always describes
the version you deployed. A release also carries a static `index.html` next to
`openapi.json`, which is the offline copy of the same document.

What is stable across releases — the public API surface, the versioning rules and
the export columns — is written down in
[docs/api-contracts.md](docs/api-contracts.md). Read it before building anything
that depends on TRAC from the outside.


## Installation Instructions

TRAC consists of three components that must be set up together:

1. **Database server** — stores study definitions including available activities and results (activities reported by participants)
2. **Python/FastAPI backend** — serves the REST API of the app and the admin interface
3. **Frontend** — a static JavaScript/HTML/CSS app served by any web server


### Prerequisites

- A **PostgreSQL** server (any recent version) is recommended. We also support (and [test against](.github/workflows/backend_integration_tests_dbms_matrix_manual.yml)) MariaDB and MSSQL.
- **Python 3.11+** and [`uv`](https://github.com/astral-sh/uv) for the backend (`backend/pyproject.toml` declares `requires-python = ">=3.11"`)
- A **web server** (e.g., nginx, Apache, Caddy) to serve the frontend static files and optionally act as a reverse proxy in front of the backend
- For production: a domain name and TLS/HTTPS (strongly recommended — see [Security](#security) below)


### 1. Database Setup

Create a dedicated PostgreSQL database and user for the application, and provide the
connection details in the backend configuration (see next step). The schema is **not**
created on backend startup: run `uv run tud db upgrade` once before the first start
(see *2. Backend Configuration*), and again for every release that ships migrations.

On a local PostgreSQL server there is an idempotent helper that creates the role,
the database and the grants from an `.env` file (development only, needs `sudo` access
to the `postgres` user):

```bash
./database/create_tud_db.sh backend/.env
```

It creates no tables - `tud db upgrade` does that. Its counterpart
`./database/drop_tud_db.sh backend/.env` removes the development database again.


### 2. Backend Configuration

The backend is configured via a `.env` file placed in the directory from which the backend process is started. Copy `backend/.env.example` to `backend/.env` and adjust the values:

```ini
# Database connection: the backend reads TUD_DATABASE_URL only.
# The split USER/PASSWORD/HOST/PORT/NAME values are read by database/create_tud_db.sh.
TUD_DATABASE_USER=<db_user>
TUD_DATABASE_PASSWORD=<db_password>     # use a strong password
TUD_DATABASE_HOST=<db_host>             # usually 'localhost'
TUD_DATABASE_PORT=5432
TUD_DATABASE_NAME=<db_name>
TUD_DATABASE_URL=postgresql://<db_user>:<db_password>@<db_host>:5432/<db_name>

# CORS: list all origins (scheme + host + port) from which the frontend will be served
TUD_ALLOWED_ORIGINS='["https://your.domain.example.com"]'

# Admin interface credentials — use strong, unique values
TUD_API_ADMIN_USERNAME=<admin_username>
TUD_API_ADMIN_PASSWORD=<admin_password>

# Root path: set this if the backend API is served under a sub-path via a reverse proxy
# e.g., TUD_ROOTPATH=/tud_backend  when proxied at https://your.domain.example.com/tud_backend/
TUD_ROOTPATH=/
```

[`backend/.env.example`](backend/.env.example) is the canonical list of every
setting, including the optional ones this excerpt leaves out (scientist and backup
accounts, the admin audit log, legal-page links, external-task HMAC secrets and
field-encryption keys). Start from that file rather than from the excerpt.

Install the backend into a virtual environment and start it with a WSGI server such as `uvicorn` (development) or `gunicorn` (production).

Backend startup workflow (recommended for development, CI, and production):

1. Run schema migrations explicitly.
2. Import studies explicitly when needed.
3. Start backend (startup does not perform schema/data bootstrap).

Minimal examples:

```bash
cd backend/

# 1) Prepare runtime state explicitly
uv run tud db upgrade
uv run tud studies import --config studies_config.json
# or import multiple files (for example one file per study)
uv run tud studies import --config studies_config_a.json --config studies_config_b.json

# 2) Start backend (development)
uv run gunicorn --reload -c ../deployment/gunicorn_conf.dev.py trac_timeuse.api:app

# 3) Start backend (production-style)
uv run gunicorn -c ../deployment/gunicorn_conf.py trac_timeuse.api:app
```

Schema management is migration-first: run `uv run tud db upgrade` explicitly during deployment/startup scripts.

You can also inspect the current DB migration revision via:

```bash
cd backend/
uv run tud db current
```

**Database schema policy: forward-only.** The `downgrade()` functions in
`backend/alembic/versions/` exist because Alembic asks for them, not because
rolling a database back is a supported operation: most of them drop columns,
which cannot bring the data back, and migration 0004 cannot convert its JSON
column back to text at all. To undo a release:

1. **Redeploy the previous release.** That works because migrations are expected
   to stay additive for the code that is currently deployed: add a column as
   nullable or with a server default, migrate its data in a separate step, and
   never drop or rename a column in the same release that stops using it - the
   contract step (dropping the old column) comes a release later.
2. **Restore a backup** (take a `pg_dump` before a release that does anything
   destructive) and start the restored database at the revision it was taken at.

A database that was created before Alembic existed is adopted once, by hand:
`uv run alembic stamp <revision whose schema matches>` followed by the normal
`uv run tud db upgrade`.

What is verified automatically (`./test_backend_migrations.sh`, and the
"Database Migrations (forward-only)" workflow on every push):

- `tud db upgrade` on an empty database, and upgrading twice,
- upgrading a database that already holds data **from every revision** to head,
  and then running `tud studies import` against the result,
- adopting a database that was created by `create_all()` before Alembic existed
  (this is what executes migration 0004's conversion of existing values),
- that `models.py` and `alembic/versions/` agree - a model change without a
  migration fails that check, which the integration tests cannot see because they
  build their schema from the models.


### 3. Study Configuration

> **Scientists and study administrators**: See the dedicated guide
> **[How to Create a Study](README_CREATE_STUDY.md)** for comprehensive
> documentation on defining studies, configuring `studies_config.json`,
> creating activities files, setting up external tasks, managing invitation
> links, and using the admin web interface to validate and import your
> configuration.

Studies are defined in `studies_config.json` files and imported via the CLI:

```bash
cd backend/
uv run tud studies import --config studies_config.json
```

To remove a study and every row that belongs to it (participants, activities,
study configuration, external tasks), use the same cascade deletion as the admin
interface:

```bash
cd backend/
uv run tud studies delete my_study --dry-run   # show what would be deleted
uv run tud studies delete my_study             # asks for confirmation
uv run tud studies delete my_study --yes       # non-interactive
```

To wipe the whole server (for example between test runs), `delete-all` reports
what it would remove and only deletes when told to explicitly:

```bash
cd backend/
uv run tud studies delete-all            # report only, nothing is deleted
uv run tud studies delete-all --yes-all  # delete every study on this server
```

To get an overview of every study in the database, use `tud studies list`. It
prints one CSV row per study (header first), sorted by short name, with the same
participant and activity numbers as the study detail page in the admin portal:

```bash
cd backend/
uv run tud studies list
```

The same numbers can be written to disk as CSV, for one study or for all of
them, without a running server:

```bash
cd backend/
uv run tud studies export-results-csv --out-dir ./exports --study my_study
uv run tud studies export-results-csv --out-dir ./exports   # every study
```

This writes `my_study_activities.csv` and `my_study_participants.csv` with the
same columns, sorted column order and UTF-8 BOM as the admin downloads
(*Export study data*), because both call the same row builders. Activities and
participants live in separate files with different grains: one row per activity
and one row per participant. Add `--no-metadata` / `--no-path` to drop those
optional column groups from the activities file. Studies that have no
participants or no activities are reported and skipped.

```
name_short,is_proxy,status,participants,activities
adult_pilot_de,false,closed,15,1240
pilot_mpiae_01_open,false,open,42,3100
pilot_mpiae_02_proxy,true,closed,8,96
```

`status` is `open` when anyone with the link can join the study
(`allow_unlisted_participants`) and `closed` when it is invitation-only; proxy
studies are always closed. `participants` counts enrolled participant rows, and
`activities` counts logged diary entries for the study.

The admin web interface at `<TUD_ROOTPATH>/admin` also lets you validate and
import study configurations interactively through the browser.

Each study uses `name_short` as its technical identifier, used in the frontend
configuration and in participant invitation links via the `study` URL
parameter. It must consist of lowercase letters (`a-z`), digits (`0-9`) and `_`,
2 to 50 characters. The admin interface shows the same rule in the study rename
form and when resolving a short-name clash during study setup.



### 4. Frontend Configuration

The frontend has a single settings file: `frontend/src/js/config.js`.

```js
export const config = {
  // URL of the backend API as seen from the user's browser.
  apiBaseUrl: '/tud_backend/api',

  // Locales ship inside the app (src/locales/). Resolving against this module
  // rather than the site root lets the app be mounted under any path.
  localesUrl: new URL('../locales/', import.meta.url).href,

  // Help screenshots (src/assets/help/), resolved like localesUrl.
  assetsUrl: new URL('../assets/', import.meta.url).href,

  supportedLanguages: ['de', 'en', 'sv'],
  defaultLanguage: 'de',

  // Safety net for an imported legacy config that still defines a second
  // timeline: 'ignore' | 'merge' | 'error'.
  multiTimelinePolicy: 'ignore',

  // Per participant from the query string; these are the fallbacks.
  studyName: null,
  participantId: null,

  // Shown in the startup-failure panel if the app cannot boot (email or URL).
  supportContact: null,
};
```

No build step is required. `frontend/src/` is a directory of static files: copy it
as-is to any static file server.

The keys the app cannot start without (`apiBaseUrl`, `localesUrl`,
`supportedLanguages`, `defaultLanguage`) and the optional ones are declared in
`frontend/src/config-manifest.json`. A deployed config is checked against it on
startup; a missing required key shows a failure panel instead of a blank page,
and missing optional keys are logged and degrade one feature. `tud
frontend-config --check` compares a deployed file with the manifest, and `tud
frontend-config --write` appends missing keys while keeping existing values.

This file is not the only copy. `run_dev_nginx_both.bash`, `docker-compose.dev.yml`,
the CI workflows and `dev_tools/local_minimal/README.md` each overwrite
`frontend/src/js/config.js` with a copy from `dev_tools/*/frontend_settings/`. Any
setting added here has to be added to those copies as well, otherwise it is
silently dropped wherever such a copy is used.


### 5. Web Server and Reverse Proxy

In a typical production setup a single web server (or reverse proxy) handles all traffic:

- Static frontend files are served directly from the `frontend/src/` directory.
- Requests to the backend API path (e.g., `/tud_backend/`) are forwarded to the running backend process.

Make sure the proxy passes the correct `X-Forwarded-*` headers so that the backend can construct correct URLs, and configure `TUD_ROOTPATH` and `TUD_ALLOWED_ORIGINS` accordingly. The proxy must **strip** `TUD_ROOTPATH` before forwarding and the ASGI server sets it as the request's `root_path`; the shipped gunicorn config and nginx template already do this (see [deployment/README.md](deployment/README.md)).

A complete nginx configuration — TLS, security headers, compression, caching,
rate limits and a path whitelist — ships in [`deployment/nginx/`](deployment/nginx/),
together with a systemd unit and an operations runbook in
[deployment/README.md](deployment/README.md). Start there rather than from an
empty file; the subsections below explain the settings it contains.

#### Serving the participant frontend

The app is a directory of static files: **copy it, do not build it.** There is no
bundler, no transpiler and no generated `dist/` in the delivery path — the files
you copy are the files the browser runs, which is also why a problem can be read
straight out of the served source. (An optional minified build exists for hosts
that cannot serve it this way, see *Delivery settings* below.)

It does not care which path it lives at (the development and CI setups use
`/report/`): script, style and locale URLs resolve relative to the files
themselves, so moving it to another path is a copy rather than a configuration
change.

One file is per-deployment:

- `frontend/src/js/config.js` — `apiBaseUrl` must be the API as the browser sees
  it (for example `/tud_backend/api`), without a trailing slash. **Set it on the
  copy you deploy.** That file is tracked in git, and the development and CI
  setups each overwrite it with their own variant (see *4. Frontend
  Configuration*); keep your production version outside the installation
  directory, or restore it after a local run, or a deployment will ship
  development values.

The app needs a browser with `<dialog>` support: **Safari/iOS 15.4+, Chrome 105+
or Firefox 121+** (the last two are set by `:has()`, and the missing pieces below
that point are styling rather than function). Older engines are not turned away
with a message — they simply fail to render — so a study aimed at a population
with older devices should confirm the requirement before collecting data.

The wiring that can only break in deployment — that the app is served, reaches
the API, and finds its own locale files — is asserted by
`frontend/tests/e2e/deployment.spec.js`, which is the quickest way to answer
"is this frontend deployed correctly?" against a real host.

#### Delivery settings: compression, HTTP/2, caching, rate limits

**The app works on any web server.** Nothing in this section is required: it
changes how fast a first visit loads, not whether the app runs. If your
environment already does these things, there is nothing to do; if it does not,
the app is simply heavier on a mobile connection. Check these before the first
pilot, not as a prerequisite for deploying.

The participant frontend is served as plain ES modules with no build step:
`frontend/src/js/` holds about a hundred small `.js` files that the browser
fetches individually instead of one bundle. That is deliberate — there is no
toolchain to install, run or keep in sync before a deployment, and the files in
the browser are exactly the files a maintainer reads. The price is paid at
delivery time, so three server settings decide how good that price is:

- **Compression (gzip or brotli) on text assets.** HTML, JS, CSS and JSON compress
  by roughly a factor of three and a half: a first visit transfers around 545 KB
  of text raw and around 150 KB gzipped (the three locale files ship together at
  about 90 KB raw, but only one is fetched). Without compression a first visit
  transfers three and a half times as much, which is the difference that matters
  on a mobile connection.
- **HTTP/2.** It lets the browser fetch those hundred modules over a single
  connection in parallel. Over HTTP/1.1 they queue six at a time, and the import
  graph is six levels deep, so the browser waits through several round-trips.
  Browsers only negotiate HTTP/2 over TLS, so if the site is served over HTTPS
  this is very likely already on — treat it as a confirmation, not as a task.
- **A sensible cache policy.** More consequential than the other two for
  participants who open the diary more than once, and easy to get wrong — see
  below.

**A complete, production-ready nginx configuration ships with this repository**
in [`deployment/nginx/`](deployment/nginx/) — TLS, compression, caching, rate
limits, security headers and a whitelist of the only paths that exist. Copy it
rather than assembling the directives by hand, and read
[deployment/README.md](deployment/README.md) for the surrounding runbook
(systemd, the environment file, certbot, verification and updates). The rest of
this section explains what those settings are for.

Three details decide whether a setting does anything at all:

- `gzip on;` compresses only `text/html` until you add the types, so the
  application's JavaScript and CSS stay uncompressed. The shipped config has
  them; if you write your own, the trap is forgetting them. Caddy
  (`encode gzip`) and the Apache `deflate` defaults on Debian/Ubuntu usually
  already cover these types.
- `http2 on;` requires nginx 1.25.1 or newer. On older versions — including the
  1.24 that Ubuntu 24.04 ships — append it to the TLS `listen` line instead:
  `listen 443 ssl http2;`. Where both forms work, prefer `http2 on;`, because
  `certbot --nginx` rewrites `listen` lines and would drop the appended flag.
- **Caching:** do not serve the frontend with `Cache-Control: no-store`. The
  development configurations in this repository set that because they must show
  every edit immediately; copying it into production makes every page load of
  every visit re-download the entire app. Because file names are not
  content-hashed, the production value is `no-cache` (the browser revalidates,
  nginx answers `304 Not Modified` with an empty body once `ETag` matches), or a
  short `max-age` if you would rather trade a stale-file window after a redeploy
  for fewer revalidations.

A first visit issues roughly 115 requests: about a hundred ES modules, fourteen
stylesheets, one locale file. Serving that is trivial for any web server. It only
matters if you throttle request rate — a WAF or CDN rule at the edge, or nginx
`limit_req` — so make sure a burst of that size is allowed for paths under the
frontend. Note that the limit is per address, and participants share addresses
in a classroom or a family network; the shipped config explains the arithmetic.

None of these settings changes what the app does, so none of them shows up in the
tests: verify them against the deployed host, where `<frontend-url>` is the URL
the participants use.

```sh
curl -sI -H 'Accept-Encoding: gzip' <frontend-url>/js/main.js | grep -i content-encoding
curl -sI <frontend-url>/js/main.js | grep -i content-type
curl -sI <frontend-url>/js/main.js | grep -i cache-control
curl -so /dev/null -w '%{http_version}\n' <frontend-url>/index.html
```

The first should report `gzip` (or `br`), the second a JavaScript MIME type, the
third must not be `no-store`, and the fourth `2` or `3`. A missing or wrong
`Content-Type` breaks ES modules outright if
`X-Content-Type-Options: nosniff` is set, and the failure looks like a blank page
rather than a serving problem.

If your environment cannot support module-per-file delivery at all — an edge that
rate-limits static assets and cannot be changed, a mandatory proxy that breaks ES
modules, or a network where those requests are expensive — build the optional
minified variant instead of working around it:

```sh
cd frontend
npm ci                 # once: the build is a frontend dev dependency
npm run build:min      # writes frontend/dist/
sudo cp -r dist/. /var/www/trac/report/
```

It is the same source, minified and joined into one file per entry point: a first
visit drops from roughly 115 requests to about six, and from about 545 KB of text
to about 265 KB (around 78 KB gzipped). Two things stay exactly as described
above. `frontend/dist/js/config.js` is a plain, **unminified** copy of the file,
so `apiBaseUrl` is still set on the copy you deploy. And `frontend/src/` remains
the file of record: `dist/` is not shipped in the repository, so there is nothing
that can drift from the source. Should you keep a built `dist/` around for a
repeated deployment, `npm run build:min:check` fails when it no longer matches
the working tree.

The build deliberately refuses to guess: a page that grows a stylesheet or a
second script it does not know about stops it instead of shipping a page that
loads half of itself. `frontend/tools/build-minified.mjs` is the whole toolchain,
and the modules still work untouched — the build is a delivery option, not a
delivery requirement.


### 6. Admin Interface

TRAC includes a small server-rendered admin interface implemented in the backend using FastAPI templates. It is separate from the participant frontend and is intended for researchers or administrators who need to inspect studies, manage participants, and export collected data.

Access is protected with HTTP Basic Auth using the credentials configured in the backend `.env` file via `TUD_API_ADMIN_USERNAME` and `TUD_API_ADMIN_PASSWORD`.

The main entry point is:

```text
https://your.domain.example.com/<TUD_ROOTPATH>/admin
```

For example, if `TUD_ROOTPATH=/tud_backend`, the admin overview page will be available at:

```text
https://your.domain.example.com/tud_backend/admin
```

Because the admin interface is part of the backend application, it must be exposed through the same reverse-proxy setup as the API. As with the rest of the backend, it should only be made available over HTTPS.

The admin area has two entry pages: **Overview** is the dashboard (statistics, the server message, the completion chart, studies that need attention, recent activities and super-admin tools), and **Studies** (`/admin/studies`) is the full study list with search, a status filter and direct links to each study's details, participants, texts, message and UX signals. The overview's stat cards link to both pages.

Each study detail page has a **Texts** page for editing the localized study description, `study_text_*` fields, and inactivity-page text in every supported language. The editor uses the same completeness rules as the config parser: a text that is configured must be present in all supported languages. See `README_CREATE_STUDY.md` for the field semantics.

The **Finished participants over time** chart shows one cumulative line per study plus the total. It counts closed diaries (submitted or skipped) from participant submission timestamps and joins them to their study in one query; it does not scan the activities table. Super admins see all studies, scientists see their own studies. The server-message editor on the overview is folded away while the message is off and opens automatically while it is active.


#### 6.1 Study ownership and scientist accounts

The admin interface knows three kinds of accounts:

- **Super admins** (`TUD_API_ADMIN_USERNAME` / `TUD_API_ADMIN_PASSWORD`) can manage every study.
- **Scientists** (`TUD_API_SCIENTISTS`) can fully manage the studies they own, plus any study that is explicitly granted to them.
- **Backup accounts** (`TUD_API_BACKUP_USERS`) are read-only and server-wide: they may only call the three data-extraction endpoints, and nothing else.

Scientist accounts are configured as a JSON list in the backend `.env` file:

```dotenv
TUD_API_SCIENTISTS='[{"name": "alice", "password": "secret1", "studies": ["existing_study"]}, {"name": "bob", "password": "secret2"}]'
```

- `studies` is optional and grants access to studies that are not (yet) owned by that scientist (values are study `name_short` names).
- A username must not appear both in `TUD_API_ADMIN_USERNAME` and in `TUD_API_SCIENTISTS`; the backend refuses to start otherwise.
- A study created by a scientist (admin interface, *Study Setup* → create study) is owned by that scientist. Studies created by a super admin, or imported with `tud studies import` / `POST /api/admin/studies/import-config`, are **unowned** and can only be managed by super admins.
- Ownership is edited in the *Study Owners* section at the bottom of the study detail page. It sits in the danger zone, so it only becomes editable after clicking *Enable Editing* - removing an owner revokes their access immediately. A study can have several owners. Scientists may add and remove co-owners but cannot remove themselves, so they cannot lock themselves out of a study they administer. A super admin can also remove all owners, which makes the study unowned again.
- Every ownership change is recorded as its own entry in the admin audit log (`added owner 'bob' to study 'x'`, `removed owner ...`).
- A super admin sees an **Admin Users** section at the bottom of the admin overview page: every configured super admin, scientist (with the studies she manages) and backup account, plus a warning for study owner entries whose account is no longer configured as a scientist. Scientists do not get that section at all.

Scientists have the full set of admin capabilities for their studies: study settings and texts, participant management, token and pool management, data export, and deleting the study. For studies they do not own they get HTTP 403.

Two operations stay super-admin-only because they are not scoped to a single study:

- `POST /api/admin/studies/import-config` (bulk import - scientists create studies through the file-validation flow instead)
- `GET /api/admin/export/studies-runtime-config` without a `study_name` parameter (export of *all* studies)

##### What this isolation is (and is not)

Study ownership is an **accident-prevention feature for a trusted group of researchers, not a security boundary**:

- It prevents a scientist from accidentally changing or deleting a colleague's study.
- It does **not** hide information: study short names are discoverable (study `name_short` values are globally unique, so creating a study with an existing name_short reveals that it exists). Participant IDs are scoped to a study: the same ID in two studies is two unrelated participants, so a scientist seeing one study cannot infer anything about the other.
- Super admins always have unrestricted access to every study and participant.
- Co-owners are equals: any owner of a study can delete that study together with its data and can remove the other owners (but not themselves).
- All accounts use long-lived HTTP Basic Auth credentials. Use strong passwords and serve the admin interface over HTTPS only.

Removing a scientist from `TUD_API_SCIENTISTS` disables the account but leaves the owner entries of her studies in the database. Those studies stay unreachable for scientists until a super admin assigns new owners.


#### 6.2 Read-only backup accounts

For an automated job that pulls the data into a separate system, use a **backup account** instead of a super admin credential:

```dotenv
TUD_API_BACKUP_USERS='[{"name": "backup_bot", "password": "secret3"}]'
```

- A backup account may **only** call the three read-only extraction endpoints: `GET /api/admin/studies`, `GET /api/admin/participants` and `GET /api/admin/activities` (see section 7). Every other admin route - including the admin overview, the file-validation tools, study creation and the runtime-config export - answers HTTP 403.
- It is **server-wide**: it can read every study and participant, and therefore accepts no `studies` list. Entries with unsupported fields are rejected at startup rather than silently ignored, so a `studies` list cannot create the illusion of a restriction.
- It is **read-only**: no admin route it can reach writes anything. Every call is recorded in the admin audit log like any other admin action.
- A username must not appear in `TUD_API_ADMIN_USERNAME` or `TUD_API_SCIENTISTS` (or twice in `TUD_API_BACKUP_USERS`); the backend refuses to start otherwise.
- Removing an account from `TUD_API_BACKUP_USERS` disables it immediately.

Because the extraction endpoints hold the whole server's research data, treat these credentials like the super-admin ones: long-lived HTTP Basic Auth, strong passwords, HTTPS only.


### 7. API and Automation

The backend exposes a REST API and also serves FastAPI's live interactive API documentation. A convenient entry point is:

```text
https://your.domain.example.com/<TUD_ROOTPATH>/api/docs
```

This redirects to the automatically generated FastAPI docs for the running backend instance.

Some endpoints are especially useful for automation, monitoring, backup, and integration with other systems:

- `GET /api/health` is a liveness probe: it answers `200` with the backend version as long as the process is serving, and touches no other component, so a database problem does not make a monitor restart a healthy process. `GET /api/ready` is the readiness probe: it also checks that the database answers, and returns `503` when it does not. Point a keep-alive check at `/api/health` and an alerting/load-balancer check at `/api/ready`; neither endpoint is authenticated and neither reports study counts.
- `POST` / `GET` / `DELETE /api/studies/{study_name_short}/participants/{participant_id}/session` (and `POST .../session/touch`) manage the opt-in inactivity session. The timeout is `0` (off) by default for every study; with a positive `inactivity_timeout_minutes` the app requires an HttpOnly session cookie, so participants who block cookies cannot use the study. See `README_CREATE_STUDY.md` before enabling it.
- `POST /api/admin/studies/import-config` creates one or more studies from a study configuration payload (including activities and study texts), which is useful for automated study setup and server-to-server provisioning workflows. Restricted to super admins.
- `GET` / `PATCH /api/admin/studies/{study_name_short}/texts` reads or updates the localized study texts (`description`, `study_text_*`, `inactivity_page_custom_text`). The PATCH body carries the `revision` returned by GET and only the changed fields, so concurrent edits are detected instead of silently overwritten.
- `PATCH /api/admin/studies/{study_name_short}/runtime-settings` updates the participant-facing runtime settings (`require_consent`, `allow_skip_timeuse`, `show_skip_option_in_review_screen`, `num_recent_activities_shown`, `time_step_minutes`, `min_duration_minutes`, `inactivity_timeout_minutes`, `hide_server_wide_links`, `save_ux_events`, `save_browser_identification`). The request is partial; time step and minimum duration are validated as a pair, and consent can only be enabled when the consent text exists for every supported language. Existing consent flags are not reset. Turning `save_ux_events` or `save_browser_identification` off stops new collection immediately; stored data is kept until it is purged.
- `POST /api/admin/studies/{study_name_short}/auxiliary-data/purge` deletes only the opt-in auxiliary data older than `older_than_days`: the unlinked usability signals (`ux_events`) and the browser/device snapshots on participant rows (`client_info`). Body: `{"datasets": ["ux_events", "client_info"], "older_than_days": 30, "dry_run": true}`; `dry_run` defaults to true and returns the matched and affected counts per dataset. Diary activities, consent and participant records are untouched. Clearing a browser snapshot is durable only while the study does not collect new ones; disable `save_browser_identification` first if the deletion should be permanent. The server-wide equivalent is `tud data purge`, and `deployment/` ships a daily systemd timer template.
- `PATCH /api/admin/studies/{study_name_short}/collection-window` updates the study data-collection time window (`data_collection_start`/`data_collection_end`), which is useful for closing a study early, extending it, or pausing data collection by setting a date range that excludes today.
- `GET /api/admin/export/studies-runtime-config` exports the **study configuration** (settings, texts, day labels, activities definitions, enrolment of closed studies and external-task definitions) so the same studies can be set up on another deployment. Open studies export no participant ids: theirs are browser-generated, are never mailed, and would otherwise grow the backup without bound; proxy studies travel as their parent/child roster. It is **not a data export**: logged activities, participant progress (consent, instructions, submitted/skipped diaries), browser identification, UX events, sessions, messages and external-task tokens are not included - use `/api/admin/export/{study_name_short}/activities` and `/participants` for data, and the token tools for credentials. Restoring a configuration export creates fresh studies with no answers. Exporting all studies at once is restricted to super admins; pass `study_name` to export a single study.
- `PATCH /api/admin/studies/{study_name_short}/owners` replaces the list of scientist owners of a study (`{"owner_usernames": ["alice", "bob"]}`). Only configured scientists can be owners; an empty list makes the study super-admin-only.
- `POST` / `DELETE /api/admin/studies/{study_name_short}/owners/{username}` add or remove a single owner (both idempotent, so they are safe to retry and cannot overwrite a concurrent change by someone else). `DELETE` also removes owner entries whose account is no longer configured; scientists cannot delete themselves.
- `GET /api/admin/export/{study_name_short}/activities` exports all recorded activities for one study in CSV or JSON, which is useful for data pipelines and integration with external systems. Rows are ordered by participant, day label display order and start time, and carry the derived (non-authoritative) `start_minutes_since_diary_start`/`end_minutes_since_diary_start` columns: minutes since the start of the first reporting day, so they keep growing across days instead of restarting every day. `study_day_start_minutes` (included with the metadata columns) documents the origin of that axis. Proxy studies add `participant_role` (`parent`/`child`/`self`) to each row.
- `GET /api/admin/export/{study_name_short}/participants` exports one row per study participant (no activity data), so participants who never logged an activity are still covered. It carries the browser/device identification columns and can be joined to the activities export on `participant_id`. Pass `only_with_client_info=true` to export only participants with stored browser data; in a proxy study that is the parent, because the browser snapshot is family-level. Proxy rows also carry `participant_role` and `proxy_participant_id`, so children can be grouped by family, and their consent/instructions columns report the parent's decision.
- `GET /api/admin/participants`, `GET /api/admin/activities` and `GET /api/admin/studies` form the **backup extraction API**: a join-free, non-duplicated copy of the data for an admin team that stores it in a separate system. `participants` has one row per participant-per-study and is the poll target for "who has finished?" (filter with `submitted=true` / `submitted_after=<ISO timestamp>`); `activities` has one row per reported activity, can be narrowed with `participant=<id>` and `study=<name_short>`, and otherwise returns one page of **participants** at a time (`limit`, or `cursor` from the previous page's `next_cursor` / `X-Next-Cursor` header, until `has_more` is false - a page whose participants have not reported anything yet is legitimately empty, so follow the cursor rather than stopping at an empty page) so a full-server copy cannot exhaust the server's memory; `studies` returns the study metadata, day labels, timelines and activity definitions that keep the copy interpretable off-server. A participant counts as done when `submitted` is true, i.e. `effective_submitted_at` is set (for a proxy parent, when its last child finished); the backend only allows a child to submit once every day met its timeline `min_coverage`, and external tasks are ignored. A submitted diary is immutable, so each participant only has to be pulled once. All three are restricted to super admins and to read-only backup accounts (`TUD_API_BACKUP_USERS`); omit `study` to extract every study, and an empty result is a `200` with zero records, never a `404`.
- `POST /api/admin/studies/{study_name_short}/assign-participants` assigns one or more participants to a study and can create participant records when needed, which is useful for automated invitation workflows. It is refused for proxy studies: those participants and their parent/child links come only from the roster upload.

The `/api/admin/...` endpoints are protected with the same admin authentication as the admin interface.


### Security

Because TRAC collects research data from study participants over the internet, you **must** secure the deployment:

- **Use HTTPS** for all traffic. Never run the app over plain HTTP in production.
- **Set strong, unique passwords** for the database user and the admin interface.
- **Restrict `TUD_ALLOWED_ORIGINS`** to only the exact origin(s) from which the frontend is served.
- **Protect the admin interface** — it is served at `<TUD_ROOTPATH>/admin/`. Make sure the admin password is strong and that it is only transmitted over HTTPS. The shipped nginx template rate-limits it, but on a publicly reachable host also add an IP allow-list or proxy-level authentication in front of it (see [deployment/README.md](deployment/README.md)).
- **Use the shipped web-server configuration** as the starting point: it sets HTTPS-only TLS policy, `X-Content-Type-Options`, frame and referrer policies, a strict `Content-Security-Policy` for the participant app, `X-Robots-Tag: noindex`, and rate limits that answer `429` instead of `503`. Beyond that, follow your institution's hardening rules for firewall and host configuration.


## Author, License and Citing

The TRAC software was written by Tim Schäfer as part of employment at the [Department of Cognitive Neuropsychology (Fredrik Ullén's Lab), Max-Planck Institute for Empirical Aesthetics, Frankfurt am Main, Germany](https://www.aesthetics.mpg.de/en/research/department-of-cognitive-neuropsychology.html).

Copyright 2025-2026 Max-Planck Institute for Empirical Aesthetics.


The core project team at MPIAE and Karolinska Insitutet responsible for TRAC consists of:

* [Miriam Mosing](https://ki.se/en/people/miriam-mosing)
* [Fredrik Ullén](https://www.aesthetics.mpg.de/en/research/department-of-cognitive-neuropsychology.html)
* Ana Henriques Fürst
* Tim Schäfer

We received valuable input from a number of other people, including:

* **Alexander Dominic Horré** ([Linkedin profile](https://se.linkedin.com/in/alexander-horr%C3%A9-9b959a6)) designed the prototype of the user interface and the user experience
* Various people at MPIAE and Karolinska Institute provided feedback on the app


TRAC is published under the very permissive [MIT License](./LICENSE).

There is no academic paper on TRAC yet, but this software has a [DOI](https://doi.org/10.5281/zenodo.19594929) and is fully citeable. Please see the [CITATION.cff file](./CITATION.cff) for full information on how to properly cite TRAC in academic work.
