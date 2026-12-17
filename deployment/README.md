# Deploying TRAC on a Linux server

This is the operator runbook. It assumes a single Debian/Ubuntu-style host that
runs PostgreSQL, the Python backend under systemd, and nginx as the only public
listener. The goal is a deployment an institute's operations team can reason
about, not the most sophisticated possible architecture.

Everything here is copy-and-adapt. The two nginx files are templates, not
configuration to be included from a package.

## What is in this directory

| File | Purpose |
|---|---|
| `gunicorn_conf.py` | Production backend configuration (workers, timeouts, recycling). |
| `gunicorn_conf.dev.py` | The same for local development, with `--reload`. |
| `trac_timeuse.service.template` | systemd unit for the backend, already hardened. |
| `nginx/trac-http.conf.example` | `http {}` scope: upstream, rate-limit zones, TLS policy, gzip, logging. |
| `nginx/trac-site.conf.example` | The `server` blocks: TLS, the app, the API, security headers. |

## Layout used below

```
/opt/tud-backend/            backend installation (checkout or wheel) + .venv
/var/www/trac/report/        the participant app (frontend/src copied here)
/etc/nginx/conf.d/trac-http.conf
/etc/nginx/sites-available/trac -> sites-enabled/trac
/etc/trac/trac.env           environment file, mode 0600
```

The URL layout is:

| URL | Serves |
|---|---|
| `https://<host>/report/` | participant app (static files) |
| `https://<host>/tud_backend/api/…` | REST API |
| `https://<host>/tud_backend/admin` | admin portal |
| `https://<host>/tud_backend/docs` | generated API reference |

`/tud_backend/` (underscore) is the path every config and document in this
repository uses. `TUD_ROOTPATH` must be exactly that prefix. The reverse proxy
**strips** the prefix before forwarding, and the ASGI server (gunicorn, via
`deployment/gunicorn_conf.py`) tells the app about it, so the browser still sees
`https://<host>/tud_backend/...` while the app routes on `/api/...` and
`/admin/...`. If you prefer a hyphen, change it in the nginx config, the
settings file and the frontend's `config.js` together.

The backend itself is unprefixed: `curl http://127.0.0.1:8000/api/health` works,
`http://127.0.0.1:8000/tud_backend/api/health` is a 404. Only the proxy exposes
the deployment path.

> **Updating an existing deployment?** The root path used to be passed to
> `FastAPI()` and the proxy used to forward the prefix unchanged. Both sides
> must change in the same release; section 8 has the exact diff and the safe
> rollout order.

## 1. System packages

```bash
sudo apt install nginx postgresql python3-venv
curl -LsSf https://astral.sh/uv/install.sh | sh
```

## 2. Database

Create a role and a database. Give the role no `CREATEDB` and no superuser
rights:

```bash
sudo -u postgres psql -c "CREATE ROLE tuduser LOGIN PASSWORD '<strong-password>';"
sudo -u postgres psql -c "CREATE DATABASE timeusediary_db OWNER tuduser;"
```

Schema migrations are **not** run at startup. Run them explicitly, and again for
every release that ships a migration:

```bash
cd /opt/tud-backend && sudo -u tuduser .venv/bin/tud db upgrade
```

## 3. Backend

```bash
sudo useradd --system --home /opt/tud-backend --shell /usr/sbin/nologin tuduser
sudo mkdir -p /opt/tud-backend && sudo chown tuduser: /opt/tud-backend
```

Then install the backend one of two ways. Both leave the layout the unit below
expects, with the venv at `/opt/tud-backend/backend/.venv`.

**From a git checkout:**

```bash
sudo -u tuduser git clone <repository> /opt/tud-backend
cd /opt/tud-backend/backend && sudo -u tuduser uv sync --no-dev
```

**From a release wheel** (no repository on the server):

