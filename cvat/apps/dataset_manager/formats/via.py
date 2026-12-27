# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

import json
import math
from collections.abc import Iterable, Iterator, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from .file_format import (
    MANIFEST_NAME,
    UNKNOWN_LABEL,
    DatasetContext,
    FileFormat,
    convert_attribute,
    find_first_json,
    register,
    split_file_name,
)
from .records import AREA_TYPES, ImageRecord, Record, RecordType

_PROJECT_FILE = "via_project.json"
_LABEL_ATTRIBUTE = "label"
_LABEL_ALIASES = (_LABEL_ATTRIBUTE, "class", "class_name", "category", "type", "name")
_TAG_ATTRIBUTE = "tags"
_TAG_SEPARATOR = ", "


def _make_shapes(record: Record) -> list[dict[str, Any]]:
    points = record.points
    match record.type:
        case RecordType.RECTANGLE if not record.rotation:
            x1, y1, x2, y2 = points
            return [{"name": "rect", "x": x1, "y": y1, "width": x2 - x1, "height": y2 - y1}]
        case RecordType.ELLIPSE:
            x1, y1, x2, y2 = points
            return [
                {
                    "name": "ellipse",
                    "cx": (x1 + x2) / 2,
                    "cy": (y1 + y2) / 2,
                    "rx": (x2 - x1) / 2,
                    "ry": (y2 - y1) / 2,
                    "theta": math.radians(record.rotation),
                }
            ]
        case RecordType.POLYGON | RecordType.POLYLINE:
            return [
                {
                    "name": record.type.value,
                    "all_points_x": points[::2],
                    "all_points_y": points[1::2],
                }
            ]
        case RecordType.POINTS:
            return [{"name": "point", "cx": x, "cy": y} for x, y in np.reshape(points, (-1, 2))]
        case area if area in AREA_TYPES:
            return [s for polygon in record.to_polygons() for s in _make_shapes(polygon)]
    return []


def _parse_shape(shape: dict[str, Any], **fields: Any) -> Record:
    rotation = 0.0
    match shape["name"]:
        case "rect":
            record_type = RecordType.RECTANGLE
            x, y = shape["x"], shape["y"]
            points = [x, y, x + shape["width"], y + shape["height"]]
        case "circle" | "ellipse" as kind:
            record_type = RecordType.ELLIPSE
            rx, ry = (shape["r"],) * 2 if kind == "circle" else (shape["rx"], shape["ry"])
            points = [shape["cx"] - rx, shape["cy"] - ry, shape["cx"] + rx, shape["cy"] + ry]
            rotation = math.degrees(shape.get("theta", 0))
        case "polygon" | "polyline" as kind:
            record_type = RecordType(kind)
            points = np.stack([shape["all_points_x"], shape["all_points_y"]], axis=1).reshape(-1)
        case "point":
            record_type = RecordType.POINTS
            points = [shape["cx"], shape["cy"]]
        case kind:
            raise ValueError(f"VIA shape '{kind}' is not supported")
    return Record(type=record_type, points=[float(v) for v in points], rotation=rotation, **fields)


def _parse_region(region: dict[str, Any]) -> Record:
    attributes = dict(region["region_attributes"])
    label_name = next((name for name in _LABEL_ALIASES if attributes.get(name)), None)
    label = attributes.pop(label_name) if label_name else UNKNOWN_LABEL
    return _parse_shape(
        region["shape_attributes"],
        label=str(label),
        attributes={name: convert_attribute(value) for name, value in attributes.items()},
    )


@register
class VggImageAnnotator(FileFormat):
    """A VIA 2 project. Classes are stored in the region attribute "label"."""

    NAME = "VGG Image Annotator"
    FILE_EXT = "JSON"

    def detect(self, paths: Sequence[Path]) -> bool:
        data = find_first_json(paths)
        if not isinstance(data, dict) or not data:
            return False
        entry = next(iter(data.values()))
        return "_via_img_metadata" in data or (isinstance(entry, dict) and "regions" in entry)

    def write(self, images: Iterable[ImageRecord], context: DatasetContext) -> None:
        metadata = {}
        for image in images:
            regions = [
                {
                    "shape_attributes": shape,
                    "region_attributes": {
                        **{name: str(value) for name, value in record.attributes.items()},
                        _LABEL_ATTRIBUTE: record.label,
                    },
                }
                for record in image.records
                for shape in _make_shapes(record)
            ]
            tags = [record.label for record in image.records if record.type is RecordType.TAG]
            file_name = self.media_path(image)
            media_path = context.directory / file_name
            size = media_path.stat().st_size if media_path.is_file() else -1
            metadata[f"{file_name}{size}"] = {
                "filename": file_name,
                "size": size,
                "regions": regions,
                "file_attributes": {_TAG_ATTRIBUTE: _TAG_SEPARATOR.join(tags)} if tags else {},
            }

        project = {
            "_via_settings": {
                "ui": {},
                "core": {"buffer_size": 18, "filepath": {}, "default_filepath": ""},
                "project": {"name": "CVAT"},
            },
            "_via_img_metadata": metadata,
            "_via_attributes": {
                "region": {
                    _LABEL_ATTRIBUTE: {
                        "type": "dropdown",
                        "description": "",
                        "options": dict.fromkeys(context.label_names, ""),
                        "default_options": {},
                    }
                },
                "file": {},
            },
            "_via_data_format_version": "2.0.10",
            "_via_image_id_list": list(metadata),
        }
        (context.directory / _PROJECT_FILE).write_text(json.dumps(project), encoding="utf-8")

    def read(self, context: DatasetContext) -> Iterator[ImageRecord]:
        images = {f"images/{image.subset}/{image.id}": image for image in context.images or []}
        for path in sorted(context.directory.rglob("*.json")):
            if path.name == MANIFEST_NAME:
                continue
            data = json.loads(path.read_text(encoding="utf-8"))
            # An annotation export of VIA only consists of the image metadata
            for entry in data.get("_via_img_metadata", data).values():
                image_id, ext = split_file_name(entry["filename"])
                image = images.get(image_id) or ImageRecord(id=image_id, ext=ext)
                regions = entry["regions"]
                # VIA 1 stores the regions in an object
                for region in regions.values() if isinstance(regions, dict) else regions:
                    image.records.append(_parse_region(region))
                tags = (entry.get("file_attributes") or {}).get(_TAG_ATTRIBUTE)
                if isinstance(tags, str):
                    image.records += [
                        Record(type=RecordType.TAG, label=label)
                        for label in filter(None, tags.split(_TAG_SEPARATOR))
                    ]
                yield context.fill_size(image)
