import argparse
import asyncio
import csv
import os
import re
import sys
from pathlib import Path

from sqlalchemy import func, text
from sqlmodel import Session, select

from .database import (
    create_config_file_studies_in_database,
    engine,
    initialize_db_schema,
    show_db_current_revision,
    upgrade_db_schema,
)
from .models import Activity, Study, StudyParticipant
from .parsers.studies_config import load_studies_config
from .proxy_families import is_proxy_study
from .frontend_config import (
    audit_config,
    manifest_key_lists,
    write_missing_keys,
)
from .frontend_health import get_frontend_check
from .settings import settings
from .study_cleanup import delete_study_data


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tud",
        description="TRAC backend utility commands",
    )

    subparsers = parser.add_subparsers(dest="command")

    db_parser = subparsers.add_parser("db", help="Database schema migration commands")
    db_subparsers = db_parser.add_subparsers(dest="db_command")

    db_upgrade_parser = db_subparsers.add_parser(
        "upgrade", help="Upgrade database schema to target Alembic revision"
    )
    db_upgrade_parser.add_argument(
        "--revision",
        default="head",
        help="Alembic target revision (default: head)",
    )

    db_subparsers.add_parser("current", help="Show current database schema revision")

    studies_parser = subparsers.add_parser("studies", help="Study management commands")
    studies_subparsers = studies_parser.add_subparsers(dest="studies_command")

    import_parser = studies_subparsers.add_parser(
        "import",
        help="Import studies from one or more studies_config JSON/YAML files",
    )
    import_parser.add_argument(
        "--config",
        required=True,
        action="append",
        nargs="+",
        help=(
            "Path(s) to studies config file(s) (JSON/YAML). "
            "You can pass this option multiple times."
        ),
    )
    import_parser.add_argument(
        "--no-ensure-schema",
        action="store_true",
        help="Skip schema initialization before import",
    )

    export_runtime_parser = studies_subparsers.add_parser(
        "export-runtime-config",
        help="Export full runtime studies config as split ZIP backup",
    )
    export_runtime_parser.add_argument(
        "--output",
        help=(
            "Output file path for the backup ZIP. "
            "If omitted, the filename from the export response is used in the current directory."
        ),
    )

    delete_parser = studies_subparsers.add_parser(
        "delete",
        help="Delete a study and all data that belongs to it",
    )
    delete_parser.add_argument(
        "study_name_short",
        help="Short name of the study to delete",
    )
    delete_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Report the rows that would be deleted, without deleting them.",
    )
    delete_parser.add_argument(
        "--yes",
        action="store_true",
        help="Delete without asking for interactive confirmation.",
    )

    delete_all_parser = studies_subparsers.add_parser(
        "delete-all",
        help=(
            "Delete every study on this server. Without --yes-all the command "
            "only reports how many studies would be deleted."
        ),
    )
    delete_all_parser.add_argument(
        "--yes-all",
        action="store_true",
        help=(
            "Actually delete every study (and all data that belongs to it). "
            "Without this flag nothing is changed."
        ),
    )

    studies_subparsers.add_parser(
        "list",
        help=(
            "Print one CSV row per study: short name, proxy flag, open/closed "
            "state, participant count and activities logged"
        ),
    )

    export_results_parser = studies_subparsers.add_parser(
        "export-results-csv",
        help=(
            "Write the participant and activity result CSVs of one or all "
            "studies to a directory"
        ),
    )
    export_results_parser.add_argument(
        "--out-dir",
        required=True,
        help="Directory the CSV files are written to (created when missing).",
    )
    export_results_parser.add_argument(
        "--study",
        action="append",
        default=None,
        metavar="NAME_SHORT",
        help=(
            "Export only this study. Repeat the option to export several. "
            "Default: every study in the database."
        ),
    )
    export_results_parser.add_argument(
        "--no-metadata",
        action="store_true",
        help="Omit the metadata columns from the activities CSV.",
    )
    export_results_parser.add_argument(
        "--no-path",
        action="store_true",
        help="Omit the activity path columns from the activities CSV.",
    )

    ux_parser = subparsers.add_parser(
        "ux-events", help="Unlinked usability signal commands"
    )
    ux_subparsers = ux_parser.add_subparsers(dest="ux_command")

    purge_parser = ux_subparsers.add_parser(
        "purge", help="Delete usability signals older than the retention window"
    )
    purge_parser.add_argument(
        "--days",
        type=int,
        default=None,
        help=(
            "Keep signals newer than this many days "
            "(default: TUD_UX_EVENT_RETENTION_DAYS, 90)"
        ),
    )
    purge_parser.add_argument(
        "--study",
        default=None,
        help="Only purge this study (name_short). Default: all studies.",
    )
    purge_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Report how many rows would be deleted, without deleting them.",
    )

    data_parser = subparsers.add_parser(
        "data", help="Auxiliary data retention commands"
    )
    data_subparsers = data_parser.add_subparsers(dest="data_command")

    data_purge_parser = data_subparsers.add_parser(
        "purge",
        help=(
            "Delete opt-in auxiliary data (UX signals and/or browser snapshots) "
            "older than the retention window"
        ),
    )
    data_purge_parser.add_argument(
        "--datasets",
        default="ux_events,client_info",
        help=(
            "Comma-separated datasets to purge: ux_events, client_info. "
            "Default: both."
        ),
    )
    data_purge_parser.add_argument(
        "--days",
        type=int,
        default=None,
        help=(
            "Keep data newer than this many days "
            "(default: TUD_UX_EVENT_RETENTION_DAYS, 90)"
        ),
    )
    data_purge_parser.add_argument(
        "--study",
        default=None,
        help="Only purge this study (name_short). Default: all studies.",
    )
    data_purge_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Report how many rows would be affected, without deleting them.",
    )

    doctor_parser = subparsers.add_parser(
        "doctor", help="Check the database and the served participant app"
    )
    doctor_parser.add_argument(
        "--frontend-url",
        default=None,
        help="Participant app base URL (default: TUD_FRONTEND_URL)",
    )
    doctor_parser.add_argument("--timeout", type=float, default=5.0)
    doctor_parser.add_argument("--skip-db", action="store_true")
    doctor_parser.add_argument("--skip-frontend", action="store_true")

    frontend_config_parser = subparsers.add_parser(
        "frontend-config",
        help="Check (or complete) a deployed participant js/config.js",
    )
    frontend_config_parser.add_argument(
        "--frontend-dir",
        default=os.getenv("TUD_FRONTEND_DIR", "/var/www/trac/report"),
        help="Deployed app directory that holds js/config.js",
    )
    frontend_config_parser.set_defaults(write=False)
    frontend_config_mode = frontend_config_parser.add_mutually_exclusive_group()
    frontend_config_mode.add_argument(
        "--check",
        action="store_true",
        help="Only report missing keys (the default)",
    )
    frontend_config_mode.add_argument(
        "--write",
        action="store_true",
        help="Append keys that are missing; existing values are kept",
    )
    frontend_config_parser.add_argument(
        "--api-base-url",
        default=os.getenv("TUD_FRONTEND_API_BASE_URL"),
        help="Value for a missing apiBaseUrl (default: TUD_FRONTEND_API_BASE_URL)",
    )
    frontend_config_parser.add_argument(
        "--support-contact",
        default=os.getenv("TUD_SUPPORT_CONTACT"),
        help="Value for a missing supportContact (default: TUD_SUPPORT_CONTACT)",
    )

    return parser


