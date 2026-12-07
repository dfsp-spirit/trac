import os
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from sqlmodel import Session, SQLModel, create_engine, select

os.environ.setdefault("TUD_DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("TUD_ALLOWED_ORIGINS", '["http://localhost:3000"]')
os.environ.setdefault("TUD_API_ADMIN_USERNAME", "admin")
os.environ.setdefault("TUD_API_ADMIN_PASSWORD", "admin")

from trac_timeuse import cli
from trac_timeuse.models import (
    REPORT_MODE_PROXY,
    REPORT_MODE_SELF,
    Activity,
    DayLabel,
    Study,
    StudyParticipant,
    Timeline,
)


def test_cli_studies_import_runs_schema_then_import(monkeypatch, tmp_path, capsys):
    config_path = tmp_path / "studies_config.json"
    config_path.write_text('{"studies": []}', encoding="utf-8")

    calls = []

    def _fake_counts():
        if not calls:
            return {"studies": 0, "participants": 0, "activities": 0}
        return {"studies": 1, "participants": 2, "activities": 3}

    def _fake_initialize_schema():
        calls.append("init")

    def _fake_import(path: str):
        calls.append(("import", path))
        return [
            {
                "study_name_short": "demo",
                "created": True,
                "reason": "",
                "is_error": False,
            }
        ]

    monkeypatch.setattr(cli, "_get_db_counts", _fake_counts)
    monkeypatch.setattr(cli, "initialize_db_schema", _fake_initialize_schema)
    monkeypatch.setattr(cli, "create_config_file_studies_in_database", _fake_import)

    exit_code = cli.main(["studies", "import", "--config", str(config_path)])

    assert exit_code == 0
    assert calls[0] == "init"
    assert calls[1] == ("import", str(config_path.resolve()))
    assert cli.settings.studies_config_path == str(config_path.resolve())

    output = capsys.readouterr().out
    assert "Study import summary:" in output
    assert "Created studies:" in output
    assert "- demo" in output
    assert "studies 0->1" in output


def test_cli_studies_import_supports_multiple_config_files(monkeypatch, tmp_path):
    config_path_one = tmp_path / "studies_config_a.json"
    config_path_two = tmp_path / "studies_config_b.json"
    config_path_one.write_text('{"studies": []}', encoding="utf-8")
    config_path_two.write_text('{"studies": []}', encoding="utf-8")

    calls = []

    monkeypatch.setattr(
        cli,
        "_get_db_counts",
        lambda: {"studies": 0, "participants": 0, "activities": 0},
    )

    def _fake_initialize_schema():
        calls.append("init")

    def _fake_import(path: str):
        calls.append(("import", path))
        study_name = "a" if path == str(config_path_one.resolve()) else "b"
        return [
            {
                "study_name_short": study_name,
                "created": True,
                "reason": "",
                "is_error": False,
            }
        ]

    monkeypatch.setattr(cli, "initialize_db_schema", _fake_initialize_schema)
    monkeypatch.setattr(cli, "create_config_file_studies_in_database", _fake_import)

    exit_code = cli.main(
        [
            "studies",
            "import",
            "--config",
            str(config_path_one),
            "--config",
            str(config_path_two),
        ]
    )

    assert exit_code == 0
    assert calls == [
        "init",
        ("import", str(config_path_one.resolve())),
        ("import", str(config_path_two.resolve())),
    ]
    assert cli.settings.studies_config_path == str(config_path_two.resolve())


def test_cli_studies_import_fails_early_on_duplicate_short_names(monkeypatch, tmp_path):
    config_path_one = tmp_path / "study_alpha.json"
    config_path_two = tmp_path / "study_beta.json"
    config_path_one.write_text('{"studies": []}', encoding="utf-8")
    config_path_two.write_text('{"studies": []}', encoding="utf-8")

    def _fake_load(path: str):
        if path == str(config_path_one.resolve()):
            return SimpleNamespace(studies=[SimpleNamespace(name_short="pilot")])
        if path == str(config_path_two.resolve()):
            return SimpleNamespace(studies=[SimpleNamespace(name_short="pilot")])
        raise AssertionError(f"Unexpected config path: {path}")

    monkeypatch.setattr(cli, "load_studies_config", _fake_load)
    monkeypatch.setattr(
        cli,
        "_get_db_counts",
        lambda: pytest.fail(
            "DB counts should not be queried when duplicate short names exist"
        ),
    )
    monkeypatch.setattr(
        cli,
        "initialize_db_schema",
        lambda: pytest.fail(
            "Schema initialization should not run on duplicate short names"
        ),
    )
    monkeypatch.setattr(
        cli,
        "create_config_file_studies_in_database",
        lambda _: pytest.fail("Import should not start on duplicate short names"),
    )

    exit_code = cli.main(
        [
            "studies",
            "import",
            "--config",
            str(config_path_one),
            "--config",
            str(config_path_two),
        ]
    )
    assert exit_code == 1


def test_cli_studies_import_no_ensure_schema(monkeypatch, tmp_path):
    config_path = tmp_path / "studies_config.json"
    config_path.write_text('{"studies": []}', encoding="utf-8")

    calls = []

    monkeypatch.setattr(
        cli,
        "_get_db_counts",
        lambda: {"studies": 0, "participants": 0, "activities": 0},
    )
    monkeypatch.setattr(
        cli,
        "initialize_db_schema",
        lambda: calls.append("init"),
    )
    monkeypatch.setattr(
        cli,
        "create_config_file_studies_in_database",
        lambda path: (
            calls.append(("import", path))
            or [
                {
                    "study_name_short": "demo",
                    "created": True,
                    "reason": "",
                    "is_error": False,
                }
            ]
        ),
    )

    exit_code = cli.main(
        [
            "studies",
            "import",
            "--config",
            str(config_path),
            "--no-ensure-schema",
        ]
    )

    assert exit_code == 0
    assert calls == [("import", str(config_path.resolve()))]


def test_cli_studies_import_reports_not_created_reason(monkeypatch, tmp_path, capsys):
    config_path = tmp_path / "studies_config.json"
    config_path.write_text('{"studies": []}', encoding="utf-8")

    monkeypatch.setattr(
        cli,
        "_get_db_counts",
        lambda: {"studies": 2, "participants": 5, "activities": 10},
    )
    monkeypatch.setattr(cli, "initialize_db_schema", lambda: None)
    monkeypatch.setattr(
        cli,
        "create_config_file_studies_in_database",
        lambda _path: [
            {
                "study_name_short": "existing_study",
                "created": False,
                "reason": "already exists in database",
                "is_error": False,
            }
        ],
    )

    exit_code = cli.main(["studies", "import", "--config", str(config_path)])
    assert exit_code == 0

    output = capsys.readouterr().out
    assert "Not created studies:" in output
    assert "- existing_study: already exists in database" in output


def test_cli_db_upgrade_dispatch(monkeypatch):
    called = {"revision": None}

    def _fake_run_db_upgrade(revision: str):
        called["revision"] = revision
        return 0

    monkeypatch.setattr(cli, "_run_db_upgrade", _fake_run_db_upgrade)

    exit_code = cli.main(["db", "upgrade", "--revision", "head"])

    assert exit_code == 0
    assert called["revision"] == "head"


def test_cli_db_current_dispatch(monkeypatch):
    called = {"value": False}

    def _fake_run_db_current():
        called["value"] = True
        return 0

    monkeypatch.setattr(cli, "_run_db_current", _fake_run_db_current)

    exit_code = cli.main(["db", "current"])

    assert exit_code == 0
    assert called["value"] is True


def test_cli_studies_export_runtime_config_writes_zip(monkeypatch, tmp_path, capsys):
    class _DummySession:
        def __init__(self, _engine):
            self._engine = _engine

        def __enter__(self):
            return object()

        def __exit__(self, exc_type, exc, tb):
            return False

    monkeypatch.setattr(cli, "Session", _DummySession)

    fake_response = SimpleNamespace(
        status_code=200,
        body=b"zip-bytes",
        headers={
            "Content-Disposition": "attachment; filename=studies_config_2026-06-18.zip"
        },
    )
    monkeypatch.setattr(
        cli, "_build_runtime_export_response", lambda _session: fake_response
    )

    out_file = tmp_path / "backup.zip"
    exit_code = cli.main(
        [
            "studies",
            "export-runtime-config",
            "--output",
            str(out_file),
        ]
    )

    assert exit_code == 0
    assert out_file.read_bytes() == b"zip-bytes"
    output = capsys.readouterr().out
    assert "Runtime config backup written to:" in output


def test_extract_filename_from_content_disposition_parses_value():
    filename = cli._extract_filename_from_content_disposition(
        'attachment; filename="studies_config_2026-06-18.zip"',
        fallback="fallback.zip",
    )
    assert filename == "studies_config_2026-06-18.zip"


def test_cli_studies_export_runtime_config_uses_directory_output(monkeypatch, tmp_path):
    class _DummySession:
        def __init__(self, _engine):
            self._engine = _engine

        def __enter__(self):
            return object()

        def __exit__(self, exc_type, exc, tb):
            return False

    monkeypatch.setattr(cli, "Session", _DummySession)
    fake_response = SimpleNamespace(
        status_code=200,
        body=b"zip-bytes",
        headers={"Content-Disposition": "attachment; filename=my_export.zip"},
    )
    monkeypatch.setattr(
        cli, "_build_runtime_export_response", lambda _session: fake_response
    )

    exit_code = cli.main(
        [
            "studies",
            "export-runtime-config",
            "--output",
            str(tmp_path),
        ]
    )

    assert exit_code == 0
    assert (tmp_path / "my_export.zip").read_bytes() == b"zip-bytes"


class _FakeStudyResult:
    def __init__(self, value):
        self._value = value

    def first(self):
        return self._value

    def one(self):
        return self._value


class _FakeDeleteSession:
    last_committed = False

    def __init__(self, _engine):
        _FakeDeleteSession.last_committed = False

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def exec(self, _statement):
        return _FakeStudyResult(SimpleNamespace(id=1))

    def commit(self):
        _FakeDeleteSession.last_committed = True


class _MissingStudySession(_FakeDeleteSession):
    def exec(self, _statement):
        return _FakeStudyResult(None)


def _patch_studies_delete(monkeypatch, session_class):
    calls = []

    def _fake_delete_study_data(_session, study_name_short):
        calls.append(study_name_short)
        return True

    monkeypatch.setattr(cli, "Session", session_class)
    monkeypatch.setattr(cli, "delete_study_data", _fake_delete_study_data)
    monkeypatch.setattr(
        cli,
        "_study_row_counts",
        lambda _session, _study_id: {"participants": 2, "activities": 3},
    )
    return calls


def test_cli_studies_delete_requires_confirmation_without_yes(monkeypatch, capsys):
    calls = _patch_studies_delete(monkeypatch, _FakeDeleteSession)
    monkeypatch.setattr("sys.stdin", SimpleNamespace(isatty=lambda: False))

    exit_code = cli.main(["studies", "delete", "demo"])

    assert exit_code == 1
    assert calls == []
    assert "Refusing to delete without confirmation" in capsys.readouterr().out


def test_cli_studies_delete_aborts_on_negative_prompt(monkeypatch, capsys):
    calls = _patch_studies_delete(monkeypatch, _FakeDeleteSession)
    monkeypatch.setattr("sys.stdin", SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr("builtins.input", lambda _prompt: "n")

    exit_code = cli.main(["studies", "delete", "demo"])

    assert exit_code == 1
    assert calls == []
    assert "Aborted." in capsys.readouterr().out


def test_cli_studies_delete_with_yes_deletes_study(monkeypatch, capsys):
    calls = _patch_studies_delete(monkeypatch, _FakeDeleteSession)

    exit_code = cli.main(["studies", "delete", "demo", "--yes"])

    assert exit_code == 0
    assert calls == ["demo"]
    assert _FakeDeleteSession.last_committed is True
    assert "Deleted study 'demo'." in capsys.readouterr().out


def test_cli_studies_delete_dry_run_reports_without_deleting(monkeypatch, capsys):
    calls = _patch_studies_delete(monkeypatch, _FakeDeleteSession)

    exit_code = cli.main(["studies", "delete", "demo", "--dry-run"])

    assert exit_code == 0
    assert calls == []
    assert _FakeDeleteSession.last_committed is False
    output = capsys.readouterr().out
    assert "Would delete study 'demo'" in output
    assert "2 participants, 3 activities" in output


def test_cli_studies_delete_reports_missing_study(monkeypatch, capsys):
    calls = _patch_studies_delete(monkeypatch, _MissingStudySession)

    exit_code = cli.main(["studies", "delete", "missing", "--yes"])

    assert exit_code == 1
    assert calls == []
    assert "Study 'missing' not found." in capsys.readouterr().out


def _engine_with_studies(*specs):
    """An in-memory database holding ``(name_short, participants, activities)``."""
    engine = create_engine("sqlite:///:memory:")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        for name_short, participants, activities in specs:
            _add_study_with_data(
                session,
                name_short,
                participants=participants,
                activities=activities,
            )
    return engine


def test_cli_studies_delete_all_reports_without_deleting(monkeypatch, capsys):
    """Without --yes-all the command is a report: it must not touch anything."""
    engine = _engine_with_studies(("a_study", 2, 3), ("b_study", 1, 0))
    monkeypatch.setattr(cli, "engine", engine)

    exit_code = cli.main(["studies", "delete-all"])

    assert exit_code == 0
    output = capsys.readouterr().out
    assert "2 studies would be deleted" in output
    assert "(3 participants, 3 activities)" in output
    assert "Nothing was deleted" in output
    assert "--yes-all" in output
    with Session(engine) as session:
        assert session.exec(select(Study.name_short)).all() == ["a_study", "b_study"]


def test_cli_studies_delete_all_with_yes_all_deletes_every_study(monkeypatch, capsys):
    engine = _engine_with_studies(("a_study", 1, 2), ("b_study", 0, 0))
    monkeypatch.setattr(cli, "engine", engine)

    exit_code = cli.main(["studies", "delete-all", "--yes-all"])

    assert exit_code == 0
    assert "Deleted 2 of 2 studies." in capsys.readouterr().out
    with Session(engine) as session:
        assert session.exec(select(Study.name_short)).all() == []
        assert session.exec(select(Activity.id)).all() == []
        assert session.exec(select(StudyParticipant.id)).all() == []


def test_cli_studies_delete_all_reports_when_there_is_nothing_to_delete(
    monkeypatch, capsys
):
    engine = create_engine("sqlite:///:memory:")
    SQLModel.metadata.create_all(engine)
    monkeypatch.setattr(cli, "engine", engine)

    exit_code = cli.main(["studies", "delete-all", "--yes-all"])

    assert exit_code == 0
    assert "No studies found; nothing to delete." in capsys.readouterr().out


def test_cli_studies_delete_all_continues_after_a_failed_study(monkeypatch, capsys):
    """One failing study must not stop the others, and must fail the run."""
    engine = _engine_with_studies(("a_study", 0, 0), ("b_study", 0, 0))
    monkeypatch.setattr(cli, "engine", engine)

    real_delete_study_data = cli.delete_study_data

    def _flaky_delete(session, study_name_short):
        if study_name_short == "a_study":
            raise RuntimeError("boom")
        return real_delete_study_data(session, study_name_short)

    monkeypatch.setattr(cli, "delete_study_data", _flaky_delete)

    exit_code = cli.main(["studies", "delete-all", "--yes-all"])

    assert exit_code == 1
    output = capsys.readouterr().out
    assert "Deleted 1 of 2 studies." in output
    assert "Could not delete:" in output
    assert "- a_study (boom)" in output
    with Session(engine) as session:
        # The failing study is still there; the one after it was deleted.
        assert session.exec(select(Study.name_short)).all() == ["a_study"]


def _add_study_with_data(
    session: Session,
    name_short: str,
    *,
    report_mode: str = REPORT_MODE_SELF,
    allow_unlisted_participants: bool = True,
    participants: int = 0,
    activities: int = 0,
) -> None:
    study = Study(
        name=f"Study {name_short}",
        name_short=name_short,
        report_mode=report_mode,
        allow_unlisted_participants=allow_unlisted_participants,
        activities_json_url=f"db_blob://{name_short}/en",
        data_collection_start=datetime(2024, 1, 1, tzinfo=UTC),
        data_collection_end=datetime(2028, 1, 1, tzinfo=UTC),
    )
    session.add(study)
    session.commit()
    session.refresh(study)

    if not participants and not activities:
        return

    day_label = DayLabel(
        study_id=study.id, name="monday", display_order=0, display_name="Monday"
    )
    timeline = Timeline(
        study_id=study.id, name="primary", display_name="Primary", mode="single-choice"
    )
    session.add_all([day_label, timeline])
    session.commit()
    session.refresh(day_label)
    session.refresh(timeline)

    for index in range(participants):
        session.add(StudyParticipant(study_id=study.id, participant_id=f"p{index}"))
    for index in range(activities):
        session.add(
            Activity(
                study_id=study.id,
                participant_id="p0",
                day_label_id=day_label.id,
                timeline_id=timeline.id,
                start_minutes=index * 10,
                end_minutes=index * 10 + 10,
                activity_code=100,
                activity_name="Work",
                activity_path_frontend="General > Work",
            )
        )
    session.commit()


def test_cli_studies_list_prints_one_csv_row_per_study(monkeypatch, capsys):
    engine = create_engine("sqlite:///:memory:")
    SQLModel.metadata.create_all(engine)

    with Session(engine) as session:
        _add_study_with_data(session, "b_open", participants=2, activities=3)
        _add_study_with_data(
            session,
            "a_closed",
            allow_unlisted_participants=False,
            participants=1,
        )
        _add_study_with_data(
            session,
            "c_proxy",
            report_mode=REPORT_MODE_PROXY,
            allow_unlisted_participants=False,
        )

    monkeypatch.setattr(cli, "engine", engine)

    exit_code = cli.main(["studies", "list"])

    assert exit_code == 0
    # Sorted by name_short; studies without participants or activities report 0.
    assert capsys.readouterr().out.strip().splitlines() == [
        "name_short,is_proxy,status,participants,activities",
        "a_closed,false,closed,1,0",
        "b_open,false,open,2,3",
        "c_proxy,true,closed,0,0",
    ]


def test_cli_studies_export_results_csv_writes_both_files(
    monkeypatch, tmp_path, capsys
):
    engine = create_engine("sqlite:///:memory:")
    SQLModel.metadata.create_all(engine)

    with Session(engine) as session:
        _add_study_with_data(session, "with_data", participants=2, activities=3)

    monkeypatch.setattr(cli, "engine", engine)

    exit_code = cli.main(
        [
            "studies",
            "export-results-csv",
            "--out-dir",
            str(tmp_path),
            "--study",
            "with_data",
        ]
    )

    assert exit_code == 0
    activities = tmp_path / "with_data_activities.csv"
    participants = tmp_path / "with_data_participants.csv"
    assert activities.exists() and participants.exists()

    activity_header = activities.read_text(encoding="utf-8-sig").splitlines()[0]
    assert "activity_name" in activity_header
    assert "activity_path_full" in activity_header
    assert "created_at" in activity_header
    # One row per activity plus the header.
    assert len(activities.read_text(encoding="utf-8-sig").splitlines()) == 4

    participant_header = participants.read_text(encoding="utf-8-sig").splitlines()[0]
    assert "participant_id" in participant_header
    assert len(participants.read_text(encoding="utf-8-sig").splitlines()) == 3

    output = capsys.readouterr().out
    assert "Wrote 2 CSV file(s)" in output


def test_cli_studies_export_results_csv_can_drop_optional_columns(
    monkeypatch, tmp_path
):
    engine = create_engine("sqlite:///:memory:")
    SQLModel.metadata.create_all(engine)

    with Session(engine) as session:
        _add_study_with_data(session, "trimmed", participants=1, activities=1)

    monkeypatch.setattr(cli, "engine", engine)

    exit_code = cli.main(
        [
            "studies",
            "export-results-csv",
            "--out-dir",
            str(tmp_path),
            "--no-metadata",
            "--no-path",
        ]
    )

    assert exit_code == 0
    header = (
        (tmp_path / "trimmed_activities.csv")
        .read_text(encoding="utf-8-sig")
        .splitlines()[0]
    )
    assert "activity_name" in header
    assert "created_at" not in header
    assert "activity_path_full" not in header


def test_cli_studies_export_results_csv_skips_studies_without_results(
    monkeypatch, tmp_path, capsys
):
    engine = create_engine("sqlite:///:memory:")
    SQLModel.metadata.create_all(engine)

    with Session(engine) as session:
        _add_study_with_data(session, "empty")

    monkeypatch.setattr(cli, "engine", engine)

    exit_code = cli.main(["studies", "export-results-csv", "--out-dir", str(tmp_path)])

    assert exit_code == 0
    assert not (tmp_path / "empty_activities.csv").exists()
    output = capsys.readouterr().out
    assert "no activities to export, skipped" in output
    assert "Wrote 0 CSV file(s)" in output


def test_cli_studies_export_results_csv_reports_missing_study(
    monkeypatch, tmp_path, capsys
):
    engine = create_engine("sqlite:///:memory:")
    SQLModel.metadata.create_all(engine)
    monkeypatch.setattr(cli, "engine", engine)

    exit_code = cli.main(
        ["studies", "export-results-csv", "--out-dir", str(tmp_path), "--study", "nope"]
    )

    assert exit_code == 1
    assert "Study 'nope' not found." in capsys.readouterr().out


def test_cli_data_purge_dispatch(monkeypatch):
    called = {}

    def _fake_run_data_purge(datasets_raw, days, study_name_short, dry_run):
        called.update(
            datasets=datasets_raw,
            days=days,
            study=study_name_short,
            dry_run=dry_run,
        )
        return 0

    monkeypatch.setattr(cli, "_run_data_purge", _fake_run_data_purge)

    exit_code = cli.main(
        [
            "data",
            "purge",
            "--datasets",
            "ux_events,client_info",
            "--days",
            "30",
            "--study",
            "demo",
            "--dry-run",
        ]
    )

    assert exit_code == 0
    assert called == {
        "datasets": "ux_events,client_info",
        "days": 30,
        "study": "demo",
        "dry_run": True,
    }


def test_cli_ux_events_purge_dispatch(monkeypatch):
    called = {}

    def _fake_run_ux_events_purge(days, study_name_short, dry_run):
        called.update(days=days, study=study_name_short, dry_run=dry_run)
        return 0

    monkeypatch.setattr(cli, "_run_ux_events_purge", _fake_run_ux_events_purge)

    exit_code = cli.main(["ux-events", "purge", "--days", "7"])

    assert exit_code == 0
    assert called == {"days": 7, "study": None, "dry_run": False}
