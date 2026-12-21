import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from trac_timeuse.parsers.studies_config import (
    CfgFileStudies,
    load_studies_config,
)


def _valid_studies_payload() -> dict:
    return {
        "studies": [
            {
                "name": "Demo Study",
                "name_short": "demo_study",
                "description": "Short description",
                "day_labels": [
                    {
                        "name": "day1",
                        "display_order": 1,
                        "display_names": {"en": "Day 1", "sv": "Day 1"},
                    }
                ],
                "study_participant_ids": ["p1"],
                "allow_unlisted_participants": False,
                "default_language": "en",
                "activities_json_files": {
                    "en": "activities_default.json",
                    "sv": "activities_default.sv.json",
                },
                "data_collection_start": "2024-01-01T00:00:00Z",
                "data_collection_end": "2024-01-07T00:00:00Z",
            }
        ]
    }


def _minimal_activities_payload(codes: list[int]) -> dict:
    return {
        "general": {"app_name": "TRAC"},
        "timeline": {
            "primary": {
                "name": "Primary",
                "mode": "single-choice",
                "categories": [
                    {
                        "name": "Main",
                        "activities": [
                            {"name": f"Activity {code}", "code": code} for code in codes
                        ],
                    }
                ],
            }
        },
    }


def _with_frequency_options(payload: dict, options: list[dict], name: str = "occasionally") -> dict:
    """Give the payload's first activity a frequency option set, by reference."""
    payload.setdefault("frequency_option_sets", {})[name] = options
    payload["timeline"]["primary"]["categories"][0]["activities"][0]["frequency"] = name
    return payload


def _write_default_multilingual_activities(
    tmp_path, codes_en: list[int] | None = None, codes_sv: list[int] | None = None
):
    en_codes = codes_en or [100, 200, 300]
    sv_codes = codes_sv or en_codes

    (tmp_path / "activities_default.json").write_text(
        json.dumps(_minimal_activities_payload(en_codes)),
        encoding="utf-8",
    )
    (tmp_path / "activities_default.sv.json").write_text(
        json.dumps(_minimal_activities_payload(sv_codes)),
        encoding="utf-8",
    )


def _external_task_payload(task_key: str, *, confirmation_type: str = "none") -> dict:
    return {
        "task_key": task_key,
        "name": {"en": "Payment Survey"},
        "description": {"en": "Complete payment handoff."},
        "outbound_url": "https://example.org/payment?pid={participant_id}&study={study_name}&task={task_key}&token={survey_token}",
        "confirmation_type": confirmation_type,
        "outbound_tokens": [
            {
                "name": "survey_token",
                "by_participant": {
                    "p1": "tok-1",
                },
            }
        ],
    }


def test_load_studies_config_from_json(tmp_path):
    _write_default_multilingual_activities(tmp_path)
    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(_valid_studies_payload()), encoding="utf-8")

    config = load_studies_config(str(config_file))

    assert len(config.studies) == 1
    assert config.studies[0].name_short == "demo_study"
    assert config.studies[0].default_language == "en"
    assert sorted(config.studies[0].get_supported_languages()) == ["en", "sv"]


def test_inactivity_timeout_defaults_to_off_for_open_and_closed_studies(tmp_path):
    _write_default_multilingual_activities(tmp_path)

    for allow_unlisted in (False, True):
        payload = _valid_studies_payload()
        study = payload["studies"][0]
        study.pop("inactivity_timeout_minutes", None)
        study["allow_unlisted_participants"] = allow_unlisted
        if allow_unlisted:
            study["study_participant_ids"] = []
        config_file = tmp_path / f"studies_config_{allow_unlisted}.json"
        config_file.write_text(json.dumps(payload), encoding="utf-8")

        config = load_studies_config(str(config_file))
        assert config.studies[0].inactivity_timeout_minutes == 0


def test_inactivity_timeout_explicit_zero_and_positive_value_are_kept(tmp_path):
    _write_default_multilingual_activities(tmp_path)

    for value in (0, 12):
        payload = _valid_studies_payload()
        payload["studies"][0]["inactivity_timeout_minutes"] = value
        config_file = tmp_path / f"studies_config_{value}.json"
        config_file.write_text(json.dumps(payload), encoding="utf-8")

        config = load_studies_config(str(config_file))
        assert config.studies[0].inactivity_timeout_minutes == value


def test_load_studies_config_rejects_an_invalid_participant_id(tmp_path):
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["studies"][0]["study_participant_ids"] = ["p1", "not a pid"]
    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="Invalid participant ids"):
        load_studies_config(str(config_file))


def test_load_studies_config_rejects_a_blank_participant_id(tmp_path):
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["studies"][0]["study_participant_ids"] = ["p1", " "]
    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="empty"):
        load_studies_config(str(config_file))


@pytest.mark.parametrize(
    "bad_name_short", ["", "a", "Demo", "demo-study", "demo study", "a" * 51]
)
def test_load_studies_config_rejects_an_invalid_name_short(tmp_path, bad_name_short):
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["studies"][0]["name_short"] = bad_name_short
    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="Invalid name_short of study"):
        load_studies_config(str(config_file))


