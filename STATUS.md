# CVAT Desktop status

**Stages 1 (desktop runtime), 2 (single-user UI, simplified workflow), 6 (formats) and 7 (import/export manager, CLI)
are complete.**
`./cvat-desktop/run.sh` sets up and opens the application. After updating the source code, add `--setup`.

See [docs/ROADMAP.md](docs/ROADMAP.md), [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md),
[docs/DECISIONS.md](docs/DECISIONS.md), [docs/FORMATS.md](docs/FORMATS.md).

## Measurements

One development machine, Fedora 44, source tree, small data directory.

| Metric                                  | Value                                |
| --------------------------------------- | ------------------------------------ |
| Backend ready, database already created | 1.5 s                                |
| Tasks page visible in Electron          | 3.9-7.7 s                            |
| Backend memory (sum of RSS)             | about 810 MB, 4 main processes       |
| Quick annotation of 12 images, whole wizard, scripted | 2.1 s                  |
| Exit, idle / with a running job         | 2-3 s / 3.5 s, no processes left     |

The backend log is `~/.config/cvat-desktop/logs/backend.log`.

## Known limitations

- Linux only. Tested on Fedora 44, not on Ubuntu.
- Runs from the source tree. There are no installable packages.
- Automatic annotation needs LibreYOLO (optional, see `cvat-desktop/README.md`) or Nuclio.
  LibreYOLO was tested on the CPU with one model each for detection, segmentation and classification.
- Labels added from a model keep its shape type, which hides the other tools if no label allows any shape.
- A mask with several parts keeps only the largest one if it is converted to a polygon.
- Templates belong to the UI storage: another data directory opened by the same user sees the templates of the first one.
- If the application is killed while it creates a project, the unfinished project stays in the list.
- Progress of a project counts completed jobs, not annotated frames.
- New dataset formats were not opened in the applications they are meant for. Other format limitations are listed
  in `docs/FORMATS.md`.
- The import/export manager runs one operation at a time, and copies the dataset to a temporary archive to read it.
- Event export and analytics are unavailable.
- Sorting, filters and CSV export still offer the assignee.
- The UI still requests Google Fonts, and the request is blocked. Only the unused sign-in pages need them.
- Files are copied into the data directory on import.
- A job aborted on exit is not resumed.
- `TaskExportTest.test_empty_images_are_exported` fails when run separately from the full suite,
  also on the upstream base commit.
- SQLite in the bundled Python accepts 32,766 query variables. Requests for 40,000 shapes passed,
  larger ones were not tested.
- Not tested: Cypress suite. Not tested in the desktop runtime: 3D and audio tasks, cloud storages, native open and save dialogs
  (typed paths were tested), the unsaved changes dialog.
- The Docker version was built and tested with one image task: create, annotate, export. Its REST API and SDK test suites
  were not run.

## Next task

Stage 3 of the roadmap: open local files and folders without copying them.