```bash
# The wheel contains only the trac_timeuse package (and its Alembic files).
# deployment/, backend/.env.example and the unit/nginx templates are not part
# of it - copy those from the release's source archive (the tarball GitHub
# attaches to the tag, or a `git archive <tag>` prepared on a build host).
cd /opt/tud-backend && sudo -u tuduser mkdir -p backend
cd backend && sudo -u tuduser uv venv
sudo -u tuduser uv pip install /path/to/trac_timeuse-<version>-py3-none-any.whl
sudo -u tuduser mkdir -p /opt/tud-backend/deployment
sudo -u tuduser cp -r <release-source>/deployment/. /opt/tud-backend/deployment/
sudo -u tuduser cp <release-source>/backend/.env.example /opt/tud-backend/backend/.env.example
```

The remaining commands in this section and in section 5 use paths relative to
`/opt/tud-backend`; run them from that directory.

Configuration lives in an environment file, not in the installation directory:

```bash
sudo install -d -m 750 -o root -g tuduser /etc/trac
sudo install -m 640 -o root -g tuduser /opt/tud-backend/backend/.env.example /etc/trac/trac.env
sudo editor /etc/trac/trac.env      # see the list below
```

Set at least:

- `TUD_DATABASE_URL` — the only database setting the backend reads.
- `TUD_ALLOWED_ORIGINS` — a JSON list, and exactly the origin(s) the app is
  served from.
- `TUD_ROOTPATH=/tud_backend`
- `TUD_FRONTEND_URL=https://<host>/report/` — used for redirects, invitation
  links and external-task returns, so it must be the URL a participant can open.
  The backend also fetches it for the admin frontend check and `tud doctor`, so
  it must be reachable from the server itself (if it is not, the check says
  *could not check* rather than failing).
- `TUD_SUPPORT_CONTACT` (optional) — address `tud frontend-config --write` puts
  into a missing `supportContact`; the browser-facing value lives in the
  deployed `js/config.js`.
- `TUD_API_ADMIN_USERNAME` / `TUD_API_ADMIN_PASSWORD` — strong, unique.
- `TUD_IMPRINT_URL` / `TUD_PRIVACY_URL` — initial defaults for the deployment's legal pages. Super admins can change the links in the admin overview without a restart.
- `TUD_SUPPORT_CONTACT` — initial default for the deployment-wide technical support contact (email address or absolute http(s) URL) shown on the participant contact page; also written into `js/config.js` as `supportContact` by `tud frontend-config`. Super admins can change it in the admin overview without a restart.

Optional, and only if the deployment uses them: `TUD_API_SCIENTISTS`,
`TUD_API_BACKUP_USERS`, `TUD_FIELD_ENCRYPTION_KEYS` (required for proxy studies,
and unrecoverable if lost), `TUD_EXTERNAL_TASK_HMAC_SECRETS`,
`TUD_UX_EVENT_RETENTION_DAYS` (default 90; used by `tud data purge` and the
retention timer), `TUD_FEEDBACK_RATE_LIMIT` (default 5 participant feedback
messages per credential, per worker, per hour - a runaway-client ceiling, not a
participant quota), `TUD_APP_LOG_FILE` (default `app.log` next to
`TUD_ADMIN_AUDIT_LOG_FILE`, i.e. `/var/log/trac/app.log` in the shipped unit;
super admins see the last 100 lines of TRAC's own application event logger on
the Admin Tools page), `TUD_APP_LOG_MAX_BYTES`, `TUD_APP_LOG_BACKUP_COUNT`.

Install the unit and start it:

```bash
sudo cp deployment/trac_timeuse.service.template \
        /etc/systemd/system/trac_timeuse.service
sudo systemctl daemon-reload
sudo systemctl enable --now trac_timeuse
sudo systemctl status trac_timeuse
```

The unit expects the installation at `/opt/tud-backend` with the venv in
`backend/.venv` (a checkout or a wheel install, see above). Point its
`EnvironmentFile` at `/etc/trac/trac.env` if you moved the environment out of
the installation directory.

### Worker count and database connections

