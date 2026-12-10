"""The backend-side check of the served participant frontend.

The incident this covers: a release added a key to `js/config.js`, the deployed
copy did not have it, and every participant page stayed on the bare HTML shell
while the admin panel (which only knows the backend and the DB) looked healthy.
"""

from __future__ import annotations

import asyncio
import json
import os

import httpx

os.environ.setdefault("TUD_DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("TUD_ALLOWED_ORIGINS", '["http://localhost:3000"]')

from trac_timeuse import frontend_health

BASE = "https://fe.example.org/report"

INDEX_OK = """<!doctype html>
<html><head><meta name="trac-version" content="0.36.0"></head>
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


def _serve(routes, *, fail: bool = False):
    """A MockTransport handler for the fixtures above; ``routes`` overrides a path."""

    def handler(request: httpx.Request) -> httpx.Response:
        if fail:
            raise httpx.ConnectError("no route to host", request=request)
        path = request.url.path
        if path in routes:
            return routes[path]
        defaults = {
            "/report/index.html": httpx.Response(
                200, text=INDEX_OK, headers={"content-type": "text/html"}
            ),
            "/report/config-manifest.json": httpx.Response(200, text=json.dumps(MANIFEST_OK)),
            "/report/js/config.js": httpx.Response(
                200, text=CONFIG_OK, headers={"content-type": "application/javascript"}
            ),
            "/report/js/main.js": httpx.Response(
                200, text="export const app = 1;", headers={"content-type": "text/javascript"}
            ),
            "/report/locales/de.json": httpx.Response(200, text='{"diary": {}}'),
        }
        if path in defaults:
            return defaults[path]
        return httpx.Response(404, text="not found")

    return httpx.MockTransport(handler)


def _run(transport, **kwargs):
    return asyncio.run(
        frontend_health.run_frontend_check(BASE, transport=transport, **kwargs)
    )


def test_a_healthy_frontend_is_reported_ok():
    result = _run(_serve({}))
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
    result = _run(_serve({"/report/js/config.js": httpx.Response(200, text=broken)}))
    assert result.status == "broken"
    detail = next(item.detail for item in result.failures if item.name == "js/config.js")
    assert "apiBaseUrl" in detail


def test_a_frontend_from_another_release_is_only_a_warning():
    index = INDEX_OK.replace("0.36.0", "0.35.0")
    result = _run(_serve({"/report/index.html": httpx.Response(200, text=index)}))
    assert result.status == "warning"
    assert "0.35.0" in result.warnings[0].detail


def test_a_missing_entry_script_is_broken():
    result = _run(
        _serve({"/report/js/main.js": httpx.Response(404, text="not found")})
    )
    assert result.status == "broken"
    assert any(item.name == "js/main.js" for item in result.failures)


def test_an_index_that_is_not_served_is_broken():
    result = _run(
        _serve({"/report/index.html": httpx.Response(404, text="not found")})
    )
    assert result.status == "broken"
    assert any(item.name == "index.html" for item in result.failures)


def test_an_unreachable_frontend_is_unchecked_not_broken():
    result = _run(_serve({}, fail=True))
    assert result.status == "unchecked"
    assert "ConnectError" in (result.error or "")


def test_an_unsupported_url_scheme_is_unchecked():
    result = asyncio.run(frontend_health.run_frontend_check("file:///var/www/report"))
    assert result.status == "unchecked"
    assert "scheme" in (result.error or "")


def test_the_cache_avoids_refetching_but_force_bypasses_it():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        return _serve({}).handle_request(request)

    transport = httpx.MockTransport(handler)
    frontend_health.clear_cache()
    try:
        first = asyncio.run(frontend_health.get_frontend_check(BASE, transport=transport))
        second = asyncio.run(frontend_health.get_frontend_check(BASE, transport=transport))
        assert first == second
        counted = len(calls)
        asyncio.run(frontend_health.get_frontend_check(BASE, transport=transport, force=True))
        assert len(calls) > counted
        assert frontend_health.peek_frontend_check(BASE) is not None
    finally:
        frontend_health.clear_cache()
