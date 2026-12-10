"""Keep a deployed ``js/config.js`` complete.

The participant app ships ``frontend/src/js/config.js`` as the template, but the
file on a server is a per-deployment copy that replaces it wholesale. A release
that adds a key therefore leaves older deployments missing it - which is how a
production app once stayed on its bare HTML shell. ``tud frontend-config``
compares a deployed file with the key lists in ``config-manifest.json`` and, with
``--write``, appends the keys that are missing, keeping every existing value.

The file is flat (one ``key: value`` per line, no nesting), which is what makes a
line-preserving merge possible without evaluating JavaScript.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

#: Fallback when the served manifest is missing (a frontend from an older release).
BUILTIN_REQUIRED = ("apiBaseUrl", "localesUrl", "supportedLanguages", "defaultLanguage")
BUILTIN_OPTIONAL = (
    "assetsUrl",
    "supportContact",
    "multiTimelinePolicy",
    "studyName",
    "participantId",
)

#: Values for keys the app can run without; only used by ``--write``.
DEFAULT_EXPRESSIONS: Dict[str, str] = {
    "assetsUrl": "new URL('../assets/', import.meta.url).href",
    "supportContact": "null",
    "multiTimelinePolicy": "'ignore'",
    "studyName": "null",
    "participantId": "null",
}

#: Values for the required keys, when ``--write`` is asked to repair them.
REQUIRED_EXPRESSIONS: Dict[str, str] = {
    "localesUrl": "new URL('../locales/', import.meta.url).href",
    "supportedLanguages": "['de', 'en', 'sv']",
    "defaultLanguage": "'de'",
}

_TOP_LEVEL_KEY = re.compile(r"(?m)^\s*([A-Za-z_$][\w$]*)\s*:")
_MARKER = "\n};"


@dataclass(frozen=True)
class ConfigAudit:
    """What a deployed config is missing, against the manifest."""

    path: Path
    present: Tuple[str, ...]
    missing_required: Tuple[str, ...]
    missing_optional: Tuple[str, ...]

    @property
    def is_complete(self) -> bool:
        return not self.missing_required


def manifest_key_lists(frontend_dir: Path) -> Tuple[Tuple[str, ...], Tuple[str, ...]]:
    """The required/optional lists the shipped manifest declares.

    Falls back to the built-in lists when the manifest is absent or unreadable.
    """
    path = frontend_dir / "config-manifest.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return BUILTIN_REQUIRED, BUILTIN_OPTIONAL
    required = payload.get("required")
    optional = payload.get("optional")
    if not isinstance(required, list) or not all(isinstance(key, str) for key in required):
        required = list(BUILTIN_REQUIRED)
    if not isinstance(optional, list) or not all(isinstance(key, str) for key in optional):
        optional = list(BUILTIN_OPTIONAL)
    return tuple(required), tuple(optional)


def keys_in(source: str) -> Tuple[str, ...]:
    """The top-level keys a config file declares, in order."""
    seen: List[str] = []
    for match in _TOP_LEVEL_KEY.finditer(source):
        key = match.group(1)
        if key not in seen:
            seen.append(key)
    return tuple(seen)


def audit_config(
    path: Path,
    required: Sequence[str] = BUILTIN_REQUIRED,
    optional: Sequence[str] = BUILTIN_OPTIONAL,
) -> ConfigAudit:
    """Compare one deployed config file with the key lists."""
    source = path.read_text(encoding="utf-8")
    present = keys_in(source)
    return ConfigAudit(
        path=path,
        present=present,
        missing_required=tuple(key for key in required if key not in present),
        missing_optional=tuple(key for key in optional if key not in present),
    )


def suggested_value(key: str, *, api_base_url: Optional[str] = None, support_contact: Optional[str] = None) -> Optional[str]:
    """A JavaScript expression for a missing key, or ``None`` when it needs a human."""
    if key == "apiBaseUrl":
        return f"'{api_base_url}'" if api_base_url else None
    if key == "supportContact" and support_contact:
        escaped = support_contact.replace("\\", "\\\\").replace("'", "\\'")
        return f"'{escaped}'"
    return DEFAULT_EXPRESSIONS.get(key) or REQUIRED_EXPRESSIONS.get(key)


def insert_keys(source: str, values: Dict[str, str]) -> str:
    """Append missing ``key: expression`` lines to the config object.

    The insertion point is the closing ``};`` of the exported object, so comments
    and formatting above it survive untouched.
    """
    if not values:
        return source
    marker = source.rfind(_MARKER)
    if marker == -1:
        raise ValueError("config file has no closing '};' to insert keys before")
    lines = "".join(
        f"\n  // Added by `tud frontend-config --write`.\n  {key}: {expression},"
        for key, expression in values.items()
    )
    return source[:marker] + lines + source[marker:]


def write_missing_keys(
    path: Path,
    *,
    api_base_url: Optional[str] = None,
    support_contact: Optional[str] = None,
) -> Tuple[ConfigAudit, Dict[str, str], Tuple[str, ...]]:
    """Insert every missing key that has a known value.

    Returns the audit taken before writing, the values inserted, and the keys that
    still need a human (a required key with no derivable value).
    """
    required, optional = manifest_key_lists(path.parent.parent)
    before = audit_config(path, required, optional)
    missing = [*before.missing_required, *before.missing_optional]
    values: Dict[str, str] = {}
    unresolved: List[str] = []
    for key in missing:
        expression = suggested_value(
            key, api_base_url=api_base_url, support_contact=support_contact
        )
        if expression is None:
            unresolved.append(key)
        else:
            values[key] = expression
    if values:
        source = path.read_text(encoding="utf-8")
        path.write_text(insert_keys(source, values), encoding="utf-8")
    return before, values, tuple(unresolved)
