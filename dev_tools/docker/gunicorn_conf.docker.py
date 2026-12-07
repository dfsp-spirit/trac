import multiprocessing

from trac_timeuse.gunicorn_worker import TracUvicornWorker

workers = max(1, min(multiprocessing.cpu_count() * 2 - 1, 8))
worker_class = TracUvicornWorker

bind = "0.0.0.0:8000"

timeout = 120
keepalive = 5

accesslog = "-"
errorlog = "-"
loglevel = "info"

proc_name = "tud_backend_docker_dev"