def _csv_cell(value: str) -> str:
    text = str(value)
    if any(char in text for char in ',"\n'):
        return '"' + text.replace('"', '""') + '"'
    return text


def _parse_dataset_names(raw: str) -> list[str]:
    return [part.strip() for part in (raw or "").split(",") if part.strip()]


def _run_data_purge(
    datasets_raw: str,
    days: int | None,
    study_name_short: str | None,
    dry_run: bool,
) -> int:
    """Age-based deletion of the opt-in auxiliary datasets.

    Shared by ``tud data purge`` and the older ``tud ux-events purge``. The
    admin endpoint uses the same helper; this command is the server-wide path
    and the one a scheduled timer should call.
    """
    from sqlmodel import Session, select

    from .data_retention import AUXILIARY_DATASETS, purge_auxiliary_data
    from .database import engine
    from .models import Study

    retention_days = settings.ux_event_retention_days if days is None else days
    if retention_days <= 0:
        print(
            "Refusing to purge: the retention window must be a positive number of days."
        )
        return 1

    datasets = _parse_dataset_names(datasets_raw)
    totals = {dataset: {"matched": 0, "affected": 0} for dataset in AUXILIARY_DATASETS}

    with Session(engine) as session:
        query = select(Study).order_by(Study.name_short)
        if study_name_short:
            query = query.where(Study.name_short == study_name_short)
        studies = session.exec(query).all()
        if study_name_short and not studies:
            print(f"Study '{study_name_short}' not found.")
            return 1
        if not studies:
            print("No studies found; nothing to purge.")
            return 0

        try:
            for study in studies:
                summary = purge_auxiliary_data(
                    session,
                    study=study,
                    datasets=datasets,
                    older_than_days=retention_days,
                    dry_run=dry_run,
                )
                for dataset in AUXILIARY_DATASETS:
                    if dataset not in summary:
                        continue
                    totals[dataset]["matched"] += summary[dataset]["matched"]
                    key = "deleted" if dataset == "ux_events" else "cleared"
                    totals[dataset]["affected"] += summary[dataset][key]
        except ValueError as error:
            print(str(error))
            return 1

    scope = "all studies" if not study_name_short else f"study {study_name_short}"
    ux = totals["ux_events"]
    client_info = totals["client_info"]
    if dry_run:
        print(
            f"Dry run: {ux['matched']} UX row(s) and {client_info['matched']} "
            f"browser snapshot(s) older than {retention_days} day(s) would be "
            f"affected ({scope})."
        )
    else:
        print(
            f"Deleted {ux['affected']} UX row(s) and cleared "
            f"{client_info['affected']} browser snapshot(s) older than "
            f"{retention_days} day(s) ({scope})."
        )
    return 0


