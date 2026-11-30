import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from o_timeusediary_backend.formats import ACTIVITIES_SCHEMA_VERSION
from o_timeusediary_backend.parsers.activities_config import (
    ActivitiesConfig,
    get_activity_codes_by_timeline,
    get_activity_codes_set,
    get_all_activity_codes,
    load_activities_config,
    validate_multiple_activity_codes,
)


def _example_activities_payload() -> dict:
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
                            {
                                "name": "Sleep",
                                "code": 100,
                                "childItems": [{"name": "Nap", "code": 101}],
                            },
                            {"name": "Work", "code": 200},
                        ],
                    }
                ],
            }
        },
    }


def test_get_all_activity_codes_includes_child_context():
    config = ActivitiesConfig(**_example_activities_payload())

    all_codes = get_all_activity_codes(config)

    assert set(all_codes.keys()) == {100, 101, 200}
    assert all_codes[100]["timeline"] == "primary"
    assert all_codes[100]["category"] == "Main"
    assert all_codes[101]["is_child"] is True
    assert all_codes[101]["parent_name"] == "Sleep"


def test_get_activity_codes_set_collects_all_codes():
    config = ActivitiesConfig(**_example_activities_payload())

    assert get_activity_codes_set(config) == {100, 101, 200}


def test_validate_multiple_activity_codes_reports_valid_and_invalid(tmp_path):
    config_file = tmp_path / "activities_test.json"
    config_file.write_text(json.dumps(_example_activities_payload()), encoding="utf-8")

    result = validate_multiple_activity_codes(str(config_file), [100, 999, 200])

    assert result == {
        "valid": [100, 200],
        "invalid": [999],
        "all_valid": False,
    }


def test_search_terms_default_to_none_and_are_cleaned():
    payload = _example_activities_payload()
    activity = payload["timeline"]["primary"]["categories"][0]["activities"][0]
    assert "search_terms" not in activity

    config = ActivitiesConfig(**payload)
    assert get_all_activity_codes(config)[100]["search_terms"] == []


def test_search_terms_are_trimmed_and_deduplicated():
    payload = _example_activities_payload()
    payload["timeline"]["primary"]["categories"][0]["activities"][0]["search_terms"] = [
        "  tiktok ",
        "TikTok",
        "instagram",
    ]

    config = ActivitiesConfig(**payload)

    assert get_all_activity_codes(config)[100]["search_terms"] == [
        "tiktok",
        "instagram",
    ]


def test_an_empty_search_term_is_rejected():
    payload = _example_activities_payload()
    payload["timeline"]["primary"]["categories"][0]["activities"][0]["search_terms"] = [
        "   "
    ]

    with pytest.raises(ValidationError, match="empty entry in search_terms"):
        ActivitiesConfig(**payload)


def test_a_search_term_that_repeats_the_name_is_rejected():
    """This is what the old `label` field filled up with: copies of the name."""
    payload = _example_activities_payload()
    activity = payload["timeline"]["primary"]["categories"][0]["activities"][0]
    activity["name"] = "Soziale Medien"
    activity["search_terms"] = ["soziale medien"]

    with pytest.raises(ValidationError, match="lists its own name"):
        ActivitiesConfig(**payload)


@pytest.mark.parametrize(
    "legacy_key,value,match",
    [
        ("label", "sleeping", "sets 'label'"),
        ("short", "sleep", "sets 'short'"),
        ("vshort", "slp", "sets 'vshort'"),
    ],
)
def test_the_removed_activity_fields_are_refused_by_name(legacy_key, value, match):
    """Silently ignoring them would drop whatever an author put in them."""
    payload = _example_activities_payload()
    payload["timeline"]["primary"]["categories"][0]["activities"][0][legacy_key] = value

    with pytest.raises(ValidationError, match=match):
        ActivitiesConfig(**payload)


def test_rejects_third_level_activity_nesting():
    payload = _example_activities_payload()
    payload["timeline"]["primary"]["categories"][0]["activities"][0]["childItems"][0][
        "childItems"
    ] = [{"name": "Too Deep", "code": 102}]

    with pytest.raises(
        ValueError,
        match="found 3 levels of activities, but only 2 are allowed",
    ):
        ActivitiesConfig(**payload)


