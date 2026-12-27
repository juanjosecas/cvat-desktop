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
| Nuclio               | Optional. LibreYOLO models run in the backend processes       |

## Simplified workflow

`cvat-ui/src/components/desktop` contains the pages, available when the `SINGLE_USER` flag is set.
They call the existing project, task and import actions. Only the import/export manager has its own endpoints.

- `dataset-actions.ts` creates a project with one task for all images and one task per video, because
  CVAT does not support tasks with mixed media. Failure or cancellation removes everything created.
- `presets.ts` defines the annotation templates. The template of a project and the interface mode
  are stored in the browser storage.
- The annotation page and the export dialog read the template to choose the default tool,
  the order of the tools and the recommended formats.

`cvat.apps.desktop.libreyolo_gateway` adds local models to the existing lambda function API.

## Import and export

- `dataset_manager/formats`: the adapters and their registry. `file_format.py` is the interface of the formats
  that have no Datumaro plugin. They only convert `records.py` structures to files and back.
- `dataset_manager/formats/capabilities.py`: what each 2D format keeps. Used by the warnings, detection, tests and docs.
- `dataset_manager/interchange`: detection, validation, dataset changes (mapping, filters, split), and the operations
  *inspect*, *import*, *export* and *convert*. Independent of the UI. The common representation is a Datumaro dataset.
- `desktop/interchange_jobs.py` runs the operations in the existing import worker, one at a time.
  `desktop/interchange_views.py` is their API, which takes local paths. It needs the session of the desktop window.
- `cvat-desktop/interchange.sh`: the command line. Conversion and export run in its own process. Import uses the worker
  of the running application.
- `cvat-ui/src/components/desktop/dataset-manager`: the pages. `cvat-desktop/src/preload.js` provides native file dialogs.

## Data directory

Default: `~/.local/share/cvat-desktop`. Contains `db.sqlite3`, `data/` (media and caches),
`redis/` (queue state), `models/` (LibreYOLO weights), `keys/`, `logs/`, and `run/` (lock and socket).
