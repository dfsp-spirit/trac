from types import SimpleNamespace
import os

os.environ.setdefault("TUD_DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("TUD_ALLOWED_ORIGINS", '["http://localhost:3000"]')

from o_timeusediary_backend import api


def test_diary_requirement_lock_disabled_returns_false():
    study = SimpleNamespace(require_diary_before_external_tasks=False)

    is_locked = api._is_external_tasks_locked_by_diary_requirement(
        session=None,
        study=study,
        participant_id="p1",
        study_days_count=7,
    )

    assert is_locked is False


def test_diary_requirement_lock_enabled_returns_true_when_study_incomplete(monkeypatch):
    study = SimpleNamespace(require_diary_before_external_tasks=True)

    monkeypatch.setattr(api, "_is_participant_diary_skipped", lambda *_, **__: False)
    monkeypatch.setattr(api, "_is_participant_study_complete", lambda **_: False)

    is_locked = api._is_external_tasks_locked_by_diary_requirement(
        session=None,
        study=study,
        participant_id="p1",
        study_days_count=7,
    )

    assert is_locked is True


def test_diary_requirement_lock_enabled_returns_false_when_study_complete(monkeypatch):
    study = SimpleNamespace(require_diary_before_external_tasks=True)

    monkeypatch.setattr(api, "_is_participant_diary_skipped", lambda *_, **__: False)
    monkeypatch.setattr(api, "_is_participant_study_complete", lambda **_: True)

    is_locked = api._is_external_tasks_locked_by_diary_requirement(
        session=None,
        study=study,
        participant_id="p1",
        study_days_count=7,
    )

    assert is_locked is False


def test_a_skipped_diary_counts_as_missing_for_the_requirement(monkeypatch):
    """Skipping closes the diary without filling it (D41).

    A submitted-but-skipped diary must not unlock tasks that the study requires a
    diary for, so the skip outranks the submission.
    """
    study = SimpleNamespace(require_diary_before_external_tasks=True)

    monkeypatch.setattr(api, "_is_participant_diary_skipped", lambda *_, **__: True)
    monkeypatch.setattr(api, "_is_participant_study_complete", lambda **_: True)

    is_locked = api._is_external_tasks_locked_by_diary_requirement(
        session=None,
        study=study,
        participant_id="p1",
        study_days_count=7,
    )

    assert is_locked is True


def _family_child(*, submitted: bool, skipped: bool = False):
    return SimpleNamespace(
        study_submitted_at=object() if submitted else None,
        skipped_at=object() if skipped else None,
    )


def test_family_gate_stays_locked_until_every_child_finishes():
    study = SimpleNamespace(require_diary_before_external_tasks=True)
    family = SimpleNamespace(
        children=[
            _family_child(submitted=True),
            _family_child(submitted=False),
        ]
    )

    assert api._is_external_tasks_locked_for_family(study, family) is True


def test_family_gate_opens_when_every_child_finished():
    study = SimpleNamespace(require_diary_before_external_tasks=True)
    family = SimpleNamespace(
        children=[
            _family_child(submitted=True),
            _family_child(submitted=True),
        ]
    )

    assert api._is_external_tasks_locked_for_family(study, family) is False


def test_family_gate_stays_locked_when_every_child_skipped():
    """Skipping closes a child's diary without filling it (D41)."""
    study = SimpleNamespace(require_diary_before_external_tasks=True)
    family = SimpleNamespace(
        children=[
            _family_child(submitted=True, skipped=True),
            _family_child(submitted=True, skipped=True),
        ]
    )

    assert api._is_external_tasks_locked_for_family(study, family) is True


def test_family_gate_accepts_a_mixed_family_as_completed():
    """A family that handed in at least one diary did fill in data."""
    study = SimpleNamespace(require_diary_before_external_tasks=True)
    family = SimpleNamespace(
        children=[
            _family_child(submitted=True),
            _family_child(submitted=True, skipped=True),
        ]
    )

    assert api._is_external_tasks_locked_for_family(study, family) is False


def test_family_gate_is_off_when_the_study_does_not_require_the_diary():
    study = SimpleNamespace(require_diary_before_external_tasks=False)
    family = SimpleNamespace(children=[_family_child(submitted=False)])

    assert api._is_external_tasks_locked_for_family(study, family) is False


def test_expected_return_url_template_fills_known_study_and_task(monkeypatch):
    monkeypatch.setenv("TUD_FRONTEND_URL", "https://frontend.example.org/report/")

    url = api._build_external_task_expected_return_url_template(
        study_name_short="adult_pilot_de",
        task_key="depression_survey",
    )

    assert (
        url == "https://frontend.example.org/report/index.html"
        "?study=adult_pilot_de"
        "&pid={participant_id}"
        "&callback_task_key=depression_survey"
        "&callback_token={assigned_token}"
        "#/tasks"
    )


def test_build_frontend_study_join_url_builds_concrete_participant_link(monkeypatch):
    monkeypatch.setenv("TUD_FRONTEND_URL", "https://frontend.example.org/report/")

    url = api._build_frontend_study_join_url(
        study_name_short="adult pilot/de",
        participant_id="user 1",
    )

    assert (
        url == "https://frontend.example.org/report/index.html"
        "?study=adult+pilot%2Fde"
        "&pid=user+1"
    )


def test_build_frontend_study_join_url_omits_pid_for_open_study_link(monkeypatch):
    monkeypatch.setenv("TUD_FRONTEND_URL", "https://frontend.example.org/report/")

    url = api._build_frontend_study_join_url(study_name_short="adult_pilot_de")

    assert url == "https://frontend.example.org/report/index.html?study=adult_pilot_de"


def test_expected_return_url_template_carries_the_hmac_placeholder(monkeypatch):
    monkeypatch.setenv("TUD_FRONTEND_URL", "https://frontend.example.org/report/")

    url = api._build_external_task_expected_return_url_template(
        study_name_short="adult pilot/de",
        task_key="payment",
        hmac_secret_reference="survey_hub_v1",
    )

    assert url.startswith(
        "https://frontend.example.org/report/index.html?study=adult%20pilot%2Fde"
    )
    assert url.endswith("&hmac={hmac_signature}#/tasks")


def test_locked_reason_names_the_gate_and_never_a_finished_task():
    reason = api._external_task_locked_reason

    assert (
        reason(is_confirmed=False, can_launch=True, locked_by_diary_requirement=False)
        is None
    )
    assert (
        reason(is_confirmed=False, can_launch=False, locked_by_diary_requirement=False)
        == "task_level"
    )
    assert (
        reason(is_confirmed=False, can_launch=False, locked_by_diary_requirement=True)
        == "diary"
    )
    assert (
        reason(is_confirmed=True, can_launch=False, locked_by_diary_requirement=False)
        is None
    )
