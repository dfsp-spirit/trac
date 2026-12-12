"""One version number, several surfaces.

The backend version appears in five places a user or a script may read: the
package (`trac_timeuse.__version__`), the participant frontend
(`APP_VERSION`), the API document (`info.version`, generated from the package),
the footer of every admin page, and the release itself (a git tag, and
`CITATION.cff` when it is filled in).

A mismatch ships quietly: ``/api/health`` would report one number while the
browser runs another build, and a bug report would name the wrong release. This
test makes the two hand-maintained copies agree, and checks the tag at release
time only (a checkout without tags is normal).
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_ROOT.parent
APP_INFO_JS = REPO_ROOT / "frontend" / "src" / "js" / "domain" / "appInfo.js"
CITATION_CFF = REPO_ROOT / "CITATION.cff"


def _backend_version() -> str:
    from trac_timeuse import __version__

    return __version__


def _frontend_version() -> str:
    source = APP_INFO_JS.read_text(encoding="utf-8")
    match = re.search(r"APP_VERSION\s*=\s*'([^']+)'", source)
    assert match, f"no APP_VERSION found in {APP_INFO_JS}"
    return match.group(1)


def test_backend_and_frontend_versions_match():
    assert _frontend_version() == _backend_version(), (
        "frontend/src/js/domain/appInfo.js and "
        "backend/src/trac_timeuse/__init__.py disagree; a release "
        "bumps both (see README_DEVELOPMENT.md, 'How to make a Release')"
    )


_RELEASE_VERSION_PATTERN = r"\d+\.\d+\.\d+(?:(?:a|b|rc)\.?\d+)?"


def test_the_version_is_a_release_or_a_release_candidate():
    """No local or development segment ever reaches a published build.

    A release candidate is versioned rather than only tagged, so that
    ``/api/health``, the admin footer and UX feedback name the build under test
    instead of the final release it precedes. PEP 440 orders it below the
    final version, so pip never prefers it.
    """
    version = _backend_version()
    assert re.fullmatch(_RELEASE_VERSION_PATTERN, version), (
        "expected MAJOR.MINOR.PATCH or MAJOR.MINOR.PATCHrcN, got "
        f"{version!r}"
    )


def test_the_api_document_reports_the_package_version():
    from trac_timeuse.api import app

    assert app.openapi()["info"]["version"] == _backend_version()


def test_the_admin_footer_reports_the_package_version():
    """Admins read the running release off every shared admin page."""
    from types import SimpleNamespace

    from trac_timeuse import api

    request = SimpleNamespace(scope={"root_path": ""})
    page = api.templates.env.get_template("admin_base.html").render(request=request)
    assert f"TRAC version {_backend_version()}" in page


def test_citation_version_matches_when_it_is_set():
    """``CITATION.cff`` may leave ``version`` out; once filled in it must agree."""
    source = CITATION_CFF.read_text(encoding="utf-8")
    match = re.search(r"^version:\s*\"?'?([0-9][^\"'\n]*)'?\"?\s*$", source, re.MULTILINE)
    if not match:
        pytest.skip("CITATION.cff does not declare a version yet")
    assert match.group(1).strip() == _backend_version()


def test_the_git_tag_matches_when_the_head_is_tagged():
    """Catches a tag pushed without the version bump in the same commit."""
    try:
        tag = subprocess.run(
            ["git", "describe", "--tags", "--exact-match", "HEAD"],
            cwd=REPO_ROOT,
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):  # pragma: no cover - no git
        pytest.skip("git is not available")
    if tag.returncode != 0:
        pytest.skip("HEAD is not tagged (normal outside a release)")
    assert tag.stdout.strip().lstrip("v") == _backend_version(), (
        f"HEAD is tagged {tag.stdout.strip()} but the code says {_backend_version()}"
    )


def test_the_contract_snapshot_records_the_same_version():
    """The snapshot is a reviewed file; it should not lag the package version."""
    snapshot = json.loads(
        (BACKEND_ROOT / "tests" / "snapshots" / "openapi-contract.json").read_text(
            encoding="utf-8"
        )
    )
    assert snapshot["info"]["version"] == _backend_version(), (
        "tests/snapshots/openapi-contract.json is stale. Regenerate it with "
        "TUD_UPDATE_OPENAPI_CONTRACT=1 (see tests/unit/test_openapi_contract.py)"
    )
