# Desktop architecture

```text
Electron (cvat-desktop)            window, native file dialogs, blocks remote requests
└─ manage.py rundesktop            supervisor and HTTP server (uvicorn + Django), 127.0.0.1
   ├─ redis-server                 job queues and locks, Unix socket only
   ├─ rqworker chunks              prepares frames for the canvas
   └─ rqworker (other queues)      import, export, quality, consensus, cleaning
```

| Component                          | Responsibility                                                     |
| ---------------------------------- | ------------------------------------------------------------------ |
| `cvat-desktop/`                    | Electron shell, source launcher                                    |
| `cvat/settings/desktop.py`         | Desktop configuration, inherits the server settings                |
| `cvat/apps/desktop/`               | Supervisor command, session opening, UI and file serving           |
| `cvat-ui`, `cvat-core`, `cvat-canvas*`, `cvat-data` | Reused. The `SINGLE_USER` server plugin flag hides multi-user controls |

## Startup and shutdown

1. The supervisor locks the data directory, starts Redis, and applies migrations.
2. It creates `local_user`, queues the periodic cleanup jobs, and starts the workers.
3. It prints `{"url": ...}`. The URL contains a random token valid for this launch, which opens a session.
4. It stops when its stdin is closed. Running jobs get 2 seconds to finish, then they are aborted.

On Linux, the kernel stops the child processes if the supervisor is killed.

## Replaced server infrastructure

| Server deployment    | Desktop                                                       |
| -------------------- | ------------------------------------------------------------- |
| PostgreSQL           | SQLite, WAL mode                                              |
| Kvrocks              | Django file cache                                             |
| Open Policy Agent    | `IAM_SINGLE_USER`: the only user has the admin role           |
| nginx, UI container  | `cvat.apps.desktop` middleware and views                      |
| Traefik, smokescreen | Not needed on the loopback interface                          |
| rqscheduler (cron)   | Periodic jobs are queued at every start                       |
| ClickHouse, Vector, Grafana | Removed. Event export and analytics are unavailable    |
| Nuclio               | Not replaced yet. Automatic annotation is unavailable         |

## Data directory

Default: `~/.local/share/cvat-desktop`. Contains `db.sqlite3`, `data/` (media and caches),
`redis/` (queue state), `keys/`, `logs/`, and `run/` (lock and socket).
