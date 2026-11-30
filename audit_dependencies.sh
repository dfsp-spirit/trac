#!/usr/bin/env bash
#
# Dependency vulnerability gate.
#
# Two dependency sets are checked, because they are attacked differently:
#
#   backend/   Packages that end up on the deployment server, audited from
#              uv.lock against the OSV advisory database. `uv audit` exits
#              non-zero when an advisory affects a locked version, so no
#              wrapper logic is needed - it is the gate.
#   frontend/  The browser receives hand-written ES modules, so nothing in
#              package.json is served to a participant; those packages are test
#              and lint tooling. Only high/critical findings block, since a
#              moderate advisory in a test runner is not a release blocker.
#
# Run from anywhere: ./audit_dependencies.sh
#
# When a finding cannot be fixed yet (no release, or blocked by a pin), add one
# of its advisory IDs to extra_arguments below with the reason and a date to
# revisit. One identifier is enough to silence an advisory - the same issue is
# listed as CVE, GHSA and PYSEC, and uv reports the unused ones as unmatched.
# Prefer upgrading.
#
# The release checklist in README_DEVELOPMENT.md runs this before tagging.

set -uo pipefail

cd "$(dirname "$0")"

extra_arguments=()
# Example, deliberately commented out so the list cannot silently grow:
# extra_arguments+=(--ignore GHSA-aaaa-bbbb-cccc --ignore PYSEC-2026-0000)
#     starlette 1.4.0, fixed in 1.6.0 which needs a FastAPI release we cannot
#     take before the pilot; the only affected path is behind the admin login.
#     Revisit after 2026-12-31.

status=0

echo "== backend: packages installed on the server (uv.lock, OSV) =="
( cd backend && uv audit --locked "${extra_arguments[@]}" ) || status=1

echo
echo "== frontend: test and lint tooling (package-lock.json, npm) =="
( cd frontend && npm audit --audit-level=high ) || status=1

echo
if [ "$status" -eq 0 ]; then
    echo "No unhandled vulnerabilities in either dependency set."
else
    echo "A dependency has a known vulnerability: upgrade it, or record the reason in"
    echo "extra_arguments at the top of this script."
fi

exit "$status"
