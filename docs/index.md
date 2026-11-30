# TRAC Documentation

TRAC is a web-based data collection tool for time-use research: participants
report what they did during one or more days by selecting activities and placing
them on a timeline.

This page is the map. Everything is plain Markdown in the
[repository](https://github.com/dfsp-spirit/trac), so each page reads the same
here and on GitHub.

## I want to…

| Goal | Read |
|---|---|
| **Deploy TRAC** — database, backend, web server, TLS | [Main README — Installation](https://github.com/dfsp-spirit/trac#installation-instructions) |
| **Harden and tune a deployment** — CORS, compression, HTTP/2, caching, rate limits | [Main README — Security](https://github.com/dfsp-spirit/trac#security) and [Delivery settings](https://github.com/dfsp-spirit/trac#delivery-settings-compression-http2-caching-rate-limits) |
| **Design a study** — `studies_config.json`, activities, day labels, external tasks, proxy studies | [How to Create a Study](../README_CREATE_STUDY.md) |
| **Extract collected data into another system** | [Backup and extraction API](backup-api.md) |
| **Look up an HTTP endpoint** | the running backend at `<TUD_ROOTPATH>/docs`, or the `openapi.json` attached to a release |
| **Rely on the API or an export from another system** | [API and format contracts](api-contracts.md) — what is stable, how formats are versioned, how a change is made |
| **Contribute** — local stack, test suites, release process | [Developer documentation](../README_DEVELOPMENT.md) |

## Architecture notes

The per-domain notes below describe how each layer is put together and why. They
are written for contributors and for the AI developer agents that work on this
repository; the user-facing guides above assume none of it.

- [Frontend](agents/frontend.md) — the participant app: stage machine, diary
  timeline, configuration, locales, browser support
- [Backend](agents/backend.md) — FastAPI application, admin portal, auth,
  exports, background concerns
- [Database](agents/database.md) — schema, migrations, explicit study import,
  data constraints
- [Testing & Environment](agents/testing.md) — test suites, CI pipelines, the
  local nginx stack

## Conventions

- The **main README** is the deployer's entry point and the GitHub landing page.
  Installation-critical content lives there, not here.
- Every guide is Markdown in this repository and is published from here; there is
  no separate source of truth.
- Configuration references describe the format as the parser accepts it
  (`backend/src/o_timeusediary_backend/parsers/`). If a field is accepted only for
  compatibility with older files, the guide says so.
