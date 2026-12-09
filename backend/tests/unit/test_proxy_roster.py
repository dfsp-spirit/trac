"""The KI's parent/child roster: grouping, encryption and re-upload behaviour."""

import os
from datetime import UTC, datetime

import pytest
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select

os.environ.setdefault("TUD_DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("TUD_ALLOWED_ORIGINS", '["http://localhost:3000"]')

from trac_timeuse import encrypted_fields as ef  # noqa: E402
from trac_timeuse.models import (  # noqa: E402
    REPORT_MODE_PROXY,
    Study,
    StudyParticipant,
)
from trac_timeuse.participant_ids import (  # noqa: E402
    PARTICIPANT_ID_POLICY_ALIAS,
    PARTICIPANT_ID_POLICY_AS_SUPPLIED,
)
from trac_timeuse.proxy_roster import (  # noqa: E402
    ProxyRosterError,
    apply_proxy_roster,
    parse_proxy_roster,
    parse_twins_roster,
)
from trac_timeuse.tabular_files import (  # noqa: E402
    DelimitedUploadError,
    ParsedDelimitedFile,
)

TEST_KEY = "dHJhYy11bml0LXRlc3Qta2V5LTMyYnl0ZXMtcGFkISE="
# The parametrized cases below seal values at import time, so the key has to
# exist then; the autouse fixture re-applies it for the test bodies.
os.environ.setdefault(ef.KEY_ENV, TEST_KEY)

HEADERS = [
    "parent_id",
    "subject_id",
    "subject_name",
    "latest_possible_submission_at",
]

STUDY_END = datetime(2028, 1, 1, tzinfo=UTC)


@pytest.fixture(autouse=True)
def key(monkeypatch):
    monkeypatch.setenv(ef.KEY_ENV, TEST_KEY)


@pytest.fixture
def session():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)
    with Session(engine) as open_session:
        yield open_session


def _study(
    session: Session,
    name_short: str = "proxy",
    policy: str = PARTICIPANT_ID_POLICY_AS_SUPPLIED,
) -> Study:
    study = Study(
        name="Proxy Study",
        name_short=name_short,
        report_mode=REPORT_MODE_PROXY,
        participant_id_policy=policy,
        allow_unlisted_participants=False,
        activities_json_url=f"db_blob://{name_short}/en",
        data_collection_start=datetime(2024, 1, 1, tzinfo=UTC),
        data_collection_end=STUDY_END,
    )
    session.add(study)
    session.commit()
    session.refresh(study)
    return study


def _roster(*rows: dict) -> ParsedDelimitedFile:
    return ParsedDelimitedFile(
        headers=HEADERS,
        rows=[(index + 2, row) for index, row in enumerate(rows)],
        delimiter=",",
    )


def _row(parent: str, subject: str, name: str = "", deadline: str = "") -> dict:
    """A roster row as the institute sends it: plain text."""
    return {
        "parent_id": parent,
        "subject_id": subject,
        "subject_name": name,
        "latest_possible_submission_at": deadline,
    }


TWINS_HEADERS = [
    "parent_uid",
    "twin1_uid",
    "twin1_firstname",
    "twin2_uid",
    "twin2_firstname",
    "latest_possible_submission_date",
]


def _twins_roster(*rows: dict) -> ParsedDelimitedFile:
    return ParsedDelimitedFile(
        headers=TWINS_HEADERS,
        rows=[(index + 2, row) for index, row in enumerate(rows)],
        delimiter="\t",
    )


def _twins_row(
    parent: str,
    first: str,
    first_name: str = "",
    second: str = "",
    second_name: str = "",
    deadline: str = "",
) -> dict:
    """A twins row as the institute sends it: one family, plain text."""
    return {
        "parent_uid": parent,
        "twin1_uid": first,
        "twin1_firstname": first_name,
        "twin2_uid": second,
        "twin2_firstname": second_name,
        "latest_possible_submission_date": deadline,
    }


