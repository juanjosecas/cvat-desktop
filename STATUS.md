# CVAT Desktop status

**Stages 1 (desktop runtime) and 2 (single-user UI) are complete.** `./cvat-desktop/run.sh` sets up and opens the application.

See [docs/ROADMAP.md](docs/ROADMAP.md), [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md),
[docs/DECISIONS.md](docs/DECISIONS.md), [docs/FORMATS.md](docs/FORMATS.md).

## Measurements

One development machine, Fedora 44, source tree, small data directory.

| Metric                                  | Value                                |
| --------------------------------------- | ------------------------------------ |
| Backend ready, database already created | 1.5 s                                |
| Tasks page visible in Electron          | 3.9-7.7 s                            |
| Backend memory (sum of RSS)             | about 810 MB, 4 main processes       |
| Exit, idle / with a running job         | 2-3 s / 3.5 s, no processes left     |

The backend log is `~/.config/cvat-desktop/logs/backend.log`.

## Known limitations

- Linux only. Tested on Fedora 44, not on Ubuntu.
- Runs from the source tree. There are no installable packages.
- Automatic annotation does not work without Nuclio. The Models page is hidden then.
- Event export and analytics are unavailable.
- Sorting, filters and CSV export still offer the assignee.
- The UI still requests Google Fonts, and the request is blocked. Only the unused sign-in pages need them.
- Files are copied into the data directory on import.
- A job aborted on exit is not resumed.
- `TaskExportTest.test_empty_images_are_exported` fails when run separately from the full suite,
  also on upstream `develop`.
- SQLite in the bundled Python accepts 32,766 query variables. Requests for 40,000 shapes passed,
  larger ones were not tested.
- Not tested in the desktop runtime: 3D and audio tasks, cloud storages, native open and save dialogs,
  the unsaved changes dialog.

## Next task

Stage 3 of the roadmap: open local files and folders without copying them.