`gunicorn_conf.py` runs up to 8 workers. Each worker owns its own connection
pool, so the number of connections the database must accept is
`workers × (TUD_DB_POOL_SIZE + TUD_DB_MAX_OVERFLOW)`. The defaults (5 + 2) put
the ceiling at 56, which fits PostgreSQL's default `max_connections = 100`.
If you raise either value, raise `max_connections` accordingly, or a busy day
will show up as intermittent 500s instead of a clear error.

## 4. Frontend

There is no build step: the participant app is a directory of static files.

```bash
sudo install -d -o root -g root /var/www/trac/report
sudo cp -r frontend/src/. /var/www/trac/report/
sudo install -m 644 <your-production-config.js> /var/www/trac/report/js/config.js
```

`js/config.js` is per deployment: `apiBaseUrl` must be the API as the browser
sees it (`/tud_backend/api`, no trailing slash). Keep your production copy
outside the installation directory, because the development scripts overwrite
that file.

Your production copy replaces the tracked file wholesale, so it also has to carry
every key a newer release added. The key lists live in
`frontend/src/config-manifest.json`; after an upgrade, run

```bash
tud frontend-config --check --frontend-dir /var/www/trac/report
tud frontend-config --write --frontend-dir /var/www/trac/report \
    --support-contact help@example.org
```

`--check` names the missing keys and exits non-zero when a required one is
absent. `--write` appends them with safe defaults and keeps every existing
value; `apiBaseUrl` is never invented (pass `--api-base-url` or set
`TUD_FRONTEND_API_BASE_URL`).

A missing required key no longer blanks the page: the participant gets a red
startup panel with a Reload button and the `supportContact` address, and the
browser console names the key. A missing optional key degrades one feature (for
example, no help screenshots) and logs a warning. Both are still worth fixing
before participants see them.

`TUD_SUPPORT_CONTACT` is only read by the CLI above; the address the browser
shows lives in `supportContact` in `js/config.js`.

### Optional: the minified build

Source delivery needs no toolchain and is what the numbers in this runbook
assume. A host that cannot serve ~115 module requests — an edge rate limit you
cannot change, a proxy that breaks ES modules, an expensive mobile network — can
deploy the built variant instead:

```bash
cd frontend && npm ci && npm run build:min
sudo cp -r dist/. /var/www/trac/report/
sudo install -m 644 <your-production-config.js> /var/www/trac/report/js/config.js
```

`frontend/dist/` has the same layout as `frontend/src/` (one JS file, one
stylesheet and one `config.js` per page instead of a hundred modules and eighteen
stylesheets), so the rest of the runbook — paths, nginx config, the rate-limit
arithmetic written for ~115 requests — is unchanged; only the request count and
the transfer size drop (about 6 requests and 265 KB instead of 115 and 545 KB).
`js/config.js` in the built tree is a plain, unminified copy: it is still the file
you edit per deployment. `frontend/src/` stays the file of record, and
`npm run build:min:check` reports a `dist/` that no longer matches it.

The build keeps `js/boot-guard.js` as a separate, unminified classic script, so
the startup-failure panel still works when the bundle does not. It also ships
`config-manifest.json`, which the backend uses to validate a deployed
`js/config.js`.

A release attaches the same tree automatically as `trac-frontend-<tag>.tar.gz`, so
you do not need Node.js on the server to use it: `tar -xzf trac-frontend-<tag>.tar.gz
-C /var/www/trac/report/` replaces the first two commands above. Build it yourself
only if your release predates the asset.

## 5. nginx

```bash
sudo cp deployment/nginx/trac-http.conf.example /etc/nginx/conf.d/trac-http.conf
sudo cp deployment/nginx/trac-site.conf.example /etc/nginx/sites-available/trac
sudo ln -s /etc/nginx/sites-available/trac /etc/nginx/sites-enabled/trac
sudo editor /etc/nginx/sites-available/trac     # replace every example.org
sudo nginx -t && sudo systemctl reload nginx
```

### Verify the install

```bash
tud doctor
```