# ── parsing ────────────────────────────────────────────────────────────────
def test_a_roster_is_grouped_into_families(session):
    study = _study(session)
    parsed = _roster(
        _row("parent_a", "child_a1", "Tim", "2027-06-01T12:00:00+02:00"),
        _row("parent_a", "child_a2", "Tom", "2027-06-01T12:00:00+02:00"),
        _row("parent_b", "child_b1", "Ada", "2027-07-01T00:00:00Z"),
    )

    families, warnings = parse_proxy_roster(parsed, study)

    assert warnings == []
    assert [family.supplied_parent_id for family in families] == [
        "parent_a",
        "parent_b",
    ]
    assert [child.supplied_participant_id for child in families[0].children] == [
        "child_a1",
        "child_a2",
    ]
    assert families[0].deadline_at == datetime(2027, 6, 1, 10, 0, tzinfo=UTC)


def test_the_name_is_validated_and_sealed_for_storage(session):
    study = _study(session)
    families, _ = parse_proxy_roster(_roster(_row("p", "c", "  Tim  ")), study)

    assert families[0].children[0].display_name == "Tim"
    apply_proxy_roster(session, study, families)
    session.commit()

    child = _by_supplied(session, study)["c"]
    assert child.subject_name_encrypted != "Tim"
    assert ef.decrypt_text(child.subject_name_encrypted, aad=child.participant_id) == "Tim"


def test_the_deadline_is_sealed_for_storage_and_bound_to_the_parent(session):
    study = _study(session)
    families, _ = parse_proxy_roster(
        _roster(_row("p", "c", deadline="2027-06-01T12:00:00+02:00")), study
    )

    assert families[0].deadline_at == datetime(2027, 6, 1, 10, 0, tzinfo=UTC)
    apply_proxy_roster(session, study, families)
    session.commit()

    parent = _by_supplied(session, study)["p"]
    assert parent.proxy_deadline_at_encrypted is not None
    # Bound to the parent row: readable with that id, unreadable with any other.
    sealed = ef.decrypt_text(
        parent.proxy_deadline_at_encrypted, aad=parent.participant_id
    )
    assert datetime.fromisoformat(sealed) == families[0].deadline_at
    with pytest.raises(ef.DecryptionError):
        ef.decrypt_text(
            parent.proxy_deadline_at_encrypted, aad="someone_else"
        )


def test_a_child_name_token_cannot_be_moved_to_another_child(session):
    """The AAD is what makes a swapped ciphertext fail instead of exposing a name."""
    study = _study(session)
    families, _ = parse_proxy_roster(
        _roster(_row("p", "c1", "Tim"), _row("p", "c2", "Tom")), study
    )
    apply_proxy_roster(session, study, families)
    session.commit()

    rows = _by_supplied(session, study)
    first, second = rows["c1"], rows["c2"]

    with pytest.raises(ef.DecryptionError):
        ef.decrypt_text(first.subject_name_encrypted, aad=second.participant_id)


def test_a_deadline_without_an_offset_is_utc(session):
    study = _study(session)
    families, _ = parse_proxy_roster(
        _roster(_row("p", "c", deadline="2027-06-01T12:00:00")), study
    )

    assert families[0].deadline_at == datetime(2027, 6, 1, 12, 0, tzinfo=UTC)


def test_a_bare_date_deadline_is_the_last_second_of_that_day_utc(session):
    """A KI states a cut-off as a day; the family can use all of it, not midnight."""
    study = _study(session)
    families, warnings = parse_proxy_roster(
        _roster(_row("p", "c", deadline="2027-06-01")), study
    )

    assert warnings == []
    assert families[0].deadline_at == datetime(2027, 6, 1, 23, 59, 59, tzinfo=UTC)


def test_a_date_and_that_days_last_second_are_the_same_deadline(session):
    """The two accepted spellings must not be reported as a family conflict."""
    study = _study(session)
    families, _ = parse_proxy_roster(
        _roster(
            _row("p", "c1", deadline="2027-06-01"),
            _row("p", "c2", deadline="2027-06-01T23:59:59Z"),
        ),
        study,
    )

    assert families[0].deadline_at == datetime(2027, 6, 1, 23, 59, 59, tzinfo=UTC)


