# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

import tempfile
from pathlib import Path

from django.conf import settings
from django.http import HttpResponse
from django.test import AsyncRequestFactory, SimpleTestCase, TestCase, override_settings

from cvat.apps.desktop.middleware import InternalRedirectMiddleware
from cvat.apps.iam.models import User

_CONTENT = b"0123456789"


class InternalRedirectMiddlewareTest(SimpleTestCase):
    def setUp(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        Path(temp_dir.name, "a file.zip").write_bytes(_CONTENT)

        overridden_settings = override_settings(SENDFILE_ROOT=temp_dir.name)
        overridden_settings.enable()
        self.addCleanup(overridden_settings.disable)

    async def _get(self, redirect: str | None = "/a%20file.zip", **headers: str):
        original = HttpResponse(b"original", content_type="application/zip")
        original["Content-Disposition"] = 'attachment; filename="export.zip"'
        if redirect:
            original["X-Accel-Redirect"] = redirect

        request = AsyncRequestFactory().get("/", headers=headers)
        response = InternalRedirectMiddleware(lambda _: original)(request)
        content = (
            b"".join([chunk async for chunk in response])
            if response.streaming
            else response.content
        )
        return response, content

    async def test_can_send_whole_file(self):
        response, content = await self._get()

        assert (response.status_code, content) == (200, _CONTENT)
        assert response["Content-Length"] == "10"
        assert response["Content-Type"] == "application/zip"
        assert response["Content-Disposition"] == 'attachment; filename="export.zip"'
        assert not response.has_header("X-Accel-Redirect")

    async def test_can_send_requested_range(self):
        for header, expected_content, expected_range in [
            ("bytes=2-4", b"234", "bytes 2-4/10"),
            ("bytes=7-", b"789", "bytes 7-9/10"),
            ("bytes=-3", b"789", "bytes 7-9/10"),
            ("bytes=8-100", b"89", "bytes 8-9/10"),
        ]:
            with self.subTest(header):
                response, content = await self._get(Range=header)

                assert (response.status_code, content) == (206, expected_content)
                assert response["Content-Range"] == expected_range

    async def test_can_reject_range_outside_file(self):
        response, _ = await self._get(Range="bytes=10-")

        assert response.status_code == 416
        assert response["Content-Range"] == "bytes */10"

    async def test_can_report_missing_file(self):
        response, _ = await self._get("/missing.zip")

        assert response.status_code == 404

    async def test_can_pass_other_responses_through(self):
        response, content = await self._get(redirect=None)

        assert (response.status_code, content) == (200, b"original")


class DesktopTestCase(TestCase):
    def setUp(self):
        self.client.defaults["HTTP_HOST"] = "127.0.0.1"


@override_settings(DESKTOP_LAUNCH_TOKEN="launch-token")
class SessionTest(DesktopTestCase):
    @classmethod
    def setUpTestData(cls):
        User.objects.create_superuser(settings.DESKTOP_USERNAME)

    def test_can_sign_in_with_launch_token(self):
        self.client.get("/desktop/session", {"token": "launch-token"})

        response = self.client.get("/api/users/self")
        assert response.status_code == 200
        assert response.json()["username"] == settings.DESKTOP_USERNAME

    def test_cannot_sign_in_with_wrong_token(self):
        for query in ({"token": "wrong"}, {}):
            with self.subTest(query):
                response = self.client.get("/desktop/session", query)

                assert response.status_code == 403
                assert self.client.get("/api/users/self").status_code == 403

    @override_settings(DESKTOP_LAUNCH_TOKEN=None)
    def test_cannot_sign_in_without_configured_token(self):
        assert self.client.get("/desktop/session", {"token": ""}).status_code == 403


class SingleUserPolicyTest(DesktopTestCase):
    def test_cannot_use_api_without_admin_role(self):
        self.client.force_login(User.objects.create_user("regular"))

        assert self.client.get("/api/tasks").status_code == 403


class UiTest(DesktopTestCase):
    def setUp(self):
        super().setUp()
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        ui_root = Path(temp_dir.name, "dist")
        (ui_root / "assets").mkdir(parents=True)
        (ui_root / "index.html").write_text("index")
        (ui_root / "assets/worker.mjs").write_text("worker")
        Path(temp_dir.name, "secret").write_text("secret")

        overridden_settings = override_settings(DESKTOP_UI_ROOT=ui_root)
        overridden_settings.enable()
        self.addCleanup(overridden_settings.disable)

    def test_can_serve_index_for_client_side_routes(self):
        for path in ("/", "/tasks/1/jobs/2"):
            with self.subTest(path):
                assert self.client.get(path).content == b"index"

    def test_can_serve_module_scripts(self):
        response = self.client.get("/assets/worker.mjs")

        assert response.content == b"worker"
        assert response["Content-Type"] == "application/javascript"

    def test_cannot_get_missing_asset(self):
        assert self.client.get("/assets/missing.js").status_code == 404

    def test_cannot_read_files_outside_ui_directory(self):
        assert self.client.get("/%2e%2e/secret").status_code == 404

    def test_unknown_api_path_is_not_a_page(self):
        assert self.client.get("/api/missing").status_code == 404
