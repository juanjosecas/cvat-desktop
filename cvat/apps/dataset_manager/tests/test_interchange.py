# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

import io
import json
import tempfile
import zipfile
from itertools import product
from pathlib import Path
from unittest import TestCase, skipUnless

import cv2
import datumaro as dm
import numpy as np

from cvat.apps.dataset_manager.bindings import (
    CvatDatasetNotFoundError,
    CvatExportError,
    CvatImportError,
)
from cvat.apps.dataset_manager.formats.capabilities import (
    CAPABILITIES,
    ROTATION_IS_IGNORED,
    Kind,
    Property,
    get_import_format,
)
from cvat.apps.dataset_manager.formats.file_format import FILE_FORMATS, MANIFEST_NAME
from cvat.apps.dataset_manager.formats.records import (
    Record,
    RecordType,
    annotation_to_record,
    record_to_annotation,
)
from cvat.apps.dataset_manager.formats.registry import EXPORT_FORMATS
from cvat.apps.dataset_manager.interchange.compatibility import IssueKind, get_kind
from cvat.apps.dataset_manager.interchange.dataset_io import open_dataset, save_dataset
from cvat.apps.dataset_manager.interchange.detection import detect_formats
from cvat.apps.dataset_manager.interchange.formats_info import make_matrix
from cvat.apps.dataset_manager.interchange.operations import (
    IncompatibleDatasetError,
    convert,
    inspect_source,
)
from cvat.apps.dataset_manager.interchange.pipeline import PipelineOptions, assign_subsets

_SIZE = (60, 80)
_LABELS = dm.LabelCategories.from_iterable(
    [("car",), ("bus",), ("body",), ("head", "body"), ("foot", "body")]
)
_CATEGORIES = {
    dm.AnnotationType.label: _LABELS,
    dm.AnnotationType.points: dm.PointsCategories.from_iterable([(2, ["head", "foot"], {(1, 2)})]),
}
_FORMATS_DOC = Path(__file__).parents[4] / "docs" / "FORMATS.md"

# Cannot be written without a project, see apps/desktop/tests/test_interchange_api.py
_DATABASE_FORMATS = {"CVAT for video 1.1"}
# The importer fails if there is nothing but these annotations
_UNREADABLE_EXPORTS = {("LFW 1.0", Kind.POINTS)}
# The exporter rejects several boxes in one image
_SINGLE_OBJECT_FORMATS = {"VGGFace2 1.0"}

_AVAILABLE_FORMATS = [
    name for name in CAPABILITIES if name not in _DATABASE_FORMATS and EXPORT_FORMATS[name].ENABLED
]

# The formats that only export the objects with specific classes or attributes
_REQUIRED_LABELS = {"Market-1501 1.0": "market-1501"}
_REQUIRED_ATTRIBUTES = {
    "Market-1501 1.0": {"query": True, "person_id": 1, "camera_id": 1},
    "ICDAR Recognition 1.0": {"text": "word"},
    "ICDAR Segmentation 1.0": {"text": "word", "index": 0, "color": "10 20 30", "center": "1 2"},
}


def _make_mask() -> np.ndarray:
    """Two parts, one of them with a hole"""
    mask = np.zeros(_SIZE, dtype=bool)
    mask[10:20, 10:30] = True
    mask[13:16, 15:20] = False
    mask[30:40, 5:9] = True
    return mask