def test_a_deadline_in_the_past_is_a_warning_not_an_error(session):
    study = _study(session)
    families, warnings = parse_proxy_roster(
        _roster(_row("p", "c", deadline="2024-02-01T00:00:00Z")), study
    )

    assert families  # still parseable
    assert any("past" in warning for warning in warnings)


# ── whole-file refusals ────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "rows, expected",
    [
        ([_row("p", "c 1")], "Invalid line 2 subject_id"),
        ([_row("p", "c"), _row("q", "c")], "more than once"),
        ([_row("p", "p")], "its own parent"),
        ([_row("a", "b"), _row("b", "c")], "parent in one row and a child"),
        (
            [
                _row("p", "c1", deadline="2027-01-01T00:00:00Z"),
                _row("p", "c2", deadline="2027-02-01T00:00:00Z"),
            ],
            "two different deadlines",
        ),
        (
            [_row("p", "c", deadline="not-a-date")],
            "not an ISO 8601",
        ),
        (
            [_row("p", "c", deadline="2027-02-30")],
            "not an ISO 8601",
        ),
        (
            [_row("p", "c", name="x" * 80)],
            "longer than 50 characters",
        ),
    ],
)
def test_a_bad_file_is_refused_as_a_whole(session, rows, expected):
    study = _study(session)

    with pytest.raises(ProxyRosterError, match=expected):
        parse_proxy_roster(_roster(*rows), study)


def test_a_file_in_the_old_sealed_format_is_refused_by_name(session):
    """A file that still carries the 2026-11-27 shape must not import silently.

    Ignoring the old columns would import children with no name and no deadline
    while reporting success, so the missing plaintext columns are an error that
    names what the file should contain.
    """
    study = _study(session)
    parsed = ParsedDelimitedFile(
        headers=["parent_id", "subject_id", "subject_name_encrypted"],
        rows=[
            (
                2,
                {
                    "parent_id": "p",
                    "subject_id": "c",
                    "subject_name_encrypted": "v1.bm90LWEtdG9rZW4",
                },
            )
        ],
        delimiter=",",
    )

    with pytest.raises(DelimitedUploadError, match="subject_name"):
        parse_proxy_roster(parsed, study)


# ── twins short format ─────────────────────────────────────────────────────
def test_a_twins_row_is_one_family_with_two_children_in_file_order(session):
    study = _study(session)
    families, warnings = parse_twins_roster(
        _twins_roster(
            _twins_row("p1", "t1a", "Ada", "t1b", "Bo", "2027-11-03"),
            _twins_row("p2", "t2a", "Cleo", "t2b", "Dee", "2027-11-07T12:00:00Z"),
        ),
        study,
    )

    assert warnings == []
    assert [family.supplied_parent_id for family in families] == ["p1", "p2"]
    assert [
        child.supplied_participant_id for child in families[0].children
    ] == ["t1a", "t1b"]
    assert [child.display_name for child in families[0].children] == ["Ada", "Bo"]
    # A bare date is the end of that day, exactly as in the long format.
    assert families[0].deadline_at == datetime(2027, 11, 3, 23, 59, 59, tzinfo=UTC)
    assert families[1].deadline_at == datetime(2027, 11, 7, 12, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    "rows, expected",
    [
        (
            [_twins_row("p1", "t1a", "Ada", "", "", "2027-11-03")],
            "both twin ids are required",
        ),
        (
            [
                _twins_row("p1", "t1a", "Ada", "t1b", "Bo", "2027-11-03"),
                _twins_row("p1", "t1c", "Cleo", "t1d", "Dee", "2027-11-03"),
            ],
            "appears more than once",
        ),
        (
            [_twins_row("p1", "t1a", "Ada", "t1a", "Ada", "2027-11-03")],
            "listed twice in one row",
        ),
        (
            [_twins_row("t1a", "t1a", "Ada", "t1b", "Bo", "2027-11-03")],
            "its own parent",
        ),
        (
            [
                _twins_row("p1", "t1a", "Ada", "t1b", "Bo", "2027-11-03"),
                _twins_row("p2", "t1a", "Ada", "t2b", "Dee", "2027-11-03"),
            ],
            "appears more than once",
        ),
        (
            [
                _twins_row("p1", "t1a", "Ada", "t1b", "Bo", "2027-11-03"),
                _twins_row("p2", "p1", "Pat", "t2b", "Dee", "2027-11-03"),
            ],
            "parent in one row and a child",
        ),
        (
            [_twins_row("p1", "t1a", "Ada", "t1b", "Bo", "not-a-date")],
            "not an ISO 8601",
        ),
        (
            [_twins_row("p1", "t1a", "x" * 80, "t1b", "Bo", "2027-11-03")],
            "longer than 50 characters",
        ),
    ],
)
def test_a_bad_twins_file_is_refused_as_a_whole(session, rows, expected):
    study = _study(session)

    with pytest.raises(ProxyRosterError, match=expected):
        parse_twins_roster(_twins_roster(*rows), study)


