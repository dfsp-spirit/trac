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


def _has_touch_points(value: Any) -> bool:
    return (
        isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0
    )


def _device_model_label(
    os_family: Optional[str],
    device_family: Optional[str],
    brand: Optional[str],
    model: Optional[str],
    device: str,
    *,
    ipad_in_desktop_mode: bool = False,
) -> str:
    """A human-readable device label: model/brand for phones, OS family for desktops.

    Phones and tablets get the brand and model the user agent reports (for
    example "Apple iPhone", "Samsung SM-A525F"). Chrome on Android reduces the
    user agent to ``Android 10; K``, which carries no model; those are labelled
    by class ("Android phone"/"Android tablet") instead of a bogus "K".
    Desktops have no model in the user agent, so the OS family is the label.
    """
    os_name = (os_family or "").strip()
    family = (device_family or "").strip()
    brand_name = (brand or "").strip()
    model_name = (model or "").strip()
    text = " ".join(
        value for value in (os_name, family, brand_name, model_name) if value
    ).lower()

    if ipad_in_desktop_mode or "ipad" in text:
        return "Apple iPad"
    if "iphone" in text:
        return "Apple iPhone"

    if device == "Desktop":
        if os_name == "Mac OS X" or family.lower() == "mac":
            return "Mac"
        if os_name == "Windows":
            return "Windows PC"
        if os_name in ("Chrome OS", "Chromium OS"):
            return "Chrome OS"
        if os_name in _DESKTOP_OS:
            return "Linux PC"
        return family or UNKNOWN

    generic_brand = brand_name.lower().startswith("generic")
    reduced_model = (
        not model_name
        or model_name.upper() == "K"
        or model_name.lower().startswith("generic")
    )
    if reduced_model:
        if os_name == "Android":
            return "Android tablet" if device == "Tablet" else "Android phone"
        return device if device != UNKNOWN else UNKNOWN
    if (
        brand_name
        and not generic_brand
        and brand_name.lower() not in model_name.lower()
    ):
        return f"{brand_name} {model_name}"
    return model_name


def parse_device_detail(
    user_agent: Optional[str],
    client_info: Optional[Dict[str, Any]] = None,
) -> Dict[str, str]:
    """Parse one stored UA into browser, OS, device class and a device model label.

    ``client_info`` is optional; its ``max_touch_points`` distinguishes an iPad
    that presents a desktop Macintosh user agent (iPadOS 13+), because Macs
    report no touch points. Returns the four ``parse_snapshot`` keys plus
    ``model``.
    """
    raw = user_agent.strip() if isinstance(user_agent, str) else ""
    if not raw:
        return {
            "browser": UNKNOWN,
            "version": UNKNOWN,
            "os": UNKNOWN,
            "device": UNKNOWN,
            "model": UNKNOWN,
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
    device_family = _attr(device, "family")
    brand = _attr(device, "brand")
    model = _attr(device, "model")

    browser = _BROWSER_ALIASES.get(family or "", family or UNKNOWN) or UNKNOWN
    device_label = device_class(os_family, device_family, brand, model)
    touch_points = (
        client_info.get("max_touch_points")
        if isinstance(client_info, dict)
        else None
    )
    ipad_in_desktop_mode = False
    if (
        device_label == "Desktop"
        and os_family == "Mac OS X"
        and _has_touch_points(touch_points)
    ):
        device_label = "Tablet"
        ipad_in_desktop_mode = True

    return {
        "browser": browser,
        "version": str(major) if major else UNKNOWN,
        "os": os_family or UNKNOWN,
        "device": device_label,
        "model": _device_model_label(
            os_family,
            device_family,
            brand,
            model,
            device_label,
            ipad_in_desktop_mode=ipad_in_desktop_mode,
        ),
    }


def parse_snapshot(user_agent: Optional[str]) -> Dict[str, str]:
    """Parse one stored UA into browser, version, OS and device class."""
    detail = parse_device_detail(user_agent)
    return {key: detail[key] for key in ("browser", "version", "os", "device")}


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
        client_info = row.get("client_info")
        parsed = parse_device_detail(
            _snapshot_user_agent(row),
            client_info if isinstance(client_info, dict) else None,
        )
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
