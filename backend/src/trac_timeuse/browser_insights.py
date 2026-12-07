# browser_insights.py -- aggregate the opt-in browser/device snapshots.
"""Turn stored ``client_info`` blobs into browser/device distributions.

Kept separate from :mod:`api` and free of SQL like :mod:`ux_signals`: the caller
loads one window of snapshots, this module parses the stored user agent at read
time and groups the result.

The stored blob deliberately keeps the raw user agent: parsing rules improve, so
the interpretation belongs here rather than in the browser or at capture time.
Nothing returns a participant id; the admin page only ever renders aggregates.
"""

from __future__ import annotations

from collections import Counter
from typing import Any, Dict, List, Optional

from ua_parser import parse as parse_user_agent

UNKNOWN = "Unknown"

# Mobile variants are the same browser family for a "which browser?" table; the
# phone/tablet split lives in the device-class table instead.
_BROWSER_ALIASES = {
    "Chrome Mobile": "Chrome",
    "Chrome Mobile WebView": "Chrome",
    "Mobile Safari": "Safari",
    "Mobile Safari UI/WKWebView": "Safari",
    "Edge Mobile": "Edge",
    "Firefox Mobile": "Firefox",
}

_DESKTOP_OS = {
    "Windows",
    "Mac OS X",
    "Linux",
    "Ubuntu",
    "Fedora",
    "Debian",
    "Chrome OS",
    "Chromium OS",
}


def _share(numerator: float, denominator: float) -> Optional[float]:
    if not denominator:
        return None
    return round(numerator / denominator * 100.0, 1)


def _attr(value: Any, name: str) -> Optional[str]:
    return getattr(value, name, None) if value is not None else None


def device_class(
    os_family: Optional[str],
    device_family: Optional[str],
    brand: Optional[str] = None,
    model: Optional[str] = None,
) -> str:
    """Coarse desktop/phone/tablet split from the parsed UA.

    ``device_family`` is a model on Android ("SM-X700"), so the brand and model
    are part of the match: ua-parser reports ``Generic_Android_Tablet`` there.
    """
    text = " ".join(
        value for value in (os_family, device_family, brand, model) if value
    ).lower()
    if not text:
        return UNKNOWN
    if "ipad" in text or "tablet" in text or " tab" in text:
        return "Tablet"
    if (
        os_family in {"iOS", "Android"}
        or "iphone" in text
        or "mobile" in text
        or "phone" in text
    ):
        return "Phone"
    if os_family in _DESKTOP_OS:
        return "Desktop"
    return UNKNOWN


def parse_snapshot(user_agent: Optional[str]) -> Dict[str, str]:
    """Parse one stored UA into browser, version, OS and device class."""
    raw = user_agent.strip() if isinstance(user_agent, str) else ""
    if not raw:
        return {
            "browser": UNKNOWN,
            "version": UNKNOWN,
            "os": UNKNOWN,
            "device": UNKNOWN,
        }

    try:
        result = parse_user_agent(raw)
    except Exception:
        result = None

    ua = _attr(result, "user_agent")
    os_info = _attr(result, "os")
    device = _attr(result, "device")

    family = _attr(ua, "family")
    major = _attr(ua, "major")
    os_family = _attr(os_info, "family")

    browser = _BROWSER_ALIASES.get(family or "", family or UNKNOWN)
    return {
        "browser": browser or UNKNOWN,
        "version": str(major) if major else UNKNOWN,
        "os": os_family or UNKNOWN,
        "device": device_class(
            os_family,
            _attr(device, "family"),
            _attr(device, "brand"),
            _attr(device, "model"),
        ),
    }


def _snapshot_user_agent(row: Dict[str, Any]) -> Optional[str]:
    value = row.get("user_agent")
    if isinstance(value, str):
        return value
    blob = row.get("client_info")
    if isinstance(blob, dict):
        value = blob.get("user_agent")
        return value if isinstance(value, str) else None
    return None


def _ranked(counts: Counter, key_name: str, total: int) -> List[Dict[str, Any]]:
    return [
        {key_name: value, "count": count, "share": _share(count, total)}
        for value, count in sorted(
            counts.items(), key=lambda item: (-item[1], str(item[0]).lower())
        )
    ]


def build_report(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Aggregate one window of per-participant snapshots.

    The denominator is the number of snapshots, not page loads: the client
    stores one latest snapshot per participant, so this describes participants.
    """
    browsers: Counter = Counter()
    families: Counter = Counter()
    systems: Counter = Counter()
    devices: Counter = Counter()

    for row in rows:
        parsed = parse_snapshot(_snapshot_user_agent(row))
        browsers[(parsed["browser"], parsed["version"])] += 1
        families[parsed["browser"]] += 1
        systems[parsed["os"]] += 1
        devices[parsed["device"]] += 1

    total = sum(browsers.values())
    browser_rows = [
        {
            "browser": browser,
            "version": version,
            "count": count,
            "share": _share(count, total),
        }
        for (browser, version), count in sorted(
            browsers.items(),
            key=lambda item: (-item[1], item[0][0].lower(), item[0][1]),
        )
    ]
    family_rows = _ranked(families, "browser", total)
    os_rows = _ranked(systems, "os", total)

    return {
        "snapshots": total,
        "browsers": browser_rows,
        "browser_families": family_rows,
        "oses": os_rows,
        "devices": _ranked(devices, "device", total),
        "top_browser": family_rows[0]["browser"] if family_rows else None,
        "top_os": os_rows[0]["os"] if os_rows else None,
    }
