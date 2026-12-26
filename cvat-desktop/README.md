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

## Data

To back up all projects, close the application and copy the data directory.

Backend tests:

```bash
DJANGO_SETTINGS_MODULE=cvat.settings.desktop CVAT_BASE_DIR=$(mktemp -d) \
    .env-desktop/bin/python manage.py test cvat.apps.desktop
```
