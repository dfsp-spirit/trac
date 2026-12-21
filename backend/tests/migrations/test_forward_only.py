"""The database schema is forward-only, so the forward path is what is tested.

Every scenario below is a deployment that really happens:

* a fresh server (`upgrade head` on an empty database),
* an existing server that already holds participant data and is migrated from
  whatever revision it is at to head - the scenario that was never exercised
  before, and the only thing that runs the data-rewriting code in migration 0004,
* a server whose database was created before Alembic existed and is adopted with
  `alembic stamp` (that is how the running MPIAE servers were moved over),
* a repeated `upgrade head`, because a startup script cannot know whether the
  schema is current.

There is deliberately no downgrade test: reverting a migration that dropped a
column cannot bring the data back, and the project decided not to pretend
otherwise (see README, "Database schema policy").
"""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest
from migration_helpers import all_revisions
from sqlalchemy import text

# Tables that the baseline migration (0001) creates and that every later revision
# keeps. A migration that loses one of these is a bug in every scenario.
BASELINE_TABLES = (
    "studies",
    "study_participants",
    "timelines",
    "day_labels",
    "activities",
)

REVISIONS = all_revisions()  # head first
HEAD = REVISIONS[0]

# Columns that migrations after 0003 add, i.e. the difference between a database
# created by create_all() before Alembic existed (which is what `stamp
# 0003_add_study_footer_links` assumes) and the current models. Every additive
# column must be listed here, or an adopted database keeps it from create_all()
# and the migration that adds it fails with "column already exists".
COLUMNS_ADDED_AFTER_0003 = (
    ("studies", "study_text_instructions"),
    ("studies", "study_text_instructions_title"),
    ("studies", "owner_usernames"),
    ("studies", "save_browser_identification"),
    ("studies", "save_ux_events"),
    ("studies", "allow_diary_feedback"),
    ("studies", "show_skip_option_in_review_screen"),
    ("studies", "is_listed_publicly"),
    ("studies", "day_start_minutes"),
    ("studies", "day_groups"),
    ("studies", "num_recent_activities_shown"),
    ("studies", "time_step_minutes"),
    ("studies", "min_duration_minutes"),
    ("studies", "report_mode"),
    ("studies", "participant_id_policy"),
    ("studies", "allow_template_copy"),
    ("studies", "study_text_proxy_handoff"),
    ("studies", "study_contact_email"),
    ("studies", "study_contact_note"),
    ("day_labels", "display_names"),
    ("study_participants", "study_submitted_at"),
    ("study_participants", "display_name"),
    ("study_participants", "user_agent"),
    ("study_participants", "client_info"),
    ("study_participants", "client_info_captured_at"),
    ("study_participants", "skipped_at"),
    ("study_participants", "skip_reason_code"),
    ("study_participants", "skip_note"),
    ("study_participants", "proxy_participant_id"),
    ("study_participants", "subject_name_encrypted"),
    ("study_participants", "proxy_deadline_at_encrypted"),
    ("study_participants", "supplied_participant_id"),
    ("study_participants", "consent_text_revision"),
    ("study_participants", "study_first_seen_at"),
    ("study_participants", "study_started_at"),
    ("study_participants", "consent_entered_at"),
    ("study_participants", "instructions_entered_at"),
    ("study_participants", "diary_entered_at"),
    ("timelines", "max_overlap"),
    ("activities", "client_uuid"),
    ("activities", "group_id"),
    ("activities", "catalogue_version"),
    ("activities", "updated_at"),
    ("study_external_tasks", "task_type"),
    ("study_external_task_assignments", "launched_at"),
    ("study_external_task_assignments", "confirmation_source"),
    ("study_external_task_assignments", "confirmed_by"),
    ("study_external_task_assignments", "confirmation_note"),
)

# Whole tables that later migrations add. A pre-Alembic database cannot have
# them, so the simulation drops them before stamping - otherwise `create_table`
# in the migration would fail on an object that is already there.
TABLES_ADDED_AFTER_0003 = (
    "ux_events",
    "study_feedback",
    "study_inline_task_responses",
    "server_message",
    "study_messages",
    "participant_sessions",
    "admin_auth_failure_buckets",
    "server_settings",
)