def test_load_studies_config_strips_name_short_whitespace(tmp_path):
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["studies"][0]["name_short"] = "  demo_study  "
    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    config = load_studies_config(str(config_file))

    assert config.studies[0].name_short == "demo_study"


def test_load_studies_config_accepts_external_tasks(tmp_path):
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["studies"][0]["external_tasks"] = [_external_task_payload("payment")]

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    config = load_studies_config(str(config_file))

    assert len(config.studies[0].external_tasks) == 1
    assert config.studies[0].external_tasks[0].task_key == "payment"


def test_load_studies_config_accepts_require_diary_before_external_tasks_setting(
    tmp_path,
):
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["studies"][0]["require_diary_before_external_tasks"] = True

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    config = load_studies_config(str(config_file))

    assert config.studies[0].require_diary_before_external_tasks is True


def test_load_studies_config_allow_skip_timeuse_defaults_false(tmp_path):
    """Skipping the diary is opt-in: a diary-only study never offers it.

    The option is meant for studies where the diary is one part of a longer
    protocol; a button that ends the study must not appear by accident.
    """
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    config = load_studies_config(str(config_file))

    assert config.studies[0].allow_skip_timeuse is False


def test_load_studies_config_accepts_allow_skip_timeuse_setting(tmp_path):
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["studies"][0]["allow_skip_timeuse"] = True

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    config = load_studies_config(str(config_file))

    assert config.studies[0].allow_skip_timeuse is True


def test_load_studies_config_review_skip_option_defaults_true(tmp_path):
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    config = load_studies_config(str(config_file))

    assert config.studies[0].show_skip_option_in_review_screen is True


def test_load_studies_config_accepts_review_skip_option_setting(tmp_path):
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["studies"][0]["show_skip_option_in_review_screen"] = False

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    config = load_studies_config(str(config_file))

    assert config.studies[0].show_skip_option_in_review_screen is False


def test_load_studies_config_num_recent_activities_shown_defaults_to_five(tmp_path):
    """Existing studies keep the "Used recently" row the client used to hard-code."""
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    config = load_studies_config(str(config_file))

    assert config.studies[0].num_recent_activities_shown == 5


def test_load_studies_config_accepts_zero_recent_activities_shown(tmp_path):
    """0 is a real setting, not a missing value: it hides the shortcut row."""
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["studies"][0]["num_recent_activities_shown"] = 0

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    config = load_studies_config(str(config_file))

    assert config.studies[0].num_recent_activities_shown == 0


def test_load_studies_config_rejects_negative_recent_activities_shown(tmp_path):
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["studies"][0]["num_recent_activities_shown"] = -1

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="num_recent_activities_shown"):
        load_studies_config(str(config_file))


def test_load_studies_config_save_browser_identification_defaults_false(tmp_path):
    """Browser/device identification is opt-in and must stay off unless asked for."""
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    config = load_studies_config(str(config_file))

    assert config.studies[0].save_browser_identification is False


def test_load_studies_config_accepts_save_browser_identification_opt_in(tmp_path):
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["studies"][0]["save_browser_identification"] = True

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    config = load_studies_config(str(config_file))

    assert config.studies[0].save_browser_identification is True


def test_load_studies_config_is_listed_publicly_defaults_false(tmp_path):
    """The public study list is opt-in: a config that says nothing stays unlisted."""
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    config = load_studies_config(str(config_file))

    assert config.studies[0].is_listed_publicly is False


def test_load_studies_config_accepts_is_listed_publicly_for_an_open_study(tmp_path):
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["studies"][0]["allow_unlisted_participants"] = True
    payload["studies"][0]["is_listed_publicly"] = True

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    config = load_studies_config(str(config_file))

    assert config.studies[0].is_listed_publicly is True


def test_load_studies_config_rejects_is_listed_publicly_for_a_closed_study(tmp_path):
    """A closed study cannot be joined from the public list, so listing it is an error.

    Silently ignoring the flag would leave a config that says "listed" next to a
    study that never appears, which is exactly the confusion the error prevents.
    """
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["studies"][0]["allow_unlisted_participants"] = False
    payload["studies"][0]["is_listed_publicly"] = True

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="is_listed_publicly requires an open study"):
        load_studies_config(str(config_file))


def _external_task_payload_open_pool(
    task_key: str,
    *,
    pool_tokens: list[str] | None = None,
    confirmation_type: str = "callback",
) -> dict:
    """Build an external task payload using open_pool instead of by_participant."""
    tokens = pool_tokens if pool_tokens is not None else ["open-tok-1", "open-tok-2"]
    return {
        "task_key": task_key,
        "name": {"en": "Payment Survey"},
        "description": {"en": "Complete payment handoff."},
        "outbound_url": "https://example.org/payment?pid={participant_id}&study={study_name}&task={task_key}&token={survey_token}",
        "confirmation_type": confirmation_type,
        "outbound_tokens": [
            {
                "name": "survey_token",
                "open_pool": tokens,
            }
        ],
        "callback_token_name": "survey_token",
    }


