"""Rules for the optional participant feedback channel (issue #186).

The feature is opt-in per study (``studies.allow_diary_feedback``). A submission
is unlinked: the participant id is only used to validate the request and to
bucket the diary context, and is never stored with the message. The values here
are the closed vocabulary the client and the admin page share.
"""

from __future__ import annotations

from typing import Optional

#: Stable codes; their labels live in the client's locale files and on the admin
#: page. Keeping the set closed means the admin list never has to render a
#: participant's own words as a category.
FEEDBACK_CATEGORY_CODES = (
    "technical_problem",
    "did_not_understand",
    "missing_activity",
    "too_difficult",
    "other",
)

FEEDBACK_CATEGORY_LABELS = {
    "technical_problem": "Technical problem",
    "did_not_understand": "Did not understand what to do",
    "missing_activity": "An activity is missing",
    "too_difficult": "Too much effort",
    "other": "Other",
}

#: How the participant reached the form. `prompt` is reserved for the later
#: proactive notice and is accepted now so the column does not need a migration.
FEEDBACK_SOURCES = ("menu", "topbar", "prompt")

#: Stages the entry is offered in. The diary is the only one today; `review`
#: stays available for a later entry point without changing the stored shape.
FEEDBACK_STAGES = ("diary", "review")

VIEWPORT_CLASSES = ("phone", "tablet", "desktop")

MAX_FEEDBACK_MESSAGE_CHARS = 2000

#: The shortest message that can say anything useful; the client gates on it.
MIN_FEEDBACK_MESSAGE_CHARS = 10


def clean_message(value: Optional[str]) -> Optional[str]:
    """Trimmed, printable message; line breaks are kept, other controls are not."""
    if not isinstance(value, str):
        return None
    text = "".join(ch for ch in value if ch.isprintable() or ch in "\n\r\t").strip()
    return text or None


def entries_bucket(count: int) -> str:
    """Coarse diary-context bucket, so a row cannot identify a participant."""
    if count <= 0:
        return "0"
    if count <= 5:
        return "1to5"
    if count <= 20:
        return "6to20"
    return "gt20"
