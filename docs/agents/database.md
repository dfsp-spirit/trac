# Database Agent Documentation

## Stack
- PostgreSQL persistence layer.
- SQLModel/SQLAlchemy ORM models in `backend/src/trac_timeuse/models.py`.
- Schema helper scripts in `database/`.

## Backend portability (the DBMS matrix must stay green)
- The manual DBMS matrix workflow runs the integration suite against
  PostgreSQL, MariaDB and SQL Server. Write portable SQLAlchemy, not
  PostgreSQL SQL.
- **Boolean predicates:** compare with `== false()` / `== true()`, not
  `.is_(False)`. `.is_()` renders `IS 0` where the backend has no native
  boolean type (SQL Server), which is a syntax error there.
  `backend/tests/unit/test_sql_portability_guards.py` fails on that shape, so the
  regular unit suite catches it without the manual matrix.
- **Read order is stated, never inherited.** Add `order_by(...)` to every query
  whose row order reaches a response or a test; an unordered `SELECT` returns
  different orders on different backends.

## Seeding / Hydration
- Study config source: `backend/studies_config.json`.
- Activity source files: `backend/activities_*.json`.
- Study rows are created only by an explicit import (`tud studies import`, or
  the admin import endpoints). Backend startup is API-only: it validates the
  configuration and applies nothing, so a stale database is never silently
  updated at boot.
- An import is idempotent for a study that already exists: it fills in what the
  config defines (texts, day groups, day-label names, the activity catalogue,
  external tasks, the configured participants) and applies a corrected display
  name. It never deletes participants or logged activities.

## Frequency options in the activities file
- Activities that happen less often than weekly offer "how often" answers
  (`frequency_options` on the stored row, `frequency_options` in the i18n
  tables). The keys are the same in every language of a study; only the labels
  are translated, and `studies_config` import refuses a mismatch.
- **The list is written once per file** under a top-level
  `frequency_option_sets` map, and an activity names the list:
  `"frequency": "less_than_weekly"`. Repeating the same block on every activity
  was the error-prone version: `activities_newui_main*.json` carried the
  identical three options on three activities.
- `parsers/activities_config.py` resolves the name into the activity's options
  while the file is parsed, so hydration, `/activities-config`, the export and
  `api_deps/frequency.py` keep seeing a plain `frequency_options` list - the
  reference never leaves the parser.
- An unknown set name fails the parse with the activity's name and code, and a
  key that is still written inline under an activity is refused by name instead
  of being ignored. Both are startup/import errors, not a quietly missing
  dropdown.
- `ACTIVITIES_SCHEMA_VERSION` is 2. A version 1 file without frequency data
  still means exactly what it did, so the readable floor stays at 1.

## Participant-observation flags in the study config
- `save_browser_identification` (device snapshot, per participant) and
  `save_ux_events` (unlinked usability signals: refused saves, dead-end
  searches, app-help searches with whether anything matched, client errors) are
  both **opt-in and off by default**. A study that
  wants them sets them in its entry in `studies_config.json`; re-importing the
  config applies the flag to an existing study (`create_config_file_studies_in_database`
  syncs it).
- `save_ux_events` writes to `ux_events` (migration 0016), which carries no
  participant id: study, random per-load id, event name, timestamps, language,
  app version and a bounded JSON `props`. Read it through `/admin/ux-signals`,
  never through a join to `activities`. The retention purge
  (`tud ux-events purge`) filters on `received_at` alone, which is why that
  column has its own index (0027) - the study-first indexes cannot serve it.
- Both flags are observation of participants, so they belong in the study's
  consent text. Suggested sentence for a consent-requiring study: *"To improve
  the diary, the app records anonymous usage signals (for example which
  validation message appeared, or that a search found nothing). These signals
  are not linked to your answers."*

## Participant identity (migration 0030)
- `studies.participant_id_policy` is `alias` (new default) or `as_supplied`;
  the CHECK keeps it to those two values. `study_participants.supplied_participant_id`
  stores the id from study setup and is NULL for open studies.
- A plain index (`ix_study_participants_supplied`) serves lookups; it is **not**
  a UNIQUE constraint, because SQL Server permits only one NULL in a unique
  constraint and every open-study row has no supplied id. The importers enforce
  uniqueness within a study.
- Migration 0030 backfills existing rows: a closed study's `participant_id` was
  the supplied id, so it becomes `as_supplied` and the value is copied into
  `supplied_participant_id`. An open study stays on the default `alias` with a
  NULL supplied id, because its participant ids were always browser-generated
  app keys and `as_supplied` is refused for open studies. Without the closed-study
  copy, every existing invitation link would stop working.
- The policy is immutable once a study has participants (`participant_identity.ensure_policy_can_change`);
  no migration or endpoint changes it. A manual database edit would also have
  to re-encrypt AAD-bound ciphertext.

## Participant sessions (migration 0024)
- `participant_sessions` backs the opt-in inactivity timeout. One row per
  browser session: `study_id` (FK, `ON DELETE CASCADE`), the study-scoped
  `participant_id`, a SHA-256 `token_hash` (unique), `created_at`,
  `last_seen_at`, and nullable `ended_at`. The raw cookie token is never stored.
- The table deliberately keys on `study_id` + the string participant id rather
  than `study_participants.id`: an open study creates a session before the first
  diary write materialises the association row.
- `study_cleanup.delete_study_data` and the participant deletion/reset endpoints
  delete sessions explicitly as well as relying on the FK, matching the existing
  pattern for SQLite test runs without FK enforcement.
