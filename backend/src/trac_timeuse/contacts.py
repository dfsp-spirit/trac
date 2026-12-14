"""Validation for participant-facing contact addresses (issue #193).

The study contact is an email address in the study config; the deployment's
technical support contact (``server_settings.support_contact``) may also be an
absolute http(s) URL, because central IT helpdesks often use a ticket page.
One rule lives here so the config parser and the admin settings API agree.
"""

from __future__ import annotations

import re
from typing import Optional

#: The RFC 5321 maximum length of an email address.
EMAIL_MAX_LENGTH = 320

# Deliberately permissive: an @, no whitespace inside, and a dot in the domain.
# Enough to catch a typo without rejecting a valid institutional address.
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def is_email_address(value: str) -> bool:
    return len(value) <= EMAIL_MAX_LENGTH and bool(_EMAIL_RE.match(value))


def normalize_email_address(raw: Optional[str]) -> Optional[str]:
    """Trim and validate an email address. Empty input means "not configured".

    Raises ``ValueError`` for anything that is not a single plausible address.
    """
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise ValueError("must be a string")
    value = raw.strip()
    if not value:
        return None
    if not is_email_address(value):
        raise ValueError("must be a valid email address")
    return value