def test_load_studies_config_accepts_external_tasks_with_open_pool(tmp_path):
    """Open studies with open_pool tokens should load successfully."""
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["studies"][0]["allow_unlisted_participants"] = True
    payload["studies"][0]["study_participant_ids"] = []
    payload["studies"][0]["external_tasks"] = [
        _external_task_payload_open_pool("payment")
    ]

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    config = load_studies_config(str(config_file))

    assert len(config.studies[0].external_tasks) == 1
    assert config.studies[0].external_tasks[0].task_key == "payment"
    assert config.studies[0].external_tasks[0].outbound_tokens[0].open_pool == [
        "open-tok-1",
        "open-tok-2",
    ]


def test_load_studies_config_rejects_open_pool_for_closed_study(tmp_path):
    """Closed studies should not accept open_pool tokens."""
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["studies"][0]["external_tasks"] = [
        _external_task_payload_open_pool("payment")
    ]

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="closed studies require 'by_participant'"):
        load_studies_config(str(config_file))


def test_load_studies_config_rejects_both_by_participant_and_open_pool(tmp_path):
    """Token groups must not define both by_participant and open_pool."""
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["studies"][0]["external_tasks"] = [
        {
            "task_key": "payment",
            "name": {"en": "Payment"},
            "description": {"en": "Pay."},
            "outbound_url": "https://example.org/p?token={survey_token}",
            "confirmation_type": "callback",
            "outbound_tokens": [
                {
                    "name": "survey_token",
                    "by_participant": {"p1": "tok-1"},
                    "open_pool": ["tok-2"],
                }
            ],
        }
    ]

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(
        ValueError,
        match="must use either 'by_participant' or 'open_pool', not both",
    ):
        load_studies_config(str(config_file))


def test_load_studies_config_rejects_neither_by_participant_nor_open_pool(tmp_path):
    """Token groups must define at least one of by_participant or open_pool."""
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["studies"][0]["external_tasks"] = [
        {
            "task_key": "payment",
            "name": {"en": "Payment"},
            "description": {"en": "Pay."},
            "outbound_url": "https://example.org/p?token={survey_token}",
            "confirmation_type": "callback",
            "outbound_tokens": [{"name": "survey_token"}],
        }
    ]

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(
        ValueError,
        match="must define either 'by_participant' or 'open_pool'",
    ):
        load_studies_config(str(config_file))


def test_load_studies_config_rejects_empty_open_pool_tokens(tmp_path):
    """open_pool tokens must be non-empty strings."""
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["studies"][0]["allow_unlisted_participants"] = True
    payload["studies"][0]["study_participant_ids"] = []
    payload["studies"][0]["external_tasks"] = [
        _external_task_payload_open_pool("payment", pool_tokens=["good", "  "])
    ]

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="contains empty token values"):
        load_studies_config(str(config_file))


def test_load_studies_config_rejects_duplicate_open_pool_tokens(tmp_path):
    """open_pool must not contain duplicate tokens."""
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["studies"][0]["allow_unlisted_participants"] = True
    payload["studies"][0]["study_participant_ids"] = []
    payload["studies"][0]["external_tasks"] = [
        _external_task_payload_open_pool("payment", pool_tokens=["dup", "dup"])
    ]

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="contains duplicate tokens"):
        load_studies_config(str(config_file))


def test_load_studies_config_rejects_external_tasks_with_wrong_token_count(tmp_path):
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["studies"][0]["study_participant_ids"] = ["p1", "p2"]
    payload["studies"][0]["external_tasks"] = [_external_task_payload("payment")]

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(
        ValueError, match="must define tokens for exactly the study participants"
    ):
        load_studies_config(str(config_file))


def test_load_studies_config_allows_a_closed_task_without_tokens_yet(tmp_path):
    """An empty by_participant map means "no tokens generated yet".

    The runtime-config export deliberately carries no credentials, so every
    token group is written empty and has to import back. A *partial* map is
    still an error (see the wrong-count test above).
    """
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["studies"][0]["study_participant_ids"] = ["p1", "p2"]
    task = _external_task_payload("payment")
    task["outbound_tokens"] = [{"name": "survey_token", "by_participant": {}}]
    payload["studies"][0]["external_tasks"] = [task]

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    config = load_studies_config(str(config_file))

    assert config.studies[0].external_tasks[0].outbound_tokens[0].by_participant == {}


def test_load_studies_config_allows_an_open_task_with_an_empty_pool(tmp_path):
    """An open study's task may have no pool tokens yet (same restore contract)."""
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["studies"][0]["allow_unlisted_participants"] = True
    payload["studies"][0]["study_participant_ids"] = []
    payload["studies"][0]["external_tasks"] = [
        _external_task_payload_open_pool("payment", pool_tokens=[])
    ]

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    config = load_studies_config(str(config_file))

    assert config.studies[0].external_tasks[0].outbound_tokens[0].open_pool == []