# ── applying ───────────────────────────────────────────────────────────────
def _by_id(session, study) -> dict:
    rows = session.exec(
        select(StudyParticipant).where(StudyParticipant.study_id == study.id)
    ).all()
    return {row.participant_id: row for row in rows}


def _by_supplied(session, study) -> dict:
    rows = session.exec(
        select(StudyParticipant).where(StudyParticipant.study_id == study.id)
    ).all()
    return {row.supplied_participant_id: row for row in rows}


def test_applying_creates_parents_children_and_links(session):
    study = _study(session)
    families, _ = parse_proxy_roster(
        _roster(_row("p", "c1", "Tim"), _row("p", "c2", "Tom")), study
    )

    summary = apply_proxy_roster(session, study, families)
    session.commit()

    assert summary == {
        "families": 1,
        "parents_created": 1,
        "children_created": 2,
        "children_updated": 0,
        "children_unlinked": 0,
    }
    rows = _by_supplied(session, study)
    assert rows["p"].proxy_participant_id is None
    assert rows["p"].participant_id == "p"
    assert rows["c1"].proxy_participant_id == "p"
    assert rows["c1"].display_name is None
    assert rows["c1"].subject_name_encrypted is not None
    # The deadline lives on the parent row only, never on a child.
    assert rows["c1"].proxy_deadline_at_encrypted is None


def test_applying_a_twins_roster_links_both_twins_to_their_parent(session):
    study = _study(session)
    families, _ = parse_twins_roster(
        _twins_roster(
            _twins_row("p1", "t1a", "Ada", "t1b", "Bo", "2027-11-03"),
            _twins_row("p2", "t2a", "Cleo", "t2b", "Dee", "2027-11-07"),
        ),
        study,
    )

    summary = apply_proxy_roster(session, study, families)
    session.commit()

    assert summary["families"] == 2
    assert summary["parents_created"] == 2
    assert summary["children_created"] == 4
    rows = _by_supplied(session, study)
    assert rows["t1a"].proxy_participant_id == "p1"
    assert rows["t1b"].proxy_participant_id == "p1"
    assert rows["t2a"].proxy_participant_id == "p2"
    assert rows["t2b"].proxy_participant_id == "p2"
    first = rows["t1a"]
    # Both twin names are sealed like a long-format name: plaintext never lands.
    assert first.display_name is None
    assert first.subject_name_encrypted not in (None, "Ada")
    assert ef.decrypt_text(first.subject_name_encrypted, aad=first.participant_id) == "Ada"
    second = rows["t1b"]
    assert ef.decrypt_text(second.subject_name_encrypted, aad=second.participant_id) == "Bo"


def test_re_uploading_updates_the_name(session):
    study = _study(session)
    families, _ = parse_proxy_roster(_roster(_row("p", "c1", "Tim")), study)
    apply_proxy_roster(session, study, families)
    session.commit()

    families, _ = parse_proxy_roster(_roster(_row("p", "c1", "Timo")), study)
    summary = apply_proxy_roster(session, study, families)
    session.commit()

    assert summary["children_updated"] == 1
    child = _by_supplied(session, study)["c1"]
    assert (
        ef.decrypt_text(child.subject_name_encrypted, aad=child.participant_id)
        == "Timo"
    )


