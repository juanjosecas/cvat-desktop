# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

import base64
import io
import json
import subprocess
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np
import requests
from django.test import TestCase, override_settings
from PIL import Image
from rest_framework import status

from cvat.apps.desktop.libreyolo_gateway import DesktopLambdaGateway
from cvat.apps.iam.models import User

_MODULE = "cvat.apps.desktop.libreyolo_gateway"


class _Result(SimpleNamespace):
    def cpu(self):
        return self

    def numpy(self):
        return self


class LibreYoloGatewayTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_superuser("local_user")

    def setUp(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.models_root = Path(temp_dir.name, "models")
        self.models_root.mkdir()
        self._start(
            override_settings(DESKTOP_MODELS_ROOT=self.models_root, CACHE_ROOT=Path(temp_dir.name))
        )
        self._start(mock.patch(f"{_MODULE}._get_libreyolo_version", return_value="1.0"))
        self._start(
            mock.patch(
                "cvat.apps.lambda_manager.views.LambdaGateway._http",
                side_effect=requests.ConnectionError,
            )
        )
        self.client.force_login(self.user)

    def _start(self, context):
        context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)

    def _add_model(self, name: str, task: str, names: list[str]):
        (self.models_root / name).write_bytes(b"weights")
        output = "log line\n" + json.dumps({"task": task, "names": names})
        self._start(
            mock.patch(
                f"{_MODULE}.subprocess.run",
                return_value=subprocess.CompletedProcess([], 0, stdout=output),
            )
        )

    def _invoke(self, result: _Result):
        buffer = io.BytesIO()
        Image.new("RGB", (8, 6)).save(buffer, "PNG")
        payload = {"image": base64.b64encode(buffer.getvalue()).decode(), "threshold": 0.4}

        gateway = DesktopLambdaGateway()
        function = next(iter(gateway.list()))
        with mock.patch(f"{_MODULE}._load_model", return_value=lambda image, conf: result):
            return gateway.invoke(function, payload)

    def test_lists_models_without_nuclio(self):
        self._add_model("my model.pt", "detect", ["cat", "dog", "cat"])

        response = self.client.get("/api/lambda/functions")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        (function,) = response.json()
        self.assertEqual(function["id"], "libreyolo.my_model")
        self.assertEqual(function["kind"], "detector")
        self.assertEqual(
            [(label["name"], label["type"]) for label in function["labels_v2"]],
            [("cat", "rectangle"), ("dog", "rectangle")],
        )

    def test_lists_nothing_when_libreyolo_is_not_installed(self):
        self._add_model("model.pt", "detect", ["cat"])
        with mock.patch(f"{_MODULE}._get_libreyolo_version", return_value=None):
            response = self.client.get("/api/lambda/functions")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json(), [])

    def test_skips_unusable_weights_and_inspects_them_once(self):
        (self.models_root / "broken.pt").write_bytes(b"not weights")
        error = subprocess.CalledProcessError(1, "python", stderr="cannot load")
        with mock.patch(f"{_MODULE}.subprocess.run", side_effect=error) as run:
            for _ in range(2):
                self.assertEqual(self.client.get("/api/lambda/functions").json(), [])
        run.assert_called_once()

    def test_skips_unsupported_tasks(self):
        self._add_model("model.pt", "depth", [])
        self.assertEqual(self.client.get("/api/lambda/functions").json(), [])

    def test_reports_missing_model(self):
        response = self.client.get("/api/lambda/functions/libreyolo.missing")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_converts_boxes(self):
        self._add_model("model.pt", "detect", ["cat", "dog"])
        boxes = SimpleNamespace(
            xyxy=np.array([[1.0, 2.0, 3.0, 4.0]]), conf=np.array([0.9]), cls=np.array([1])
        )

        (annotation,) = self._invoke(
            _Result(names={0: "cat", 1: "dog"}, boxes=boxes, masks=None, probs=None)
        )

        self.assertEqual(annotation["type"], "rectangle")
        self.assertEqual(annotation["label"], "dog")
        self.assertEqual(annotation["points"], [1.0, 2.0, 3.0, 4.0])

    def test_converts_all_parts_of_a_mask(self):
        self._add_model("model.pt", "segment", ["cat"])
        mask = np.zeros((6, 8), dtype=bool)
        mask[1, 2] = mask[3, 5] = True
        boxes = SimpleNamespace(
            xyxy=np.array([[2.0, 1.0, 5.0, 3.0]]), conf=np.array([0.9]), cls=np.array([0])
        )
        masks = SimpleNamespace(data=np.array([mask]), xy=[np.array([[2.0, 1.0]])])

        (annotation,) = self._invoke(
            _Result(names={0: "cat"}, boxes=boxes, masks=masks, probs=None)
        )

        self.assertEqual(annotation["type"], "mask")
        self.assertEqual(annotation["mask"], [1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 2, 1, 5, 3])
        self.assertNotIn("points", annotation)

    def test_converts_confident_class_to_tag(self):
        self._add_model("model.pt", "classify", ["cat", "dog"])
        for confidence, expected_labels in ((0.9, ["dog"]), (0.1, [])):
            with self.subTest(confidence=confidence):
                probs = SimpleNamespace(top1=1, top1conf=confidence)
                annotations = self._invoke(
                    _Result(names={0: "cat", 1: "dog"}, boxes=None, masks=None, probs=probs)
                )
                self.assertEqual([a["label"] for a in annotations], expected_labels)
                self.assertTrue(all(a["type"] == "tag" for a in annotations))
