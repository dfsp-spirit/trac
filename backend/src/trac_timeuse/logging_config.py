import logging
import os
from pathlib import Path
from logging.handlers import RotatingFileHandler

from .settings import settings

APP_LOGGER_NAME = "trac_timeuse"
APP_LOG_HANDLER_ATTR = "_trac_app_event_log_handler"
APP_LOG_TAIL_LINES = 100


def setup_logging():
    """Set up consistent logging configuration for the entire application"""
    logging.basicConfig(
        format="%(levelname)s: %(name)s: %(message)s",
        level=logging.INFO,
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    attach_app_log_handler()


def get_app_log_path() -> Path:
    """Return the configured path of TRAC's application event log."""
    return Path(settings.app_log_file).expanduser()


def attach_app_log_handler() -> None:
    """Write TRAC's own application logger events to a rotating file.

    The handler is attached to the package logger (``trac_timeuse``), not the
    root logger, so web-server access logs and third-party loggers stay out of
    this file. The admin Tools page shows its tail to super admins.
    """
    app_logger = logging.getLogger(APP_LOGGER_NAME)
    if any(
        getattr(handler, APP_LOG_HANDLER_ATTR, False)
        for handler in app_logger.handlers
    ):
        return

    log_path = get_app_log_path()
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            filename=str(log_path),
            maxBytes=settings.app_log_max_bytes,
            backupCount=settings.app_log_backup_count,
            encoding="utf-8",
        )
    except (OSError, ValueError) as error:
        app_logger.warning(
            "Could not open application event log %s: %s", log_path, error
        )
        return

    setattr(handler, APP_LOG_HANDLER_ATTR, True)
    handler.setLevel(logging.INFO)
    handler.setFormatter(
        logging.Formatter(
            fmt="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
    )
    if app_logger.getEffectiveLevel() > logging.INFO:
        app_logger.setLevel(logging.INFO)
    app_logger.addHandler(handler)


def read_log_tail(
    path: Path,
    *,
    max_lines: int = APP_LOG_TAIL_LINES,
    max_bytes: int = 256 * 1024,
) -> list[str]:
    """Return the last ``max_lines`` lines of a text log without loading it all."""
    if max_lines <= 0 or max_bytes <= 0:
        return []

    with Path(path).open("rb") as handle:
        handle.seek(0, os.SEEK_END)
        size = handle.tell()
        position = size
        start = max(0, size - max_bytes)
        chunks: list[bytes] = []
        newline_count = 0
        while position > start and newline_count <= max_lines:
            step = min(8192, position - start)
            position -= step
            handle.seek(position)
            chunk = handle.read(step)
            chunks.append(chunk)
            newline_count += chunk.count(b"\n")
        data = b"".join(reversed(chunks))

    lines = data.decode("utf-8", errors="replace").splitlines()
    # Reading backwards can start in the middle of a line; drop that partial
    # first line instead of showing a mangled record.
    if position > 0 and lines:
        lines = lines[1:]
    return lines[-max_lines:]


def get_admin_audit_logger() -> logging.Logger:
    """Return a dedicated logger for persistent admin action audit events."""
    logger_name = "tud.admin_audit"
    audit_logger = logging.getLogger(logger_name)
    audit_logger.setLevel(logging.INFO)
    audit_logger.propagate = False

    if audit_logger.handlers:
        return audit_logger

    log_file = os.getenv("TUD_ADMIN_AUDIT_LOG_FILE", "admin_actions.log")
    max_bytes = int(os.getenv("TUD_ADMIN_AUDIT_LOG_MAX_BYTES", str(5 * 1024 * 1024)))
    backup_count = int(os.getenv("TUD_ADMIN_AUDIT_LOG_BACKUP_COUNT", "10"))

    log_path = Path(log_file).expanduser()
    log_path.parent.mkdir(parents=True, exist_ok=True)

    handler = RotatingFileHandler(
        filename=str(log_path),
        maxBytes=max_bytes,
        backupCount=backup_count,
        encoding="utf-8",
    )
    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    handler.setFormatter(formatter)
    audit_logger.addHandler(handler)

    return audit_logger