def test_load_studies_config_rejects_external_tasks_with_unsupported_confirmation_type(
    tmp_path,
):
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    external_task = _external_task_payload("payment")
    external_task["confirmation_type"] = "email"
    payload["studies"][0]["external_tasks"] = [external_task]

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="unsupported confirmation_type"):
        load_studies_config(str(config_file))


def test_load_studies_config_rejects_external_tasks_with_invalid_task_level(tmp_path):
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    external_task = _external_task_payload("payment")
    external_task["task_level"] = 0
    payload["studies"][0]["external_tasks"] = [external_task]

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="task_level must be an integer >= 1"):
        load_studies_config(str(config_file))


def test_load_studies_config_accepts_external_task_self_confirmation(tmp_path):
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    external_task = _external_task_payload("payment", confirmation_type="callback")
    external_task["allow_self_confirmation"] = True
    external_task["self_confirmation_delay_minutes"] = 15
    payload["studies"][0]["external_tasks"] = [external_task]

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    config = load_studies_config(str(config_file))

    loaded = config.studies[0].external_tasks[0]
    assert loaded.allow_self_confirmation is True
    assert loaded.self_confirmation_delay_minutes == 15


def test_external_task_self_confirmation_defaults_off(tmp_path):
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["studies"][0]["external_tasks"] = [
        _external_task_payload("payment", confirmation_type="callback")
    ]

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    loaded = load_studies_config(str(config_file)).studies[0].external_tasks[0]
    assert loaded.allow_self_confirmation is False
    assert loaded.self_confirmation_delay_minutes == 5


def test_load_studies_config_rejects_self_confirmation_without_callback(tmp_path):
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    external_task = _external_task_payload("payment", confirmation_type="none")
    external_task["allow_self_confirmation"] = True
    payload["studies"][0]["external_tasks"] = [external_task]

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(
        ValueError,
        match="allow_self_confirmation requires confirmation_type 'callback'",
    ):
        load_studies_config(str(config_file))


@pytest.mark.parametrize(
    "delay, expected_message",
    [
        (True, "Input should be a valid integer"),
        (-1, "self_confirmation_delay_minutes must be an integer between 0 and 1440"),
        (1441, "self_confirmation_delay_minutes must be an integer between 0 and 1440"),
    ],
)
def test_load_studies_config_rejects_invalid_self_confirmation_delay(
    tmp_path, delay, expected_message
):
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    external_task = _external_task_payload("payment", confirmation_type="callback")
    external_task["self_confirmation_delay_minutes"] = delay
    payload["studies"][0]["external_tasks"] = [external_task]

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match=expected_message):
        load_studies_config(str(config_file))


def test_external_task_effective_config_keeps_self_confirmation_fields(tmp_path):
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    external_task = _external_task_payload("payment", confirmation_type="callback")
    external_task["allow_self_confirmation"] = True
    external_task["self_confirmation_delay_minutes"] = 20
    payload["studies"][0]["external_tasks"] = [external_task]
    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    loaded = load_studies_config(str(config_file)).studies[0].external_tasks[0]

    from trac_timeuse.parsers.studies_config import get_external_task_effective_config

    effective = get_external_task_effective_config(loaded)
    assert effective["allow_self_confirmation"] is True
    assert effective["self_confirmation_delay_minutes"] == 20


def test_load_studies_config_rejects_external_tasks_with_duplicate_task_keys(tmp_path):
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    task_a = _external_task_payload("payment", confirmation_type="none")
    task_b = _external_task_payload("payment", confirmation_type="callback")
    task_b["outbound_tokens"][0]["by_participant"]["p1"] = "tok-2"
    payload["studies"][0]["external_tasks"] = [task_a, task_b]

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="duplicate external task key"):
        load_studies_config(str(config_file))


def test_load_studies_config_rejects_invalid_name_short(tmp_path):
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["studies"][0]["name_short"] = "Demo-Study"

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="name_short"):
        load_studies_config(str(config_file))


def test_load_studies_config_rejects_missing_daylabel_translation_for_existing_activity_language(
    tmp_path,
):
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["studies"][0]["day_labels"][0]["display_names"] = {"en": "Day 1"}

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="missing translated display names"):
        load_studies_config(str(config_file))


def test_load_studies_config_rejects_missing_day_labels_field(tmp_path):
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["studies"][0].pop("day_labels", None)

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="day_labels"):
        load_studies_config(str(config_file))


def test_load_studies_config_rejects_empty_day_labels(tmp_path):
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["studies"][0]["day_labels"] = []

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="day_labels"):
        load_studies_config(str(config_file))


def test_load_studies_config_rejects_duplicate_day_label_names(tmp_path):
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["studies"][0]["day_labels"] = [
        {
            "name": "day1",
            "display_order": 0,
            "display_names": {"en": "Day 1", "sv": "Day 1"},
        },
        {
            "name": "day1",
            "display_order": 1,
            "display_names": {"en": "Day One", "sv": "Day One"},
        },
    ]

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="duplicate name"):
        load_studies_config(str(config_file))


