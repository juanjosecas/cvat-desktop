# CVAT Desktop status

**Stage 1 (desktop runtime) is complete.** `./cvat-desktop/run.sh` sets up and opens the application.

See [docs/ROADMAP.md](docs/ROADMAP.md), [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md),
[docs/DECISIONS.md](docs/DECISIONS.md), [docs/FORMATS.md](docs/FORMATS.md).

## Measurements

One development machine, Fedora 44, source tree, small data directory.

| Metric                                  | Value                                |
| --------------------------------------- | ------------------------------------ |
| Backend ready, database already created | 1.5 s                                |
| Tasks page visible in Electron          | 3.9-4.3 s                            |
| Backend memory (sum of RSS)             | about 810 MB, 4 main processes       |
| Exit, idle / with a running job         | 2-3 s / 3.5 s, no processes left     |

## Known limitations

- Linux only. Tested on Fedora 44, not on Ubuntu.
- Runs from the source tree. There are no installable packages.
- The Models page and automatic annotation do not work without Nuclio.
- Event export and analytics are unavailable.
- Assignee fields and Cloud Storages are still visible.
- The Google Fonts request is blocked, so system fonts are used.
- Files are copied into the data directory on import.
- A job aborted on exit is not resumed.
- `TaskExportTest.test_empty_images_are_exported` fails when run separately from the full suite,
  also on upstream `develop`.
- SQLite in the bundled Python accepts 32,766 query variables. Requests for 40,000 shapes passed,
  larger ones were not tested.
- Not tested in the desktop runtime: 3D and audio tasks, cloud storages, native open and save dialogs,
  the unsaved changes dialog.

## Next task

Stage 2 of the roadmap: offline and single-user UI.