It checks the database connection and fetches `TUD_FRONTEND_URL`, then verifies
the entry page, the entry script, `js/config.js` (every required key from
`config-manifest.json`), the served manifest and one locale file. Exits non-zero
on a real problem, so it can gate a release step.

The admin portal has the same check under **Admin Tools → Participant app**, and
the dashboard's **Needs attention** block shows it for super admins (cached for
five minutes). It needs the backend process to be able to reach
`TUD_FRONTEND_URL`; behind NAT or split DNS that can fail even though the app is
fine - the result then says *could not check* rather than *broken*, and is not
treated as a fault.

TLS certificates, after the DNS name resolves:

```bash
sudo apt install certbot python3-certbot-nginx
sudo certbot --nginx -d <host>
```

Certbot rewrites the `listen` lines; review them afterwards. On nginx 1.25.1 or
newer prefer `listen 443 ssl;` plus `http2 on;`, because the flag on the listen
line can be dropped by a rewrite.

### What the template already does, and why

- **Whitelist routing.** Only `/report/` and `/tud_backend/` are mapped; every
  other path is a 403, so dotfiles and stray files are unreachable by default.
- **Prefix stripping.** The three backend locations remove `/tud_backend` with a
  `rewrite` before proxying. The ASGI server sets `root_path` from
  `TUD_ROOTPATH`, so the app keeps generating prefixed links while routing on
  the unprefixed path. A plain `proxy_pass ... /;` is wrong here: in the
  `/admin` and `/docs` locations it strips those segments too.
- **No SPA fallback.** The app routes in `#/…`, so a missing asset is a real
  404 rather than a second copy of the app.
- **Production caching.** `Cache-Control: no-cache` plus ETag: a repeat visit
  revalidates and gets `304 Not Modified` instead of re-downloading ~150 KB.
  Do not copy a development server's `no-store` here.
- **Compression and HTTP/2** on text assets, which is what makes the
  module-per-file frontend tolerable on a mobile connection.
- **Rate limiting with 429**, not 503, and generous bursts. Sizing: a first
  page load is ~115 requests, so the static burst of 400 covers about three
  people behind one address. A classroom with ten participants on one NAT
  arrives as ~1,150 requests - raise the burst for that kind of study, or
  remove the limit from `/report/`.
- **A strict security header set**, repeated per location (a location that sets
  any `add_header` drops the inherited ones): `Content-Security-Policy`,
  `X-Frame-Options: DENY` for the app and `SAMEORIGIN` for the portal,
  `X-Content-Type-Options`, `Referrer-Policy: no-referrer`,
  `Permissions-Policy` denying camera/geolocation/microphone/payment and the
  rest, `Cross-Origin-Opener-Policy` and `Cross-Origin-Resource-Policy`, and
  `X-Permitted-Cross-Domain-Policies: none`.
- **HSTS**, one year, repeated in every location. The port-80 server redirects,
  so a deployment of this template is HTTPS-only by construction. Browsers
  remember it: while testing on a throwaway host, comment the lines out rather
  than leaving a half-configured deployment behind. `includeSubDomains` is
  deliberately absent.
- **TLS hardening**: TLS 1.2/1.3 only, an explicit AEAD-only TLS 1.2 suite list,
  session tickets off, and OCSP stapling.
- **`X-Robots-Tag: noindex`.** Study links are invitations; they should not end
  up in a search index.
- **`proxy_read_timeout 130s`**, just above gunicorn's own 120 s, so a slow
  export fails with the app's message rather than a bare nginx 504.

### Deliberately not enabled

- **`includeSubDomains` / HSTS preload.** Both extend a one-way promise beyond
  this host, and only the operator knows whether that is true.
- **`real_ip`** is commented out. Without it, a CDN or load balancer in front
  makes all participants share one address in the rate-limit zones.
- **OCSP stapling needs a resolver.** `ssl_stapling` is on, but nginx silently
  serves no staple until you uncomment `resolver` with your nameserver.

### Admin portal and API docs

