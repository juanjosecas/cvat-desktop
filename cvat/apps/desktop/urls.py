# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

from django.contrib.staticfiles.views import serve as serve_static
from django.urls import include, path, re_path

from . import views

urlpatterns = [
    path("", views.serve_ui, {"path": ""}),
    path("desktop/session", views.open_session, name="desktop-session"),
    # DEBUG is disabled, so Django requires an explicit permission to serve these files itself
    path("static/<path:path>", serve_static, {"insecure": True}),
    path("", include("cvat.urls")),
    re_path(r"^(?!api/|admin/|django-rq/|desktop/)(?P<path>.+)$", views.serve_ui),
]
