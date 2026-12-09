## dev_tools/local_nginx -- Configuration and helpers to run in nginx

The files in this directory allwo you to run this app locally in nginx. This setup uses:

* a reverse proxy to access the backend
* runs the frontend at http://localhost:3000/report/
* runs the backend at http://localhost:3000/tud_backend/ (via nginx proxy)
* runs the internal uvicorn server at http://localhost:8000, but you should not use this and access the backend via the proxy


This setup is a lot closer to what you will get in production than the minimal dev setup, so it is easier to find path issues early.
It is a bit more complex to setup though, as it requires a locally running nginx.


### Large Request Body Handling

TRAC supports importing study configurations with embedded activity definitions, which can result in HTTP POST request bodies of 10-50 KB or larger. By default, nginx buffers large request bodies to disk. The `dev.nginx.conf.template` in this directory includes the configuration directive `client_body_temp_path` to direct nginx to use a user-writable directory for temporary buffering.

When running the development setup locally as your user (not as root), nginx needs write permissions to the temporary directory. The startup script `./run_dev_nginx_both.bash` automatically creates this directory before starting nginx.

If you get HTTP 500 errors when importing large study configurations, check the nginx error log for "Permission denied" messages related to the temporary path. This typically means the temporary directory is not writable by your user. The automatic setup should handle this, but if you need to troubleshoot:

1. Verify the `client_body_temp_path` directory in your nginx config and ensure it exists
2. Ensure your user has write permissions on that directory: `ls -ld /path/to/temp/dir`
3. If needed, create it manually: `mkdir -p ~/nginx-client-body-temp` and ensure it's readable/writable


### Usage

```sh
# start script that copies proper cfg files in place and then runs nginx and uvicorn
./run_dev_nginx_both.bash

# same, but against the throwaway test database the E2E suites use.
# Use this before ./test_e2e.sh so a test run leaves nothing in the development data.
./run_dev_nginx_both.bash --test-db

# same stack, but serving the optional minified build instead of frontend/src.
# The script rebuilds frontend/dist on every start, then serves it at /report/.
./run_dev_nginx_both.bash --dist
```

With `--test-db`, the backend is pointed at `<development database>_test` instead of the development
database. The script creates that database when it does not exist, migrates it to head and imports
the fixture studies on every start (`backend/tests/support/database_tools.py reset`). If the
database role may not `CREATE DATABASE`, create it once with an administrator account, e.g.
`sudo -u postgres createdb -O timeusediary_user timeusediary_db_test`, or set
`TUD_TEST_DATABASE_URL` to an existing throwaway database.




### One frontend

The participant frontend lives in `frontend/` and is served at `/report/`:

| Path | Serves |
| --- | --- |
| `http://localhost:3000/report/` | the frontend (`frontend/src`, or `frontend/dist` with `--dist`) |
| `http://localhost:3000/tud_backend/` | the API, proxied |

Each environment has one nginx config and one settings file:

- `frontend_settings/config.dev-nginx.js` → `<served tree>/js/config.js`

It is a plain static file copied into the served tree (no build step of its own).
The optional minified build copies it too and then gets the same file copied over
it, so `apiBaseUrl` is `/tud_backend/api` in both variants. Its `localesUrl` and
`assetsUrl` are relative to `config.js`, so it does not care which host or path
prefix it is mounted under.
