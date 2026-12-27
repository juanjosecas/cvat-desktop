# CVAT Desktop

Runs CVAT as a single-user application, without Docker or any system service.

```bash
./cvat-desktop/run.sh
```

The first start installs the dependencies and builds the UI, which requires Internet access,
`uv`, Node.js 22.12 or newer (with `npm` and `corepack`) and a C/C++ compiler.
Later starts work offline. After updating the source code, run `./cvat-desktop/run.sh --setup`.

| Environment variable         | Meaning                                                             |
| ---------------------------- | ------------------------------------------------------------------- |
| `CVAT_BASE_DIR`              | Data directory. Default: `$XDG_DATA_HOME/cvat-desktop`              |
| `CVAT_DESKTOP_PYTHON`        | Python interpreter with the backend dependencies                    |
| `CVAT_DESKTOP_REDIS_SERVER`  | Redis server binary to use instead of the one from `redislite`      |
| `CVAT_DESKTOP_UI_ROOT`       | Directory with the built UI                                         |

## Automatic annotation

Optional. Install [LibreYOLO](https://pypi.org/project/libreyolo/) and copy its weights (`*.pt`)
to the `models` folder of the data directory, `~/.local/share/cvat-desktop/models` by default:

```bash
uv pip install --python .env-desktop/bin/python libreyolo
```

Restart the application. Models for detection, instance segmentation and classification appear on the Models page.
The first start with a new model takes several seconds longer. Other kinds of models are ignored.
Only use weights from sources you trust.

## Import, export and conversion

*Import / Export* in the application, or the command line:

```bash
./cvat-desktop/interchange.sh list
./cvat-desktop/interchange.sh detect dataset.zip
./cvat-desktop/interchange.sh convert *.zip --to "COCO 1.0" --output-dir converted --split train=0.8,val=0.2 --seed 1
./cvat-desktop/interchange.sh export --project 1 --to "QuPath GeoJSON 1.0" -o project.zip --strict
./cvat-desktop/interchange.sh import dataset.zip --new-project Cells --map "tumour=tumor"
```

`import` needs the running application. `--dry-run` only reports what would be lost, and `--strict` refuses to lose anything.
Use `<command> --help` for the other options. The formats are described in [docs/FORMATS.md](../docs/FORMATS.md).

## Data

To back up all projects, close the application and copy the data directory.

Backend tests:

```bash
DJANGO_SETTINGS_MODULE=cvat.settings.desktop CVAT_BASE_DIR=$(mktemp -d) \
    .env-desktop/bin/python manage.py test cvat.apps.desktop cvat.apps.dataset_manager.tests.test_interchange
```
