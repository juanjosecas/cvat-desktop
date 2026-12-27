# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

import base64
import json
import os
from collections.abc import Iterable, Iterator, Sequence
from pathlib import Path, PurePosixPath
from typing import Any

import cv2
import numpy as np

from .file_format import DatasetContext, FileFormat, find_first_json, register, split_file_name
from .records import ImageRecord, Record, RecordType

# https://github.com/wkentaro/labelme/blob/main/labelme/_label_file.py
_LABELME_VERSION = "5.5.0"
_FIELDS = ("occluded", "z_order")


def _encode_mask(mask: np.ndarray) -> str:
    _, data = cv2.imencode(".png", mask.astype(np.uint8))
    return base64.b64encode(data.tobytes()).decode("ascii")


def _make_shapes(record: Record) -> list[dict[str, Any]]:
    mask = None
    match record.type:
        case RecordType.RECTANGLE if not record.rotation:
            kind = "rectangle"
        case RecordType.RECTANGLE | RecordType.ELLIPSE:
            return [s for polygon in record.to_polygons() for s in _make_shapes(polygon)]
        case RecordType.POLYGON:
            kind = "polygon"
        case RecordType.POLYLINE:
            kind = "line" if len(record.points) == 4 else "linestrip"
        case RecordType.POINTS:
            kind = "point" if len(record.points) == 2 else "points"
        case RecordType.MASK if record.mask.any():
            kind = "mask"
            x1, y1, x2, y2 = map(int, record.bounds())
            mask = _encode_mask(record.mask[y1:y2, x1:x2])
        case _:
            return []

    # The corners of a mask are the first and the last pixel
    points = [x1, y1, x2 - 1, y2 - 1] if mask else record.points
    shape = {
        "label": record.label,
        "points": np.reshape(points, (-1, 2)).tolist(),
        "group_id": record.group or None,
        "description": "",
        "shape_type": kind,
        "flags": {},
        "mask": mask,
        # labelme keeps the fields it does not know
        "attributes": record.attributes,
        **{name: getattr(record, name) for name in _FIELDS},
    }
    if record.track_id is not None:
        shape.update(track_id=record.track_id, keyframe=record.keyframe)
    return [shape]


def _parse_shape(shape: dict[str, Any], size: tuple[int, int]) -> Record:
    points = [float(v) for point in shape["points"] for v in point]
    fields: dict[str, Any] = {
        "label": shape["label"],
        "group": shape.get("group_id") or 0,
        "attributes": {**(shape.get("flags") or {}), **(shape.get("attributes") or {})},
    }
    if description := shape.get("description"):
        fields["attributes"]["description"] = description
    for name in (*_FIELDS, "track_id", "keyframe"):
        if name in shape:
            fields[name] = shape[name]

    match shape.get("shape_type") or "polygon":
        case "rectangle":
            (x1, x2), (y1, y2) = sorted(points[::2]), sorted(points[1::2])
            return Record(type=RecordType.RECTANGLE, points=[x1, y1, x2, y2], **fields)
        case "circle":
            x, y = points[:2]
            radius = float(np.hypot(points[2] - x, points[3] - y))
            points = [x - radius, y - radius, x + radius, y + radius]
            return Record(type=RecordType.ELLIPSE, points=points, **fields)
        case "polygon":
            return Record(type=RecordType.POLYGON, points=points, **fields)
        case "line" | "linestrip":
            return Record(type=RecordType.POLYLINE, points=points, **fields)
        case "point" | "points":
            return Record(type=RecordType.POINTS, points=points, **fields)
        case "mask":
            data = np.frombuffer(base64.b64decode(shape["mask"]), np.uint8)
            crop = cv2.imdecode(data, cv2.IMREAD_GRAYSCALE)
            left, top = int(points[0]), int(points[1])
            mask = np.zeros(size, dtype=bool)
            target = mask[top : top + crop.shape[0], left : left + crop.shape[1]]
            target[:] = crop[: target.shape[0], : target.shape[1]] > 0
            return Record(type=RecordType.MASK, mask=mask, **fields)
        case kind:
            raise ValueError(f"LabelMe shape type '{kind}' is not supported")


@register
class LabelMeJson(FileFormat):
    """One JSON file per image. Tags of images are stored as flags."""

    NAME = "LabelMe JSON"

    def detect(self, paths: Sequence[Path]) -> bool:
        data = find_first_json(paths)
        return isinstance(data, dict) and {"shapes", "imagePath"} <= data.keys()

    def write(self, images: Iterable[ImageRecord], context: DatasetContext) -> None:
        for image in images:
            height, width = image.require_size()
            path = context.annotation_path(image, ".json")
            media_path = context.directory / self.media_path(image)
            data = {
                "version": _LABELME_VERSION,
                "flags": {r.label: True for r in image.records if r.type is RecordType.TAG},
                "shapes": [shape for record in image.records for shape in _make_shapes(record)],
                "imagePath": Path(os.path.relpath(media_path, path.parent)).as_posix(),
                "imageData": None,
                "imageHeight": height,
                "imageWidth": width,
            }
            path.write_text(json.dumps(data), encoding="utf-8")

    def read(self, context: DatasetContext) -> Iterator[ImageRecord]:
        for image, path in context.iter_annotation_files(".json"):
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or "shapes" not in data:
                raise ValueError(f"'{path.name}' is not a LabelMe file")
            if context.images is None:
                name, image.ext = split_file_name(PurePosixPath(data["imagePath"]).name)
                image.id = (PurePosixPath(image.id).parent / name).as_posix()
            image.size = int(data["imageHeight"]), int(data["imageWidth"])
            image.records = [
                Record(type=RecordType.TAG, label=name)
                for name, is_set in (data.get("flags") or {}).items()
                if is_set
            ]
            image.records += [_parse_shape(shape, image.size) for shape in data["shapes"]]
            yield image
