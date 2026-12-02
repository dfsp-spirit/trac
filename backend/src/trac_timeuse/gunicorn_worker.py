"""Gunicorn worker that hands the deployment's path prefix to uvicorn.

FastAPI 0.165 deprecated ``FastAPI(root_path=...)``: the ASGI server owns the
root path. Gunicorn has no option for it, so the worker class reads
``TUD_ROOTPATH`` (systemd's EnvironmentFile puts it into the process
environment) and passes it on to uvicorn's config.
"""

from uvicorn_worker import UvicornWorker

from .settings import settings


class TracUvicornWorker(UvicornWorker):
    CONFIG_KWARGS = {**UvicornWorker.CONFIG_KWARGS, "root_path": settings.rootpath}