def test_load_studies_config_rejects_mismatching_activity_code_sets_across_languages(
    tmp_path,
):
    _write_default_multilingual_activities(
        tmp_path, codes_en=[100, 200], codes_sv=[100, 300]
    )
    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(_valid_studies_payload()), encoding="utf-8")

    with pytest.raises(ValueError, match="inconsistent activity code sets"):
        load_studies_config(str(config_file))


def test_load_studies_config_accepts_matching_activity_code_sets_across_languages(
    tmp_path,
):
    _write_default_multilingual_activities(
        tmp_path, codes_en=[100, 200, 300], codes_sv=[100, 200, 300]
    )
    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(_valid_studies_payload()), encoding="utf-8")

    config = load_studies_config(str(config_file))
    assert len(config.studies) == 1


def test_load_studies_config_warns_for_extra_text_language_without_activities_file(
    tmp_path, caplog
):
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["studies"][0]["study_text_intro"] = {
        "en": "English intro",
        "sv": "Swedish intro",
    }
    payload["studies"][0]["study_text_intro"]["de"] = (
        "Zusätzlicher Text ohne Activities-Datei"
    )

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    config = load_studies_config(str(config_file))
    assert len(config.studies) == 1
    assert config.studies[0].get_supported_languages() == ["en", "sv"]
    assert "extra language 'de'" in caplog.text


def test_load_studies_config_warns_for_extra_daylabel_language_without_activities_file(
    tmp_path, caplog
):
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["studies"][0]["day_labels"][0]["display_names"]["de"] = "Tag 1"

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    config = load_studies_config(str(config_file))
    assert len(config.studies) == 1
    assert config.studies[0].get_supported_languages() == ["en", "sv"]
    assert "defines extra translation languages ['de']" in caplog.text


def test_load_studies_config_uses_explicit_supported_languages_subset(tmp_path):
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["studies"][0]["supported_languages"] = ["en"]

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    config = load_studies_config(str(config_file))
    study = config.studies[0]

    assert study.get_supported_languages() == ["en"]
    assert study.get_supported_activities_json_files() == {
        "en": "activities_default.json",
    }


def test_load_studies_config_rejects_supported_languages_missing_text_translation(
    tmp_path,
):
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["studies"][0]["supported_languages"] = ["en", "sv"]
    payload["studies"][0]["study_text_intro"] = {
        "en": "English intro only",
    }

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(
        ValueError,
        match="study_text_intro is missing translations for supported_languages",
    ):
        load_studies_config(str(config_file))


def test_load_studies_config_accepts_study_text_instructions_title(tmp_path):
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["studies"][0]["study_text_instructions_title"] = {
        "en": "English title",
        "sv": "Svensk titel",
    }

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    config = load_studies_config(str(config_file))
    study = config.studies[0]

    assert study.get_study_text("study_text_instructions_title", "sv") == "Svensk titel"
    assert (
        study.get_study_text("study_text_instructions_title", "en") == "English title"
    )


def test_load_studies_config_rejects_missing_title_translation(tmp_path):
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["studies"][0]["supported_languages"] = ["en", "sv"]
    payload["studies"][0]["study_text_instructions_title"] = {
        "en": "English title only",
    }

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(
        ValueError,
        match="study_text_instructions_title is missing translations for supported_languages",
    ):
        load_studies_config(str(config_file))


def test_load_studies_config_rejects_supported_language_without_activity_file(tmp_path):
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["studies"][0]["supported_languages"] = ["en", "de"]

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(
        ValueError,
        match="supported_languages contains languages without activities configuration",
    ):
        load_studies_config(str(config_file))


def test_load_studies_config_ignores_unsupported_language_file_for_code_consistency(
    tmp_path,
):
    _write_default_multilingual_activities(
        tmp_path, codes_en=[100, 200], codes_sv=[100, 200]
    )
    (tmp_path / "activities_default.de.json").write_text(
        json.dumps(_minimal_activities_payload([999])),
        encoding="utf-8",
    )

    payload = _valid_studies_payload()
    payload["studies"][0]["activities_json_files"]["de"] = "activities_default.de.json"
    payload["studies"][0]["supported_languages"] = ["en", "sv"]

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    config = load_studies_config(str(config_file))
    assert len(config.studies) == 1


def test_load_studies_config_accepts_embedded_activities_json_data(tmp_path):
    payload = _valid_studies_payload()
    payload["studies"][0].pop("activities_json_files", None)
    payload["studies"][0]["supported_languages"] = ["en", "sv"]
    payload["studies"][0]["activities_json_data"] = {
        "en": _minimal_activities_payload([100, 200]),
        "sv": _minimal_activities_payload([100, 200]),
    }

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    config = load_studies_config(str(config_file))
    study = config.studies[0]
    assert study.get_supported_languages() == ["en", "sv"]
    assert set(study.get_supported_activities_json_data().keys()) == {"en", "sv"}
    assert study.get_supported_activities_json_files() == {}


