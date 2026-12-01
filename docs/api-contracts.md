# API and format contracts

This page says what other systems may rely on, and what may change without
notice. It exists because TRAC is deployed by other institutes and fed into other
pipelines: a study team builds an R or pandas script against an export once and
runs it for the lifetime of the study.

## What is public

| Surface | Stability |
|---|---|
| **Participant API** — `/api/studies/{study}/participants/{pid}/…`, `/api/health`, `/api/ready`, `/api/listed_public_studies`, `/api/messages`, `/api/studies/{study}/activities-config`, `/api/studies/{study}/study-config` | Public. The participant frontend is one client of it; nothing else may break it between releases. |
| **Admin API** — `/api/admin/…` (JSON), including the extraction endpoints | Public. Used by scripts and by the backup/extraction integration. |
| **Admin HTML pages** — `/admin/…` | Not a contract. Rendered for humans; markup, class names and form field names change freely. Script against the JSON API. |
| **Generated docs** — `/docs`, `/openapi.json` | Generated from the running backend, so they always describe that instance. |
| **Static frontend** — `/report/…` file names and paths | Not a contract. Deploy the directory; do not link into it from other systems apart from an invitation link's `?study=`/`?pid=` query. |
| **Extraction API** — `/api/admin/{studies,participants,activities}` | Public, with its own page: [Backup and extraction API](backup-api.md). The read-only account contract is part of it. |

Everything else is internal: `/api/…` paths not listed above, `/static/…`,
`/favicon.ico`, and the header names the frontend uses internally.

`/api/health` answers for the process only. `/api/ready` answers for the whole
service: it returns `503` when the database is unreachable **or** when the
database's Alembic revision differs from the one this release ships, so a
forgotten `tud db upgrade` is visible to a monitor instead of surfacing as 500s
on the first request that touches a new column.

## How changes are allowed

`/api` carries **no version segment**. The paths and their schemas are the
interface, so:

- **Additive changes are always allowed** — a new endpoint, a new *optional*
  parameter, a new field in a response. Clients must ignore fields they do not
  know.
- **Removing or renaming a field, changing a type, or making an optional
  parameter required is a breaking change.** It needs a new path (for example
  `/api/admin/activities/v2`) or, before 1.0, a coordinated change in the one
  client that ships with the server.
- **Deprecation** runs for at least one release: the old shape keeps working, the
  docs mark it deprecated, and the new one is documented next to it.
- **Behaviour changes that a client can observe** (status codes, error `code`
  values such as `study_unavailable`, `overlap.limit_reached`) follow the same
  rule as fields.

`backend/tests/snapshots/openapi-contract.json` records the observable API:
every path with its methods, operation ids, success and error status codes, and
the required fields, property names and JSON types of every request and response
schema. `backend/tests/unit/test_openapi_contract.py` fails when the running app
disagrees with it, so a rename cannot slip through unnoticed. After an
intentional change:

```bash
cd backend
TUD_UPDATE_OPENAPI_CONTRACT=1 uv run pytest tests/unit/test_openapi_contract.py
```

and commit the snapshot with the code change — that diff is the review.

## Format versions

Three independent formats carry a schema version (details and the reading policy
live in `backend/src/trac_timeuse/formats.py`):

| Format | Constant | Where it appears |
|---|---|---|
| `studies_config` | `STUDIES_CONFIG_SCHEMA_VERSION` (1) | `studies_config.json`, the re-importable part of the runtime-config export |
| activities file | `ACTIVITIES_SCHEMA_VERSION` (3) | `activities_*.json`, the activities blob |
| data export | `EXPORT_SCHEMA_VERSION` (1) | JSON envelope (`metadata.schema_version`) and the `X-Export-Schema-Version` header for CSV/TSV |

The reading policy is the same for all three:

- absent → treated as version 1 (files written before versioning still work),
- equal to the supported version → parsed,
- lower, with a reader for the old shape → parsed,
- **higher → rejected** with a message naming both versions. A newer file is
  never parsed silently, because the readers ignore unknown fields and would
  drop data without a trace.

The writing policy: always emit the key, even at version 1.

A version bump is the *last* resort. A format that only gained optional fields
does not need one, because additions are allowed by construction.

## The analysis exports

`/api/admin/export/{study}/activities` (CSV or JSON) and
`/api/admin/export/{study}/participants` (CSV or JSON) are what a study team analyses.
Within one `EXPORT_SCHEMA_VERSION`:

- **columns may be added**, never removed or renamed for a given study
  configuration, and they are always appended in a stable order (`export_csv`
  sorts field names),
- new columns are nullable or empty for existing rows,
- **some columns depend on the study's settings.** A study that requires
  consent carries `study_requires_consent`, `participant_consent_*`; a study
  that allows skipping carries the `participant_skip*` columns; a study that
  collects browser identification carries the `client_*` columns. Turning such a
  setting off removes those columns from that study's future exports. That is a
  study-configuration change, not a format change — scripts must not assume a
  fixed header across studies, or across a setting change within one study.

Since the participant identity split (migration 0030), the participant and
activity exports and the extraction API always carry both
`participant_id` (the app key / alias) and `supplied_participant_id` (the id
from study setup). Under `as_supplied` the two values are equal; the columns do
not depend on the study's policy, because a conditional shape would break every
analysis script.

Proxy studies add `participant_role` (`parent` / `child` / `self`) to both
exports, and the participant export also carries `proxy_participant_id` (the
parent of a child row, empty for parents and self-report studies). Consent and
instructions are family-level, so a child row reports the value stored on its
parent.

`backend/tests/integration/test_export_columns_are_stable.py` pins the exact
column lists of both exports and of the extraction API's activity table. A
failure there is a breaking change for every existing analysis script: extend the
pinned list in the same commit that adds a column, and reconsider the schema
version if anything had to be renamed.

## Delimited-text downloads

Two audiences read the same CSV writer, and they need different bytes:

- **Admin downloads** (activity export, participant export, token and invitation
  lists) are opened in a spreadsheet. They start with a UTF-8 byte order mark so
  Excel detects the encoding; without it Excel guesses the system code page and
  renders `Draußen` as `DrauÃŸen`. They use `,` as the delimiter, which is what R,
  pandas and the international convention expect; a German Excel needs
  *Data → Text to Columns* once, or use the `tsv` variant where it is offered.
- **The extraction API** (`GET /api/admin/activities` and friends with
  `format=csv`) is read by a script, so it carries **no** BOM: Python's
  `csv.DictReader(open(..., encoding="utf-8"))` would otherwise see the mark as
  part of the first column name.

Column order in these files is stable (fields are sorted by name), so positional
readers keep working, and the export schema version travels in a response header
because a comment line would break both `csv.reader` and Excel.

## Version identity

The version reported by `/api/health` and `/api/ready`, by the API document, and
by the participant app must be the same number. `backend/tests/unit/test_version_consistency.py`
enforces the two hand-maintained copies and, when the release is tagged, the tag
itself.

## Related

- [Backup and extraction API](backup-api.md) — the read-only extraction contract
  in full.
- [How to Create a Study](../README_CREATE_STUDY.md) — the configuration formats
  described field by field.
- [Deployment runbook](../deployment/README.md) — the server side of the same
  contracts (TLS, headers, timeouts).
