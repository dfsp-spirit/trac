# activities_config.py -- Parser for activities.json configuration file.

from typing import List, Optional, Dict, Any, Set
from pydantic import (
    BaseModel,
    ValidationInfo,
    field_validator,
    model_validator,
    ConfigDict,
    PrivateAttr,
)
import json
import unicodedata
from pathlib import Path
from functools import lru_cache

from ..formats import (
    ACTIVITIES_SCHEMA_VERSION,
    UnsupportedSchemaVersionError,
    coerce_schema_version,
)

# Oldest activities schema this reader still parses. Version 2 added
# `frequency_option_sets`; a version 1 file that carries no frequency data means
# exactly the same thing as before, and one that does is refused by name
# (`ActivityItem.reject_inline_frequency_options`) rather than misread - so the
# floor stays at 1.
OLDEST_READABLE_ACTIVITIES_SCHEMA_VERSION = 1


def _fold_for_comparison(text: str) -> str:
    """Case-, accent- and whitespace-insensitive form, for spotting duplicates.

    Mirrors `fold()` in the frontend search, so "Weiß nicht mehr" and
    "weiss nicht mehr" are recognised as the same term rather than stored twice.
    """
    decomposed = unicodedata.normalize("NFKD", str(text))
    stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
    return stripped.replace("ß", "ss").casefold().strip()


class FrequencyOption(BaseModel):
    key: str
    label: str


def _validated_frequency_options(
    options: List[FrequencyOption], where: str
) -> List[FrequencyOption]:
    """Check one authored list of frequency options and return it normalized."""
    if len(options) == 0:
        raise ValueError(f"{where} cannot be an empty list")

    seen_keys: Set[str] = set()
    for option in options:
        option.key = option.key.strip()
        option.label = option.label.strip()

        if not option.key:
            raise ValueError(f"{where}[].key must be a non-empty string")
        if not option.label:
            raise ValueError(f"{where}[].label must be a non-empty string")
        if option.key in seen_keys:
            raise ValueError(f"{where} contains duplicate key '{option.key}'")
        seen_keys.add(option.key)

    return options