# Constraints and indexes that 0013 adds. They exist in the create_all() schema
# too, so an adopted database has to have them dropped before the upgrade - a
# column cannot be dropped while a multi-column constraint still needs it.
# Columns that existed at 0003, are gone from the current models, and are dropped
# by a later migration (0028 removes the never-rendered activity i18n labels).
# create_all() builds the *current* schema, so an adopted database has to get
# them back before the upgrade can drop them again.
COLUMNS_REMOVED_SINCE_0003 = (
    ("study_available_activity_i18n", "label"),
    ("study_available_activity_i18n", "short"),
    ("study_available_activity_i18n", "vshort"),
    ("studies", "inactivity_timeout_stress_time_left"),
)

CONSTRAINTS_ADDED_AFTER_0003 = (
    ("activities", "ix_activities_group_id"),
    ("activities", "uq_activity_client_uuid"),
    ("activities", "uq_activity_slot"),
    ("activities", "ck_activity_end_after_start"),
    ("activities", "ck_activity_duration_max"),
    ("studies", "ck_studies_report_mode"),
    ("studies", "ck_studies_participant_id_policy"),
    ("study_participants", "fk_study_participant_proxy"),
    ("study_participants", "ck_study_participant_proxy_not_self"),
    ("study_participants", "ix_study_participants_proxy"),
    ("study_participants", "ix_study_participants_supplied"),
    ("study_participants", "ix_study_participants_study_submitted"),
)


def test_upgrade_head_from_empty_database(scratch_database):
    scratch_database.upgrade("head")

    assert scratch_database.current() == HEAD
    missing = [
        table for table in BASELINE_TABLES if table not in scratch_database.tables()
    ]
    assert not missing, f"after `upgrade head` these tables are missing: {missing}"


def test_models_match_the_migrated_schema(scratch_database):
    """A model change without a migration is invisible everywhere else.

    The integration tests build their schema from the models themselves
    (`create_all`), so they cannot notice it, and the failure only appears at
    runtime as "column ... does not exist" on a server that ran the migrations.
    """
    scratch_database.upgrade("head")

    try:
        scratch_database.assert_no_model_drift()
    except Exception as exc:  # noqa: BLE001 - report what Alembic wants to change
        pytest.fail(
            "models.py and alembic/versions disagree - add a migration for the "
            f"model change:\n{exc}"
        )


def test_upgrading_twice_is_a_no_op(scratch_database):
    scratch_database.upgrade("head")
    tables_before = sorted(scratch_database.tables())

    scratch_database.upgrade("head")  # deployment scripts may just call this again

    assert scratch_database.current() == HEAD
    assert sorted(scratch_database.tables()) == tables_before


def test_proxy_link_rules_are_enforced_by_the_database(scratch_database):
    """The parent link is a schema rule, not only an import check.

    Migration 0025 adds the self-referential link. Three properties have to hold
    on the migrated database, not just in the importer:

    * a child in the same study may point at its parent,
    * no row may point at itself (CHECK),
    * a link may not cross studies (the composite foreign key, which is the
      whole reason the column stores the participant id instead of the row id).
    """
    from sqlalchemy.exc import IntegrityError

    scratch_database.upgrade("head")
    scratch_database.seed("studies", name="Proxy study", name_short="proxy_links")
    scratch_database.seed("studies", name="Other study", name_short="proxy_other")
    proxy_study = scratch_database.scalar(
        "SELECT id FROM studies WHERE name_short = 'proxy_links'"
    )
    other_study = scratch_database.scalar(
        "SELECT id FROM studies WHERE name_short = 'proxy_other'"
    )

    scratch_database.seed(
        "study_participants", study_id=proxy_study, participant_id="parent_1"
    )
    scratch_database.seed(
        "study_participants",
        study_id=proxy_study,
        participant_id="child_1",
        proxy_participant_id="parent_1",
    )

    with pytest.raises(IntegrityError):
        scratch_database.seed(
            "study_participants",
            study_id=proxy_study,
            participant_id="own_parent",
            proxy_participant_id="own_parent",
        )

    with pytest.raises(IntegrityError):
        scratch_database.seed(
            "study_participants",
            study_id=other_study,
            participant_id="child_in_other_study",
            proxy_participant_id="parent_1",
        )