`/tud_backend/admin` is protected only by the app's HTTP Basic Auth, and
`/tud_backend/docs` is not protected at all. The template rate-limits both, but
on a publically reachable host you should add one more layer outside this file:

- an IP allow-list (`allow` / `deny` in the admin location),
- client-certificate or proxy-level authentication, or
- nginx `auth_basic` in front of `/tud_backend/admin` and `/tud_backend/docs`.

The admin portal runs under a **strict** policy too: no inline event handler, no
`style="..."` attribute, and its page-specific inline `<script>` blocks carry a
per-response nonce. The app knows that nonce, so **the backend sends the admin
policy itself** and the nginx template deliberately adds none for
`/tud_backend/admin` - two policies would intersect, and the intersection has no
nonce. You can see the header with:

```bash
curl -sI -u <admin>:<password> https://<host>/tud_backend/admin | grep -i content-security-policy
```

The generated API docs are different: Swagger UI loads its CSS and JS from a CDN,
so `/tud_backend/docs` has its own location whose policy allows exactly
`cdn.jsdelivr.net` (plus the FastAPI favicon) and nothing else. If you do not
need interactive docs in production, replace that block's body with
`return 404;` - every release also ships `openapi.json` as an asset.

## 6. Verify

Run these against the deployed host. Each answers a question that cannot be
answered from the repository.

```bash
# The app, its compression and its cache policy
curl -sI -H 'Accept-Encoding: gzip' https://<host>/report/js/main.js | grep -iE 'content-encoding|cache-control|etag'
curl -sI https://<host>/report/js/nonexistent.js | head -1        # 404, not 200
# HTTP/2, and a revalidation that must be a 304
curl -so /dev/null -w '%{http_version}\n' https://<host>/report/index.html
ETAG=$(curl -sI https://<host>/report/js/main.js | awk -F': ' 'tolower($1)=="etag"{print $2}' | tr -d '\r')
curl -so /dev/null -w '%{http_code}\n' -H "If-None-Match: $ETAG" https://<host>/report/js/main.js
# The hardened header set, and that HSTS is present on every location
curl -sI https://<host>/report/js/main.js | grep -iE 'strict-transport|content-security|x-frame|permissions-policy'
curl -sI https://<host>/tud_backend/api/health | grep -i strict-transport
# The API is reachable and the prefix is preserved
curl -s https://<host>/tud_backend/api/health
# Readiness, which must fail with 503 while the database is down
curl -s -o /dev/null -w '%{http_code}\n' https://<host>/tud_backend/api/ready
```

Use `/tud_backend/api/health` for a liveness check (process only, never fails
because of the database) and `/tud_backend/api/ready` for anything that should
take the instance out of service (it answers `503` when PostgreSQL is
unreachable).

The frontend's own deployment check does the rest, including that the app finds
its locale files where it is mounted:

```bash
cd frontend && PLAYWRIGHT_BASE_URL=https://<host>/report/ npx playwright test tests/e2e/deployment.spec.js
```

## 7. Backups

Take a `pg_dump` before every release that ships a migration. Migrations are
forward-only and additive from the 1.0 baseline on, so a rollback means
redeploying the previous release, which only works while the schema stayed
additive - or restoring a database backup.

A `pg_dump` alone is **not** a restorable backup of a proxy study. The child's
name and the family deadline are sealed with `TUD_FIELD_ENCRYPTION_KEYS`; the
database (and the runtime-config export, which deliberately carries ciphertext)
is unreadable without the key that wrote it. Store the key set separately from
the database, and keep every key that was ever used, because the first key
encrypts while all configured keys decrypt. Losing the keys is unrecoverable.

After `tud db upgrade`, confirm the deployment is really serving the schema:
`/api/ready` returns `503` while the database revision differs from the release.

### Optional data retention

UX signals (`save_ux_events`) and browser/device snapshots
(`save_browser_identification`) are opt-in and are not research data. Delete
them by age, either per study in the admin UI (**Delete optional data**) or
server-wide with the CLI:

