"""Check the served participant frontend from the backend.

The admin panel only knows the backend and the database. When the participant
app cannot start - a stale ``config.js`` missing a key a newer release reads, a
frontend from an older release than the API - every admin page can still look
healthy while participants get a blank page. This module fetches the few files
the app cannot work without and reports what it finds.

It is deliberately best-effort and cheap:

* only the deployment-configured frontend URL is fetched (``TUD_FRONTEND_URL``),
* a short timeout and an in-process cache keep it off the request path,
* "the server cannot reach its own public URL" is reported as *unchecked*, not
  as *broken* - hairpin NAT and split DNS are real and must not raise alarms.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Dict, Optional, Tuple
from urllib.parse import urlparse

import httpx

from . import __version__

#: Keys the frontend cannot start without. Used when the served manifest is
#: missing (an older frontend); the manifest is authoritative when present.
BUILTIN_REQUIRED_KEYS: Tuple[str, ...] = (
    "apiBaseUrl",
    "localesUrl",
    "supportedLanguages",
    "defaultLanguage",
)

CACHE_TTL_SECONDS = 300
#: A failed connection is retried sooner: the frontend may be restarting.
UNCHECKED_TTL_SECONDS = 60

_MODULE_SCRIPT = re.compile(r'<script\s+type="module"\s+src="([^"]+)"')
_VERSION_META = re.compile(r'<meta\s+name="trac-version"\s+content="([^"]+)"')
_STRING_VALUE = r"""\s*:\s*['"]([^'"]+)['"]"""


@dataclass(frozen=True)
class FrontendCheckItem:
    """One file or rule the check looked at."""

    name: str
    ok: bool
    detail: str
    warning: bool = False


@dataclass(frozen=True)
class FrontendCheckResult:
    """What the last check found.

    ``status`` is one of ``ok``, ``warning``, ``broken`` or ``unchecked``. Only
    the first three describe the frontend; ``unchecked`` means this server could
    not look at it.
    """

    status: str
    url: str
    items: Tuple[FrontendCheckItem, ...] = ()
    error: Optional[str] = None
    checked_at: Optional[datetime] = None

    @property
    def failures(self) -> Tuple[FrontendCheckItem, ...]:
        return tuple(item for item in self.items if not item.ok and not item.warning)

    @property
    def warnings(self) -> Tuple[FrontendCheckItem, ...]:
        return tuple(item for item in self.items if not item.ok and item.warning)

    @property
    def summary(self) -> str:
        """One line for a dashboard; the Tools page lists every item."""
        for item in (*self.failures, *self.warnings):
            return f"{item.name}: {item.detail}"
        return self.error or "no details"


@dataclass
class _CacheEntry:
    at: float
    result: FrontendCheckResult


_CACHE: Dict[str, _CacheEntry] = {}


def clear_cache() -> None:
    """Forget cached results (tests, and after an upgrade)."""
    _CACHE.clear()


def peek_frontend_check(base_url: str) -> Optional[FrontendCheckResult]:
    """The cached result, without fetching anything."""
    entry = _CACHE.get(_normalize_base(base_url))
    return entry.result if entry else None


def _normalize_base(base_url: str) -> str:
    return base_url.strip().rstrip("/")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _result(
    status: str,
    url: str,
    items: Tuple[FrontendCheckItem, ...] = (),
    error: Optional[str] = None,
) -> FrontendCheckResult:
    return FrontendCheckResult(
        status=status, url=url, items=items, error=error, checked_at=_now()
    )


async def _text(client: httpx.AsyncClient, url: str) -> Tuple[httpx.Response, str]:
    response = await client.get(url)
    return response, response.text


async def run_frontend_check(
    base_url: str,
    *,
    expected_version: str = __version__,
    timeout: float = 3.0,
    transport: Optional[httpx.AsyncBaseTransport] = None,
) -> FrontendCheckResult:
    """Fetch the frontend and report whether it can start.

    ``transport`` exists for tests; production uses the default.
    """
    base = _normalize_base(base_url)
    scheme = urlparse(base).scheme.lower()
    if scheme not in {"http", "https"}:
        return _result(
            "unchecked", base, error=f"unsupported frontend URL scheme: {scheme or 'none'}"
        )

    items = []
    try:
        async with httpx.AsyncClient(
            timeout=timeout, follow_redirects=True, transport=transport
        ) as client:
            response, html = await _text(client, f"{base}/index.html")
            if response.status_code != 200:
                return _result(
                    "broken",
                    base,
                    items=(
                        FrontendCheckItem(
                            "index.html", False, f"HTTP {response.status_code}"
                        ),
                    ),
                )
            items.append(FrontendCheckItem("index.html", True, "served"))

            module_match = _MODULE_SCRIPT.search(html)
            version_item = _version_item(html, expected_version)
            items.append(version_item)

            manifest, manifest_item = await _read_manifest(client, base)
            items.append(manifest_item)

            config_source, config_items = await _read_config(client, base, manifest)
            items.extend(config_items)

            if module_match:
                items.append(
                    await _check_file(client, base, module_match.group(1))
                )
            else:
                items.append(
                    FrontendCheckItem(
                        "entry script", False, "index.html names no module script"
                    )
                )

            items.append(await _check_locale(client, base, config_source))
    except httpx.HTTPError as error:
        return _result(
            "unchecked",
            base,
            items=tuple(items),
            error=f"{type(error).__name__}: {error}",
        )

    return _result(_status_of(items), base, items=tuple(items))


def _status_of(items) -> str:
    if any(not item.ok and not item.warning for item in items):
        return "broken"
    if any(not item.ok and item.warning for item in items):
        return "warning"
    return "ok"


def _version_item(html: str, expected_version: str) -> FrontendCheckItem:
    match = _VERSION_META.search(html)
    if not match:
        return FrontendCheckItem(
            "version", False, "index.html carries no trac-version marker", warning=True
        )
    served = match.group(1)
    if served == expected_version:
        return FrontendCheckItem("version", True, served)
    return FrontendCheckItem(
        "version",
        False,
        f"frontend {served} does not match backend {expected_version}",
        warning=True,
    )


def _required_keys(manifest: object) -> Tuple[str, ...]:
    if isinstance(manifest, dict):
        keys = manifest.get("required")
        if isinstance(keys, list) and keys and all(isinstance(key, str) for key in keys):
            return tuple(keys)
    return BUILTIN_REQUIRED_KEYS


def _missing_keys(source: str, required: Tuple[str, ...]) -> Tuple[str, ...]:
    return tuple(
        key for key in required if not re.search(rf"(?m)^\s*{re.escape(key)}\s*:", source)
    )


async def _read_manifest(
    client: httpx.AsyncClient, base: str
) -> Tuple[object, FrontendCheckItem]:
    try:
        response, text = await _text(client, f"{base}/config-manifest.json")
    except httpx.HTTPError as error:
        return None, FrontendCheckItem(
            "config manifest", False, f"request failed: {error}", warning=True
        )
    if response.status_code != 200:
        return None, FrontendCheckItem(
            "config manifest",
            False,
            f"HTTP {response.status_code}; the built-in key list is used",
            warning=True,
        )
    try:
        return json.loads(text), FrontendCheckItem("config manifest", True, "served")
    except json.JSONDecodeError:
        return None, FrontendCheckItem(
            "config manifest", False, "not valid JSON", warning=True
        )


async def _read_config(
    client: httpx.AsyncClient, base: str, manifest: object
) -> Tuple[str, Tuple[FrontendCheckItem, ...]]:
    try:
        response, source = await _text(client, f"{base}/js/config.js")
    except httpx.HTTPError as error:
        return "", (
            FrontendCheckItem("js/config.js", False, f"request failed: {error}"),
        )
    if response.status_code != 200:
        return "", (
            FrontendCheckItem("js/config.js", False, f"HTTP {response.status_code}"),
        )
    if _looks_like_html(source, response):
        return "", (
            FrontendCheckItem(
                "js/config.js", False, "served an HTML page instead of the file"
            ),
        )
    missing = _missing_keys(source, _required_keys(manifest))
    if missing:
        return source, (
            FrontendCheckItem(
                "js/config.js", False, "missing key(s): " + ", ".join(missing)
            ),
        )
    return source, (
        FrontendCheckItem("js/config.js", True, "all required keys present"),
    )


def _looks_like_html(text: str, response: httpx.Response) -> bool:
    content_type = response.headers.get("content-type", "").lower()
    if "html" not in content_type:
        return False
    stripped = text.lstrip().lower()
    return stripped.startswith(("<!doctype", "<html"))


async def _check_file(
    client: httpx.AsyncClient, base: str, relative: str
) -> FrontendCheckItem:
    try:
        response, text = await _text(client, f"{base}/{relative.lstrip('/')}")
    except httpx.HTTPError as error:
        return FrontendCheckItem(relative, False, f"request failed: {error}")
    if response.status_code != 200:
        return FrontendCheckItem(relative, False, f"HTTP {response.status_code}")
    if _looks_like_html(text, response):
        return FrontendCheckItem(
            relative, False, "served an HTML page instead of the file"
        )
    return FrontendCheckItem(relative, True, f"{len(text)} characters")


async def _check_locale(
    client: httpx.AsyncClient, base: str, config_source: str
) -> FrontendCheckItem:
    match = re.search(r"(?m)^\s*defaultLanguage" + _STRING_VALUE, config_source)
    if not match:
        return FrontendCheckItem(
            "locale", False, "defaultLanguage is missing from js/config.js"
        )
    relative = f"locales/{match.group(1)}.json"
    try:
        response, text = await _text(client, f"{base}/{relative}")
    except httpx.HTTPError as error:
        return FrontendCheckItem(relative, False, f"request failed: {error}")
    if response.status_code != 200:
        return FrontendCheckItem(relative, False, f"HTTP {response.status_code}")
    try:
        json.loads(text)
    except json.JSONDecodeError:
        return FrontendCheckItem(relative, False, "not valid JSON")
    return FrontendCheckItem(relative, True, "served")


async def get_frontend_check(
    base_url: str,
    *,
    force: bool = False,
    timeout: float = 3.0,
    transport: Optional[httpx.AsyncBaseTransport] = None,
    expected_version: str = __version__,
) -> FrontendCheckResult:
    """Cached :func:`run_frontend_check`.

    Never raises: a check that cannot run is itself a result.
    """
    base = _normalize_base(base_url)
    now = time.monotonic()
    entry = _CACHE.get(base)
    if entry and not force:
        ttl = (
            UNCHECKED_TTL_SECONDS
            if entry.result.status == "unchecked"
            else CACHE_TTL_SECONDS
        )
        if now - entry.at < ttl:
            return entry.result

    try:
        result = await run_frontend_check(
            base, expected_version=expected_version, timeout=timeout, transport=transport
        )
    except Exception as error:  # noqa: BLE001 - a check must never break a page
        result = _result("unchecked", base, error=f"{type(error).__name__}: {error}")

    _CACHE[base] = _CacheEntry(at=now, result=result)
    return result
