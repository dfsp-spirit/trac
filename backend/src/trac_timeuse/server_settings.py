"""Deployment-wide settings that a super admin may change at runtime.

The imprint and data-protection links used to come only from
``TUD_IMPRINT_URL`` / ``TUD_PRIVACY_URL``, so changing them required a restart
of every backend worker. They now live in the single-row ``server_settings``
table and can be edited in the admin panel, together with the technical
support contact shown on the participant contact page (``TUD_SUPPORT_CONTACT``
is its environment default).

Resolution rule: while no row exists, the environment variables are the
defaults, so existing deployments and development setups keep working without
a data migration. Once a super admin saves, the row is authoritative - a
``NULL`` field means "not configured", and the environment cannot silently
restore a link the admin cleared. The editor is pre-filled with the effective
values, so saving unchanged preserves the environment defaults.
"""

from __future__ import annotations

from typing import Optional
from urllib.parse import urlsplit

from sqlmodel import Session

from .contacts import is_email_address
from .models import ServerSettings
from .settings import settings
from .utils import utc_now

#: The fixed id of the single server-wide settings row.
SERVER_SETTINGS_ID = 1

#: Long enough for a deep institutional URL, short enough to stay a link.
LEGAL_LINK_MAX_LENGTH = 2048


class ServerSettingsValidationError(ValueError):
    """A settings payload the admin API must reject with a 400."""


def normalize_legal_link(raw: Optional[str], field: str) -> Optional[str]:
    """Trim and validate one legal-page URL.

    Empty input means "not configured" (``None``) so an admin can remove a link.
    Only absolute ``http``/``https`` URLs are accepted: these values become
    ``href`` attributes in the participant client, so a ``javascript:`` or
    ``data:`` value must never reach the database.
    """
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise ServerSettingsValidationError(f"{field} must be a string")

    value = raw.strip()
    if not value:
        return None
    if len(value) > LEGAL_LINK_MAX_LENGTH:
        raise ServerSettingsValidationError(
            f"{field} is longer than {LEGAL_LINK_MAX_LENGTH} characters"
        )

    parts = urlsplit(value)
    if parts.scheme.lower() not in {"http", "https"} or not parts.netloc:
        raise ServerSettingsValidationError(
            f"{field} must be an absolute http(s) URL"
        )
    return value


def normalize_support_contact(raw: Optional[str]) -> Optional[str]:
    """Trim and validate the deployment's technical support contact.

    An email address or an absolute http(s) URL: central IT helpdesks often use
    a ticket page rather than a mailbox. Empty input means "not configured".
    """
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise ServerSettingsValidationError("support_contact must be a string")

    value = raw.strip()
    if not value:
        return None
    if value.lower().startswith(("http://", "https://")):
        return normalize_legal_link(value, "support_contact")
    if not is_email_address(value):
        raise ServerSettingsValidationError(
            "support_contact must be an email address or an absolute http(s) URL"
        )
    return value


def resolve_legal_links(
    row: Optional[ServerSettings],
    *,
    env_imprint: Optional[str],
    env_privacy: Optional[str],
) -> tuple[Optional[str], Optional[str]]:
    """Effective ``(imprint, privacy)`` pair for a settings row.

    Split from the database lookup so the fallback rule can be tested without a
    session. An absent row means the deployment has not been edited yet.
    """
    if row is None:
        return env_imprint, env_privacy
    return (row.imprint_url or None, row.privacy_url or None)


def effective_legal_links(session: Session) -> tuple[Optional[str], Optional[str]]:
    """Resolve the links served to participants and shown in the admin panel."""
    row = session.get(ServerSettings, SERVER_SETTINGS_ID)
    return resolve_legal_links(
        row,
        env_imprint=settings.imprint_url,
        env_privacy=settings.privacy_url,
    )


def resolve_support_contact(
    row: Optional[ServerSettings],
    *,
    env_support: Optional[str],
) -> Optional[str]:
    """Effective technical support contact; see :func:`resolve_legal_links`."""
    if row is None:
        return env_support
    return row.support_contact or None


def effective_support_contact(session: Session) -> Optional[str]:
    """Resolve the technical support contact served to participants."""
    row = session.get(ServerSettings, SERVER_SETTINGS_ID)
    return resolve_support_contact(row, env_support=settings.support_contact)


def save_legal_links(
    session: Session,
    *,
    imprint_url: Optional[str],
    privacy_url: Optional[str],
    support_contact: Optional[str],
    updated_by: str,
) -> ServerSettings:
    """Validate and stage an update of the single settings row.

    The caller commits, matching the other admin endpoints in this codebase.
    """
    normalized_imprint = normalize_legal_link(imprint_url, "imprint_url")
    normalized_privacy = normalize_legal_link(privacy_url, "privacy_url")
    normalized_support = normalize_support_contact(support_contact)

    row = session.get(ServerSettings, SERVER_SETTINGS_ID)
    if row is None:
        row = ServerSettings(id=SERVER_SETTINGS_ID)
    row.imprint_url = normalized_imprint
    row.privacy_url = normalized_privacy
    row.support_contact = normalized_support
    row.updated_at = utc_now()
    row.updated_by = updated_by
    session.add(row)
    return row
