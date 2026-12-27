# CVAT and CVAT Desktop

Image and video annotation, in two versions that share the same source code:

- **CVAT Desktop**: a single-user application for Linux. It works offline, without Docker.
- **CVAT server**: the original multi-user web application, started with Docker Compose.

This is an independent project based on [CVAT](https://github.com/cvat-ai/cvat). It is not affiliated with
or supported by CVAT.ai.

## CVAT Desktop

Requires `uv`, Node.js 22.12 or newer (with `npm` and `corepack`) and a C/C++ compiler.
The first start needs Internet access to install the dependencies and build the UI.

```bash
./cvat-desktop/run.sh
```

After updating the source code, run `./cvat-desktop/run.sh --setup`.
See [cvat-desktop/README.md](cvat-desktop/README.md) for the settings, automatic annotation, the import/export
command line and backups.

## CVAT server

Requires Docker with the Compose plugin. Build the images from this repository and start the services:

```bash
export CVAT_VERSION=local
docker compose -f docker-compose.yml -f docker-compose.dev.yml build cvat_server cvat_ui
docker compose up -d
docker exec -it cvat_server bash -ic 'python3 ~/manage.py createsuperuser'
```

Then open <http://localhost:8080>. Requests can fail with error 500 during the first minute, until the
permission service has loaded its rules.

Keep `CVAT_VERSION=local` set: without it, Compose downloads the official CVAT
images, which don't contain the changes made in this repository.

Stop the services with `docker compose down`. The data is kept in Docker volumes.

For models that run as serverless functions, see [components/serverless](components/serverless/README.md).
The [CVAT documentation](https://docs.cvat.ai/docs/) describes the annotation tools and the server administration.

## Repository structure

| Path                                                     | Contents                                              |
| -------------------------------------------------------- | ----------------------------------------------------- |
| `cvat-desktop/`                                          | Desktop shell, launcher and command line              |
| `cvat/`                                                  | Django backend, used by both versions                 |
| `cvat-ui/`, `cvat-core/`, `cvat-canvas*/`, `cvat-data/`  | Web UI, used by both versions                         |
| `cvat-sdk/`, `cvat-cli/`                                 | Python SDK and command line client of the server      |
| `components/`, `supervisord/`, `backend_entrypoint*`     | Services and startup files of the Docker version      |
| `serverless/`                                            | Automatic annotation models for the Docker version    |
| `tests/`                                                 | REST API, SDK, CLI and Cypress tests                  |
| `utils/`, `dev/`                                         | Dataset manifest and other utilities, code formatting |
| `docs/`                                                  | Project documentation                                 |

## Documentation

- [Status](STATUS.md) and [roadmap](docs/ROADMAP.md)
- [Architecture](docs/ARCHITECTURE.md) and [decisions](docs/DECISIONS.md)
- [Dataset formats](docs/FORMATS.md)
- [Engineering guidelines](docs/ENGINEERING_GUIDELINES.md)

## License

[MIT](LICENSE). Some models in `serverless/` and other dependencies, such as FFmpeg, have their own licenses.