def test_load_studies_config_rejects_mismatching_codes_for_mixed_file_and_embedded_data(
    tmp_path,
):
    _write_default_multilingual_activities(
        tmp_path, codes_en=[100, 200], codes_sv=[100, 200]
    )
    payload = _valid_studies_payload()
    payload["studies"][0]["activities_json_data"] = {
        "sv": _minimal_activities_payload([100, 999]),
    }

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="inconsistent activity code sets"):
        load_studies_config(str(config_file))


def test_load_studies_config_rejects_frequency_option_presence_mismatch_across_languages(
    tmp_path,
):
    en_payload = _minimal_activities_payload([100, 200])
    sv_payload = _minimal_activities_payload([100, 200])

    _with_frequency_options(en_payload, [{"key": "monthly", "label": "Monthly"}])

    (tmp_path / "activities_default.json").write_text(
        json.dumps(en_payload), encoding="utf-8"
    )
    (tmp_path / "activities_default.sv.json").write_text(
        json.dumps(sv_payload), encoding="utf-8"
    )

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(_valid_studies_payload()), encoding="utf-8")

    with pytest.raises(
        ValueError, match="inconsistent activity frequency_options across languages"
    ):
        load_studies_config(str(config_file))


def test_load_studies_config_rejects_frequency_option_key_mismatch_across_languages(
    tmp_path,
):
    en_payload = _minimal_activities_payload([100, 200])
    sv_payload = _minimal_activities_payload([100, 200])

    _with_frequency_options(
        en_payload,
        [
            {"key": "bi_weekly", "label": "Bi-weekly"},
            {"key": "monthly", "label": "Monthly"},
        ],
    )
    _with_frequency_options(
        sv_payload,
        [
            {"key": "annan_vecka", "label": "Varannan vecka"},
            {"key": "monthly", "label": "Manadsvis"},
        ],
    )

    (tmp_path / "activities_default.json").write_text(
        json.dumps(en_payload), encoding="utf-8"
    )
    (tmp_path / "activities_default.sv.json").write_text(
        json.dumps(sv_payload), encoding="utf-8"
    )

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(_valid_studies_payload()), encoding="utf-8")

    with pytest.raises(
        ValueError, match="inconsistent activity frequency_options across languages"
    ):
        load_studies_config(str(config_file))


def test_load_studies_config_accepts_matching_frequency_option_keys_across_languages(
    tmp_path,
):
    en_payload = _minimal_activities_payload([100, 200])
    sv_payload = _minimal_activities_payload([100, 200])

    _with_frequency_options(
        en_payload,
        [
            {"key": "bi_weekly", "label": "Bi-weekly"},
            {"key": "monthly", "label": "Monthly"},
        ],
    )
    _with_frequency_options(
        sv_payload,
        [
            {"key": "bi_weekly", "label": "Varannan vecka"},
            {"key": "monthly", "label": "Manadsvis"},
        ],
    )

    (tmp_path / "activities_default.json").write_text(
        json.dumps(en_payload), encoding="utf-8"
    )
    (tmp_path / "activities_default.sv.json").write_text(
        json.dumps(sv_payload), encoding="utf-8"
    )

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(_valid_studies_payload()), encoding="utf-8")

    config = load_studies_config(str(config_file))
    assert len(config.studies) == 1


def test_load_studies_config_rejects_unknown_top_level_field(tmp_path):
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["unexpected_root_key_typo"] = True

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="Unknown field 'unexpected_root_key_typo'"):
        load_studies_config(str(config_file))


def test_load_studies_config_rejects_unknown_study_field(tmp_path):
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["studies"][0]["allow_skip_timeus"] = False

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="Unknown field 'allow_skip_timeus'"):
        load_studies_config(str(config_file))


def test_load_studies_config_rejects_unknown_nested_day_label_field(tmp_path):
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["studies"][0]["day_labels"][0]["display_namess"] = {"en": "Typo"}

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="Unknown field 'display_namess'"):
        load_studies_config(str(config_file))


def test_load_studies_config_day_start_minutes_defaults_to_midnight(tmp_path):
    """New studies start their reporting day at midnight (D26)."""
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    config = load_studies_config(str(config_file))

    assert config.studies[0].day_start_minutes == 0


def test_shipped_studies_declare_their_reporting_day():
    """Every seeded study must say where its day starts, not inherit a default.

    The pilot studies in `studies_config.json` were filled in through the old
    frontend, whose reporting day runs 04:00-04:00 and whose participants enter
    one 04:00-01:00 record per day. Under the midnight default that record covers
    20 hours of its own day, so a study with `min_coverage: 1440` would look
    incomplete and reject the submission - which is exactly what happened on a
    freshly imported database while a migrated one (where the migration sets 240)
    was fine. Requiring the field makes the decision explicit for every study.
    """
    from pathlib import Path

    path = Path(__file__).resolve().parents[2] / "studies_config.json"
    payload = json.loads(path.read_text(encoding="utf-8"))

    missing = [
        study["name_short"]
        for study in payload["studies"]
        if "day_start_minutes" not in study
    ]
    assert not missing, (
        "these studies in studies_config.json do not declare day_start_minutes: "
        f"{missing}"
    )