def _make_record(kind: Kind, *, label: str = "car", offset: float = 0, **fields) -> Record:
    geometry = {
        Kind.TAG: dict(type=RecordType.TAG),
        Kind.RECTANGLE: dict(type=RecordType.RECTANGLE, points=[10.5, 5.25, 30.5, 17.25]),
        Kind.ROTATED_RECTANGLE: dict(
            type=RecordType.RECTANGLE, points=[30, 20, 50, 30], rotation=30
        ),
        Kind.ELLIPSE: dict(type=RecordType.ELLIPSE, points=[20, 18, 60, 42]),
        Kind.POLYGON: dict(type=RecordType.POLYGON, points=[10, 10, 40.5, 12, 35, 40, 12, 30]),
        Kind.POLYLINE: dict(type=RecordType.POLYLINE, points=[10, 10, 40.5, 12, 35, 40]),
        Kind.POINTS: dict(type=RecordType.POINTS, points=[10, 10]),
        Kind.MASK: dict(type=RecordType.MASK, mask=_make_mask()),
        Kind.SKELETON: dict(type=RecordType.SKELETON, label="body"),
    }[kind]
    if kind is Kind.SKELETON:
        geometry["elements"] = [
            Record(type=RecordType.POINTS, label="head", points=[10 + offset, 10]),
            Record(type=RecordType.POINTS, label="foot", points=[20 + offset, 30.5]),
        ]
    if kind is Kind.MASK and offset:
        geometry["mask"] = np.roll(geometry["mask"], int(offset), axis=1)
    if "points" in geometry:
        geometry["points"] = (
            (np.reshape(geometry["points"], (-1, 2)) + [offset, 0]).ravel().tolist()
        )
    return Record(**{"label": label, **geometry, **fields})


def _make_dataset(images: dict[str, list[Record]], *, subset: str = "train") -> dm.Dataset:
    labels = _CATEGORIES
    if any(r.label in _REQUIRED_LABELS.values() for records in images.values() for r in records):
        names = [*_LABELS.items, *_REQUIRED_LABELS.values()]
        labels = {
            **_CATEGORIES,
            dm.AnnotationType.label: dm.LabelCategories.from_iterable(
                (item.name, item.parent) if isinstance(item, dm.LabelCategories.Category) else item
                for item in names
            ),
        }
    return dm.Dataset.from_iterable(
        [
            dm.DatasetItem(
                name,
                subset=subset,
                media=dm.Image.from_numpy(np.full((*_SIZE, 3), 100, np.uint8), ext=".png"),
                annotations=[
                    record_to_annotation(record, labels[dm.AnnotationType.label])
                    for record in records
                ],
                attributes={"frame": frame},
            )
            for frame, (name, records) in enumerate(images.items())
        ],
        categories=labels,
    )


def _read_records(path: Path, import_format: str) -> dict[tuple[str, str], list[Record]]:
    with open_dataset(path, import_format) as dataset:
        labels = dataset.categories().get(dm.AnnotationType.label, dm.LabelCategories())
        return {
            (item.subset, item.id): [
                annotation_to_record(annotation, labels)
                for annotation in item.annotations
                if annotation.label is not None
            ]
            for item in dataset
        }


class _TempDirTestCase(TestCase):
    def setUp(self) -> None:
        super().setUp()
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.temp_dir = Path(temp_dir.name)

    def _round_trip(self, records: list[Record], export_format: str) -> list[Record]:
        path = self.temp_dir / "dataset.zip"
        save_dataset(_make_dataset({"a": records}), export_format, path, save_media=True)
        try:
            images = _read_records(path, get_import_format(export_format))
        except CvatDatasetNotFoundError:
            # Some of the exporters do not make files if there is nothing to export
            return []
        return [record for image in images.values() for record in image]


def _require_format(name: str):
    return skipUnless(EXPORT_FORMATS[name].ENABLED, f"'{name}' needs an optional package")


