#!/usr/bin/env bash

# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

# Start the desktop application from the source tree.
# Missing dependencies are installed first. Use --setup to repeat the installation after an update.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(dirname "$SCRIPT_DIR")"
VENV_DIR="$REPO_DIR/.env-desktop"
SETUP_MARKER="$VENV_DIR/.setup-complete"

setup() {
    local command
    for command in uv npm corepack gcc; do
        if ! command -v "$command" > /dev/null; then
            echo >&2 "$0: '$command' is required for the setup, install it and try again"
            exit 1
        fi
    done

    rm -f "$SETUP_MARKER"

    # The LDAP packages are only needed by server deployments, and require system libraries to build
    uv venv --allow-existing --managed-python --python 3.12 "$VENV_DIR"
    cat "$REPO_DIR"/cvat/requirements/{base,production}.txt \
        "$REPO_DIR/utils/dataset_manifest/requirements.txt" "$SCRIPT_DIR/requirements.txt" \
        "$SCRIPT_DIR/requirements-formats.txt" \
        | grep -vE '^(-r |python-ldap==|django-auth-ldap==)' \
        | DATUMARO_HEADLESS=1 uv pip install --python "$VENV_DIR/bin/python" \
            --only-binary lxml --only-binary xmlsec -r -

    (
        cd "$REPO_DIR"
        export DISABLE_HUSKY=1 COREPACK_ENABLE_DOWNLOAD_PROMPT=0
        corepack yarn install --immutable
        corepack yarn build:cvat-ui
    )

    (
        cd "$SCRIPT_DIR"
        npm ci
        node node_modules/electron/install.js
    )

    touch "$SETUP_MARKER"
}

if [[ "${1:-}" == "--setup" ]]; then
    shift
    setup
elif ! [[ -e "$SETUP_MARKER" ]]; then
    setup
fi

exec "$SCRIPT_DIR/node_modules/electron/dist/electron" "$SCRIPT_DIR" "$@"
