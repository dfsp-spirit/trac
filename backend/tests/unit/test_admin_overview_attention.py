"""The dashboard's deployment-level "needs attention" item.

A missing field-encryption key only matters once a proxy study exists, so the
alert must not appear on a self-report-only deployment (where the key is an
optional setting) and must name the variable when it does.
"""

from __future__ import annotations

import os
from types import SimpleNamespace

os.environ.setdefault("TUD_DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("TUD_ALLOWED_ORIGINS", '["http://localhost:3000"]')

from o_timeusediary_backend import api
from o_timeusediary_backend.encrypted_fields import EncryptionConfigError


def _study(report_mode: str) -> SimpleNamespace:
    return SimpleNamespace(report_mode=report_mode)


def test_self_report_deployment_is_not_asked_for_a_key(monkeypatch):
    def must_not_read() -> list[bytes]:
        raise AssertionError("a deployment without proxy studies needs no key")

    monkeypatch.setattr(api, "configured_keys", must_not_read)

    assert api._encryption_attention_detail([_study("self")]) is None


def test_proxy_study_without_a_key_is_flagged(monkeypatch):
    monkeypatch.setattr(api, "configured_keys", lambda: [])

    detail = api._encryption_attention_detail([_study("self"), _study("proxy")])

    assert detail is not None
    assert "TUD_FIELD_ENCRYPTION_KEYS" in detail
    assert "Proxy rosters cannot be imported" in detail


def test_proxy_study_with_a_usable_key_is_quiet(monkeypatch):
    monkeypatch.setattr(api, "configured_keys", lambda: [b"\x00" * 32])

    assert api._encryption_attention_detail([_study("proxy")]) is None


def test_a_malformed_key_reports_the_configuration_error(monkeypatch):
    def broken() -> list[bytes]:
        raise EncryptionConfigError("TUD_FIELD_ENCRYPTION_KEYS contains an empty entry at position 1.")

    monkeypatch.setattr(api, "configured_keys", broken)

    detail = api._encryption_attention_detail([_study("proxy")])

    assert detail is not None
    assert "empty entry at position 1" in detail


def _attention_row(
    *,
    open_study: bool = False,
    timeout_minutes: int = 0,
    paused: bool = False,
    ended: bool = False,
    days_until_end: int | None = None,
) -> dict:
    study = SimpleNamespace(
        allow_unlisted_participants=open_study,
        inactivity_timeout_minutes=timeout_minutes,
        is_paused=paused,
    )
    return {
        "study": study,
        "is_ended": ended,
        "is_open": ended,
        "is_actively_collecting": days_until_end is not None,
        "days_until_end": days_until_end,
    }


def test_timeout_on_an_open_study_is_flagged():
    items = api._build_study_attention([_attention_row(open_study=True, timeout_minutes=20)])

    assert [item["kind"] for item in items] == ["timeout"]
    assert items[0]["label"] == "Timeout on open study"
    assert "Set the inactivity timeout to 0" in items[0]["detail"]


def test_a_timeout_on_a_closed_study_is_not_flagged():
    assert api._build_study_attention([_attention_row(timeout_minutes=20)]) == []


def test_an_open_study_without_a_timeout_is_not_flagged():
    assert api._build_study_attention([_attention_row(open_study=True)]) == []


def test_the_timeout_warning_accompanies_a_collection_state_reason():
    items = api._build_study_attention(
        [_attention_row(open_study=True, timeout_minutes=20, paused=True)]
    )

    assert [item["kind"] for item in items] == ["timeout", "paused"]