def _run_ux_events_purge(
    days: int | None, study_name_short: str | None, dry_run: bool
) -> int:
    """Backwards-compatible UX-only entry point; delegates to the shared purge."""
    return _run_data_purge("ux_events", days, study_name_short, dry_run)


def _get_db_counts() -> dict[str, int]:
    with Session(engine) as session:
        studies_count = session.exec(select(func.count(Study.id))).one()
        # One row per participant per study: participants exist only inside a
        # study, so this counts enrolments.
        participants_count = session.exec(select(func.count(StudyParticipant.id))).one()
        activities_count = session.exec(select(func.count(Activity.id))).one()

    return {
        "studies": int(studies_count or 0),
        "participants": int(participants_count or 0),
        "activities": int(activities_count or 0),
    }


def _collect_studies_and_duplicates_across_configs(
    config_paths: list[str],
) -> tuple[list[tuple[str, str]], dict[str, set[str]]]:
    studies_in_order: list[tuple[str, str]] = []
    short_name_to_path: dict[str, str] = {}
    duplicate_entries: dict[str, set[str]] = {}

    for config_path in config_paths:
        studies_config = load_studies_config(config_path)
        for study in studies_config.studies:
            studies_in_order.append((study.name_short, config_path))
            existing_path = short_name_to_path.get(study.name_short)
            if existing_path is None:
                short_name_to_path[study.name_short] = config_path
                continue

            duplicate_paths = duplicate_entries.setdefault(study.name_short, set())
            duplicate_paths.add(existing_path)
            duplicate_paths.add(config_path)

    return studies_in_order, duplicate_entries