class FormatRoundTripTest(_TempDirTestCase):
    """Checks that the capability table, which the loss warnings are based on, is right"""

    def _make_sample(self, format_name: str, kind: Kind, **fields) -> Record:
        attributes = {**_REQUIRED_ATTRIBUTES.get(format_name, {}), **fields.pop("attributes", {})}
        if format_name == "MOTS PNG 1.0":
            fields = {"track_id": 1, "keyframe": True, **fields}
        if format_name == "ICDAR Segmentation 1.0":
            # Numbers have to be consecutive
            offset = int(fields.get("offset", 0))
            attributes.update(index=int(offset > 1), color=f"{offset} 20 30")
        if label := _REQUIRED_LABELS.get(format_name):
            fields["label"] = label
        return _make_record(kind, attributes=attributes, **fields)

    def _assert_same_geometry(self, record: Record, original: Record, *, exact: bool) -> None:
        if record.type is RecordType.TAG:
            return
        if record.type is RecordType.SKELETON:
            # Not compared by names, because YOLO only numbers the points
            for element, expected in zip(record.elements, original.elements, strict=True):
                np.testing.assert_allclose(element.points, expected.points, atol=0.02)
        elif exact and record.type is not RecordType.MASK:
            np.testing.assert_allclose(record.points, original.points, atol=0.02)
            self.assertAlmostEqual(record.rotation, original.rotation, places=1)
        elif exact:
            np.testing.assert_array_equal(record.mask, original.mask)
        elif record.type is RecordType.RECTANGLE:
            np.testing.assert_allclose(record.bounds(), original.bounds(), atol=1)
        else:
            actual, expected = record.to_mask(*_SIZE), original.to_mask(*_SIZE)
            iou = (actual & expected).sum() / (actual | expected).sum()
            self.assertGreater(iou, 0.9)

    def test_keeps_the_declared_kinds(self):
        for name, kind in product(_AVAILABLE_FORMATS, Kind):
            if kind is Kind.CUBOID or (name, kind) in _UNREADABLE_EXPORTS:
                continue
            with self.subTest(format=name, kind=str(kind)):
                original = self._make_sample(name, kind)
                records = self._round_trip([original], name)
                expected = CAPABILITIES[name].kinds.get(kind)
                if expected is None:
                    self.assertEqual(records, [])
                    continue
                self.assertEqual({get_kind(record) for record in records}, {expected})
                if not name.startswith("ICDAR"):
                    self.assertEqual({record.label for record in records}, {original.label})
                if len(records) == 1:
                    if ROTATION_IS_IGNORED in CAPABILITIES[name].notes:
                        original.rotation = 0
                    self._assert_same_geometry(records[0], original, exact=expected is kind)

    def test_keeps_the_declared_properties(self):
        for name in _AVAILABLE_FORMATS:
            if name in _SINGLE_OBJECT_FORMATS:
                continue
            with self.subTest(format=name):
                self.assertEqual(self._measure_properties(name), set(CAPABILITIES[name].properties))

    def _measure_properties(self, name: str) -> set[Property]:
        capabilities = CAPABILITIES[name]
        kind = next(
            kind
            for kind in (Kind.RECTANGLE, Kind.POLYGON, Kind.SKELETON, Kind.MASK, Kind.TAG)
            if kind in capabilities.kinds
        )

        separate = self._round_trip(
            [
                self._make_sample(name, kind, offset=offset, track_id=offset, keyframe=True)
                for offset in (1, 30)
            ],
            name,
        )
        if not separate:
            return set()
        kept = set()
        if len(separate) == 2:
            kept.add(Property.INSTANCES)
        records = self._round_trip(
            [
                self._make_sample(
                    name,
                    kind,
                    offset=offset,
                    group=group,
                    z_order=z_order,
                    occluded=occluded,
                    track_id=track_id,
                    keyframe=True,
                    attributes={"material": "steel"},
                )
                for offset, group, z_order, occluded, track_id in (
                    (0, 3, 2, True, 7),
                    (22, 3, 1, False, 8),
                    (44, 0, 0, False, 9),
                )
            ],
            name,
        )
        if records and all(record.attributes.get("material") == "steel" for record in records):
            kept.add(Property.ATTRIBUTES)
        if any(record.occluded for record in records):
            kept.add(Property.OCCLUDED)
        track_ids = [record.track_id for record in records]
        if track_ids and None not in track_ids and len(set(track_ids)) == len(track_ids):
            kept.add(Property.TRACKS)
        if len(records) == 3:
            groups = sorted(record.group for record in records)
            if groups[0] == 0 and groups[1] == groups[2] != 0:
                kept.add(Property.GROUPS)
            if len({record.z_order for record in records}) == 3:
                kept.add(Property.Z_ORDER)
        return kept


