# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

from django.contrib.staticfiles.views import serve as serve_static
from django.urls import include, path, re_path

from . import interchange_views, views

urlpatterns = [
    path("", views.serve_ui, {"path": ""}),
    path("desktop/session", views.open_session, name="desktop-session"),
    # DEBUG is disabled, so Django requires an explicit permission to serve these files itself
    path("static/<path:path>", serve_static, {"insecure": True}),
    path("api/desktop/interchange/formats", interchange_views.FormatsView.as_view()),
    path("api/desktop/interchange/jobs", interchange_views.JobsView.as_view()),
    path("api/desktop/interchange/jobs/<uuid:job_id>", interchange_views.JobView.as_view()),
    path("", include("cvat.urls")),
    re_path(r"^(?!api/|admin/|django-rq/|desktop/)(?P<path>.+)$", views.serve_ui),
]
