# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

import csv
from collections import defaultdict
from collections.abc import Iterable, Iterator
from pathlib import Path

import numpy as np

from .file_format import DatasetContext, FileFormat, image_from_path, register
from .geometry import rectangle_to_ring, ring_to_rotated_rectangle
from .label_images import add_to_planes
from .records import ImageRecord, Record, RecordType

_SHAPES_SUFFIX = ".shapes.csv"
_POINTS_SUFFIX = ".points.csv"
_MASKS_SUFFIX = ".labels.tif"
_SHAPE_COLUMNS = ["index", "shape-type", "vertex-index", "axis-0", "axis-1"]
_POINT_COLUMNS = ["index", "axis-0", "axis-1", "object"]

# napari places the origin at the center of the first pixel, and CVAT at its corner
_ORIGIN_OFFSET = 0.5

_SHAPE_TYPES = {
    RecordType.RECTANGLE: "rectangle",
    RecordType.ELLIPSE: "ellipse",
    RecordType.POLYGON: "polygon",
    RecordType.POLYLINE: "path",
}
_RECORD_TYPES = {name: record_type for record_type, name in _SHAPE_TYPES.items()} | {
    "line": RecordType.POLYLINE
}


def _get_vertices(record: Record) -> np.ndarray:
    # Ellipses are defined by the corners of the box, like rectangles
    if record.type in (RecordType.RECTANGLE, RecordType.ELLIPSE):
        return rectangle_to_ring(record.points, record.rotation)
    return np.reshape(record.points, (-1, 2))


def _write_csv(path: Path, columns: list[str], rows: list[list]) -> None:
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(columns)
        writer.writerows(rows)


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as file:
        reader = csv.DictReader(file)
        if not any(name.startswith("axis-") for name in reader.fieldnames or ()):
            raise ValueError(f"'{path.name}' has no coordinates")
        return list(reader)


def _get_axes(rows: Iterable[dict[str, str]]) -> list[float]:
    """Get x1, y1, x2, y2, ... The last two axes are used if there are more of them."""
    points = []
    for row in rows:
        axes = [float(row[name]) for name in sorted(row) if name.startswith("axis-")]
        points += [axes[-1] + _ORIGIN_OFFSET, axes[-2] + _ORIGIN_OFFSET]
    return points


@register
class Napari(FileFormat):
    """
    Layers for napari: annotations/subset/image/label.{shapes.csv,points.csv,labels.tif}.
    A layer contains the objects of one class.
    """

    NAME = "napari Layers"
    DETECT_SUFFIXES = (_SHAPES_SUFFIX, _POINTS_SUFFIX, _MASKS_SUFFIX)
    PACKAGE = "tifffile"

    def write(self, images: Iterable[ImageRecord], context: DatasetContext) -> None:
        import tifffile

        for image in images:
            by_label = defaultdict(list)
            for record in image.records:
                by_label[record.label].append(record)
            for label, records in by_label.items():
                shapes = [record for record in records if record.type in _SHAPE_TYPES]
                points = [record for record in records if record.type is RecordType.POINTS]
                masks = [record for record in records if record.type is RecordType.MASK]
                if shapes:
                    rows = [
                        [index, _SHAPE_TYPES[record.type], vertex_index, y, x]
                        for index, record in enumerate(shapes)
                        for vertex_index, (x, y) in enumerate(
                            (_get_vertices(record) - _ORIGIN_OFFSET).tolist()
                        )
                    ]
                    path = context.annotation_path(image, f"/{label}{_SHAPES_SUFFIX}")
                    _write_csv(path, _SHAPE_COLUMNS, rows)
                if points:
                    rows = [
                        [index, y, x]
                        for index, record in enumerate(points)
                        for x, y in (_get_vertices(record) - _ORIGIN_OFFSET).tolist()
                    ]
                    rows = [[number, y, x, index] for number, (index, y, x) in enumerate(rows)]
                    path = context.annotation_path(image, f"/{label}{_POINTS_SUFFIX}")
                    _write_csv(path, _POINT_COLUMNS, rows)
                if masks:
                    planes = [np.zeros(image.require_size(), dtype=np.uint32)]
                    for index, record in enumerate(masks):
                        add_to_planes(planes, record.mask, index + 1)
                    # Overlapping masks are in the additional slices
                    layer = np.stack(planes) if len(planes) > 1 else planes[0]
                    path = context.annotation_path(image, f"/{label}{_MASKS_SUFFIX}")
                    tifffile.imwrite(path, layer, compression="zlib")

    def read(self, context: DatasetContext) -> Iterator[ImageRecord]:
        import tifffile

        images = {(image.subset, image.id): image for image in context.images or []}
        for path in sorted(context.directory.rglob("*")):
            suffix = next(
                (
                    suffix
                    for suffix in (_SHAPES_SUFFIX, _POINTS_SUFFIX, _MASKS_SUFFIX)
                    if path.name.endswith(suffix)
                ),
                None,
            )
            if suffix is None:
                continue
            found = image_from_path(path.parent.relative_to(context.directory).as_posix())
            image = context.fill_size(self._find_image(found, images))
            label = path.name[: -len(suffix)]
            records: list[Record]
            if suffix == _SHAPES_SUFFIX:
                records = self._read_shapes(path, label)
            elif suffix == _POINTS_SUFFIX:
                records = self._read_points(path, label)
            else:
                layer = tifffile.imread(path)
                image.size = image.size or layer.shape[-2:]
                records = [
                    Record(type=RecordType.MASK, label=label, mask=plane == value)
                    for plane in layer.reshape(-1, *layer.shape[-2:])
                    for value in np.unique(plane)
                    if value
                ]
            yield ImageRecord(
                id=image.id,
                ext=image.ext,
                subset=image.subset,
                size=image.size,
                frame=image.frame,
                records=records,
            )

    @staticmethod
    def _find_image(found: ImageRecord, images: dict[tuple[str, str], ImageRecord]) -> ImageRecord:
        # Without a manifest, only the common subset names are recognized
        subset, _, image_id = found.id.partition("/")
        return images.get((found.subset, found.id)) or images.get((subset, image_id)) or found

    @staticmethod
    def _read_shapes(path: Path, label: str) -> list[Record]:
        rows_by_shape = defaultdict(list)
        for row in _read_csv(path):
            rows_by_shape[int(float(row["index"]))].append(row)
        records = []
        for rows in rows_by_shape.values():
            points = _get_axes(rows)
            record_type = _RECORD_TYPES.get(rows[0]["shape-type"])
            if record_type is None:
                raise ValueError(f"napari shape type '{rows[0]['shape-type']}' is not supported")
            rotation = 0.0
            if record_type in (RecordType.RECTANGLE, RecordType.ELLIPSE):
                points, rotation = ring_to_rotated_rectangle(np.reshape(points, (-1, 2)))
            records.append(Record(type=record_type, label=label, points=points, rotation=rotation))
        return records

    @staticmethod
    def _read_points(path: Path, label: str) -> list[Record]:
        rows_by_object = defaultdict(list)
        for index, row in enumerate(_read_csv(path)):
            rows_by_object[row.get("object", index)].append(row)
        return [
            Record(type=RecordType.POINTS, label=label, points=_get_axes(rows))
            for rows in rows_by_object.values()
        ]
