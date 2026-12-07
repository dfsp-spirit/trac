"""The migration contract from the 1.0 baseline onward.

Migrations up to and including the baseline shaped the schema while nothing was
deployed, so some of them still drop tables and columns in ``upgrade()``. From
the baseline on, a deployment holds real study data, and ``upgrade()`` has to be
additive: a column or table dropped there is gone before the previous release
can be redeployed, and a rename looks like a drop followed by an empty column.

This test turns that rule into a build failure instead of a convention. It reads
the revision files with ``ast`` and never touches a database, so it runs with the
ordinary unit tests.

The chain checks are here for the same reason: two heads (two migrations that
both follow the same parent) cannot be applied by ``tud db upgrade``, and a
revision that is not reachable from the head would never run on a deployment.
"""

from __future__ import annotations

import ast
from pathlib import Path

VERSIONS_DIR = Path(__file__).resolve().parents[2] / "alembic" / "versions"

#: The revision 1.0 ships with. Everything up to and including it may still
#: contain the destructive steps that shaped the pre-release schema; everything
#: after it must be additive.
#:
#: Moving this line is the one edit that needs a reason, because it silently
#: grandfathers every destructive step in between. It has moved while TRAC was
#: unreleased: to 0028 (three write-only columns dropped), 0029 (plaintext family
#: deadline replaced by a sealed one) and 0032 (the write-only inactivity stress
#: column dropped). All are exactly the kind of change that becomes impossible
#: once a deployment holds data, so they belong in the schema 1.0 ships with
#: rather than in a post-release migration.
BASELINE_REVISION = "0032_drop_stress_time_left"

#: `upgrade()` operations that destroy or move existing data.
DESTRUCTIVE_OPS = {"drop_column", "drop_table", "rename_table", "rename_column"}


def _revision_files() -> list[Path]:
    return sorted(
        path
        for path in VERSIONS_DIR.glob("*.py")
        if not path.name.startswith("__")
    )


def _revisions() -> dict[str, tuple[Path, ast.Module, str | None]]:
    """Map revision id -> (file, parsed module, down_revision)."""
    revisions: dict[str, tuple[Path, ast.Module, str | None]] = {}
    for path in _revision_files():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        values: dict[str, object] = {}
        for node in tree.body:
            if (
                isinstance(node, ast.Assign)
                and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
                and node.targets[0].id in {"revision", "down_revision"}
            ):
                values[node.targets[0].id] = ast.literal_eval(node.value)
        revision = values.get("revision")
        assert isinstance(revision, str) and revision, f"{path.name} defines no revision"
        down_revision = values.get("down_revision")
        assert down_revision is None or isinstance(down_revision, str), path.name
        assert revision not in revisions, f"duplicate revision id {revision}"
        revisions[revision] = (path, tree, down_revision)
    return revisions


def _head(revisions: dict[str, tuple[Path, ast.Module, str | None]]) -> str:
    parents = {down for _, _, down in revisions.values() if down}
    heads = [revision for revision in revisions if revision not in parents]
    assert len(heads) == 1, f"expected exactly one head, found {heads}"
    return heads[0]


def _chain(revisions: dict[str, tuple[Path, ast.Module, str | None]]) -> list[str]:
    """Revisions from head back to the root."""
    chain = []
    current: str | None = _head(revisions)
    while current is not None:
        assert current in revisions, f"down_revision {current!r} has no revision file"
        chain.append(current)
        current = revisions[current][2]
    return chain


def _upgrade_calls(tree: ast.Module) -> list[str]:
    """Names of `op.<something>(...)` calls inside `upgrade()`."""
    names = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == "upgrade":
            for sub in ast.walk(node):
                if (
                    isinstance(sub, ast.Call)
                    and isinstance(sub.func, ast.Attribute)
                    and isinstance(sub.func.value, ast.Name)
                    and sub.func.value.id == "op"
                ):
                    names.append(sub.func.attr)
    return names


def test_the_migration_chain_is_linear_and_complete():
    revisions = _revisions()
    chain = _chain(revisions)
    assert set(chain) == set(revisions), (
        "every revision must be reachable from the head; "
        f"unreachable: {sorted(set(revisions) - set(chain))}"
    )


def test_the_1_0_baseline_is_in_the_chain():
    revisions = _revisions()
    assert BASELINE_REVISION in revisions, (
        "the declared 1.0 baseline has no migration file - if it was renamed, "
        "update BASELINE_REVISION in this test"
    )
    assert BASELINE_REVISION in _chain(revisions)


def test_revision_ids_fit_the_alembic_version_column():
    """A revision id longer than 32 chars fails when Alembic writes its head.

    Alembic creates ``alembic_version.version_num`` as ``VARCHAR(32)``. A longer
    id migrates fine on SQLite (which ignores the length) but aborts a
    PostgreSQL upgrade with "value too long for type character varying(32)",
    which is exactly what a live run would hit. Keep ids short rather than
    widening the table, which every existing deployment would have to migrate.
    """
    too_long = sorted(name for name in _revisions() if len(name) > 32)

    assert not too_long, (
        "revision ids must fit alembic_version.version_num (VARCHAR(32)); "
        f"too long: {too_long}"
    )


def test_upgrades_after_the_1_0_baseline_are_additive():
    revisions = _revisions()
    chain = _chain(revisions)
    after_baseline = chain[: chain.index(BASELINE_REVISION)]

    offenders = []
    for revision in after_baseline:
        path, tree, _down = revisions[revision]
        for operation in _upgrade_calls(tree):
            if operation in DESTRUCTIVE_OPS:
                offenders.append(f"{path.name}: upgrade() calls op.{operation}")

    assert not offenders, (
        "migrations after the 1.0 baseline must be additive. Add the new column "
        "as nullable or with a server default, backfill in a separate migration, "
        "and drop the old column in a later release:\n  " + "\n  ".join(offenders)
    )