def test_a_child_leaving_the_file_is_unlinked_but_keeps_its_row(session):
    study = _study(session)
    families, _ = parse_proxy_roster(_roster(_row("p", "c1"), _row("p", "c2")), study)
    apply_proxy_roster(session, study, families)
    session.commit()

    families, _ = parse_proxy_roster(_roster(_row("p", "c1")), study)
    summary = apply_proxy_roster(session, study, families)
    session.commit()

    assert summary["children_unlinked"] == 1
    rows = _by_supplied(session, study)
    assert "c2" in rows, "the row and its diary must survive an unlink"
    assert rows["c2"].proxy_participant_id is None


def test_alias_policy_keeps_supplied_ids_out_of_the_app_key(session):
    study = _study(session, policy=PARTICIPANT_ID_POLICY_ALIAS)
    families, _ = parse_proxy_roster(
        _roster(_row("parent", "child", "Tim")), study
    )
    apply_proxy_roster(session, study, families)
    session.commit()

    rows = _by_supplied(session, study)
    parent, child = rows["parent"], rows["child"]
    assert parent.participant_id != "parent"
    assert child.participant_id != "child"
    assert len(parent.participant_id) == 25
    assert child.proxy_participant_id == parent.participant_id
    assert ef.decrypt_text(
        child.subject_name_encrypted, aad=child.participant_id
    ) == "Tim"


def test_reupload_matches_on_the_supplied_id_and_keeps_the_alias(session):
    study = _study(session, policy=PARTICIPANT_ID_POLICY_ALIAS)
    families, _ = parse_proxy_roster(_roster(_row("p", "c", "Tim")), study)
    apply_proxy_roster(session, study, families)
    session.commit()
    first = _by_supplied(session, study)
    aliases = {supplied: row.participant_id for supplied, row in first.items()}

    families, _ = parse_proxy_roster(_roster(_row("p", "c", "Timo")), study)
    summary = apply_proxy_roster(session, study, families)
    session.commit()

    second = _by_supplied(session, study)
    assert summary["children_updated"] == 1
    assert {s: row.participant_id for s, row in second.items()} == aliases
    assert (
        ef.decrypt_text(
            second["c"].subject_name_encrypted,
            aad=second["c"].participant_id,
        )
        == "Timo"
    )


def test_dry_run_writes_nothing(session):
    study = _study(session)
    families, _ = parse_proxy_roster(_roster(_row("p", "c1")), study)

    summary = apply_proxy_roster(session, study, families, dry_run=True)

    assert summary["parents_created"] == 1
    assert summary["children_created"] == 1
    assert _by_id(session, study) == {}


# ── the answer for a deployment that has no key ─────────────────────────────
@pytest.mark.asyncio
async def test_a_missing_key_is_reported_to_the_admin_as_a_503(monkeypatch, session):
    """A roster upload without a configured key must name the fix.

    This is the reported failure: the roster upload answered "internal server
    error" (the generic handler) because ``EncryptionConfigError`` was unhandled,
    which told the operator nothing about ``TUD_FIELD_ENCRYPTION_KEYS``.
    """
    import httpx

    from trac_timeuse import api

    monkeypatch.delenv(ef.KEY_ENV)
    study = _study(session)

    api.app.dependency_overrides[api.verify_admin] = lambda: "unit-test-admin"
    api.app.dependency_overrides[api.get_session] = lambda: session
    try:
        transport = httpx.ASGITransport(app=api.app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as client:
            response = await client.post(
                f"/api/admin/studies/{study.name_short}"
                "/import-participants?dry_run=true",
                files={
                    "file": (
                        "roster.csv",
                        (
                            "parent_id,subject_id,subject_name,"
                            "latest_possible_submission_at\n"
                            "p1,c1,Ada,2027-06-01T12:00:00+02:00\n"
                        ),
                        "text/csv",
                    )
                },
            )
    finally:
        api.app.dependency_overrides.clear()

    assert response.status_code == 503
    assert ef.KEY_ENV in response.json()["detail"]
    assert session.exec(select(StudyParticipant)).all() == []