class DocumentationTest(TestCase):
    def test_matrix_is_up_to_date(self):
        # Update with: cvat-desktop/interchange.sh list --markdown
        self.assertIn(make_matrix(), _FORMATS_DOC.read_text())


class FileFormatTest(_TempDirTestCase):
    """Reads files that were not made by CVAT, so there is no manifest"""

    def _write(self, files: dict[str, bytes | str | dict | list]) -> Path:
        directory = self.temp_dir / "source"
        for name, content in files.items():
            path = directory / name
            path.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(content, dict | list):
                content = json.dumps(content)
            path.write_bytes(content.encode() if isinstance(content, str) else content)
        return directory

    def _write_image(self, name: str = "a.png") -> None:
        cv2.imwrite(str(self.temp_dir / "source" / name), np.zeros((*_SIZE, 3), np.uint8))

    def _read(self, source: Path, expected_format: str) -> list[Record]:
        self.assertEqual(inspect_source(source)["format"], expected_format)
        images = _read_records(source, expected_format)
        self.assertEqual({name for _, name in images}, {"a"})
        return [record for records in images.values() for record in records]

    def test_can_read_qupath_geojson(self):
        ring = [[10, 10], [30, 10], [30, 30], [10, 30], [10, 10]]
        hole = [[15, 15], [20, 15], [20, 20], [15, 20], [15, 15]]
        source = self._write(
            {
                "a.geojson": {
                    "type": "FeatureCollection",
                    "features": [
                        {
                            "type": "Feature",
                            "id": "9b7a2a4e-7b1a-4b0c-8f57-2f3f6c4b8a11",
                            "geometry": {"type": "Polygon", "coordinates": [ring, hole]},
                            "properties": {
                                "objectType": "annotation",
                                "classification": {"name": "Tumor", "color": [200, 0, 0]},
                            },
                        },
                        {
                            "type": "Feature",
                            "geometry": {"type": "Point", "coordinates": [5, 6]},
                            "properties": {"objectType": "annotation"},
                        },
                    ],
                }
            }
        )
        self._write_image()
        area, point = self._read(source, "QuPath GeoJSON 1.0")
        self.assertEqual((area.label, area.type), ("Tumor", RecordType.MASK))
        self.assertEqual(area.mask.sum(), 20 * 20 - 5 * 5)
        self.assertEqual((point.label, point.points), ("object", [5, 6]))

    def test_can_read_labelme_json(self):
        source = self._write(
            {
                "a.json": {
                    "version": "5.4.1",
                    "flags": {},
                    "imagePath": "a.png",
                    "imageData": None,
                    "imageHeight": _SIZE[0],
                    "imageWidth": _SIZE[1],
                    "shapes": [
                        {
                            "label": "cat",
                            "points": [[30, 20], [10, 5]],
                            "group_id": None,
                            "shape_type": "rectangle",
                            "flags": {},
                        }
                    ],
                }
            }
        )
        (record,) = self._read(source, "LabelMe JSON 1.0")
        self.assertEqual((record.label, record.points), ("cat", [10, 5, 30, 20]))

    def test_can_read_coco_without_extra_fields(self):
        source = self._write(
            {
                "annotations/instances_train.json": {
                    "images": [{"id": 5, "file_name": "a.png", "height": 60, "width": 80}],
                    "categories": [{"id": 3, "name": "cat"}, {"id": 18, "name": "dog"}],
                    "annotations": [
                        {
                            "id": 1,
                            "image_id": 5,
                            "category_id": 18,
                            "bbox": [10, 5, 20, 15],
                            "area": 300,
                            "iscrowd": 0,
                            "segmentation": [],
                        }
                    ],
                }
            }
        )
        (record,) = self._read(source, "COCO 1.0")
        self.assertEqual((record.label, record.points), ("dog", [10, 5, 30, 20]))

    @_require_format("ImageJ ROI 1.0")
    def test_can_read_imagej_roi_set(self):
        import roifile

        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            roi = roifile.ImagejRoi.frompoints([[10, 10], [40, 12], [35, 40]], name="cell-1")
            archive.writestr("cell-1.roi", roi.tobytes())
        source = self._write({"a.zip": buffer.getvalue()})
        self._write_image()
        (record,) = self._read(source, "ImageJ ROI 1.0")
        self.assertEqual(record.type, RecordType.POLYGON)
        np.testing.assert_allclose(record.points, [10, 10, 40, 12, 35, 40])

    @_require_format("Instance TIFF Masks 1.0")
    def test_can_read_label_image(self):
        import tifffile

        labels = np.zeros(_SIZE, np.uint16)
        labels[5:10, 5:10] = 1
        labels[20:30, 20:30] = 700
        buffer = io.BytesIO()
        tifffile.imwrite(buffer, labels)
        source = self._write({"masks/a.tif": buffer.getvalue()})
        records = self._read(source, "Instance TIFF Masks 1.0")
        self.assertEqual([record.mask.sum() for record in records], [25, 100])

    def test_can_read_table(self):
        source = self._write(
            {"boxes.csv": "image,label,xmin,ymin,xmax,ymax\na.png,cat,1,2,30,40\n"}
        )
        self._write_image()
        (record,) = self._read(source, "CSV Table 1.0")
        self.assertEqual((record.label, record.points), ("cat", [1, 2, 30, 40]))

    def test_can_read_every_format_without_the_manifest(self):
        for name in FILE_FORMATS:
            if not EXPORT_FORMATS[name].ENABLED:
                continue
            with self.subTest(format=name):
                kind = (
                    Kind.MASK if Kind.RECTANGLE not in CAPABILITIES[name].kinds else Kind.RECTANGLE
                )
                path = self.temp_dir / name
                save_dataset(
                    _make_dataset({"a": [_make_record(kind)]}), name, path, save_media=True
                )
                (path / MANIFEST_NAME).unlink()
                images = _read_records(path, name)
                self.assertEqual(sum(map(len, images.values())), 1)

    def test_can_read_every_format_from_a_nested_directory(self):
        for name in FILE_FORMATS:
            if not EXPORT_FORMATS[name].ENABLED:
                continue
            with self.subTest(format=name):
                path = self.temp_dir / name
                save_dataset(
                    _make_dataset({"a": [_make_record(Kind.RECTANGLE)]}),
                    name,
                    path / "nested",
                    save_media=True,
                )
                images = _read_records(path, name)
                self.assertEqual([len(records) for records in images.values()], [1])

    def test_reports_malformed_files(self):
        for name in FILE_FORMATS:
            if not EXPORT_FORMATS[name].ENABLED:
                continue
            with self.subTest(format=name):
                path = self.temp_dir / name
                save_dataset(_make_dataset({"a": [_make_record(Kind.RECTANGLE)]}), name, path)
                for file in path.rglob("*"):
                    if file.is_file() and file.name != MANIFEST_NAME:
                        file.write_bytes(b"\x00damaged")
                with self.assertRaises(CvatImportError):
                    inspect_source(path, name)

    def test_reports_missing_files(self):
        for name in FILE_FORMATS:
            if not EXPORT_FORMATS[name].ENABLED:
                continue
            with self.subTest(format=name):
                source = self._write({"readme.txt": "Nothing here"})
                with self.assertRaises(CvatImportError):
                    inspect_source(source, name)

    def test_cannot_read_files_outside_of_the_dataset(self):
        path = self.temp_dir / "dataset"
        save_dataset(
            _make_dataset({"a": [_make_record(Kind.RECTANGLE)]}), "QuPath GeoJSON 1.0", path
        )
        manifest = json.loads((path / MANIFEST_NAME).read_text())
        manifest["images"][0]["id"] = "../../../secret"
        (path / MANIFEST_NAME).write_text(json.dumps(manifest))
        with self.assertRaisesRegex(CvatImportError, "outside of the dataset"):
            _read_records(path, "QuPath GeoJSON 1.0")