def test_activity_frequency_options_are_optional_and_exposed_in_metadata():
    payload = _example_activities_payload()
    payload["frequency_option_sets"] = {
        "occasionally": [
            {"key": "bi_weekly", "label": "Bi-weekly"},
            {"key": "monthly", "label": "Monthly"},
        ]
    }
    payload["timeline"]["primary"]["categories"][0]["activities"][0]["frequency"] = (
        "occasionally"
    )

    config = ActivitiesConfig(**payload)
    all_codes = get_all_activity_codes(config)

    assert all_codes[100]["frequency_options"] == [
        {"key": "bi_weekly", "label": "Bi-weekly"},
        {"key": "monthly", "label": "Monthly"},
    ]
    assert all_codes[200]["frequency_options"] is None


def test_frequency_option_set_is_resolved_for_child_items():
    payload = _example_activities_payload()
    payload["frequency_option_sets"] = {
        "occasionally": [{"key": "monthly", "label": "Monthly"}]
    }
    payload["timeline"]["primary"]["categories"][0]["activities"][0]["childItems"][0][
        "frequency"
    ] = "occasionally"

    config = ActivitiesConfig(**payload)

    assert get_all_activity_codes(config)[101]["frequency_options"] == [
        {"key": "monthly", "label": "Monthly"}
    ]
    assert get_all_activity_codes(config)[100]["frequency_options"] is None


def test_rejects_unknown_frequency_option_set_name():
    payload = _example_activities_payload()
    payload["frequency_option_sets"] = {
        "occasionally": [{"key": "monthly", "label": "Monthly"}]
    }
    payload["timeline"]["primary"]["categories"][0]["activities"][0]["frequency"] = (
        "nope"
    )

    with pytest.raises(ValueError, match="unknown frequency option set 'nope'"):
        ActivitiesConfig(**payload)


def test_rejects_inline_frequency_options_with_a_pointer_to_the_sets():
    payload = _example_activities_payload()
    payload["timeline"]["primary"]["categories"][0]["activities"][0][
        "frequency_options"
    ] = [{"key": "monthly", "label": "Monthly"}]

    with pytest.raises(ValueError, match="frequency_option_sets"):
        ActivitiesConfig(**payload)


def test_rejects_duplicate_frequency_option_keys():
    payload = _example_activities_payload()
    payload["frequency_option_sets"] = {
        "occasionally": [
            {"key": "monthly", "label": "Monthly"},
            {"key": "monthly", "label": "Every month"},
        ]
    }

    with pytest.raises(ValueError, match="duplicate key"):
        ActivitiesConfig(**payload)


def test_rejects_empty_frequency_option_set():
    payload = _example_activities_payload()
    payload["frequency_option_sets"] = {"occasionally": []}

    with pytest.raises(ValueError, match="cannot be an empty list"):
        ActivitiesConfig(**payload)


def test_rejects_blank_frequency_option_set_name():
    payload = _example_activities_payload()
    payload["frequency_option_sets"] = {" ": [{"key": "monthly", "label": "Monthly"}]}

    with pytest.raises(ValueError, match="name must be a non-empty string"):
        ActivitiesConfig(**payload)


def test_shipped_activity_configs_keep_the_app_name_for_the_legacy_app():
    """The old app's tab title and footer come from `general.app_name`.

    The rewrite uses its own i18n title, so the key looks unused - but while the
    old app is still served, every config it loads must carry it, or the tab
    falls back to the generic localized page title ("Time Use Diary").
    """
    backend_root = Path(__file__).resolve().parents[2]
    studies = json.loads((backend_root / "studies_config.json").read_text())["studies"]
    referenced = {
        name
        for study in studies
        for name in (study.get("activities_json_files") or {}).values()
    }
    assert referenced, "studies_config.json should reference activity configs"

    missing = []
    for name in sorted(referenced):
        general = json.loads((backend_root / name).read_text())["general"]
        if not general.get("app_name"):
            missing.append(name)

    assert not missing, (
        "these activity configs are served to the old app but have no "
        f"general.app_name: {missing}"
    )


def test_every_shipped_activity_config_parses_and_declares_its_version():
    """The demo catalogues are the worked examples; they must load as documented.

    `test_the_removed_activity_fields_are_refused_by_name` keeps the reader
    honest about the dropped keys, and this keeps our own data from drifting back
    into them - a file that still carried `label` would now fail to import.
    """
    backend_root = Path(__file__).resolve().parents[2]
    configs = sorted(backend_root.glob("activities_*.json"))
    assert len(configs) >= 10, f"expected the shipped catalogues, found {configs}"

    for path in configs:
        config = load_activities_config(str(path))
        assert config.general.schema_version == ACTIVITIES_SCHEMA_VERSION, path.name


