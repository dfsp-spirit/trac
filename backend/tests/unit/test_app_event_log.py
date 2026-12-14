import asyncio
import logging
import os
from types import SimpleNamespace

import pytest

os.environ.setdefault("TUD_DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("TUD_ALLOWED_ORIGINS", '["http://localhost:3000"]')

from starlette.requests import Request

from trac_timeuse import api
from trac_timeuse.api_deps.admin_auth import (
    ROLE_SCIENTIST,
    ROLE_SUPER_ADMIN,
    AdminIdentity,
)
from trac_timeuse.logging_config import (
    APP_LOG_HANDLER_ATTR,
    APP_LOGGER_NAME,
    attach_app_log_handler,
    read_log_tail,
    sanitize_log_text,
)
from trac_timeuse.settings import settings


def test_app_log_defaults_next_to_admin_audit_log(monkeypatch):
    monkeypatch.delenv("TUD_APP_LOG_FILE", raising=False)
    monkeypatch.setenv(
        "TUD_ADMIN_AUDIT_LOG_FILE", "/var/log/trac/admin_actions.log"
    )

    assert settings.app_log_file == "/var/log/trac/app.log"


def test_app_log_handler_records_only_package_events(tmp_path, monkeypatch):
    log_file = tmp_path / "app.log"
    monkeypatch.setenv("TUD_APP_LOG_FILE", str(log_file))

    package_logger = logging.getLogger(APP_LOGGER_NAME)
    previous_level = package_logger.level
    package_logger.setLevel(logging.INFO)
    for handler in list(package_logger.handlers):
        if getattr(handler, APP_LOG_HANDLER_ATTR, False):
            package_logger.removeHandler(handler)
            handler.close()
    try:
        attach_app_log_handler()
        logging.getLogger("trac_timeuse.test_event").info("package event line")
        logging.getLogger("other.module").info("not our event line")

        content = log_file.read_text(encoding="utf-8")
        assert "package event line" in content
        assert "trac_timeuse.test_event" in content
        assert "not our event line" not in content
    finally:
        package_logger.setLevel(previous_level)
        for handler in list(package_logger.handlers):
            if getattr(handler, APP_LOG_HANDLER_ATTR, False):
                package_logger.removeHandler(handler)
                handler.close()


def test_read_log_tail_returns_the_requested_number_of_lines(tmp_path):
    log_file = tmp_path / "app.log"
    log_file.write_text(
        "\n".join(f"line {index}" for index in range(1, 21)) + "\n",
        encoding="utf-8",
    )

    assert read_log_tail(log_file, max_lines=3) == ["line 18", "line 19", "line 20"]


def test_app_log_formatter_neutralizes_line_and_control_injection(tmp_path, monkeypatch):
    log_file = tmp_path / "app.log"
    monkeypatch.setenv("TUD_APP_LOG_FILE", str(log_file))

    package_logger = logging.getLogger(APP_LOGGER_NAME)
    previous_level = package_logger.level
    package_logger.setLevel(logging.INFO)
    for handler in list(package_logger.handlers):
        if getattr(handler, APP_LOG_HANDLER_ATTR, False):
            package_logger.removeHandler(handler)
            handler.close()
    try:
        attach_app_log_handler()
        logging.getLogger("trac_timeuse.injection").info(
            "real event\nINFO | trac_timeuse.api | forged line\r\x1b[31m"
        )

        lines = log_file.read_text(encoding="utf-8").splitlines()
        assert len(lines) == 1
        assert "real event\\nINFO | trac_timeuse.api | forged line" in lines[0]
        assert "\\r\\x1b[31m" in lines[0]
    finally:
        package_logger.setLevel(previous_level)
        for handler in list(package_logger.handlers):
            if getattr(handler, APP_LOG_HANDLER_ATTR, False):
                package_logger.removeHandler(handler)
                handler.close()


def test_read_log_tail_sanitizes_control_characters_for_display(tmp_path):
    log_file = tmp_path / "app.log"
    log_file.write_text(
        "line\x1b[31m\u202e\u2028\u0085\x0b<script>x</script>\n", encoding="utf-8"
    )

    assert read_log_tail(log_file, max_lines=1) == [
        "line\\x1b[31m\\u202e\\u2028\\x85\\x0b<script>x</script>"
    ]
    assert sanitize_log_text("a\nb") == "a\\nb"


def test_read_log_tail_drops_a_partial_first_line_after_truncation(tmp_path):
    log_file = tmp_path / "app.log"
    lines = [f"entry-{index:03d} abcdef" for index in range(20)]
    log_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

    tail = read_log_tail(log_file, max_lines=2, max_bytes=50)

    assert tail == lines[-2:]


def test_read_log_tail_raises_for_a_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        read_log_tail(tmp_path / "missing.log")


def _request() -> Request:
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/admin/tools",
            "root_path": "",
            "headers": [],
            "query_string": b"",
            "scheme": "http",
            "server": ("timeuse.example.org", 443),
            "state": {"csp_nonce": "test-nonce"},
        }
    )


def test_admin_tools_shows_both_logs_only_to_super_admins(tmp_path, monkeypatch):
    app_log_file = tmp_path / "app.log"
    app_log_file.write_text(
        "2026-12-14 12:00:00 | INFO | trac_timeuse.api | secret-ish event <script>alert(1)</script>\n",
        encoding="utf-8",
    )
    audit_log_file = tmp_path / "admin_actions.log"
    audit_log_file.write_text(
        "2026-12-14 12:00:01 | INFO | Admin 'super_admin' did audit thing <script>alert(2)</script>\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(api, "get_app_log_path", lambda: app_log_file)
    monkeypatch.setattr(api, "get_admin_audit_log_path", lambda: audit_log_file)

    super_admin = AdminIdentity(
        username="super_admin", role=ROLE_SUPER_ADMIN
    )
    super_response = asyncio.run(
        api.admin_tools(_request(), identity=super_admin, current_admin="super_admin")
    )
    super_html = super_response.body.decode("utf-8")
    assert "Application event log" in super_html
    assert "secret-ish event" in super_html
    assert str(app_log_file) in super_html
    assert "Admin audit log" in super_html
    assert "did audit thing" in super_html
    assert str(audit_log_file) in super_html
    assert "<script>alert(1)</script>" not in super_html
    assert "<script>alert(2)</script>" not in super_html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in super_html
    assert "&lt;script&gt;alert(2)&lt;/script&gt;" in super_html

    scientist = AdminIdentity(username="alice", role=ROLE_SCIENTIST)
    scientist_response = asyncio.run(
        api.admin_tools(_request(), identity=scientist, current_admin="alice")
    )
    scientist_html = scientist_response.body.decode("utf-8")
    assert "Application event log" not in scientist_html
    assert "secret-ish event" not in scientist_html
    assert "Admin audit log" not in scientist_html
    assert "did audit thing" not in scientist_html
    assert "log-tail" not in scientist_html
