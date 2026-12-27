# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

import base64
import json
import zlib
from collections.abc import Iterable, Iterator, Sequence
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from cvat.apps.engine.label_colors import get_label_color

from .file_format import MANIFEST_NAME, DatasetContext, FileFormat, register, split_file_name
from .records import ImageRecord, Record, RecordType, area_from_parts

_META_FILE = "meta.json"
_IMAGES_DIR = "img"
_ANNOTATIONS_DIR = "ann"


def _encode_bitmap(mask: np.ndarray) -> str:
    # The mask is in the transparency
    image = np.repeat(mask[..., np.newaxis].astype(np.uint8) * 255, 4, axis=2)
    _, data = cv2.imencode(".png", image)
    return base64.b64encode(zlib.compress(data.tobytes())).decode("ascii")


def _decode_bitmap(bitmap: dict[str, Any], size: tuple[int, int]) -> np.ndarray:
    data = np.frombuffer(zlib.decompress(base64.b64decode(bitmap["data"])), np.uint8)
    crop = cv2.imdecode(data, cv2.IMREAD_UNCHANGED)
    if crop.ndim == 3:
        crop = crop[..., -1 if crop.shape[2] == 4 else 0]
    left, top = bitmap["origin"]
    mask = np.zeros(size, dtype=bool)
    target = mask[top : top + crop.shape[0], left : left + crop.shape[1]]
    target[:] = crop[: target.shape[0], : target.shape[1]] > 0
    return mask


def _make_objects(record: Record) -> list[dict[str, Any]]:
    geometry: dict[str, Any]
    exterior = np.reshape(record.points, (-1, 2)).tolist()
    match record.type:
        case RecordType.RECTANGLE if not record.rotation:
            kind = "rectangle"
        case RecordType.RECTANGLE | RecordType.ELLIPSE:
            return [o for polygon in record.to_polygons() for o in _make_objects(polygon)]
        case RecordType.POLYGON:
            kind = "polygon"
        case RecordType.POLYLINE:
            kind = "line"
        case RecordType.POINTS:
            kind = "point"
        case RecordType.MASK if record.mask.any():
            kind = "bitmap"
        case _:
            return []

    if kind == "bitmap":
        x1, y1, x2, y2 = map(int, record.bounds())
        crop = record.mask[y1:y2, x1:x2]
        geometry = {"bitmap": {"data": _encode_bitmap(crop), "origin": [x1, y1]}}
    else:
        parts = [[point] for point in exterior] if kind == "point" else [exterior]
        return [
            _make_object(record, kind, {"points": {"exterior": part, "interior": []}})
            for part in parts
        ]
    return [_make_object(record, kind, geometry)]


def _make_object(record: Record, kind: str, geometry: dict[str, Any]) -> dict[str, Any]:
    return {
        "classTitle": record.label,
        "description": "",
        "geometryType": kind,
        "tags": [
            {"name": name, "value": value if isinstance(value, int | float) else str(value)}
            for name, value in record.attributes.items()
            if not isinstance(value, bool)
        ]
        + [
            {"name": name, "value": str(value).lower()}
            for name, value in record.attributes.items()
            if isinstance(value, bool)
        ],
        **geometry,
    }


def _parse_object(data: dict[str, Any], size: tuple[int, int]) -> Record:
    fields = {
        "label": data["classTitle"],
        "attributes": {tag["name"]: _parse_tag_value(tag) for tag in data.get("tags") or []},
    }
    kind = data["geometryType"]
    if kind == "bitmap":
        return Record(type=RecordType.MASK, mask=_decode_bitmap(data["bitmap"], size), **fields)

    if kind not in ("rectangle", "polygon", "line", "point"):
        raise ValueError(f"Supervisely geometry '{kind}' is not supported")
    exterior = [float(v) for point in data["points"]["exterior"] for v in point]
    match kind:
        case "rectangle":
            (x1, x2), (y1, y2) = sorted(exterior[::2]), sorted(exterior[1::2])
            return Record(type=RecordType.RECTANGLE, points=[x1, y1, x2, y2], **fields)
        case "polygon":
            rings = [data["points"]["exterior"], *data["points"].get("interior", [])]
            return area_from_parts([[np.array(ring) for ring in rings]], size, **fields)
        case "line":
            return Record(type=RecordType.POLYLINE, points=exterior, **fields)
    return Record(type=RecordType.POINTS, points=exterior, **fields)


def _parse_tag_value(tag: dict[str, Any]) -> Any:
    value = tag.get("value")
    if value in ("true", "false"):
        return value == "true"
    # A tag without a value only marks the object
    return True if value is None else value


@register
class Supervisely(FileFormat):
    """A project of images. Subsets are datasets, and attributes are tags."""

    NAME = "Supervisely"

    def detect(self, paths: Sequence[Path]) -> bool:
        return any(path.name == _META_FILE for path in paths) and any(
            _ANNOTATIONS_DIR in path.parts for path in paths
        )

    def media_path(self, image: ImageRecord) -> str:
        return f"{image.subset}/{_IMAGES_DIR}/{image.file_name}"

    def write(self, images: Iterable[ImageRecord], context: DatasetContext) -> None:
        tag_types: dict[str, str] = {}
        for image in images:
            height, width = image.require_size()
            objects = [data for record in image.records for data in _make_objects(record)]
            image_tags = [
                {"name": record.label, "value": None}
                for record in image.records
                if record.type is RecordType.TAG
            ]
            tag_types.update({tag["name"]: "none" for tag in image_tags})
            for data in objects:
                for tag in data["tags"]:
                    is_text = isinstance(tag["value"], str) or (
                        tag_types.get(tag["name"]) == "any_string"
                    )
                    tag_types[tag["name"]] = "any_string" if is_text else "any_number"
            path = context.resolve(image.subset, _ANNOTATIONS_DIR, f"{image.file_name}.json")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                json.dumps(
                    {
                        "description": "",
                        "tags": image_tags,
                        "size": {"height": height, "width": width},
                        "objects": objects,
                    }
                ),
                encoding="utf-8",
            )

        colors: list[str] = []
        for name in (*context.label_names, *tag_types):
            colors.append(get_label_color(name, colors))
        label_count = len(context.label_names)
        meta = {
            "classes": [
                {"title": name, "shape": "any", "color": color, "geometry_config": {}}
                for name, color in zip(context.label_names, colors)
            ],
            "tags": [
                {"name": name, "value_type": value_type, "color": color}
                for (name, value_type), color in zip(tag_types.items(), colors[label_count:])
            ],
            "projectType": "images",
        }
        (context.directory / _META_FILE).write_text(json.dumps(meta), encoding="utf-8")

    def read(self, context: DatasetContext) -> Iterator[ImageRecord]:
        for path in sorted(context.directory.rglob(f"{_ANNOTATIONS_DIR}/**/*.json")):
            if path.name == MANIFEST_NAME:
                continue
            directories = path.relative_to(context.directory).parts
            index = directories.index(_ANNOTATIONS_DIR)
            file_name = "/".join(directories[index + 1 :])[: -len(".json")]
            image_id, ext = split_file_name(file_name)
            data = json.loads(path.read_text(encoding="utf-8"))
            size = data["size"]["height"], data["size"]["width"]
            yield ImageRecord(
                id=image_id,
                ext=ext,
                subset=directories[index - 1] if index else ImageRecord(id="").subset,
                size=size,
                records=[
                    *(Record(type=RecordType.TAG, label=tag["name"]) for tag in data["tags"]),
                    *(_parse_object(obj, size) for obj in data["objects"]),
                ],
            )
