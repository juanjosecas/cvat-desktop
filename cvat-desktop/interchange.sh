#!/usr/bin/env bash

# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

# Import, export and convert datasets from the command line. Run with --help for the commands.

set -euo pipefail

REPO_DIR="$(dirname "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)")"

export DJANGO_SETTINGS_MODULE=cvat.settings.desktop
exec "$REPO_DIR/.env-desktop/bin/python" "$REPO_DIR/manage.py" interchange "$@"
