# TRAC -- AI System Instructions

TRAC (Time-use Research Activity Collector) is a research application for capturing structured time-use diaries.

## 1. High-Level Architecture
- **Frontend (`frontend/src/`)**: Pure, vanilla ES-module client (no SPA framework or bundler). Deployed as static files; its per-deployment settings live in `frontend/src/js/config.js`, which points to the backend API. An optional, out-of-band minified build (`frontend/tools/build-minified.mjs`) writes `frontend/dist/` for hosts that cannot serve ~115 module requests; it never changes `src/` and is never part of the delivery path.
- **Backend (`backend/`)**: FastAPI/Python app managed with `uv`. Serves the REST API and the template-based Admin portal.
- **Database (`database/`)**: PostgreSQL schema mapped via SQLModel and managed via Alembic migrations. Preferred flow is explicit `tud db upgrade` and optional explicit `tud studies import`; backend startup is API-only and does not perform schema/data bootstrap.

---

## 2. Specialized Developer Agent Guidance

To minimize token usage and keep contexts separated, we divide development tasks among specialized **AI Developer Agents**. All agents must read and adhere to their respective rules and skills.

- **Central Agent Directory**: Read [agents.md](../agents.md) for details on role scopes.
- **Agent Documentation**: Use `docs/agents/` for architecture and operational background by domain.
- **Specialized Skills Directories**:
  - **Frontend Development**: Consult [Frontend Skill](../skills/frontend/SKILL.md).
  - **Backend API & Administration**: Consult [Backend Skill](../skills/backend/SKILL.md).
  - **Database Architecture**: Consult [Database Skill](../skills/database/SKILL.md).
  - **QA & CI Environments**: Consult [Testing Orchestration Skill](../skills/testing/SKILL.md).
  - **Direct Test Execution**: Use [Run Backend Unit Tests Skill](../skills/run-backend-unit-tests/SKILL.md), [Run Backend Integration Tests Skill](../skills/run-backend-integration-tests/SKILL.md), and [Run Frontend E2E Tests Skill](../skills/run-frontend-e2e-tests/SKILL.md).