@pytest.mark.parametrize("revision", REVISIONS[1:])
def test_upgrade_from_every_revision_keeps_the_data(scratch_database, revision):
    """Migrate an existing database that already holds data."""
    scratch_database.upgrade(revision)
    assert scratch_database.current() == revision

    study = scratch_database.seed(
        "studies", name="Legacy study", name_short=f"legacy_{revision[:4]}"
    )
    participant_id = f"legacy_participant_{revision[:4]}"
    # Revisions before 0018 require the global participants row behind the
    # study_participants foreign key. 0018 drops that table on purpose, so the
    # participant itself is only expected to survive as a study association.
    if "participants" in scratch_database.tables():
        scratch_database.seed("participants", id=participant_id)
    scratch_database.seed(
        "study_participants",
        study_id=scratch_database.scalar(
            f"SELECT id FROM studies WHERE name_short = '{study['name_short']}'"
        ),
        participant_id=participant_id,
    )

    scratch_database.upgrade("head")

    assert scratch_database.current() == HEAD, f"did not reach head from {revision}"
    assert "participants" not in scratch_database.tables(), (
        f"0018 has to drop the global participants table when upgrading from {revision}"
    )
    for table in BASELINE_TABLES:
        assert (
            table in scratch_database.tables()
        ), f"{table} disappeared while upgrading from {revision}"
    assert (
        scratch_database.scalar(
            f"SELECT count(*) FROM studies WHERE name_short = '{study['name_short']}'"
        )
        == 1
    ), f"the study that existed at {revision} was lost by the upgrade"
    assert (
        scratch_database.scalar(
            "SELECT count(*) FROM study_participants "
            f"WHERE participant_id = '{participant_id}'"
        )
        == 1
    ), f"the participant association that existed at {revision} was lost by the upgrade"

    # The deployment is only finished when the app's own command still works on
    # the migrated database.
    result = scratch_database.run_cli(
        "studies", "import", "--config", "studies_config.json"
    )
    assert result.returncode == 0, (
        f"`tud studies import` failed after upgrading {revision} -> head:\n"
        f"{result.stdout[-2000:]}\n{result.stderr[-2000:]}"
    )
    assert (
        scratch_database.scalar(
            f"SELECT count(*) FROM studies WHERE name_short = '{study['name_short']}'"
        )
        == 1
    ), "the import replaced the data that was already in the database"


def test_pre_alembic_database_can_be_adopted(scratch_database):
    """A database created by create_all() before Alembic existed.

    Such a database has no `alembic_version` row, and older models kept
    `studies.description` as plain text, so it is adopted with `stamp <last known
    revision>` and then upgraded. This is the path the running servers took, and
    the only test that executes 0004's conversion of existing values.
    """
    if scratch_database.dialect not in {"postgresql", "mysql", "mariadb"}:
        pytest.skip(
            f"legacy description conversion is not emulated for {scratch_database.dialect}"
        )

    from sqlmodel import SQLModel

    import trac_timeuse.models  # noqa: F401 - registers the tables

    SQLModel.metadata.create_all(scratch_database.engine)

    # Turn that database into a 0003-era one: drop what the later migrations
    # added, and give description the legacy text type. Constraints go first:
    # they cover columns that the 0003 schema keeps.
    for table, name in CONSTRAINTS_ADDED_AFTER_0003:
        scratch_database.drop_constraint(table, name)
    for table, column in COLUMNS_ADDED_AFTER_0003:
        if column in scratch_database.columns(table):
            scratch_database.execute(f"ALTER TABLE {table} DROP COLUMN {column}")
    for table, column in COLUMNS_REMOVED_SINCE_0003:
        if table in scratch_database.tables() and column not in scratch_database.columns(table):
            scratch_database.execute(f"ALTER TABLE {table} ADD COLUMN {column} VARCHAR(255)")
    existing_tables = scratch_database.tables()
    for table in TABLES_ADDED_AFTER_0003:
        if table in existing_tables:
            scratch_database.execute(f"DROP TABLE {table}")
    if scratch_database.dialect == "postgresql":
        scratch_database.execute(
            "ALTER TABLE studies ALTER COLUMN description TYPE text USING description::text"
        )
    else:
        # MariaDB stores JSON as LONGTEXT plus a json_valid() check; modifying
        # the column to TEXT replaces both.
        scratch_database.execute("ALTER TABLE studies MODIFY COLUMN description TEXT")

    scratch_database.seed(
        "studies",
        name="Adopted study",
        name_short="adopted",
        description="Plain text description",
    )
    scratch_database.stamp("0003_add_study_footer_links")

    scratch_database.upgrade("head")

    with scratch_database.engine.connect() as conn:
        raw = conn.execute(
            text("SELECT description FROM studies WHERE name_short = 'adopted'")
        ).scalar()
    assert raw is not None, "the adopted study was lost by the upgrade"
    # Depending on the dialect the column comes back decoded or as JSON text.
    value = raw.decode() if isinstance(raw, (bytes, bytearray)) else raw
    if isinstance(value, str) and value.startswith('"'):
        value = json.loads(value)
    assert value == "Plain text description", (
        "0004 has to keep a legacy plain-text description readable (it becomes a "
        f"JSON string), got {value!r}"
    )

    # Afterwards the adopted database is an ordinary head database.
    scratch_database.assert_no_model_drift()

