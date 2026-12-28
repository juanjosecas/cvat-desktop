# CVAT Desktop

**Anotación de imágenes y videos, en tu computadora o desde un servidor.**

Este repositorio ofrece dos formas de usar CVAT, basadas en el mismo código:

| Modalidad | Para quién | Instalación | Cómo se usa |
| --- | --- | --- | --- |
| **CVAT Desktop (recomendada)** | Una persona que quiere anotar imágenes y videos en Linux | `uv` + Node.js; el instalador prepara las dependencias | Ventana de escritorio (Electron), sin Docker |
| **CVAT Server** | Equipos que necesitan acceso web y varios usuarios | Docker + Compose | Navegador en `http://localhost:8080` |

> **¿Querés empezar a anotar sin configurar un servidor?** Elegí **CVAT Desktop**. La primera ejecución descarga y compila componentes; las siguientes pueden funcionar sin Internet. Hoy la modalidad Desktop está orientada a **Linux (Fedora/Ubuntu)**. Windows y macOS no están documentados como compatibles con este lanzador.

Proyecto independiente basado en [CVAT](https://github.com/cvat-ai/cvat); no está afiliado ni cuenta con soporte de CVAT.ai.

## 1. Descargar el proyecto

Necesitás [Git](https://git-scm.com/downloads). Abrí una terminal y ejecutá:

```bash
git clone https://github.com/juanjosecas/cvat-desktop.git
cd cvat-desktop
```

También podés elegir **Code → Download ZIP** en [GitHub](https://github.com/juanjosecas/cvat-desktop), descomprimir el archivo y abrir una terminal dentro de la carpeta. Git es preferible si vas a actualizarlo periódicamente.

El repositorio incluye tanto Desktop como Server: **no alcanza con descargar solamente la subcarpeta `cvat-desktop/`**.

## 2. Instalación de CVAT Desktop (Linux)

### Opción A — uv (recomendada)

Requisitos: [uv](https://docs.astral.sh/uv/getting-started/installation/), **Node.js 22.12 o posterior**, `npm`, `corepack` y un compilador C/C++ (el lanzador comprueba `gcc`). También necesitás las bibliotecas del sistema requeridas por las dependencias nativas y por Electron.

**En Fedora** (instalá Node.js 22.12+ si tu repositorio ofrece otra versión):

```bash
sudo dnf install git gcc gcc-c++ make nodejs npm
npm install -g corepack
```

**En Ubuntu/Debian** (verificá que Node.js sea 22.12+; el paquete de la distribución puede ser anterior):

```bash
sudo apt update
sudo apt install git build-essential nodejs npm
sudo npm install -g corepack
```

Instalá `uv` siguiendo su [guía oficial](https://docs.astral.sh/uv/getting-started/installation/). Por ejemplo, si ya tenés `pipx`: `pipx install uv`. Comprobá los componentes:

```bash
uv --version
node --version
npm --version
corepack --version
gcc --version
```

Desde la **raíz del repositorio** (la carpeta que contiene `manage.py`):

```bash
./cvat-desktop/run.sh
```

La primera ejecución instala las dependencias Python en `.env-desktop/`, instala paquetes JavaScript mediante Yarn/Corepack, compila la interfaz, instala Electron e inicia la aplicación. **No necesitás activar un entorno virtual, instalar Redis ni instalar Docker manualmente.** El instalador usa Python 3.12 administrado por `uv`.

### Opción B — Mamba o Conda (para administrar Python)

Si ya usás [Mamba](https://mamba.readthedocs.io/) o [Conda](https://docs.conda.io/), podés preparar Python con ellos. **El lanzador oficial sigue usando `uv` para crear `.env-desktop/`**, por lo que estas opciones no reemplazan el paso de instalación automática ni las dependencias Node/Yarn/Electron.

```bash
# Elegí UNO de estos comandos:
mamba create -n cvat-desktop python=3.12 -y
# o:
conda create -n cvat-desktop python=3.12 -y

conda activate cvat-desktop
python -m pip install uv
./cvat-desktop/run.sh
```

El entorno Conda/Mamba es opcional; el Python utilizado por la aplicación permanece en `.env-desktop/`. Usá la **opción A** para evitar mantener dos entornos sin necesidad.

### Opción C — pip + venv (alternativa avanzada)

`pip` puede instalar los paquetes Python del backend, pero **no instala por sí solo** el frontend React, Yarn ni Electron. Para arrancar el proyecto completo, lo más simple sigue siendo ejecutar `run.sh`. Si querés preparar Python manualmente, instalá Python 3.12, `venv` y las herramientas Node indicadas arriba y ejecutá desde la raíz:

```bash
python3.12 -m venv .env-desktop
.env-desktop/bin/python -m pip install --upgrade pip
cat cvat/requirements/base.txt cvat/requirements/production.txt \
    utils/dataset_manifest/requirements.txt \
    cvat-desktop/requirements.txt cvat-desktop/requirements-formats.txt \
    | grep -vE '^(-r |python-ldap==|django-auth-ldap==)' \
    | DATUMARO_HEADLESS=1 .env-desktop/bin/python -m pip install \
        --only-binary lxml --only-binary xmlsec -r -
```

A continuación, todavía desde la raíz, compilá el frontend e instalá Electron:

```bash
DISABLE_HUSKY=1 COREPACK_ENABLE_DOWNLOAD_PROMPT=0 corepack yarn install --immutable
corepack yarn build:cvat-ui
(cd cvat-desktop && npm ci && node node_modules/electron/install.js)
touch .env-desktop/.setup-complete
./cvat-desktop/run.sh
```

Esta alternativa reproduce los pasos principales de `run.sh`, pero depende de que Python 3.12 y las bibliotecas nativas estén correctamente configurados. **No mezcles** una instalación parcial con el entorno creado por `uv`; ante errores, preferí volver al método A.

### ¿Cuál elijo?

| Herramienta | ¿Sirve para Desktop? | Recomendación |
| --- | --- | --- |
| **uv** | Sí; es la ruta automatizada del proyecto | **Primera opción** |
| **Mamba** | Sí, para crear un entorno auxiliar de Python | Si ya usás Mamba |
| **Conda** | Sí, para crear un entorno auxiliar de Python | Si ya usás Conda |
| **pip + venv** | Sí, con instalación manual de frontend y Electron | Usuarios avanzados |
| **Docker** | Para **CVAT Server**, no para la ventana Desktop | Equipos y uso multiusuario |

## 3. Primeros pasos: crear una anotación

1. Abrí la aplicación con `./cvat-desktop/run.sh`.
2. Creá un **proyecto** si querés agrupar varias tareas y reutilizar clases (labels); para una prueba rápida, podés comenzar con una **tarea (task)**.
3. En **Create task**, definí un nombre y las clases que vas a anotar (por ejemplo, `cell` o `spheroid`). Si tu proyecto ya define esas clases, reutilizalas.
4. Agregá imágenes o un video desde tu equipo y creá la tarea. El procesamiento puede demorar según el tamaño de los archivos.
5. Abrí el trabajo de anotación de la tarea y elegí la herramienta adecuada: cajas, polígonos, puntos, máscaras o seguimiento, según el caso.
6. Guardá las anotaciones. Usá **Import / Export** para intercambiar datasets en formatos compatibles.

Para conversiones de datasets, opciones de almacenamiento y modelos automáticos, consultá la [guía específica de Desktop](cvat-desktop/README.md) y los [formatos admitidos](docs/FORMATS.md).

## 4. Ejecutar, actualizar y guardar datos

**Abrir nuevamente** (desde la raíz del proyecto):

```bash
./cvat-desktop/run.sh
```

**Actualizar el código e instalar dependencias nuevas:**

```bash
git pull --ff-only
./cvat-desktop/run.sh --setup
```

**Comprobar o repetir la instalación completa:**

```bash
./cvat-desktop/run.sh --setup
```

El proyecto guarda los datos de Desktop por defecto en `${XDG_DATA_HOME:-$HOME/.local/share}/cvat-desktop`. Para hacer un respaldo, cerrá CVAT y copiá esa carpeta completa. **No borres esa carpeta al reinstalar dependencias.**

Las instalaciones y compilaciones se guardan dentro del checkout (`.env-desktop/`, `node_modules/` y artefactos de build). La primera ejecución requiere Internet; las siguientes pueden funcionar offline si los componentes ya están preparados.

## 5. CVAT Server con Docker Compose

Elegí este método si querés CVAT desde un navegador, con infraestructura de servidor y potencial uso multiusuario. **Docker no ejecuta la aplicación Electron de escritorio**.

Requisitos: [Docker Engine](https://docs.docker.com/engine/install/) y el [plugin Docker Compose](https://docs.docker.com/compose/install/linux/). En Linux, comprobá `docker --version` y `docker compose version`. Docker debe estar iniciado y el usuario debe tener permisos para usarlo.

```bash
git clone https://github.com/juanjosecas/cvat-desktop.git
cd cvat-desktop

# Usar imágenes construidas desde ESTE repositorio:
export CVAT_VERSION=local

# Construir el backend y la interfaz modificados:
docker compose -f docker-compose.yml -f docker-compose.dev.yml build cvat_server cvat_ui

# Iniciar los servicios:
docker compose up -d

# Crear el primer usuario administrador:
docker exec -it cvat_server bash -ic 'python3 ~/manage.py createsuperuser'
```

Abrí **http://localhost:8080**. En el primer arranque, el servidor puede devolver temporalmente un error 500 mientras se inicializa el servicio de permisos.

**Importante:** conservá `CVAT_VERSION=local` al volver a ejecutar Compose desde una terminal nueva; sin esa variable, puede usar imágenes oficiales que no incluyen las modificaciones de este fork.

```bash
# Consultar servicios y logs:
docker compose ps
docker compose logs -f cvat_server

# Detener el servidor conservando los volúmenes de datos:
docker compose down
```

No uses `docker compose down -v` si querés conservar los datos. Para anotación automática con funciones serverless, consultá [components/serverless](components/serverless/README.md).

## 6. Solución de problemas frecuentes

| Problema | Qué revisar |
| --- | --- |
| `uv: command not found` | Instalá `uv` y comprobá que esté en el `PATH`. |
| `corepack: command not found` | Instalá Corepack y comprobá `corepack --version`. |
| Node.js anterior a 22.12 | Actualizá Node.js antes de compilar la interfaz. |
| `gcc: command not found` | Instalá las herramientas de compilación del sistema. |
| Error al compilar paquetes Python | Revisá dependencias nativas, bibliotecas de desarrollo y disponibilidad de wheels para Python 3.12. |
| Electron no abre o informa errores Mesa/GL | Revisá drivers gráficos, permisos de bibliotecas del sistema y ejecución desde una sesión gráfica. Los errores Mesa no siempre indican un fallo de CVAT. |
| Cambiaste de versión del repositorio | Ejecutá `./cvat-desktop/run.sh --setup`. |
| Docker inicia otra versión de CVAT | Comprobá `CVAT_VERSION=local` y reconstruí las imágenes locales. |

No hace falta ejecutar comandos de instalación global como administrador salvo cuando lo pide el gestor de paquetes del sistema. Evitá usar `sudo` con `pip`, `uv pip` o `run.sh`.

## 7. Estructura del repositorio

| Carpeta o archivo | Función |
| --- | --- |
| `cvat-desktop/` | Lanzador, Electron y herramientas de escritorio |
| `cvat/` | Backend Django compartido |
| `cvat-ui/`, `cvat-core/`, `cvat-canvas*/`, `cvat-data/` | Interfaz y componentes de anotación |
| `cvat-sdk/`, `cvat-cli/` | SDK y cliente CLI |
| `docker-compose*.yml` | Infraestructura del servidor |
| `components/`, `serverless/` | Servicios y modelos opcionales |
| `docs/` | Arquitectura, formatos y documentación técnica |

## 8. Más documentación

- [Guía de CVAT Desktop](cvat-desktop/README.md)
- [Estado actual](STATUS.md) y [hoja de ruta](docs/ROADMAP.md)
- [Formatos de importación y exportación](docs/FORMATS.md)
- [Arquitectura](docs/ARCHITECTURE.md)
- [Documentación general de CVAT](https://docs.cvat.ai/docs/)
- [Reportar problemas o sugerir mejoras](https://github.com/juanjosecas/cvat-desktop/issues)

## Licencia

[MIT](LICENSE). Las dependencias externas y algunos modelos incluidos en `serverless/` pueden tener licencias diferentes.
