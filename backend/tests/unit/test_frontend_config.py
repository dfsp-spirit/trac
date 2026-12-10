"""`tud frontend-config`: detecting and repairing a stale deployed config."""

from __future__ import annotations

import json
import os
from pathlib import Path

os.environ.setdefault("TUD_DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("TUD_ALLOWED_ORIGINS", '["http://localhost:3000"]')

from trac_timeuse import frontend_config

CONFIG = """export const config = {
  apiBaseUrl: 'https://example.org/api',
  localesUrl: new URL('../locales/', import.meta.url).href,
  supportedLanguages: ['de', 'en'],
  defaultLanguage: 'de',
  studyName: null,
  participantId: null,
};
"""

MANIFEST = {
    "config_version": 1,
    "required": ["apiBaseUrl", "localesUrl", "supportedLanguages", "defaultLanguage"],
    "optional": ["assetsUrl", "supportContact", "multiTimelinePolicy", "studyName", "participantId"],
}


def _deployment(tmp_path: Path, config: str = CONFIG, manifest: object = MANIFEST) -> Path:
    (tmp_path / "js").mkdir()
    (tmp_path / "js" / "config.js").write_text(config, encoding="utf-8")
    if manifest is not None:
        (tmp_path / "config-manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return tmp_path


def test_keys_in_reports_the_top_level_keys_in_order():
    assert frontend_config.keys_in(CONFIG) == (
        "apiBaseUrl",
        "localesUrl",
        "supportedLanguages",
        "defaultLanguage",
        "studyName",
        "participantId",
    )


def test_audit_names_missing_required_and_optional_keys(tmp_path):
    deployment = _deployment(tmp_path, CONFIG.replace("  localesUrl: new URL('../locales/', import.meta.url).href,\n", ""))
    required, optional = frontend_config.manifest_key_lists(deployment)
    audit = frontend_config.audit_config(
        deployment / "js" / "config.js", required, optional
    )
    assert audit.missing_required == ("localesUrl",)
    assert "assetsUrl" in audit.missing_optional
    assert not audit.is_complete


def test_insert_keeps_existing_values_and_comments(tmp_path):
    source = "export const config = {\n  // keep me\n  apiBaseUrl: '/api',\n};\n"
    merged = frontend_config.insert_keys(source, {"assetsUrl": "new URL('../assets/', import.meta.url).href"})
    assert "// keep me" in merged
    assert "assetsUrl: new URL('../assets/', import.meta.url).href," in merged
    assert merged.index("assetsUrl") < merged.rindex("};")
    assert merged.endswith("};\n")


def test_inserting_nothing_changes_nothing(tmp_path):
    assert frontend_config.insert_keys(CONFIG, {}) == CONFIG


def test_write_appends_missing_optional_keys(tmp_path):
    deployment = _deployment(tmp_path)
    before, written, unresolved = frontend_config.write_missing_keys(
        deployment / "js" / "config.js", support_contact="help@example.org"
    )
    assert before.missing_required == ()
    assert set(written) == {"assetsUrl", "supportContact", "multiTimelinePolicy"}
    assert unresolved == ()
    merged = (deployment / "js" / "config.js").read_text(encoding="utf-8")
    assert "supportContact: 'help@example.org'," in merged
    assert "multiTimelinePolicy: 'ignore'," in merged
    # Existing values are untouched.
    assert "apiBaseUrl: 'https://example.org/api'," in merged


def test_write_reports_a_required_key_it_cannot_invent(tmp_path):
    deployment = _deployment(
        tmp_path, CONFIG.replace("  apiBaseUrl: 'https://example.org/api',\n", "")
    )
    _, _, unresolved = frontend_config.write_missing_keys(deployment / "js" / "config.js")
    assert unresolved == ("apiBaseUrl",)


def test_a_missing_manifest_falls_back_to_the_built_in_lists(tmp_path):
    deployment = _deployment(tmp_path, manifest=None)
    required, optional = frontend_config.manifest_key_lists(deployment)
    assert required == frontend_config.BUILTIN_REQUIRED
    assert optional == frontend_config.BUILTIN_OPTIONAL


def test_a_file_without_a_closing_brace_is_refused():
    try:
        frontend_config.insert_keys("export const config = {", {"assetsUrl": "null"})
    except ValueError as error:
        assert "closing" in str(error)
    else:  # pragma: no cover - the assertion above is the point
        raise AssertionError("expected ValueError")
