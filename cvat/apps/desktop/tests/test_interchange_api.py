# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

import io
import json
import shutil
import subprocess
import tempfile
import time
import zipfile
from pathlib import Path
from typing import Any
from unittest import mock
from uuid import uuid4

import cv2
import django_rq
import numpy as np
import redislite
from django.conf import settings
from django.core.cache import caches
from django.core.management import CommandError, call_command
from django.test import TransactionTestCase

from cvat.apps.desktop import interchange_jobs
from cvat.apps.engine.models import (
    AttributeSpec,
    LabeledShape,
    LabeledTrack,
    Project,
    ShapeType,
)
from cvat.apps.iam.models import User

_API = "/api/desktop/interchange"
_FRAME_COUNT = 4
_SIZE = (60, 80)
_REDIS_START_TIMEOUT = 10


class InterchangeApiTest(TransactionTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        # The caches and the locks of the server need it as well
        assert not settings.REDIS_SOCKET.exists(), "Stop the application that uses this directory"
        redis_dir = tempfile.TemporaryDirectory()
        cls.addClassCleanup(redis_dir.cleanup)
        process = subprocess.Popen(
            [
                redislite.__redis_executable__,
                *("--port", "0"),
                *("--unixsocket", settings.REDIS_SOCKET),
                *("--save", ""),
                *("--dir", redis_dir.name),
            ],
            stdout=subprocess.DEVNULL,
        )
        cls.addClassCleanup(process.wait)
        cls.addClassCleanup(process.terminate)
        deadline = time.monotonic() + _REDIS_START_TIMEOUT
        while not settings.REDIS_SOCKET.exists():
            assert process.poll() is None and time.monotonic() < deadline, "Redis did not start"
            time.sleep(0.05)
        # Jobs run immediately, in the test process
        queue = django_rq.get_queue(settings.CVAT_QUEUES.IMPORT_DATA.value, is_async=False)
        patch = mock.patch.object(interchange_jobs, "_get_queue", return_value=queue)
        patch.start()
        cls.addClassCleanup(patch.stop)

    def setUp(self) -> None:
        super().setUp()
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.temp_dir = Path(temp_dir.name)
        # The object ids are the same in each test
        for cache in caches.all(initialized_only=False):
            cache.clear()
        self.user, _ = User.objects.get_or_create(
            username=settings.DESKTOP_USERNAME, defaults={"is_superuser": True}
        )
        self.client.force_login(self.user, backend="django.contrib.auth.backends.ModelBackend")

    def _run(self, operation: str, **params: Any) -> dict[str, Any]:
        response = self.client.post(
            f"{_API}/jobs", {"operation": operation, **params}, content_type="application/json"
        )
        self.assertEqual(response.status_code, 202, response.content)
        response = self.client.get(f"{_API}/jobs/{response.json()['id']}")
        self.assertEqual(response.status_code, 200)
        return response.json()

    def _run_successfully(self, operation: str, **params: Any) -> dict[str, Any]:
        state = self._run(operation, **params)
        self.assertEqual(state["status"], "finished", state.get("error"))
        return state["result"]

    def _make_source(self, prefix: str = "train/") -> Path:
        directory = self.temp_dir / "source"
        for index in range(_FRAME_COUNT):
            path = directory / f"images/{prefix}{index:06}.png"
            path.parent.mkdir(parents=True, exist_ok=True)
            cv2.imwrite(str(path), np.zeros((*_SIZE, 3), np.uint8))
        (directory / "annotations").mkdir()
        return directory

    def _import_boxes(self, *, prefix: str = "train/", **params: Any) -> dict[str, Any]:
        """Import a track and a box. Use the prefix "frame_" to get the names of video frames."""
        source = self._make_source(prefix)
        rows = ["image,label,xmin,ymin,xmax,ymax,track_id"]
        rows += [f"{prefix}{i:06}.png,car,{i},2,{i + 20},30,5" for i in range(_FRAME_COUNT)]
        rows += [f"{prefix}{1:06}.png,bus,40,10,60,30,"]
        (source / "annotations" / "boxes.csv").write_text("\n".join(rows))
        return self._run_successfully(
            "import", source=str(source), **({"new_project_name": "New"} | params)
        )

    def test_can_import_to_new_project(self):
        result = self._import_boxes()
        self.assertEqual(result["format"], "CSV Table 1.0")
        project = Project.objects.get(pk=result["project_id"])
        self.assertEqual(set(project.label_set.values_list("name", flat=True)), {"car", "bus"})
        task = project.tasks.get()
        self.assertEqual(task.data.size, _FRAME_COUNT)
        track = LabeledTrack.objects.get()
        self.assertEqual(track.label.name, "car")
        shape = LabeledShape.objects.get()
        self.assertEqual(
            (shape.frame, shape.label.name, shape.points), (1, "bus", [40, 10, 60, 30])
        )

    def test_every_export_of_a_project_can_be_imported_again(self):
        project_id = self._import_boxes(prefix="frame_")["project_id"]
        for name, tracks in (
            ("CVAT for video 1.1", 2),
            ("Datumaro 1.0", 1),
            ("Frame JSON 1.0", 1),
            ("Parquet Table 1.0", 1),
            ("MOT 1.1", 1),
            ("COCO 1.0", 1),
            ("CVAT for images 1.1", 0),
            ("Ultralytics YOLO Detection 1.0", 0),
        ):
            with self.subTest(format=name):
                target = self.temp_dir / f"{name}.zip"
                self._run_successfully(
                    "export",
                    project_id=project_id,
                    format=name,
                    target=str(target),
                    save_media=True,
                )
                result = self._run_successfully("import", source=str(target), new_project_name=name)
                imported = Project.objects.get(pk=result["project_id"])
                self.assertEqual(
                    LabeledTrack.objects.filter(job__segment__task__project=imported).count(),
                    tracks,
                )
                boxes = {
                    (item["frame"], *(round(v) for v in item["points"]))
                    for item in self._get_shapes(imported)
                }
                expected = {(i, i, 2, i + 20, 30) for i in range(_FRAME_COUNT)} | {
                    (1, 40, 10, 60, 30)
                }
                self.assertEqual(boxes, expected)

    def _get_shapes(self, project: Project) -> list[dict[str, Any]]:
        """Get all the visible boxes, including the ones that are interpolated in tracks"""
        target = self.temp_dir / f"check-{uuid4()}"
        self._run_successfully(
            "export", project_id=project.pk, format="Frame JSON 1.0", target=str(target)
        )
        (path,) = (p for p in target.rglob("*.json") if p.name != "cvat_dataset.json")
        frames = json.loads(path.read_text())["frames"]
        return [
            {"frame": frame["frame"], "points": record["points"]}
            for frame in frames
            for record in frame["annotations"]
        ]

    def test_can_import_annotations_to_existing_task(self):
        project = Project.objects.get(pk=self._import_boxes()["project_id"])
        task = project.tasks.get()
        table = self.temp_dir / "more.csv"
        table.write_text("image,label,xmin,ymin,xmax,ymax\n000002.png,bus,1,2,3,4\n")
        params = dict(source=str(table), task_id=task.pk)
        self._run_successfully("import", append=True, **params)
        self.assertEqual((LabeledShape.objects.count(), LabeledTrack.objects.count()), (2, 1))
        self._run_successfully("import", **params)
        self.assertEqual((LabeledShape.objects.count(), LabeledTrack.objects.count()), (1, 0))

    def test_import_requires_existing_classes(self):
        task = Project.objects.get(pk=self._import_boxes()["project_id"]).tasks.get()
        table = self.temp_dir / "more.csv"
        table.write_text("image,label,xmin,ymin,xmax,ymax\n000002.png,cat,1,2,3,4\n")
        params = dict(source=str(table), task_id=task.pk)
        state = self._run("import", **params)
        self.assertEqual(state["status"], "failed")
        self.assertIn("'cat'", state["error"])
        self.assertEqual(LabeledTrack.objects.count(), 1)
        self._run_successfully("import", options={"label_mapping": {"cat": "bus"}}, **params)
        self.assertEqual(LabeledShape.objects.get().label.name, "bus")

    def test_unused_classes_can_be_missing_in_the_project(self):
        project_id = self._import_boxes()["project_id"]
        source = self.temp_dir / "cars.zip"
        self._run_successfully(
            "export",
            project_id=project_id,
            format="Datumaro 1.0",
            target=str(source),
            save_media=True,
            options={"first_frame": 2},
        )
        project = Project.objects.create(name="Only cars", owner=self.user)
        project.label_set.create(name="car")
        self._run_successfully("import", source=str(source), project_id=project.pk)
        self.assertEqual(LabeledTrack.objects.filter(label__project=project).count(), 1)

    def test_can_import_ellipses_masks_and_skeletons_to_a_project(self):
        source = self.temp_dir / "source.zip"
        shape = 'source="manual" occluded="0" z_order="0"'
        xml = f"""<?xml version="1.0" encoding="utf-8"?>
<annotations><version>1.1</version>
<meta><project><labels><label><name>cell</name><type>any</type><attributes></attributes></label>
</labels></project></meta>
<image id="0" name="a.png" subset="train" width="80" height="60">
<ellipse label="cell" {shape} cx="40" cy="30" rx="10" ry="5"></ellipse>
<mask label="cell" {shape} rle="0, 6" left="10" top="20" width="3" height="2"></mask>
</image></annotations>"""
        image = cv2.imencode(".png", np.zeros((*_SIZE, 3), np.uint8))[1].tobytes()
        with zipfile.ZipFile(source, "w") as archive:
            archive.writestr("annotations.xml", xml)
            archive.writestr("images/train/a.png", image)
        self._run_successfully("import", source=str(source), new_project_name="Cells")
        self.assertEqual(
            set(LabeledShape.objects.values_list("type", flat=True)),
            {ShapeType.ELLIPSE, ShapeType.MASK},
        )

    def test_export_reports_and_rejects_losses(self):
        project_id = self._import_boxes()["project_id"]
        target = self.temp_dir / "out.zip"
        params = dict(project_id=project_id, format="Ultralytics YOLO Detection 1.0")
        report = self._run_successfully("export", **params)
        self.assertIn("Track numbers will be lost", [i["message"] for i in report["issues"]])
        state = self._run("export", strict=True, target=str(target), **params)
        self.assertEqual(state["status"], "failed")
        self.assertTrue(state["issues"])
        self.assertFalse(target.exists())

    def test_export_warns_about_replaced_image_names(self):
        for prefix, expected in (("images/", True), ("frame_", False)):
            with self.subTest(prefix=prefix):
                project_id = self._import_boxes(prefix=prefix)["project_id"]
                shutil.rmtree(self.temp_dir / "source")
                report = self._run_successfully(
                    "export", project_id=project_id, format="CVAT for video 1.1"
                )
                messages = [issue["message"] for issue in report["issues"]]
                self.assertEqual(
                    "Names of images will be replaced with frame numbers" in messages, expected
                )

    def test_export_can_filter_and_split(self):
        project_id = self._import_boxes()["project_id"]
        target = self.temp_dir / "out"
        self._run_successfully(
            "export",
            project_id=project_id,
            format="COCO 1.0",
            target=str(target),
            save_media=True,
            options={"labels": ["bus"], "split": {"train": 0.5, "val": 0.5}, "seed": 1},
        )
        files = sorted(path.name for path in target.glob("annotations/*.json"))
        self.assertEqual(files, ["instances_train.json", "instances_val.json"])
        self.assertEqual(len(list(target.rglob("*.png"))), _FRAME_COUNT)

    def test_export_can_select_images(self):
        project_id = self._import_boxes()["project_id"]
        for options, expected in (
            ({"first_frame": 2}, 2),
            ({"last_frame": 0}, 1),
            ({"images": ["*/000001"]}, 1),
            ({"labels": ["bus"], "skip_unannotated": True}, 1),
            ({"first_frame": 1, "labels": ["bus"], "skip_unannotated": True}, 1),
        ):
            with self.subTest(options=options):
                report = self._run_successfully(
                    "export", project_id=project_id, format="COCO 1.0", options=options
                )
                self.assertEqual(report["summary"]["images"], expected)

    def test_failed_import_leaves_no_project(self):
        source = self.temp_dir / "source"
        source.mkdir()
        (source / "a.geojson").write_text("{damaged")
        state = self._run("import", source=str(source), new_project_name="New")
        self.assertEqual(state["status"], "failed")
        self.assertFalse(Project.objects.exists())

    def test_attributes_are_kept_by_a_project_import(self):
        source = self._make_source()
        (source / "annotations" / "boxes.csv").write_text(
            "image,label,xmin,ymin,xmax,ymax,attributes\n"
            'train/000001.png,car,1,2,3,4,"{""color"": ""red""}"\n'
        )
        self._run_successfully("import", source=str(source), new_project_name="New")
        self.assertEqual(AttributeSpec.objects.get().name, "color")

    def test_rejects_invalid_requests(self):
        for params in (
            {"operation": "delete"},
            {"operation": "inspect"},
            {"operation": "inspect", "source": "relative/path"},
            {"operation": "import", "source": "/tmp/x"},
            {"operation": "import", "source": "/tmp/x", "task_id": 1, "project_id": 1},
            {
                "operation": "convert",
                "source": "/a",
                "target": "/b",
                "format": "COCO 1.0",
                "options": {"unknown": 1},
            },
        ):
            with self.subTest(params=params):
                response = self.client.post(f"{_API}/jobs", params, content_type="application/json")
                self.assertEqual(response.status_code, 400)

    def test_requires_authentication(self):
        self.client.logout()
        self.assertIn(self.client.get(f"{_API}/formats").status_code, (401, 403))
        self.assertIn(self.client.post(f"{_API}/jobs").status_code, (401, 403))

    def test_reports_unknown_jobs(self):
        self.assertEqual(self.client.get(f"{_API}/jobs/{uuid4()}").status_code, 404)

    def test_lists_formats(self):
        formats = {info["name"]: info for info in self.client.get(f"{_API}/formats").json()}
        self.assertEqual(formats["COCO 1.0"]["kinds"]["ellipse"], "mask")
        self.assertEqual(formats["CVAT for images 1.1"]["import_format"], "CVAT 1.1")


class InterchangeCommandTest(TransactionTestCase):
    def setUp(self) -> None:
        super().setUp()
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.temp_dir = Path(temp_dir.name)
        for name in ("one", "two"):
            source = self.temp_dir / name
            source.mkdir()
            cv2.imwrite(str(source / "a.png"), np.zeros((*_SIZE, 3), np.uint8))
            (source / "boxes.csv").write_text(
                "image,label,xmin,ymin,xmax,ymax\na.png,car,1,2,30,40\n"
            )

    def _call(self, *args: Any) -> tuple[str, str]:
        stdout, stderr = io.StringIO(), io.StringIO()
        call_command("interchange", *map(str, args), stdout=stdout, stderr=stderr, no_color=True)
        return stdout.getvalue(), stderr.getvalue()

    def test_can_convert_a_batch(self):
        sources = [self.temp_dir / "one", self.temp_dir / "two"]
        output = self.temp_dir / "output"
        self._call("convert", *sources, "--to", "COCO 1.0", "--output-dir", output)
        self.assertEqual({path.name for path in output.iterdir()}, {"one.zip", "two.zip"})

    def test_batch_continues_after_an_error(self):
        damaged = self.temp_dir / "damaged.zip"
        damaged.write_bytes(b"PK")
        output = self.temp_dir / "output"
        with self.assertRaisesRegex(CommandError, "1 of 2"):
            self._call(
                "convert",
                damaged,
                self.temp_dir / "one",
                "--to",
                "COCO 1.0",
                "--output-dir",
                output,
            )
        self.assertEqual([path.name for path in output.iterdir()], ["one.zip"])

    def test_can_rename_classes(self):
        target = self.temp_dir / "out"
        self._call(
            "convert",
            self.temp_dir / "one",
            "--to",
            "CSV Table 1.0",
            "-o",
            target,
            "--map",
            "car=vehicle",
        )
        stdout, _ = self._call("inspect", target)
        self.assertEqual(json.loads(stdout)["summary"]["labels"], {"vehicle": 1})

    def test_can_detect_and_list(self):
        stdout, _ = self._call("detect", self.temp_dir / "one")
        self.assertIn("CSV Table 1.0", stdout)
        stdout, _ = self._call("list")
        self.assertIn("QuPath GeoJSON 1.0", stdout)
        with self.assertRaises(CommandError):
            self._call("detect", self.temp_dir / "missing")