def test_the_demo_catalogues_show_what_search_terms_are_for():
    """Two worked examples per family, in the language of each file.

    A study is multilingual, so the terms live in each language's file; a term in
    the wrong language would be unreachable for the participants it is meant for.
    """
    backend_root = Path(__file__).resolve().parents[2]

    # (file, code, expected terms) - the two shapes worth demonstrating: a phrase
    # the name cannot spell, and an alias on a sub-activity.
    expected = [
        ("activities_ki_adults_de.json", 1249, ["weiß nicht mehr", "keine angabe"]),
        ("activities_ki_adults_de.json", 1210, ["instagram", "tiktok", "whatsapp"]),
        ("activities_ki_adults_en.json", 1249, ["do not remember", "no answer"]),
        ("activities_ki_adults_sv.json", 1249, ["minns inte", "inget svar"]),
        ("activities_newui_main.json", 1169, ["spazieren", "spaziergang"]),
        ("activities_newui_main_en.json", 1169, ["going for a walk", "stroll"]),
        ("activities_newui_main_sv.json", 1169, ["promenera", "promenad"]),
    ]

    for file_name, code, terms in expected:
        config = load_activities_config(str(backend_root / file_name))
        by_code = get_all_activity_codes(config)
        assert code in by_code, f"{file_name} has no activity {code}"
        assert by_code[code]["search_terms"] == terms, f"{file_name} activity {code}"

    # A child item carries terms too: it is the row a participant reports, so it
    # has to be findable on its own.
    newui = load_activities_config(str(backend_root / "activities_newui_main.json"))
    child = get_all_activity_codes(newui)[1169]
    assert child["is_child"] is True
    assert child["search_terms"]


def test_rejects_a_code_that_appears_in_two_timelines():
    """Codes are the identity the whole app keys on (rows, exports, the picker),
    so a code may name exactly one activity across every timeline."""
    payload = _example_activities_payload()
    payload["timeline"]["secondary"] = {
        "name": "Secondary",
        "mode": "single-choice",
        "categories": [
            {
                "name": "Parallel",
                "activities": [{"name": "Listening to music", "code": 200}],
            }
        ],
    }

    with pytest.raises(Exception) as error:
        ActivitiesConfig(**payload)

    assert "200" in str(error.value)
    assert "unique" in str(error.value).lower()


def test_codes_per_timeline_are_disjoint_and_complete():
    payload = _example_activities_payload()
    payload["timeline"]["secondary"] = {
        "name": "Secondary",
        "mode": "single-choice",
        "categories": [
            {
                "name": "Parallel",
                "activities": [
                    {"name": "Music", "code": 900, "childItems": [{"name": "Radio", "code": 901}]}
                ],
            }
        ],
    }
    config = ActivitiesConfig(**payload)

    by_timeline = get_activity_codes_by_timeline(config)

    assert by_timeline["primary"] == {100, 101, 200}
    assert by_timeline["secondary"] == {900, 901}
    assert get_activity_codes_set(config) == {100, 101, 200, 900, 901}


def test_custom_input_question_is_kept_for_parent_and_child_rows():
    payload = _example_activities_payload()
    sleep, work = payload["timeline"]["primary"]["categories"][0]["activities"]

    work["is_custom_input"] = True
    work["custom_input_question"] = "  What is your job?  "
    sleep["childItems"][0]["is_custom_input"] = True
    sleep["childItems"][0]["custom_input_question"] = "Which kind of nap?"

    config = ActivitiesConfig(**payload)

    assert (
        config.timeline["primary"].categories[0].activities[1].custom_input_question
        == "What is your job?"
    )
    assert (
        config.timeline["primary"]
        .categories[0]
        .activities[0]
        .childItems[0]
        .custom_input_question
        == "Which kind of nap?"
    )
    assert get_all_activity_codes(config)[200]["custom_input_question"] == (
        "What is your job?"
    )
    assert get_all_activity_codes(config)[100]["custom_input_question"] is None


def test_custom_input_question_defaults_to_none_and_blank_becomes_none():
    payload = _example_activities_payload()
    work = payload["timeline"]["primary"]["categories"][0]["activities"][1]
    work["is_custom_input"] = True
    work["custom_input_question"] = "   "

    config = ActivitiesConfig(**payload)

    assert config.timeline["primary"].categories[0].activities[1].custom_input_question is None
    assert config.timeline["primary"].categories[0].activities[0].custom_input_question is None


def test_custom_input_question_requires_is_custom_input():
    payload = _example_activities_payload()
    payload["timeline"]["primary"]["categories"][0]["activities"][1][
        "custom_input_question"
    ] = "What is your job?"

    with pytest.raises(Exception) as error:
        ActivitiesConfig(**payload)

    assert "custom_input_question" in str(error.value)
    assert "is_custom_input" in str(error.value)