def _print_study_creation_summary(
    created_studies: list[str],
    not_created_studies: list[tuple[str, str]],
) -> None:
    print("Study import summary:")
    print("Created studies:")
    if created_studies:
        for study_name_short in created_studies:
            print(f"- {study_name_short}")
    else:
        print("- (none)")

    print("Not created studies:")
    if not_created_studies:
        for study_name_short, reason in not_created_studies:
            print(f"- {study_name_short}: {reason}")
    else:
        print("- (none)")


def _run_studies_import(configs: list[str], ensure_schema: bool) -> int:
    config_paths = [str(Path(config).expanduser().resolve()) for config in configs]

    studies_in_order, duplicate_entries = (
        _collect_studies_and_duplicates_across_configs(config_paths)
    )

    if duplicate_entries:
        not_created_studies = []
        for study_name_short, _config_path in studies_in_order:
            duplicate_paths = duplicate_entries.get(study_name_short)
            if duplicate_paths:
                reason = (
                    "duplicate name_short across provided config files: "
                    + ", ".join(sorted(duplicate_paths))
                )
            else:
                reason = "import aborted because other files contain duplicate name_short values"
            not_created_studies.append((study_name_short, reason))

        print(
            "Studies import aborted: duplicate study name_short values were detected "
            "across the provided --config files."
        )
        _print_study_creation_summary([], not_created_studies)
        return 1

    before = _get_db_counts()

    if ensure_schema:
        initialize_db_schema()

    created_studies: list[str] = []
    not_created_studies: list[tuple[str, str]] = []
    has_errors = False

    for config_path in config_paths:
        # Keep relative activity path resolution aligned with the selected import file.
        settings.studies_config_path = config_path
        file_results = create_config_file_studies_in_database(config_path) or []
        for result in file_results:
            study_name_short = str(result.get("study_name_short", "unknown"))
            if bool(result.get("created", False)):
                created_studies.append(study_name_short)
                continue

            reason = str(result.get("reason", "not created"))
            not_created_studies.append((study_name_short, reason))
            if bool(result.get("is_error", False)):
                has_errors = True

    after = _get_db_counts()

    print("Config file(s):")
    for config_path in config_paths:
        print(f"- {config_path}")
    print(
        "Counts before/after: "
        f"studies {before['studies']}->{after['studies']}, "
        f"participants {before['participants']}->{after['participants']}, "
        f"activities {before['activities']}->{after['activities']}"
    )
    _print_study_creation_summary(created_studies, not_created_studies)

    if has_errors:
        print("Studies import completed with errors.")
        return 1

    print("Studies import completed.")
    return 0




def _run_doctor(args) -> int:
    """Check what an operator would otherwise only notice from a participant."""
    failures = 0
    print("TRAC doctor")

    if not args.skip_db:
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
            print("OK    database: connected")
        except Exception as error:  # noqa: BLE001 - a check reports, never raises
            print(f"FAIL  database: {error}")
            failures += 1

    if not args.skip_frontend:
        url = (args.frontend_url or settings.frontend_url).rstrip("/")
        print(f"      frontend: {url}")
        result = asyncio.run(get_frontend_check(url, force=True, timeout=args.timeout))
        for item in result.items:
            label = "OK" if item.ok else ("WARN" if item.warning else "FAIL")
            print(f"{label:<5} {item.name}: {item.detail}")
        if result.status == "ok":
            print("OK    frontend: the participant app can start")
        else:
            detail = f" ({result.error})" if result.error else ""
            print(f"FAIL  frontend: {result.status}{detail}")
            failures += 1

    return 1 if failures else 0