def test_shipped_legacy_studies_use_the_04_00_reporting_day():
    """The seeded studies belong to the old frontend, so they keep its day window."""
    from pathlib import Path

    path = Path(__file__).resolve().parents[2] / "studies_config.json"
    payload = json.loads(path.read_text(encoding="utf-8"))

    wrong = [
        study["name_short"]
        for study in payload["studies"]
        if study["day_start_minutes"] != 240
    ]
    assert not wrong, (
        "a study written for the old frontend must keep the 04:00 day window "
        f"(the migration sets 240 for existing databases too): {wrong}"
    )


def test_shipped_studies_state_skip_behaviour_explicitly():
    """Every shipped study must say whether skipping the diary is allowed.

    Relying on the (opt-in, default-off) setting once silently removed the skip
    button from the legacy demo studies, which the old app's E2E suite drives:
    the fixture study `default` is expected to offer skipping.
    """
    backend_root = Path(__file__).resolve().parents[2]
    config = json.loads((backend_root / "studies_config.json").read_text())

    implicit = [
        study["name_short"]
        for study in config["studies"]
        if "allow_skip_timeuse" not in study
    ]

    assert (
        not implicit
    ), f"state allow_skip_timeuse explicitly for these studies: {implicit}"


def test_load_studies_config_accepts_participant_display_names(tmp_path):
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["studies"][0]["participant_display_names"] = {"p1": "  Jörg  "}
    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    config = load_studies_config(str(config_file))

    # Normalized on read, so the fixture and the DB agree on one spelling.
    assert config.studies[0].participant_display_names == {"p1": "Jörg"}


def test_load_studies_config_rejects_a_name_for_an_undefined_participant(tmp_path):
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["studies"][0]["participant_display_names"] = {"p2": "Jörg"}
    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="not in study_participant_ids"):
        load_studies_config(str(config_file))


def test_load_studies_config_rejects_an_invalid_participant_display_name(tmp_path):
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["studies"][0]["participant_display_names"] = {"p1": "<b>Jörg</b>"}
    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="Invalid display name"):
        load_studies_config(str(config_file))


def test_load_studies_config_rejects_names_for_an_open_study(tmp_path):
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["studies"][0]["allow_unlisted_participants"] = True
    payload["studies"][0]["study_participant_ids"] = []
    payload["studies"][0]["participant_display_names"] = {"p1": "Jörg"}
    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="allow_unlisted_participants=false"):
        load_studies_config(str(config_file))


def _payload_with_day_groups(day_groups, *, default_language="en"):
    """A study with two days and the given day_groups."""
    payload = _valid_studies_payload()
    study = payload["studies"][0]
    study["default_language"] = default_language
    study["day_labels"] = [
        {
            "name": "monday",
            "display_order": 0,
            "display_names": {"en": "Monday", "sv": "Måndag"},
        },
        {
            "name": "tuesday",
            "display_order": 1,
            "display_names": {"en": "Tuesday", "sv": "Tisdag"},
        },
    ]
    study["day_groups"] = day_groups
    return payload


def _write_studies_config(tmp_path, payload):
    _write_default_multilingual_activities(tmp_path)
    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")
    return config_file


def test_load_studies_config_accepts_day_groups(tmp_path):
    config_file = _write_studies_config(
        tmp_path,
        _payload_with_day_groups(
            [
                {
                    "key": "both",
                    "names": {"en": "Both days", "de": "Beide Tage"},
                    "days": ["monday", "tuesday"],
                }
            ]
        ),
    )

    config = load_studies_config(str(config_file))

    assert [group.key for group in config.studies[0].day_groups] == ["both"]
    assert config.studies[0].day_groups[0].days == ["monday", "tuesday"]
    assert config.studies[0].day_groups[0].names["de"] == "Beide Tage"


def test_load_studies_config_rejects_a_day_group_referencing_an_unknown_day(
    tmp_path,
):
    config_file = _write_studies_config(
        tmp_path,
        _payload_with_day_groups(
            [{"key": "workdays", "names": {"en": "Work days"}, "days": ["friday"]}]
        ),
    )

    with pytest.raises(ValueError, match="unknown day\\(s\\): friday"):
        load_studies_config(str(config_file))


def test_load_studies_config_requires_a_day_group_name_in_the_default_language(
    tmp_path,
):
    config_file = _write_studies_config(
        tmp_path,
        _payload_with_day_groups(
            [{"key": "workdays", "names": {"de": "Werktage"}, "days": ["monday"]}]
        ),
    )

    with pytest.raises(ValueError, match='default language "en"'):
        load_studies_config(str(config_file))


