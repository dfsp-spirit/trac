"""The HTTP API is a contract, and a golden file keeps it honest.

``/api`` carries no version segment, so the paths, their methods and their
schemas *are* the interface every deployment and every integration script talks
to. This test renders the OpenAPI document from the app and compares a normalised
summary of it with ``tests/snapshots/openapi-contract.json``.

Why a summary instead of the raw 220 KB document: a diff has to be reviewable.
The summary keeps what a client can observe - which path answers which method,
the operation id, the success status, and the shape of every request/response
schema (required fields, property names and their JSON types). Adding a
*nullable* field therefore shows up as one added line in one schema, while
renaming or removing one is obvious.

Regenerate after an intentional API change::

    TUD_UPDATE_OPENAPI_CONTRACT=1 uv run pytest tests/unit/test_openapi_contract.py

The file is part of the repository on purpose: it is reviewed like code, and a
release that changes the API ships the new file in the same commit.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

os.environ.setdefault("TUD_DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("TUD_ALLOWED_ORIGINS", '["http://localhost:3000"]')
os.environ.setdefault("TUD_API_ADMIN_USERNAME", "contract_admin")
os.environ.setdefault("TUD_API_ADMIN_PASSWORD", "contract_password")

SNAPSHOT_PATH = Path(__file__).resolve().parents[1] / "snapshots" / "openapi-contract.json"
UPDATE_ENV = "TUD_UPDATE_OPENAPI_CONTRACT"

#: Methods that describe a route. Everything else in an OpenAPI path item
#: (`parameters`, `summary`, ...) is not part of the observable contract here.
HTTP_METHODS = ("get", "put", "post", "patch", "delete")


def _json_type(schema: dict) -> str:
    """A stable, readable type label for one schema fragment.

    OpenAPI expresses "string or null" and "one of two models" as anonymous
    unions; both are collapsed to something a reviewer can read, because the
    exact spelling of a union is not what a client depends on.
    """
    if not isinstance(schema, dict):
        return repr(schema)
    if "$ref" in schema:
        return schema["$ref"].rsplit("/", 1)[-1]
    if "anyOf" in schema or "oneOf" in schema:
        options = sorted({_json_type(option) for option in schema["anyOf" if "anyOf" in schema else "oneOf"]})
        return " | ".join(options)
    if "allOf" in schema:
        return " & ".join(sorted({_json_type(option) for option in schema["allOf"]}))
    if "const" in schema:
        return json.dumps(schema["const"])
    if "enum" in schema:
        return "enum(" + ",".join(sorted(map(str, schema["enum"]))) + ")"
    kind = schema.get("type")
    if kind == "array":
        return f"array<{_json_type(schema.get('items', {}))}>"
    if kind == "object" or "properties" in schema:
        return "object"
    return str(kind or "any")


def _schema_shape(schema: dict) -> dict:
    """Property name -> type label, plus the required list."""
    shape: dict[str, object] = {}
    properties = schema.get("properties") or {}
    if properties:
        shape["properties"] = {
            name: _json_type(spec) for name, spec in sorted(properties.items())
        }
    if schema.get("required"):
        shape["required"] = sorted(schema["required"])
    additional = schema.get("additionalProperties")
    if isinstance(additional, dict):
        shape["additional_properties"] = _json_type(additional)
    return shape


def _request_body_shape(operation: dict) -> dict:
    content = (operation.get("requestBody") or {}).get("content") or {}
    for media_type in sorted(content):
        schema = content[media_type].get("schema") or {}
        return {"media_type": media_type, **_schema_shape(schema)}
    return {}


def _response_shapes(operation: dict) -> dict:
    responses = operation.get("responses") or {}
    shapes = {}
    for status in sorted(responses):
        content = responses[status].get("content") or {}
        entry: dict[str, object] = {}
        if responses[status].get("description"):
            entry["description"] = responses[status]["description"]
        for media_type in sorted(content):
            entry["media_type"] = media_type
            entry.update(_schema_shape(content[media_type].get("schema") or {}))
            break
        shapes[str(status)] = entry
    return shapes


def contract_from_spec(spec: dict) -> dict:
    """The reviewable summary of an OpenAPI document."""
    paths = {}
    for path, item in sorted(spec.get("paths", {}).items()):
        operations = {}
        for method in HTTP_METHODS:
            operation = item.get(method)
            if not operation:
                continue
            entry: dict[str, object] = {"responses": _response_shapes(operation)}
            if operation.get("operationId"):
                entry["operation_id"] = operation["operationId"]
            if operation.get("tags"):
                entry["tags"] = sorted(operation["tags"])
            body = _request_body_shape(operation)
            if body:
                entry["request_body"] = body
            operations[method] = entry
        if operations:
            paths[path] = operations

    schemas = {
        name: _schema_shape(schema)
        for name, schema in sorted((spec.get("components", {}).get("schemas") or {}).items())
    }

    return {
        "info": {
            "title": spec.get("info", {}).get("title", ""),
            "version": spec.get("info", {}).get("version", ""),
        },
        "paths": paths,
        "schemas": schemas,
    }


def render_contract() -> str:
    """Render the contract summary of the current app as stable JSON."""
    from o_timeusediary_backend.api import app

    return json.dumps(contract_from_spec(app.openapi()), indent=2, sort_keys=True) + "\n"


def test_the_http_api_matches_the_checked_in_contract():
    rendered = render_contract()

    if os.getenv(UPDATE_ENV):
        SNAPSHOT_PATH.parent.mkdir(parents=True, exist_ok=True)
        SNAPSHOT_PATH.write_text(rendered, encoding="utf-8")
        return

    assert SNAPSHOT_PATH.exists(), (
        f"{SNAPSHOT_PATH} is missing. Generate it with {UPDATE_ENV}=1."
    )
    expected = SNAPSHOT_PATH.read_text(encoding="utf-8")
    if rendered != expected:
        # Point at the first difference instead of dumping 3000 lines.
        actual_lines = rendered.splitlines()
        expected_lines = expected.splitlines()
        for index, (got, want) in enumerate(zip(actual_lines, expected_lines), start=1):
            if got != want:
                raise AssertionError(
                    "The HTTP API changed. Line "
                    f"{index}:\n  snapshot: {want}\n  current:  {got}\n"
                    "If the change is intentional (an addition is fine, a rename or a "
                    "removal is a breaking change), regenerate with "
                    f"{UPDATE_ENV}=1 uv run pytest tests/unit/test_openapi_contract.py "
                    "and commit the snapshot with the same change."
                )
        raise AssertionError(
            f"The HTTP API changed ({len(actual_lines)} vs {len(expected_lines)} lines). "
            f"Regenerate with {UPDATE_ENV}=1."
        )