def _run_frontend_config(args) -> int:
    """Report, and with ``--write`` repair, missing keys in a deployed config."""
    directory = Path(args.frontend_dir)
    path = directory / "js" / "config.js"
    if not path.is_file():
        print(f"Cannot find {path}.", file=sys.stderr)
        return 1

    if not args.write:
        required, optional = manifest_key_lists(directory)
        audit = audit_config(path, required, optional)
        print(f"Config: {path}")
        if audit.missing_required:
            print("Missing required: " + ", ".join(audit.missing_required))
        if audit.missing_optional:
            print("Missing optional: " + ", ".join(audit.missing_optional))
        if not audit.missing_required and not audit.missing_optional:
            print("Complete.")
        return 0 if audit.is_complete else 1

    before, written, unresolved = write_missing_keys(
        path,
        api_base_url=args.api_base_url,
        support_contact=args.support_contact,
    )
    print(f"Config: {path}")
    if written:
        print("Added: " + ", ".join(written))
    if unresolved:
        print(
            "Still missing, needs a value: "
            + ", ".join(unresolved)
            + " (pass --api-base-url / --support-contact)",
            file=sys.stderr,
        )
        return 1
    if not written:
        print("Nothing to add.")
    return 0


def _run_db_upgrade(revision: str) -> int:
    upgrade_db_schema(revision)
    print(f"Database schema upgraded to revision '{revision}'.")
    return 0


def _run_db_current() -> int:
    show_db_current_revision()
    return 0


def _build_runtime_export_response(session: Session):
    # Lazy import to avoid API module side effects unless this command is used.
    from .api import export_runtime_studies_config
    from .api_deps.admin_auth import ROLE_SUPER_ADMIN, AdminIdentity

    return asyncio.run(
        export_runtime_studies_config(
            study_name=None,
            mode="split_zip",
            # The CLI runs locally on the server by an operator, so it acts as a
            # super admin (it may export every study).
            identity=AdminIdentity(username="cli", role=ROLE_SUPER_ADMIN),
            current_admin="cli",
            session=session,
        )
    )


def _extract_filename_from_content_disposition(
    content_disposition: str | None, fallback: str
) -> str:
    if not content_disposition:
        return fallback
    match = re.search(r'filename="?([^";]+)"?', content_disposition)
    if not match:
        return fallback
    filename = (match.group(1) or "").strip()
    return filename or fallback


def _run_studies_export_runtime_config(output: str | None) -> int:
    fallback_filename = "studies_runtime_config_backup.zip"

    with Session(engine) as session:
        response = _build_runtime_export_response(session)

    if getattr(response, "status_code", 500) >= 400:
        print("Runtime config export failed.")
        return 1

    export_bytes = getattr(response, "body", b"")
    if not export_bytes:
        print("Runtime config export returned empty content.")
        return 1

    suggested_filename = _extract_filename_from_content_disposition(
        response.headers.get("Content-Disposition"),
        fallback=fallback_filename,
    )

    if output:
        output_path = Path(output).expanduser()
        if output_path.exists() and output_path.is_dir():
            target_path = output_path / suggested_filename
        else:
            target_path = output_path
    else:
        target_path = Path.cwd() / suggested_filename

    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_bytes(export_bytes)

    print(f"Runtime config backup written to: {target_path.resolve()}")
    return 0