```bash
cd /opt/tud-backend/backend
sudo -u tuduser .venv/bin/tud data purge --datasets ux_events,client_info --days 90 --dry-run
sudo -u tuduser .venv/bin/tud data purge --datasets ux_events,client_info --days 90
```

`--days` defaults to `TUD_UX_EVENT_RETENTION_DAYS` (90). `--study <name_short>`
limits the run, and `--dry-run` only reports counts. Diary data, consent and
participant records are never touched.

To run it daily, install the bundled timer (edit the retention window in the
service unit if the institute's policy differs):

```bash
sudo cp deployment/trac_timeuse_retention.service.template /etc/systemd/system/trac_timeuse_retention.service
sudo cp deployment/trac_timeuse_retention.timer.template /etc/systemd/system/trac_timeuse_retention.timer
sudo systemctl daemon-reload
sudo systemctl enable --now trac_timeuse_retention.timer
systemctl list-timers trac_timeuse_retention.timer
```

Clearing browser snapshots is durable only while `save_browser_identification`
is off: the client posts on every load, so a returning participant stores a
fresh snapshot. Disable the collection flag in the study's runtime settings
first if the deletion should be permanent.

## 8. Updating a deployment

### One-time change: the root path is now owned by the server

**Do this before the regular update below** when the deployment predates this
release. A new nginx works with the old backend, but an old nginx with the new
backend answers 404 on every API and admin route; the backend therefore must
not be restarted with the new release until nginx strips the prefix.

Older releases passed `TUD_ROOTPATH` to `FastAPI(root_path=...)`, which FastAPI
0.165 deprecated, and the nginx template forwarded `/tud_backend/...` to the
backend unchanged. In the current release the ASGI server owns the root path:
gunicorn sets it from `TUD_ROOTPATH` (through
`deployment/gunicorn_conf.py` and `TracUvicornWorker`) and **nginx must strip
the prefix** before forwarding. Both sides must be updated together.

**1. gunicorn config** — update the `gunicorn_conf.py` that your unit passes with
`-c`. Where that file lives depends on how the backend was installed:

- **From a git checkout:** the shipped unit points at
  `/opt/tud-backend/deployment/gunicorn_conf.py`, so checking out the release
  updates it.
- **From a wheel:** `deployment/` is not part of the wheel, so this file is one
  you copied yourself. Replace that copy with the one from the new release's
  source archive.

In either case, replace the worker class:

```python
from trac_timeuse.gunicorn_worker import TracUvicornWorker

worker_class = TracUvicornWorker      # was: "uvicorn.workers.UvicornWorker"
```

The value comes from `TUD_ROOTPATH` in the process environment, i.e. the
`EnvironmentFile` your systemd unit already loads. `ExecStart` does not change.
The worker needs the `uvicorn-worker` package, which is a runtime dependency of
the release, so update the installation itself as well (see **Regular update**
below).

**2. nginx** — in every location that proxies to the backend, strip only the
deployment prefix. Do not use `proxy_pass http://tud_backend/;`: in the
`/tud_backend/admin` and `/tud_backend/docs` locations that also removes
`/admin` and `/docs`, and those pages break. `proxy_pass` must also carry **no
URI part** — `http://127.0.0.1:8000`, not `http://127.0.0.1:8000/tud_backend`.

```nginx
location /tud_backend/admin {
    rewrite ^/tud_backend(/.*)$ $1 break;
    proxy_pass http://tud_backend;
    ...
}

location /tud_backend/docs {
    rewrite ^/tud_backend(/.*)$ $1 break;
    proxy_pass http://tud_backend;
    ...
}

location /tud_backend/ {
    rewrite ^/tud_backend(/.*)$ $1 break;
    proxy_pass http://tud_backend;
    ...
}
```

`http://tud_backend` is the upstream name defined in
`deployment/nginx/trac-http.conf.example`; if you did not install that file
(`/etc/nginx/conf.d/trac-http.conf`), nginx rejects the name with *no host
found* — write `proxy_pass http://127.0.0.1:8000;` instead, again without a
path.

The comment in the shipped template (`deployment/nginx/trac-site.conf.example`)
says the same; copy the three blocks from there. Any other reverse proxy must
strip the prefix too (in Traefik that is a `StripPrefix` middleware).

Keep one spelling in all three places: the nginx locations **and** their
`rewrite` pattern, `TUD_ROOTPATH`, and the frontend's `apiBaseUrl`. Mixing
`/tud-backend` in one and `/tud_backend` in another produces 404s from the app,
not an nginx error. If you switch spelling, restart the backend afterwards —
`TUD_ROOTPATH` is read at process start.

**If the admin page answers a JSON body such as `{"detail":"Not Found"}`,** the
app is reachable but received the wrong path. That is what a `proxy_pass` with a
URI part, or a `rewrite` that never fired, looks like:

- `proxy_pass http://127.0.0.1:8000/tud_backend;` replaces the matched location
  prefix, so `/tud_backend/admin` reaches the app as `/tud_backend` and
  `/tud_backend/api/health` as `/tud_backendapi/health`.
- A `rewrite ^/tud_backend...` never matches a `/tud-backend/...` URL, which
  leaves the same broken `proxy_pass` in charge.

Check which side is at fault: `curl -s http://127.0.0.1:8000/api/health` answers
`200` on a healthy backend, so a JSON `Not Found` from the public URL is the
proxy's doing. A `403` from nginx instead means the location never matched (wrong
spelling). The `data-root-path` check under step 3 then confirms the root path
the app is using.

