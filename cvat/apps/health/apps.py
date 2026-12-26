# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

from django.apps import AppConfig
from django.conf import settings
from health_check.plugins import plugin_dir


class HealthConfig(AppConfig):
    name = "cvat.apps.health"

    def ready(self):
        from .backends import OPAHealthCheck

        if not settings.IAM_SINGLE_USER:
            plugin_dir.register(OPAHealthCheck)
