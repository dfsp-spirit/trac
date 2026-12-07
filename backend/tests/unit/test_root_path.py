"""The deployment prefix is an ASGI server setting, not an app setting.

FastAPI 0.165 deprecates ``FastAPI(root_path=...)`` and warns on every start.
The app now expects the server to set ``scope["root_path"]`` (gunicorn's
``TracUvicornWorker``, or uvicorn's ``--root-path``), and ``TUD_ROOTPATH`` is
normalized to a value the ASGI spec accepts.
"""

import importlib

import pytest

from trac_timeuse import api
from trac_timeuse.settings import settings


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("", ""),
        ("/", ""),
        ("/tud_backend", "/tud_backend"),
        ("tud_backend", "/tud_backend"),
        ("/tud_backend/", "/tud_backend"),
    ],
)
def test_rootpath_is_a_normalized_asgi_root_path(monkeypatch, raw, expected):
    monkeypatch.setenv("TUD_ROOTPATH", raw)
    assert settings.rootpath == expected


def test_an_unset_root_path_means_the_domain_root(monkeypatch):
    monkeypatch.delenv("TUD_ROOTPATH", raising=False)
    assert settings.rootpath == ""


def test_the_app_does_not_configure_root_path_itself():
    # The deprecated FastAPI(root_path=...) would set this.
    assert api.app.root_path == ""


def test_the_gunicorn_worker_forwards_the_root_path(monkeypatch):
    from trac_timeuse import gunicorn_worker

    for raw, expected in (("/tud_backend", "/tud_backend"), ("/", "")):
        monkeypatch.setenv("TUD_ROOTPATH", raw)
        reloaded = importlib.reload(gunicorn_worker)
        assert reloaded.TracUvicornWorker.CONFIG_KWARGS["root_path"] == expected