**3. Order** — apply and reload the nginx change first, then continue with the
regular update and restart the backend:

```bash
sudo editor /etc/nginx/sites-available/trac   # add the three rewrites
sudo nginx -t && sudo systemctl reload nginx
# only now update the release (Regular update below) and restart the backend
```

Check after the restart:

```bash
curl -s https://<host>/tud_backend/api/health
curl -sI -u <admin>:<password> https://<host>/tud_backend/admin | head -1
curl -s -u <admin>:<password> https://<host>/tud_backend/admin \
  | grep -o 'data-root-path="[^"]*"'      # data-root-path="/tud_backend"
# Which root path the process itself is using (no proxy, no auth):
curl -s http://127.0.0.1:8000/openapi.json \
  | python3 -c "import json,sys; print(json.load(sys.stdin).get('servers'))"
# [{'url': '/tud_backend'}]  the app uses that prefix
# None                       no root path is set (worker change not applied)
```

If the last command prints `data-root-path=""`, nginx is still forwarding the
prefix and uvicorn is not stripping it (or `TUD_ROOTPATH` is not in the backend
environment).

### Regular update

**From a git checkout:**

```bash
cd /opt/tud-backend
sudo -u tuduser git fetch && sudo -u tuduser git checkout <tag>
cd backend && sudo -u tuduser uv sync --no-dev
sudo -u tuduser .venv/bin/tud db upgrade
sudo systemctl restart trac_timeuse
sudo cp -r ../frontend/src/. /var/www/trac/report/     # frontend, if changed
```

**From a release wheel:**

```bash
cd /opt/tud-backend/backend
sudo -u tuduser uv pip install --upgrade /path/to/trac_timeuse-<version>-py3-none-any.whl
# Before restarting, refresh the deployment files you maintain from the release
# source archive: gunicorn_conf.py (if the unit uses a copy), nginx templates,
# and the unit template.
sudo -u tuduser .venv/bin/tud db upgrade
sudo systemctl restart trac_timeuse
sudo cp -r <release-source>/frontend/src/. /var/www/trac/report/   # if changed
```

The browser revalidates every file, so a participant with an open tab picks up
the new version on the next page load; there is no service-worker cache to
invalidate.

## A note on other web servers

These templates are nginx because that is what the development and CI setups
use. Apache and Caddy can serve TRAC just as well; the equivalent settings are
`deflate`/`encode` for compression, `LimitRequestBody` for request size, and the
same security headers. If your operations team prefers something else, translate
this file rather than fighting the templates.