def test_participant_identity_backfill_keeps_existing_links(scratch_database):
    """Migration 0030 must not turn existing supplied ids into aliases.

    A database at 0029 already has studies whose ``participant_id`` *is* the id
    their setup supplied. The upgrade has to record that as ``as_supplied`` and
    copy the value into ``supplied_participant_id``, otherwise every existing
    invitation link would stop working.
    """
    scratch_database.upgrade("0029_encrypt_proxy_deadline")
    closed = scratch_database.seed(
        "studies",
        name="Legacy closed",
        name_short="legacy_closed",
        allow_unlisted_participants=False,
    )
    scratch_database.seed(
        "studies",
        name="Legacy open",
        name_short="legacy_open",
        allow_unlisted_participants=True,
    )
    scratch_database.seed(
        "study_participants",
        study_id=scratch_database.scalar(
            "SELECT id FROM studies WHERE name_short = 'legacy_closed'"
        ),
        participant_id="institute_person_1",
    )
    scratch_database.seed(
        "study_participants",
        study_id=scratch_database.scalar(
            "SELECT id FROM studies WHERE name_short = 'legacy_open'"
        ),
        participant_id="browser_generated_app_key",
    )

    scratch_database.upgrade("head")

    assert (
        scratch_database.scalar(
            "SELECT participant_id_policy FROM studies "
            "WHERE name_short = 'legacy_closed'"
        )
        == "as_supplied"
    )
    assert (
        scratch_database.scalar(
            "SELECT supplied_participant_id FROM study_participants "
            "WHERE participant_id = 'institute_person_1'"
        )
        == "institute_person_1"
    )
    assert (
        scratch_database.scalar(
            "SELECT participant_id_policy FROM studies "
            "WHERE name_short = 'legacy_open'"
        )
        == "alias"
    )
    assert (
        scratch_database.scalar(
            "SELECT supplied_participant_id FROM study_participants "
            "WHERE participant_id = 'browser_generated_app_key'"
        )
        is None
    )
    assert closed["name_short"] == "legacy_closed"


def test_study_flow_timing_backfills_start_but_not_page_entries(scratch_database):
    """Migration 0038 must not send existing participants back to the welcome page.

    ``study_started_at`` is backfilled from the earliest existing flow signal.
    The page-entry timestamps stay NULL: the past cannot be reconstructed, and a
    zero-second welcome page would corrupt the timing averages.
    """
    scratch_database.upgrade("0037_add_feedback_device")
    scratch_database.seed(
        "studies",
        name="Timing legacy",
        name_short="timing_legacy",
    )
    study_id = scratch_database.scalar(
        "SELECT id FROM studies WHERE name_short = 'timing_legacy'"
    )
    common = {"study_id": study_id}
    scratch_database.seed(
        "study_participants",
        participant_id="consented",
        consent_decided_at=datetime(2026, 1, 2, 9, tzinfo=UTC),
        **common,
    )
    scratch_database.seed(
        "study_participants",
        participant_id="submitted_only",
        study_submitted_at=datetime(2026, 1, 4, 12, tzinfo=UTC),
        **common,
    )
    scratch_database.seed(
        "study_participants",
        participant_id="invited_but_never_opened",
        **common,
    )

    scratch_database.upgrade("head")

    assert scratch_database.scalar(
        "SELECT study_started_at FROM study_participants "
        "WHERE participant_id = 'consented'"
    ) is not None
    assert scratch_database.scalar(
        "SELECT study_started_at FROM study_participants "
        "WHERE participant_id = 'submitted_only'"
    ) is not None
    assert scratch_database.scalar(
        "SELECT study_started_at FROM study_participants "
        "WHERE participant_id = 'invited_but_never_opened'"
    ) is None
    assert scratch_database.scalar(
        "SELECT study_first_seen_at FROM study_participants "
        "WHERE participant_id = 'consented'"
    ) is None
    assert scratch_database.scalar(
        "SELECT diary_entered_at FROM study_participants "
        "WHERE participant_id = 'consented'"
    ) is None