def _write_records_csv(path: Path, rows: list[dict]) -> None:
    """Write export rows as CSV with sorted columns and a UTF-8 BOM.

    The same conventions as the admin downloads, so a file written here can be
    compared with one downloaded in the portal.
    """
    fieldnames = sorted({name for row in rows for name in row})
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _run_studies_export_results_csv(
    out_dir: str,
    study_names: list[str] | None,
    *,
    include_metadata: bool = True,
    include_path: bool = True,
) -> int:
    """Write result CSVs for the selected studies to ``out_dir``.

    The row builders live in ``api`` so this command and the admin downloads
    cannot drift apart. A study without participants or without activities is
    reported and skipped, not treated as an error.
    """
    # Lazy import: importing the API module configures logging and builds the
    # app, which only the export commands need.
    from .api import (
        _sanitize_export_filename_part,
        build_study_activity_export_rows,
        build_study_participant_export_rows,
    )

    target_dir = Path(out_dir).expanduser().resolve()
    target_dir.mkdir(parents=True, exist_ok=True)

    with Session(engine) as session:
        if study_names:
            studies = []
            for name in study_names:
                study = session.exec(
                    select(Study).where(Study.name_short == name)
                ).first()
                if study is None:
                    print(f"Study '{name}' not found.")
                    return 1
                studies.append(study)
        else:
            studies = session.exec(select(Study).order_by(Study.name_short)).all()

        if not studies:
            print("No studies found.")
            return 0

        written = 0
        for study in studies:
            safe_name = _sanitize_export_filename_part(study.name_short)
            activity_rows = build_study_activity_export_rows(
                session,
                study,
                include_metadata=include_metadata,
                include_path=include_path,
            )
            participant_rows = build_study_participant_export_rows(session, study)
            for label, rows in (
                ("activities", activity_rows),
                ("participants", participant_rows),
            ):
                if not rows:
                    print(f"- {study.name_short}: no {label} to export, skipped")
                    continue
                path = target_dir / f"{safe_name}_{label}.csv"
                _write_records_csv(path, rows)
                written += 1
                print(f"- {study.name_short}: {path} ({len(rows)} rows)")

    print(f"Wrote {written} CSV file(s) to {target_dir}")
    return 0


def _study_row_counts(session: Session, study_id: int) -> dict[str, int]:
    counts: dict[str, int] = {}
    for label, model in (("participants", StudyParticipant), ("activities", Activity)):
        counts[label] = int(
            session.exec(
                select(func.count())
                .select_from(model)
                .where(model.study_id == study_id)
            ).one()
            or 0
        )
    return counts


def _count_rows_per_study(session: Session, model) -> dict[int, int]:
    """Row count per study id for a study-scoped model, in one query."""
    return {
        int(study_id): int(count or 0)
        for study_id, count in session.exec(
            select(model.study_id, func.count(model.id)).group_by(model.study_id)
        ).all()
        if study_id is not None
    }


def _run_studies_list() -> int:
    """Print one CSV row per study, matching the admin detail page's numbers.

    Same sources as ``participant_count`` and ``total_activities_logged`` on the
    admin detail page, so the output can be compared against the portal. Open
    means anyone with the link may join (``allow_unlisted_participants``); proxy
    studies are always closed.
    """
    with Session(engine) as session:
        studies = session.exec(select(Study).order_by(Study.name_short)).all()
        participant_counts = _count_rows_per_study(session, StudyParticipant)
        activity_counts = _count_rows_per_study(session, Activity)

    lines = ["name_short,is_proxy,status,participants,activities"]
    for study in studies:
        lines.append(
            ",".join(
                [
                    _csv_cell(study.name_short),
                    "true" if is_proxy_study(study) else "false",
                    "open" if study.allow_unlisted_participants else "closed",
                    str(participant_counts.get(study.id, 0)),
                    str(activity_counts.get(study.id, 0)),
                ]
            )
        )
    print("\n".join(lines))
    return 0


def _run_studies_delete(study_name_short: str, dry_run: bool, assume_yes: bool) -> int:
    with Session(engine) as session:
        study = session.exec(
            select(Study).where(Study.name_short == study_name_short)
        ).first()
        if study is None:
            print(f"Study '{study_name_short}' not found.")
            return 1

        if dry_run:
            counts = _study_row_counts(session, study.id)
            print(
                f"Would delete study '{study_name_short}' "
                f"({counts['participants']} participants, "
                f"{counts['activities']} activities) and all its study configuration."
            )
            return 0

        if not assume_yes:
            if not sys.stdin.isatty():
                print(
                    "Refusing to delete without confirmation. "
                    "Re-run with --yes to delete non-interactively."
                )
                return 1
            answer = input(
                f"Delete study '{study_name_short}' and all its data? [y/N] "
            )
            if answer.strip().lower() not in {"y", "yes"}:
                print("Aborted.")
                return 1

        if not delete_study_data(session, study_name_short):
            print(f"Study '{study_name_short}' not found.")
            return 1

        session.commit()

    print(f"Deleted study '{study_name_short}'.")
    return 0