class DetectionTest(_TempDirTestCase):
    # The files of these formats cannot be told apart from another format
    _AMBIGUOUS = {
        "ICDAR Recognition 1.0",
        "Market-1501 1.0",
        "MOTS PNG 1.0",
    }

    def test_can_detect_exported_datasets(self):
        for name in _AVAILABLE_FORMATS:
            if name in self._AMBIGUOUS:
                continue
            with self.subTest(format=name):
                kinds = CAPABILITIES[name].kinds
                kind = Kind.RECTANGLE if Kind.RECTANGLE in kinds else next(iter(kinds))
                path = self.temp_dir / name
                save_dataset(
                    _make_dataset({"a": [_make_record(kind)]}), name, path, save_media=True
                )
                self.assertEqual(detect_formats(path)[0], get_import_format(name))

    def test_can_reject_unknown_files(self):
        (self.temp_dir / "notes.txt").write_text("hello")
        self.assertEqual(detect_formats(self.temp_dir), [])
        with self.assertRaisesRegex(CvatImportError, "not recognized"):
            convert(self.temp_dir, self.temp_dir / "out.zip", "COCO 1.0")


class ConversionTest(_TempDirTestCase):
    def _convert(
        self,
        images: dict[str, list[Record]],
        export_format: str = "Datumaro 1.0",
        /,
        **options,
    ) -> dict[tuple[str, str], list[Record]]:
        source, target = self.temp_dir / "source.zip", self.temp_dir / "target.zip"
        save_dataset(_make_dataset(images), "Datumaro 1.0", source, save_media=True)
        self.report = convert(source, target, export_format, options=PipelineOptions(**options))
        return _read_records(target, get_import_format(export_format))

    def test_can_rename_merge_and_exclude_classes(self):
        images = {
            "a": [
                _make_record(Kind.RECTANGLE, label="car"),
                _make_record(Kind.POLYGON, label="bus"),
                _make_record(Kind.SKELETON),
            ]
        }
        ((_, records),) = self._convert(
            images, label_mapping={"car": "vehicle", "bus": "vehicle", "body": None}
        ).items()
        self.assertEqual([record.label for record in records], ["vehicle", "vehicle"])
        self.assertEqual(set(self.report.summary.labels), {"vehicle"})

    def test_can_select_a_part_of_a_dataset(self):
        images = {
            f"dir/{index}": [_make_record(Kind.RECTANGLE), _make_record(Kind.TAG, label="bus")]
            for index in range(6)
        } | {"empty": []}
        for options, expected_images, expected_records in [
            (dict(first_frame=2, last_frame=3), 2, 4),
            (dict(images=("dir/1.*", "dir/5")), 2, 4),
            (dict(labels=frozenset({"bus"})), 7, 6),
            (dict(kinds=frozenset({Kind.RECTANGLE})), 7, 6),
            (dict(skip_unannotated=True), 6, 12),
            (dict(subsets=frozenset({"train"})), 7, 12),
        ]:
            with self.subTest(options=options):
                result = self._convert(images, **options)
                self.assertEqual(len(result), expected_images)
                self.assertEqual(sum(map(len, result.values())), expected_records)

    def test_split_is_reproducible(self):
        images = {str(index): [_make_record(Kind.TAG)] for index in range(10)}
        split = {"train": 0.7, "val": 0.2, "test": 0.1}
        first, second, other = (
            set(self._convert(images, split=split, seed=seed)) for seed in (1, 1, 2)
        )
        self.assertEqual(first, second)
        self.assertNotEqual(first, other)
        subsets = [subset for subset, _ in first]
        self.assertEqual([subsets.count(name) for name in split], [7, 2, 1])

    def test_split_does_not_depend_on_the_order(self):
        ids = [(str(index), "train") for index in range(20)]
        split = {"a": 1, "b": 3}
        self.assertEqual(assign_subsets(ids, split, 5), assign_subsets(ids[::-1], split, 5))

    def test_can_convert_unsupported_shapes(self):
        records = {"a": [_make_record(Kind.MASK), _make_record(Kind.ROTATED_RECTANGLE)]}
        export_format = "Ultralytics YOLO Detection 1.0"
        ((_, result),) = self._convert(records, export_format).items()
        self.assertEqual(result, [])
        self.assertEqual({issue.kind for issue in self.report.issues}, {IssueKind.DROPPED})

        ((_, result),) = self._convert(records, export_format, convert_shapes=True).items()
        expected = [list(record.bounds()) for record in records["a"]]
        np.testing.assert_allclose([record.points for record in result], expected, atol=0.01)
        self.assertEqual(self.report.issues, [])

    def test_can_change_the_origin_of_coordinates(self):
        images = {"a": [_make_record(Kind.POLYGON)]}
        ((_, (record,)),) = self._convert(images, pixel_centers=True).items()
        np.testing.assert_allclose(record.points, np.array(images["a"][0].points) - 0.5, atol=0.01)

    def test_strict_mode_does_not_write_files(self):
        source, target = self.temp_dir / "source.zip", self.temp_dir / "target.zip"
        save_dataset(_make_dataset({"a": [_make_record(Kind.POLYLINE)]}), "Datumaro 1.0", source)
        with self.assertRaises(IncompatibleDatasetError) as context:
            convert(source, target, "COCO 1.0", strict=True)
        self.assertIn("Polylines will not be exported", str(context.exception))
        self.assertFalse(target.exists())
        convert(source, target, "Datumaro 1.0", strict=True)
        self.assertTrue(target.exists())

    def test_reports_invalid_annotations(self):
        outside = _make_record(Kind.RECTANGLE, offset=500)
        self._convert({"a": [outside]})
        self.assertEqual(
            [(issue.kind, issue.message) for issue in self.report.issues],
            [(IssueKind.INVALID, "The dataset has shapes outside of the image")],
        )

    def test_does_not_overwrite_directories(self):
        source = self.temp_dir / "source.zip"
        save_dataset(_make_dataset({"a": []}), "Datumaro 1.0", source)
        target = self.temp_dir / "target"
        target.mkdir()
        (target / "file").touch()
        with self.assertRaisesRegex(CvatExportError, "not empty"):
            convert(source, target, "Datumaro 1.0")

    def test_dry_run_does_not_write_files(self):
        source, target = self.temp_dir / "source.zip", self.temp_dir / "target.zip"
        save_dataset(_make_dataset({"a": [_make_record(Kind.TAG)]}), "Datumaro 1.0", source)
        convert(source, target, "COCO 1.0", dry_run=True)
        self.assertFalse(target.exists())

    def test_inspection_describes_the_dataset(self):
        source = self.temp_dir / "source.zip"
        images = {"a": [_make_record(Kind.MASK), _make_record(Kind.SKELETON)], "b": []}
        save_dataset(_make_dataset(images), "Datumaro 1.0", source, save_media=True)
        result = json.loads(json.dumps(inspect_source(source)))
        self.assertEqual(result["summary"]["images"], 2)
        self.assertEqual(result["summary"]["unannotated_images"], 1)
        self.assertEqual(result["summary"]["kinds"], {"mask": 1, "skeleton": 1})
        (image,) = result["preview"]
        self.assertEqual([shape["type"] for shape in image["shapes"]], ["mask", "skeleton"])
        self.assertTrue(image["thumbnail"].startswith("data:image/jpeg;base64,"))