class ActivityItem(BaseModel):
    name: str
    code: int
    # Extra phrases the activity search should also match, so a participant
    # reaches the row by the words they would actually type ("tiktok" for
    # "Social Media", "spazieren" for "Walking: outdoors"). Never rendered: the
    # row is titled with `name`. On a child item the terms make the child
    # findable in its own right.
    search_terms: List[str] = []
    color: Optional[str] = None
    examples: Optional[str] = None
    # Name of a list in the file's `frequency_option_sets`. Several activities
    # that offer the same choices name one list instead of repeating it, and the
    # parser resolves the name into `frequency_options` - so every reader below
    # this module still sees a plain list and never a reference.
    frequency: Optional[str] = None
    _frequency_options: Optional[List[FrequencyOption]] = PrivateAttr(default=None)
    is_custom_input: Optional[bool] = False
    # Label of the free-text field for this row, e.g. "What is your job?".
    # Only meaningful together with `is_custom_input`; omitted means the client
    # uses its localized generic question.
    custom_input_question: Optional[str] = None
    childItems: List["ActivityItem"] = []

    model_config = ConfigDict(validate_assignment=True)

    @field_validator("search_terms")
    @classmethod
    def validate_search_terms(cls, terms: List[str], info: ValidationInfo) -> List[str]:
        """Trim, drop a repeated term, and refuse one that cannot add anything.

        A term identical to the name is what the old `label` field filled up
        with: it matches exactly where the name already matches, so it is noise
        that looks like configuration and hides the entries that do work.
        """
        activity = (info.data or {}).get("name") or (info.data or {}).get("code")
        cleaned: List[str] = []
        seen: Set[str] = set()
        for term in terms:
            text = term.strip()
            if not text:
                raise ValueError(
                    f"activity '{activity}' has an empty entry in search_terms"
                )
            key = _fold_for_comparison(text)
            if key in seen:
                continue
            seen.add(key)
            cleaned.append(text)
        return cleaned

    @model_validator(mode="after")
    def reject_terms_that_repeat_the_name(self) -> "ActivityItem":
        """A term identical to the activity name adds no reachable word."""
        for term in self.search_terms:
            if _fold_for_comparison(term) == _fold_for_comparison(self.name):
                raise ValueError(
                    f"activity '{self.name}' lists its own name as a search term; "
                    "remove it, the name is searched anyway"
                )
        return self

    @model_validator(mode="after")
    def require_custom_input_for_question(self) -> "ActivityItem":
        """Reject a question on a row that collects no free text."""
        if self.custom_input_question and not self.is_custom_input:
            raise ValueError(
                "custom_input_question is only allowed on activities with "
                f"is_custom_input=true (activity '{self.name}')"
            )
        return self

    @field_validator("custom_input_question")
    @classmethod
    def normalize_custom_input_question(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        text = v.strip()
        return text or None

    @field_validator("frequency")
    @classmethod
    def normalize_frequency(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        text = v.strip()
        return text or None

    @model_validator(mode="before")
    @classmethod
    def reject_removed_fields(cls, data: Any) -> Any:
        """Refuse the fields dropped in schema version 3, naming the replacement.

        `label` was inherited from an earlier frontend as a short title for a
        horizontal timeline bar. No client ever rendered it, and no shipped
        activities file set `short` or `vshort`; `label` had drifted into being
        searched, which is what `search_terms` now says outright. Ignoring the
        old keys would silently drop whatever an author put in them.
        """
        if not isinstance(data, dict):
            return data
        activity = data.get("name") or data.get("code")
        if "label" in data:
            raise ValueError(
                f"activity '{activity}' sets 'label', which no longer exists. "
                "It was never displayed; if it held words participants should be "
                "able to search for, move them into "
                '"search_terms": ["...", "..."] and delete the key.'
            )
        for removed in ("short", "vshort"):
            if removed in data:
                raise ValueError(
                    f"activity '{activity}' sets '{removed}', which no longer "
                    "exists: no client ever rendered it. Delete the key."
                )
        return data

    @model_validator(mode="before")
    @classmethod
    def reject_inline_frequency_options(cls, data: Any) -> Any:
        """Point an inline list at the set it should have been defined in.

        Before the sets existed, an activity carried its own `frequency_options`
        list. Ignoring the key now would silently drop every frequency choice of
        that activity, so it is refused by name.
        """
        if isinstance(data, dict) and "frequency_options" in data:
            name = data.get("name") or data.get("code")
            raise ValueError(
                f"activity '{name}' sets frequency_options inline; define the "
                "list once under 'frequency_option_sets' and reference it with "
                '"frequency": "<set name>"'
            )
        return data

    @property
    def frequency_options(self) -> Optional[List[FrequencyOption]]:
        """The choices this activity offers, resolved from `frequency`."""
        return self._frequency_options


class ActivityCategory(BaseModel):
    name: str
    activities: List[ActivityItem]
    color: Optional[str] = None


class TimelineConfig(BaseModel):
    name: str
    description: Optional[str] = None
    mode: str  # "single-choice" or "multiple-choice"
    min_coverage: Optional[int] = None
    # How many activities may cover the same minute (D27, PI answer to Q1).
    # Unset means the database default of 2.
    max_overlap: Optional[int] = None
    categories: List[ActivityCategory]

    @field_validator("mode")
    @classmethod
    def validate_mode(cls, v: str) -> str:
        valid_modes = ["single-choice", "multiple-choice"]
        if v not in valid_modes:
            raise ValueError(f'Timeline mode must be one of {valid_modes}, got "{v}"')
        return v

    @field_validator("min_coverage")
    @classmethod
    def validate_min_coverage(cls, v: Optional[int]) -> Optional[int]:
        if v is not None and (v < 0 or v > 1440):
            raise ValueError(
                f"min_coverage must be between 0 and 1440, got {v}"
            )  # day has 1440 minutes
        return v

    @field_validator("max_overlap")
    @classmethod
    def validate_max_overlap(cls, v: Optional[int]) -> Optional[int]:
        if v is not None and (v < 1 or v > 10):
            raise ValueError(f"max_overlap must be between 1 and 10, got {v}")
        return v


class GeneralConfig(BaseModel):
    experimentID: Optional[str] = None
    app_name: Optional[str] = None
    # Free-form authoring metadata (which app/version produced the file). NOT the
    # schema version - that is `schema_version` below.
    version: Optional[str] = None
    author: Optional[str] = None
    language: Optional[str] = None
    instructions: Optional[bool] = None
    primary_redirect_url: Optional[str] = None
    fallbackToCSV: Optional[bool] = None
    # Absent in files written before the key existed (treated as version 1).
    schema_version: Optional[int] = None

    @field_validator("schema_version", mode="before")
    @classmethod
    def validate_schema_version(cls, value: Optional[int]) -> Optional[int]:
        if value is None:
            return value
        version = coerce_schema_version(value)
        if (
            version > ACTIVITIES_SCHEMA_VERSION
            or version < OLDEST_READABLE_ACTIVITIES_SCHEMA_VERSION
        ):
            raise UnsupportedSchemaVersionError(
                "activities", version, ACTIVITIES_SCHEMA_VERSION
            )
        return version


class ActivitiesConfig(BaseModel):
    general: GeneralConfig
    # Optional choice lists that activities reference by name (`frequency`), so
    # the same options are authored once per language file instead of being
    # repeated on every activity that offers them.
    frequency_option_sets: Dict[str, List[FrequencyOption]] = {}
    timeline: Dict[str, TimelineConfig]

    @field_validator("frequency_option_sets")
    @classmethod
    def validate_frequency_option_sets(
        cls, v: Dict[str, List[FrequencyOption]]
    ) -> Dict[str, List[FrequencyOption]]:
        normalized: Dict[str, List[FrequencyOption]] = {}
        for raw_name, options in v.items():
            name = (raw_name or "").strip()
            if not name:
                raise ValueError("frequency_option_sets name must be a non-empty string")
            if name in normalized:
                raise ValueError(f"frequency_option_sets contains duplicate name '{name}'")
            normalized[name] = _validated_frequency_options(
                options, f"frequency_option_sets[{name}]"
            )
        return normalized

    @model_validator(mode="after")
    def resolve_frequency_option_sets(self) -> "ActivitiesConfig":
        """Attach each activity's referenced option list to the activity."""
        sets = self.frequency_option_sets or {}

        def resolve(activities: List[ActivityItem]) -> None:
            for activity in activities:
                name = activity.frequency
                if name:
                    options = sets.get(name)
                    if options is None:
                        raise ValueError(
                            f"activity '{activity.name}' (code {activity.code}) "
                            f"references unknown frequency option set '{name}'; "
                            f"defined sets: {sorted(sets) or 'none'}"
                        )
                    activity._frequency_options = options
                else:
                    activity._frequency_options = None
                resolve(activity.childItems)

        for timeline_config in self.timeline.values():
            for category in timeline_config.categories:
                resolve(category.activities)
        return self

    @field_validator("timeline")
    @classmethod
    def validate_timeline_keys(
        cls, v: Dict[str, TimelineConfig]
    ) -> Dict[str, TimelineConfig]:
        # Ensure at least one timeline exists
        if not v:
            raise ValueError("At least one timeline must be defined")

        # Validate timeline names don't contain invalid characters
        for timeline_name in v.keys():
            if not timeline_name.strip():
                raise ValueError("Timeline name cannot be empty or whitespace")
            if " " in timeline_name:
                raise ValueError(
                    f'Timeline name "{timeline_name}" cannot contain spaces'
                )

        return v

    @model_validator(mode="after")
    def validate_unique_activity_codes(self) -> "ActivitiesConfig":
        """Validate that all ActivityItem.code values are unique across all timelines"""
        seen_codes: Set[int] = set()
        duplicate_codes: Set[int] = set()
        duplicates_info: List[str] = []

        def check_activity_codes(
            activities: List[ActivityItem], parent_path: str = ""
        ) -> None:
            for activity in activities:
                # Check current activity
                if activity.code in seen_codes and activity.code not in duplicate_codes:
                    duplicate_codes.add(activity.code)
                    duplicates_info.append(
                        f"Code {activity.code} (activity: '{activity.name}'{parent_path})"
                    )
                seen_codes.add(activity.code)

                # Recursively check child items
                if activity.childItems:
                    child_path = f"{parent_path} -> child of '{activity.name}'"
                    check_activity_codes(activity.childItems, child_path)

        # Check all timelines
        for timeline_name, timeline_config in self.timeline.items():
            for category in timeline_config.categories:
                parent_path = (
                    f" in timeline '{timeline_name}', category '{category.name}'"
                )
                check_activity_codes(category.activities, parent_path)

        if duplicate_codes:
            error_msg = "Activity codes must be unique across all activities. "
            error_msg += f"Found {len(duplicate_codes)} duplicate code(s):\n"
            error_msg += "\n".join(duplicates_info)
            raise ValueError(error_msg)

        return self

    @model_validator(mode="after")
    def validate_activity_nesting_depth(self) -> "ActivitiesConfig":
        """Allow childItems only on top-level activities (max depth = 2)."""

        invalid_paths: List[str] = []

        for timeline_name, timeline_config in self.timeline.items():
            for category in timeline_config.categories:
                for activity in category.activities:
                    for child in activity.childItems:
                        if child.childItems:
                            for grandchild in child.childItems:
                                invalid_paths.append(
                                    (
                                        f"timeline '{timeline_name}' -> "
                                        f"category '{category.name}' -> "
                                        f"activity '{activity.name}' -> "
                                        f"child '{child.name}' -> "
                                        f"grandchild '{grandchild.name}'"
                                    )
                                )

        if invalid_paths:
            details = "\n".join(f"- {path}" for path in invalid_paths)
            raise ValueError(
                "Invalid activity nesting depth: found 3 levels of activities, "
                "but only 2 are allowed (top-level activity + one child level). "
                "The following paths exceed the allowed depth:\n"
                f"{details}"
            )

        return self


# Handle recursive ActivityItem
ActivityItem.model_rebuild()


def load_activities_config(config_path: str) -> ActivitiesConfig:
    """Load activities configuration from JSON file.

    @param config_path Path to the activities JSON configuration file.
    @return Parsed and validated activities configuration.
    """

    config_path = Path(config_path)

    if not config_path.exists():
        raise FileNotFoundError(
            f"Activities configuration file not found at '{config_path}'"
        )

    if config_path.suffix != ".json":
        raise ValueError(
            f"Activities config must be JSON file, got: {config_path.suffix}"
        )

    with open(config_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    return ActivitiesConfig(**data)


# ============================================================================
# Caching and Validation Helpers
# ============================================================================


@lru_cache(maxsize=10)
def get_cached_activities_config(config_path: str) -> ActivitiesConfig:
    """
    Load and cache activities config.
    Uses LRU cache to avoid repeated file reads.
    """
    return load_activities_config(config_path)


def get_all_activity_codes(config: ActivitiesConfig) -> Dict[int, Dict[str, Any]]:
    """
    Extract all activity codes from the config with their context.

    @param config Parsed activities configuration model.
    @return Dictionary mapping activity code to context metadata.
    """
    codes_info = {}

    def collect_codes(activities: List[ActivityItem], context: Dict[str, str]) -> None:
        for activity in activities:
            # Store code with context
            codes_info[activity.code] = {
                "name": activity.name,
                "search_terms": list(activity.search_terms),
                "color": activity.color,
                "examples": activity.examples,
                "frequency_options": [
                    {"key": option.key, "label": option.label}
                    for option in (activity.frequency_options or [])
                ]
                or None,
                "is_custom_input": activity.is_custom_input,
                "custom_input_question": activity.custom_input_question,
                "timeline": context.get("timeline"),
                "category": context.get("category"),
                "is_child": context.get("is_child", False),
                "parent_name": context.get("parent_name"),
            }

            # Recursively collect child items
            if activity.childItems:
                child_context = context.copy()
                child_context["is_child"] = True
                child_context["parent_name"] = activity.name
                collect_codes(activity.childItems, child_context)

    # Collect codes from all timelines
    for timeline_name, timeline_config in config.timeline.items():
        for category in timeline_config.categories:
            context = {"timeline": timeline_name, "category": category.name}
            collect_codes(category.activities, context)

    return codes_info


def get_activity_codes_by_timeline(config: ActivitiesConfig) -> Dict[str, Set[int]]:
    """
    Activity codes per timeline key, e.g. ``{"primary": {1101, ...}}``.

    A code belongs to exactly one timeline: `ActivitiesConfig` rejects duplicates
    across timelines, so these sets are disjoint. Lookups use them to keep a write
    on the timeline the client named instead of silently re-homing a code that
    belongs to another one.

    @param config Parsed activities configuration model.
    @return Mapping of timeline key to the codes it defines.
    """

    def collect(activities: List[ActivityItem], out: Set[int]) -> None:
        for activity in activities:
            out.add(activity.code)
            if activity.childItems:
                collect(activity.childItems, out)

    by_timeline: Dict[str, Set[int]] = {}
    for timeline_name, timeline_config in config.timeline.items():
        codes: Set[int] = set()
        for category in timeline_config.categories:
            collect(category.activities, codes)
        by_timeline[timeline_name] = codes

    return by_timeline


def get_activity_codes_set(config: ActivitiesConfig) -> Set[int]:
    """
    Get a simple set of all activity codes.

    @param config Parsed activities configuration model.
    @return Set of all activity codes in timelines/categories/children.
    """
    all_codes = set()

    def collect_codes_set(activities: List[ActivityItem]) -> None:
        for activity in activities:
            all_codes.add(activity.code)
            if activity.childItems:
                collect_codes_set(activity.childItems)

    for timeline_config in config.timeline.values():
        for category in timeline_config.categories:
            collect_codes_set(category.activities)

    return all_codes


@lru_cache(maxsize=10)
def get_cached_activity_codes(config_path: str) -> Set[int]:
    """
    Get cached set of activity codes for a config file.
    """
    config = get_cached_activities_config(config_path)
    return get_activity_codes_set(config)


def validate_activity_code(config_path: str, code: int) -> bool:
    """
    Validate that an activity code exists in the config.

    @param config_path Path to the activities JSON configuration file.
    @param code Activity code to validate.
    @return True when the code exists in the config, otherwise False.
    """
    valid_codes = get_cached_activity_codes(config_path)
    return code in valid_codes


def get_activity_info(config_path: str, code: int) -> Optional[Dict[str, Any]]:
    """
    Get detailed info about an activity by its code.

    @param config_path Path to the activities JSON configuration file.
    @param code Activity code to look up.
    @return Activity metadata dictionary or None if not found.
    """
    config = get_cached_activities_config(config_path)
    all_codes_info = get_all_activity_codes(config)
    return all_codes_info.get(code)


def validate_multiple_activity_codes(
    config_path: str, codes: List[int]
) -> Dict[str, Any]:
    """
    Validate multiple activity codes at once.

    @param config_path Path to the activities JSON configuration file.
    @param codes List of activity codes to validate.
    @return Validation result with `valid`, `invalid`, and `all_valid` fields.
    """
    valid_codes = get_cached_activity_codes(config_path)
    results = {"valid": [], "invalid": [], "all_valid": True}

    for code in codes:
        if code in valid_codes:
            results["valid"].append(code)
        else:
            results["invalid"].append(code)
            results["all_valid"] = False

    return results


def get_num_activities_in_cfgfile_per_timeline(config_path: str) -> Dict[str, int]:
    """
    Get the number of activities defined in the config file per timeline.

    @param config_path Path to the activities JSON configuration file.
    @return Dictionary mapping timeline name to number of activities (including child items).
    """
    config = get_cached_activities_config(config_path)
    timeline_counts = {}

    def count_activities(activities: List[ActivityItem]) -> int:
        count = 0
        for activity in activities:
            count += 1  # Count current activity
            if activity.childItems:
                count += count_activities(
                    activity.childItems
                )  # Count child items recursively
        return count

    for timeline_name, timeline_config in config.timeline.items():
        total_count = 0
        for category in timeline_config.categories:
            total_count += count_activities(category.activities)
        timeline_counts[timeline_name] = total_count

    return timeline_counts


def get_num_categories_in_cfgfile_per_timeline(config_path: str) -> Dict[str, int]:
    """
    Get the number of categories defined in the config file per timeline.

    @param config_path Path to the activities JSON configuration file.
    @return Dictionary mapping timeline name to number of categories.
    """
    config = get_cached_activities_config(config_path)
    timeline_category_counts = {}

    for timeline_name, timeline_config in config.timeline.items():
        category_count = len(timeline_config.categories)
        timeline_category_counts[timeline_name] = category_count

    return timeline_category_counts


def compute_activity_path_from_config(
    timeline_key: str,
    category_name: str,
    activity: "ActivityItem",
    parent_name: Optional[str] = None,
    short: bool = False,
    no_duplicate_parts: bool = False,
) -> str:
    """Compute the frontend_path string for an ActivityItem from the config file.

    Mirrors the logic of compute_activity_path() in api.py, adapted for config-file
    activities (which have no parent_activity_code, original_selection, etc.).

    @param timeline_key  The timeline key (e.g. 'primary').
    @param category_name The category name the activity belongs to.
    @param activity      The ActivityItem.
    @param parent_name   Parent activity name if this is a child item, otherwise None.
    @param short         Whether to omit the "timeline:" and "category:" prefixes for a more concise path (e.g. "primary > General Activities > activity:Sleeping").
    @param no_duplicate_parts Whether to avoid duplicate parts in the path. Forces short mode.
    @return Path string in the same format as activity_path_frontend on DB rows.
    """

    timeline_key_part = "" if no_duplicate_parts else timeline_key
    parts = [timeline_key_part] if short else [f"timeline:{timeline_key}"]
    if category_name and category_name.strip():
        category_name_part = "" if no_duplicate_parts else category_name
        if short:
            parts.append(category_name_part)
        else:
            parts.append(f"category:{category_name}")
    if parent_name:
        parent_name_part = "" if no_duplicate_parts else parent_name
        if short:
            parts.append(parent_name_part)
        else:
            parts.append(f"parent:{parent_name}")
    if short:
        parts.append(activity.name)
    else:
        parts.append(f"activity:{activity.name}")

    # remove all empty parts (like "") to avoid " >  > " in the path
    parts = [part for part in parts if part]

    return " > ".join(parts)


def get_activities_cfg_text(
    config: ActivitiesConfig, short: bool = False, no_duplicate_parts: bool = False
) -> str:
    """Build a condensed multi-line text representation of all activities in the config.

    Format::

        Timeline: primary (Main Activity)
          Category: General Activities
            1101  timeline:primary > category:General Activities > activity:Sleeping
            1104  ...
          Category: Travel & Transit
            1110  timeline:primary > category:Travel & Transit > activity:Travelling
              1111  timeline:primary > category:Travel & Transit > parent:Travelling > activity:Travelling: walking

    Child items are indented one additional level beyond their parent.

    @param config Parsed activities configuration.
    @return Multi-line string.
    """
    lines: List[str] = []
    for timeline_key, timeline_cfg in config.timeline.items():
        lines.append(f"Timeline: {timeline_key} ({timeline_cfg.name})")
        for category in timeline_cfg.categories:
            lines.append(f"  Category: {category.name}")
            for activity in category.activities:
                path = compute_activity_path_from_config(
                    timeline_key,
                    category.name,
                    activity,
                    short=short,
                    no_duplicate_parts=no_duplicate_parts,
                )
                lines.append(f"    {activity.code}  {path}")
                for child in activity.childItems:
                    child_path = compute_activity_path_from_config(
                        timeline_key,
                        category.name,
                        child,
                        parent_name=activity.name,
                        short=short,
                        no_duplicate_parts=no_duplicate_parts,
                    )
                    lines.append(f"      {child.code}  {child_path}")
    return "\n".join(lines)


def get_activities_cfg_text_for_path(
    config_path: str, short: bool = False, no_duplicate_parts: bool = False
) -> str:
    """Convenience wrapper: load (cached) config from *config_path* and return its condensed text.

    @param config_path Path to the activities JSON configuration file.
    @param short       Whether to use the short path format.
    @return Multi-line condensed text of all activities.
    """
    config = get_cached_activities_config(config_path)
    return get_activities_cfg_text(
        config, short=short, no_duplicate_parts=no_duplicate_parts
    )
