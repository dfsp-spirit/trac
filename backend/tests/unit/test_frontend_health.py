"""The backend-side check of the served participant frontend.

The incident this covers: a release added a key to `js/config.js`, the deployed
copy did not have it, and every participant page stayed on the bare HTML shell
while the admin panel (which only knows the backend and the DB) looked healthy.
"""

from __future__ import annotations

import asyncio
import json
import os
from urllib.parse import urlparse

os.environ.setdefault("TUD_DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("TUD_ALLOWED_ORIGINS", '["http://localhost:3000"]')

from trac_timeuse import __version__, frontend_health
from trac_timeuse.frontend_health import Fetched, FetchError

BASE = "https://fe.example.org/report"

#: Built from the package version, not a literal: a release bump must not turn
#: a healthy fixture into a version-mismatch warning.
INDEX_OK = f"""<!doctype html>
<html><head><meta name="trac-version" content="{__version__}"></head>
<body><script type="module" src="js/main.js"></script></body></html>
"""

MANIFEST_OK = {
    "config_version": 1,
    "required": ["apiBaseUrl", "localesUrl", "supportedLanguages", "defaultLanguage"],
}

CONFIG_OK = """export const config = {
  apiBaseUrl: '/api',
  localesUrl: 'https://fe.example.org/report/locales/',
  supportedLanguages: ['de'],
  defaultLanguage: 'de',
};
"""

DEFAULTS = {
    "/report/index.html": Fetched(200, INDEX_OK, "text/html"),
    "/report/config-manifest.json": Fetched(200, json.dumps(MANIFEST_OK), "application/json"),
    "/report/js/config.js": Fetched(200, CONFIG_OK, "application/javascript"),
    "/report/js/main.js": Fetched(200, "export const app = 1;", "text/javascript"),
    "/report/locales/de.json": Fetched(200, '{"diary": {}}', "application/json"),
}


def _fetcher(overrides=None, *, fail=False):
    """A fake ``Fetcher``; ``overrides`` replaces a path's response."""

    async def fetch(url: str) -> Fetched:
        if fail:
            raise FetchError("no route to host")
        path = urlparse(url).path
        if overrides and path in overrides:
            return overrides[path]
        return DEFAULTS.get(path, Fetched(404, "not found", "text/plain"))

    return fetch


def _run(fetch, **kwargs):
    return asyncio.run(frontend_health.run_frontend_check(BASE, fetch=fetch, **kwargs))


def test_a_healthy_frontend_is_reported_ok():
    result = _run(_fetcher())
    assert result.status == "ok"
    assert result.error is None
    assert {item.name for item in result.items} >= {
        "index.html",
        "version",
        "config manifest",
        "js/config.js",
        "js/main.js",
        "locales/de.json",
    }


def test_a_config_missing_a_required_key_is_broken_and_names_it():
    broken = CONFIG_OK.replace("  apiBaseUrl: '/api',\n", "")
    result = _run(_fetcher({"/report/js/config.js": Fetched(200, broken, "application/javascript")}))
    assert result.status == "broken"
    detail = next(item.detail for item in result.failures if item.name == "js/config.js")
    assert "apiBaseUrl" in detail


def test_a_frontend_from_another_release_is_only_a_warning():
    other = "0.0.0-other"
    index = INDEX_OK.replace(f'content="{__version__}"', f'content="{other}"')
    result = _run(_fetcher({"/report/index.html": Fetched(200, index, "text/html")}))
    assert result.status == "warning"
    assert other in result.warnings[0].detail


def test_a_missing_entry_script_is_broken():
    result = _run(_fetcher({"/report/js/main.js": Fetched(404, "not found", "text/plain")}))
    assert result.status == "broken"
    assert any(item.name == "js/main.js" for item in result.failures)


def test_an_index_that_is_not_served_is_broken():
    result = _run(_fetcher({"/report/index.html": Fetched(404, "not found", "text/plain")}))
    assert result.status == "broken"
    assert any(item.name == "index.html" for item in result.failures)


def test_an_unreachable_frontend_is_unchecked_not_broken():
    result = _run(_fetcher(fail=True))
    assert result.status == "unchecked"
    assert "no route to host" in (result.error or "")


def test_an_unsupported_url_scheme_is_unchecked():
    result = asyncio.run(frontend_health.run_frontend_check("file:///var/www/report"))
    assert result.status == "unchecked"
    assert "scheme" in (result.error or "")


def test_a_config_served_as_the_html_page_is_broken():
    result = _run(
        _fetcher({"/report/js/config.js": Fetched(200, INDEX_OK, "text/html")})
    )
    assert result.status == "broken"
    assert any(
        item.name == "js/config.js" and "HTML" in item.detail for item in result.failures
    )


def test_the_cache_avoids_refetching_but_force_bypasses_it():
    calls = []

    async def fetch(url: str) -> Fetched:
        calls.append(urlparse(url).path)
        return await _fetcher()(url)

    frontend_health.clear_cache()
    try:
        first = asyncio.run(frontend_health.get_frontend_check(BASE, fetch=fetch))
        second = asyncio.run(frontend_health.get_frontend_check(BASE, fetch=fetch))
        assert first == second
        counted = len(calls)
        asyncio.run(frontend_health.get_frontend_check(BASE, fetch=fetch, force=True))
        assert len(calls) > counted
        assert frontend_health.peek_frontend_check(BASE) is not None
    finally:
        frontend_health.clear_cache()
