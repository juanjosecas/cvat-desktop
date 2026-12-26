# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

import mimetypes

from django.conf import settings
from django.contrib.auth import login
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseRedirect
from django.utils.crypto import constant_time_compare
from django.views.decorators.http import require_GET, require_safe

from cvat.apps.iam.models import User

_ASSETS_PREFIX = "assets/"


@require_GET
def open_session(request: HttpRequest) -> HttpResponse:
    """Sign the desktop window in as the local user, if it knows the token of the current launch"""
    expected_token = settings.DESKTOP_LAUNCH_TOKEN
    if not expected_token or not constant_time_compare(
        request.GET.get("token", ""), expected_token
    ):
        raise PermissionDenied

    login(
        request,
        User.objects.get(username=settings.DESKTOP_USERNAME),
        backend="django.contrib.auth.backends.ModelBackend",
    )
    return HttpResponseRedirect("/")


@require_safe
def serve_ui(request: HttpRequest, path: str) -> HttpResponse:
    """
    Serve the built web UI. The headers match cvat-ui/react_nginx.conf.
    Unknown paths are client-side routes, so they get the index page.
    """
    ui_root = settings.DESKTOP_UI_ROOT.resolve()
    file_path = (ui_root / path).resolve()
    if not file_path.is_relative_to(ui_root):
        raise Http404

    is_asset = path.startswith(_ASSETS_PREFIX)
    if not file_path.is_file():
        if is_asset:
            raise Http404
        file_path = ui_root / "index.html"

    # .mjs is not known to all system MIME databases
    content_type = (
        "application/javascript"
        if file_path.suffix == ".mjs"
        else mimetypes.guess_type(file_path.name)[0]
    )
    response = HttpResponse(file_path.read_bytes(), content_type=content_type)

    if is_asset:
        response["Cache-Control"] = "public, max-age=31536000"
        response["Cross-Origin-Embedder-Policy"] = "require-corp"
        response["Service-Worker-Allowed"] = "/"
    else:
        response["Cache-Control"] = "no-cache, no-store, must-revalidate"
        response["Cross-Origin-Opener-Policy"] = "same-origin"
        response["Cross-Origin-Embedder-Policy"] = "credentialless"

    return response