def test_load_studies_config_rejects_duplicate_day_group_keys(tmp_path):
    config_file = _write_studies_config(
        tmp_path,
        _payload_with_day_groups(
            [
                {"key": "workdays", "names": {"en": "Work days"}, "days": ["monday"]},
                {"key": "workdays", "names": {"en": "Also work"}, "days": ["tuesday"]},
            ]
        ),
    )

    with pytest.raises(ValueError, match='duplicate key "workdays"'):
        load_studies_config(str(config_file))


def test_load_studies_config_rejects_a_day_listed_twice_in_one_group(tmp_path):
    config_file = _write_studies_config(
        tmp_path,
        _payload_with_day_groups(
            [
                {
                    "key": "workdays",
                    "names": {"en": "Work days"},
                    "days": ["monday", "monday"],
                }
            ]
        ),
    )

    with pytest.raises(ValueError, match='day "monday" more than once'):
        load_studies_config(str(config_file))


def test_load_studies_config_rejects_an_empty_day_group(tmp_path):
    config_file = _write_studies_config(
        tmp_path,
        _payload_with_day_groups(
            [{"key": "workdays", "names": {"en": "Work days"}, "days": []}]
        ),
    )

    with pytest.raises(ValueError, match="at least one day"):
        load_studies_config(str(config_file))


# ── Proxy studies (report_mode) ────────────────────────────────────────────


def _proxy_study_payload(**overrides) -> dict:
    """A minimal closed study; proxy-specific keys arrive via ``overrides``."""
    payload = {
        "name": "Proxy Study",
        "name_short": "proxy_study",
        "day_labels": [
            {"name": "day1", "display_order": 0, "display_names": {"en": "Day 1"}}
        ],
        "study_participant_ids": [],
        "allow_unlisted_participants": False,
        "default_language": "en",
        "supported_languages": ["en"],
        "activities_json_data": {"en": _minimal_activities_payload([100])},
        "data_collection_start": "2024-01-01T00:00:00Z",
        "data_collection_end": "2028-12-31T23:59:59Z",
    }
    payload.update(overrides)
    return payload


def test_report_mode_defaults_to_self():
    studies = CfgFileStudies(
        studies=[_proxy_study_payload(allow_unlisted_participants=True)]
    )

    assert studies.studies[0].report_mode == "self"


def test_a_closed_proxy_study_parses():
    studies = CfgFileStudies(studies=[_proxy_study_payload(report_mode="proxy")])

    assert studies.studies[0].report_mode == "proxy"


def test_a_proxy_study_cannot_be_open():
    with pytest.raises(ValidationError, match="always invitation-only"):
        CfgFileStudies(
            studies=[
                _proxy_study_payload(
                    report_mode="proxy", allow_unlisted_participants=True
                )
            ]
        )


def test_a_proxy_study_can_never_be_public():
    """Both doors are shut: it is closed, and a listed study must be open."""
    with pytest.raises(ValidationError, match="always invitation-only"):
        CfgFileStudies(
            studies=[
                _proxy_study_payload(
                    report_mode="proxy", allow_unlisted_participants=True
                )
            ]
        )

    with pytest.raises(ValidationError, match="requires an open study"):
        CfgFileStudies(
            studies=[_proxy_study_payload(report_mode="proxy", is_listed_publicly=True)]
        )


def test_a_proxy_study_takes_its_participants_from_the_roster_upload():
    with pytest.raises(ValidationError, match="roster upload"):
        CfgFileStudies(
            studies=[
                _proxy_study_payload(report_mode="proxy", study_participant_ids=["p1"])
            ]
        )


def test_an_unknown_report_mode_is_rejected():
    with pytest.raises(ValidationError, match="report_mode must be one of"):
        CfgFileStudies(studies=[_proxy_study_payload(report_mode="teacher")])


def test_load_studies_config_study_contact_is_optional(tmp_path):
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    config = load_studies_config(str(config_file))

    assert config.studies[0].study_contact_email is None
    assert config.studies[0].study_contact_note is None


def test_load_studies_config_accepts_study_contact_email_and_note(tmp_path):
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["studies"][0]["study_contact_email"] = "  study@example.org  "
    payload["studies"][0]["study_contact_note"] = {
        "en": "Mention your participant code.",
        "sv": "Ange din deltagarkod.",
    }

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    config = load_studies_config(str(config_file))

    assert config.studies[0].study_contact_email == "study@example.org"
    assert config.studies[0].study_contact_note == {
        "en": "Mention your participant code.",
        "sv": "Ange din deltagarkod.",
    }


def test_load_studies_config_rejects_an_invalid_study_contact_email(tmp_path):
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["studies"][0]["study_contact_email"] = "not-an-address"

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="study_contact_email"):
        load_studies_config(str(config_file))


def test_load_studies_config_requires_complete_contact_note_translations(tmp_path):
    """The note is a study text: missing translations are refused like any other."""
    _write_default_multilingual_activities(tmp_path)
    payload = _valid_studies_payload()
    payload["studies"][0]["study_contact_note"] = {"en": "Only English."}

    config_file = tmp_path / "studies_config.json"
    config_file.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="study_contact_note"):
        load_studies_config(str(config_file))