def _run_studies_delete_all(assume_yes_all: bool) -> int:
    """Delete every study on this server, or only report how many there are.

    The default is a report, not a prompt: this is the one command that can wipe
    a whole server, so the destructive form must be asked for explicitly with
    ``--yes-all`` - a forgotten or mistyped flag can never delete data. Each
    study goes through ``delete_study_data`` (the same cascade as the admin API
    and ``tud studies delete``) and is committed on its own, so one failing
    study is reported without hiding the studies that were deleted.

    @param assume_yes_all When true, delete; otherwise print the count only.
    @returns 0 on success (including the report-only run), 1 when at least one
        study could not be deleted.
    """
    with Session(engine) as session:
        study_names = list(
            session.exec(select(Study.name_short).order_by(Study.name_short)).all()
        )
        if not study_names:
            print("No studies found; nothing to delete.")
            return 0

        if not assume_yes_all:
            participant_counts = _count_rows_per_study(session, StudyParticipant)
            activity_counts = _count_rows_per_study(session, Activity)
            noun = "study" if len(study_names) == 1 else "studies"
            print(
                f"{len(study_names)} {noun} would be deleted "
                f"({sum(participant_counts.values())} participants, "
                f"{sum(activity_counts.values())} activities)."
            )
            print(
                "Nothing was deleted. Re-run with --yes-all to delete every "
                "study on this server."
            )
            return 0

        deleted: list[str] = []
        failed: list[str] = []
        for study_name_short in study_names:
            try:
                if not delete_study_data(session, study_name_short):
                    session.rollback()
                    failed.append(f"{study_name_short} (not found)")
                    continue
                session.commit()
                deleted.append(study_name_short)
            except Exception as error:  # noqa: BLE001 - one study must not stop the rest
                session.rollback()
                failed.append(f"{study_name_short} ({error})")

    noun = "study" if len(study_names) == 1 else "studies"
    print(f"Deleted {len(deleted)} of {len(study_names)} {noun}.")
    if failed:
        print("Could not delete:")
        for entry in failed:
            print(f"- {entry}")
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "doctor":
        return _run_doctor(args)

    if args.command == "frontend-config":
        return _run_frontend_config(args)

    if args.command == "db" and args.db_command == "upgrade":
        return _run_db_upgrade(args.revision)

    if args.command == "db" and args.db_command == "current":
        return _run_db_current()

    if args.command == "studies" and args.studies_command == "import":
        ensure_schema = not args.no_ensure_schema
        flat_configs = [item for group in args.config for item in group]
        return _run_studies_import(flat_configs, ensure_schema=ensure_schema)

    if args.command == "studies" and args.studies_command == "export-runtime-config":
        return _run_studies_export_runtime_config(args.output)

    if args.command == "studies" and args.studies_command == "export-results-csv":
        return _run_studies_export_results_csv(
            args.out_dir,
            args.study,
            include_metadata=not args.no_metadata,
            include_path=not args.no_path,
        )

    if args.command == "studies" and args.studies_command == "list":
        return _run_studies_list()

    if args.command == "studies" and args.studies_command == "delete":
        return _run_studies_delete(
            args.study_name_short,
            dry_run=args.dry_run,
            assume_yes=args.yes,
        )

    if args.command == "studies" and args.studies_command == "delete-all":
        return _run_studies_delete_all(args.yes_all)

    if args.command == "data" and args.data_command == "purge":
        return _run_data_purge(args.datasets, args.days, args.study, args.dry_run)

    if args.command == "ux-events" and args.ux_command == "purge":
        return _run_ux_events_purge(args.days, args.study, args.dry_run)

    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