- The old `studies.inactivity_timeout_stress_time_left` column was dropped by
  migration `0032`; the 1.0 baseline moved to that revision so the column is gone
  from the schema that ships.
- `study_participants.consent_text_revision` (migration `0031`) stores a hash of
  the consent text at the moment consent was given. It is set by the consent
  endpoint and exported beside the other consent columns.

## Migration Guardrail
- **The 1.0 baseline is `0032_drop_stress_time_left`.** Everything up to
  and including it shaped a schema nobody had deployed, so a few of those
  `upgrade()` functions still drop a table or a column (`0010`, `0028`, `0032`),
  add and then drop one (`0013`/`0014`), or rely on "there is no production data
  yet" (`0013`). That period ends with the first pilot import.
- **From the baseline on, `upgrade()` is additive.** Add columns nullable or with
  a server default, backfill in a separate migration, and drop the old column in
  a later release. `backend/tests/unit/test_migration_policy.py` reads the
  revision files and fails on `drop_column`, `drop_table`, `rename_table` or
  `rename_column` in any `upgrade()` after the baseline, and on a second head or
  an unreachable revision. Changing that policy is a deliberate edit to that
  test, not an accident in a migration.
- **Data invariants live in the database too.** The parser and the endpoints
  validate the study time grid (`time_step_minutes` in 5/10/15/20/30/60,
  `min_duration_minutes` a multiple of it and ≤ 1440), the day window
  (`day_start_minutes` 0–1439), activity duration and overlap, proxy self-links
  and report mode; 0027 repeats the first two and the skip state
  (`skip_reason_code` only with `skipped_at`) as CHECK constraints. A new
  invariant that matters for correctness belongs in the model and in a
  migration, not only in one endpoint.
- **Deleting a study is explicit.** `study_cleanup.delete_study_data` deletes
  every table that has a `study_id` column, including the ones whose foreign key
  also cascades, because SQLite test runs do not enforce foreign keys.
  `backend/tests/unit/test_study_cleanup.py` derives its table list from the
  SQLAlchemy metadata, so a new study-scoped table fails it until the cleanup
  deletes it.
- Existing studies keyed by `name_short` are not auto-synchronized from JSON edits.
- Non-trivial changes require explicit migration/admin intervention.
- **Forward-only**: migrations only go forwards. `downgrade()` bodies are not a
  supported operation (most drop columns, so the data is gone anyway; 0004 cannot
  reverse its type change). Rolling back a release means redeploying the previous
  release - which only works while migrations stay additive - or restoring a backup.
- **Additive for the deployed code**: add columns as nullable or with a server
  default, never drop/rename a column in the same release that stops using it, and
  change data in its own step. The contract migration (dropping the old column)
  comes a release later.
- Every model change needs a migration in the same commit; `models.py` and
  `alembic/versions/` drifting apart is caught by `alembic check` in CI, because
  the integration tests build their schema with `create_all()` and never run the
  migrations.
- Validate schema work with `./test_backend_migrations.sh` (starts a throwaway
  database, or uses `TUD_MIGRATION_TEST_DATABASE_URL`). It upgrades a database from
  every revision to head with data present, adopts a pre-Alembic database with
  `stamp`, and checks the drift. MariaDB/MSSQL are covered by the same test on
  demand (`gh workflow run migrations.yml -f run_dbms_matrix=true`) - their drivers
  are not part of the package, so the workflow installs them.
- The `tud db` CLI only offers `db upgrade` (and `db current`); there is no
  `db downgrade`. The Alembic CLI cannot be used directly either, because
  `alembic.ini` ships no URL - the URL is injected from `TUD_DATABASE_URL` in
  `database._alembic_config()`.
- A new **column on a table that already existed at 0003** also belongs in
  `COLUMNS_ADDED_AFTER_0003` in `tests/migrations/test_forward_only.py`. The
  pre-Alembic adoption test builds the current schema with `create_all()` and
  then drops everything later revisions added; an unlisted column survives, and
  the `ADD COLUMN` that re-adds it fails with "already exists". Tables added
  later go in `TABLES_ADDED_AFTER_0003` (see the banner section).

## Banner messages (migration 0022)
- `server_message` holds the single server-wide banner and has **no
  autoincrement**: `id` is fixed at 1, so "one server message" is enforced by the
  primary key (a unique index on a nullable column would not). Never insert a
  second row; `messages.get_server_message` uses `session.get(..., 1)`.
- `study_messages` is one row per study (unique `study_id`, `ON DELETE CASCADE`
  in the schema). `study_cleanup.delete_study_data` deletes it explicitly as
  well, so SQLite test runs without FK enforcement behave the same.
- Both tables are **additive** and belong in `TABLES_ADDED_AFTER_0003` in
  `tests/migrations/test_forward_only.py`; the pre-Alembic adoption test drops
  them to simulate an old database before stamping.

## Server-wide settings (migration 0035)
- `server_settings` is the other singleton row (`id = 1`, no autoincrement) and
  holds values a super admin may change at runtime, currently `imprint_url`,
  `privacy_url` and `support_contact`. Never insert a second row.
- `server_settings.effective_legal_links` / `effective_support_contact` own the
  resolution rule: while no row exists the environment (`TUD_IMPRINT_URL` /
  `TUD_PRIVACY_URL` / `TUD_SUPPORT_CONTACT`) supplies the defaults; once a row
  exists it is authoritative, and a `NULL` column means "not configured" (the
  environment does not come back).
- The table is **additive** and belongs in `TABLES_ADDED_AFTER_0003`.

