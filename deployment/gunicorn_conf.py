# gunicorn_conf.py -- Example production configuration for Gunicorn with Uvicorn workers
#
# To run the server with this configuration, use the command:
#
#     gunicorn -c /path/to/app/gunicorn_conf.py trac_timeuse.api:app
#

import multiprocessing

from trac_timeuse.gunicorn_worker import TracUvicornWorker

# Socket binding
bind = "127.0.0.1:8000"

# Worker processes
workers = min(multiprocessing.cpu_count() * 2 + 1, 8)
# Forwards TUD_ROOTPATH to uvicorn, which sets the ASGI root_path. The unit's
# EnvironmentFile provides the variable, so ExecStart stays unchanged.
worker_class = TracUvicornWorker

# Timeouts
timeout = 120
keepalive = 5

# Worker recycling (prevents memory leaks)
max_requests = 1000
max_requests_jitter = 100

# Logging
accesslog = "-"
errorlog = "-"
loglevel = "info"

# Process naming
proc_name = "tud_backend"