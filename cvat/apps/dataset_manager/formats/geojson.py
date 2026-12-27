# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

import json
import uuid
from collections.abc import Iterable, Iterator
from typing import Any

import numpy as np

from .file_format import UNKNOWN_LABEL, DatasetContext, FileFormat, convert_attribute, register
from .geometry import Ring, is_rectangle
from .records import AREA_TYPES, ImageRecord, Record, RecordType, area_from_parts

# QuPath keeps the text values in "metadata" of an object, but ignores unknown properties.
# These keys restore what GeoJSON geometry cannot express.
_TYPE_KEY = "cvat_type"
_FIELD_KEYS = {
    "cvat_group": "group",
    "cvat_track_id": "track_id",
    "cvat_z_order": "z_order",
}
_FLAG_KEYS = {"cvat_occluded": "occluded", "cvat_keyframe": "keyframe"}


def _close(ring: Ring) -> list[list[float]]:
    return [*ring.tolist(), ring[0].tolist()]


def _open(ring: list[list[float]]) -> Ring:
    points = np.asarray(ring, dtype=float)[:, :2]
    return points[:-1] if len(points) > 1 and (points[0] == points[-1]).all() else points


def _make_geometry(record: Record) -> dict[str, Any] | None:
    if record.type in AREA_TYPES:
        parts = [[_close(ring) for ring in part] for part in record.rings()]
        if len(parts) == 1:
            return {"type": "Polygon", "coordinates": parts[0]}
        return {"type": "MultiPolygon", "coordinates": parts} if parts else None
    if record.type in (RecordType.POLYLINE, RecordType.POINTS):
        return {
            "type": "LineString" if record.type is RecordType.POLYLINE else "MultiPoint",
            "coordinates": np.reshape(record.points, (-1, 2)).tolist(),
        }
    return None


def _make_feature(record: Record) -> dict[str, Any] | None:
    geometry = _make_geometry(record)
    if geometry is None:
        return None

    metadata = {name: str(value) for name, value in record.attributes.items()}
    metadata[_TYPE_KEY] = record.type.value
    for key, name in _FIELD_KEYS.items():
        if value := getattr(record, name):
            metadata[key] = str(value)
    if record.track_id is not None:
        metadata.update(cvat_track_id=str(record.track_id), cvat_keyframe=str(record.keyframe))
    if record.occluded:
        metadata["cvat_occluded"] = str(True)
    return {
        "type": "Feature",
        "id": str(uuid.uuid4()),
        "geometry": geometry,
        "properties": {
            "objectType": "annotation",
            "classification": {"name": record.label},
            "metadata": metadata,
        },
    }


def _parse_label(properties: dict[str, Any]) -> str:
    classification = properties.get("classification") or {}
    if isinstance(classification, str):
        return classification
    # QuPath stores derived classes, such as "Tumor: Positive", as a list of names
    names = classification.get("names") or [classification.get("name")]
    return ": ".join(filter(None, names)) or str(properties.get("label") or UNKNOWN_LABEL)


def _parse_measurements(measurements: Any) -> dict[str, Any]:
    if isinstance(measurements, list):
        return {entry["name"]: entry["value"] for entry in measurements}
    return dict(measurements or {})


def _parse_feature(feature: dict[str, Any], size: tuple[int, int] | None) -> Iterator[Record]:
    properties = feature.get("properties") or {}
    metadata = dict(properties.get("metadata") or {})
    source_type = metadata.pop(_TYPE_KEY, None)
    fields: dict[str, Any] = {"label": _parse_label(properties)}
    for key, name in _FIELD_KEYS.items():
        if key in metadata:
            fields[name] = int(metadata.pop(key))
    for key, name in _FLAG_KEYS.items():
        if key in metadata:
            fields[name] = metadata.pop(key) == str(True)
    fields["attributes"] = {
        **_parse_measurements(properties.get("measurements")),
        **{name: convert_attribute(value) for name, value in metadata.items()},
    }

    geometry = feature["geometry"]
    coordinates = geometry.get("coordinates")
    match geometry["type"]:
        case "Polygon" | "MultiPolygon" as kind:
            parts = [
                [_open(ring) for ring in part]
                for part in ([coordinates] if kind == "Polygon" else coordinates)
            ]
            if source_type is None and len(parts) == len(parts[0]) == 1:
                # Rectangles from other applications are only recognizable by their shape
                source_type = "rectangle" if _is_upright_rectangle(parts[0][0]) else None
            yield area_from_parts(
                parts, size, source_type=source_type and RecordType(source_type), **fields
            )
        case "Point" | "MultiPoint" as kind:
            points = np.atleast_2d(np.asarray(coordinates, dtype=float))[:, :2]
            yield Record(type=RecordType.POINTS, points=points.reshape(-1).tolist(), **fields)
        case "LineString" | "MultiLineString" as kind:
            for line in [coordinates] if kind == "LineString" else coordinates:
                points = np.asarray(line, dtype=float)[:, :2]
                yield Record(type=RecordType.POLYLINE, points=points.reshape(-1).tolist(), **fields)
        case kind:
            raise ValueError(f"GeoJSON geometry '{kind}' is not supported")


def _is_upright_rectangle(ring: Ring) -> bool:
    return is_rectangle(ring) and len(np.unique(ring[:, 0])) == len(np.unique(ring[:, 1])) == 2


@register
class QuPathGeoJson(FileFormat):
    """One feature collection per image, readable with "Import objects from file" in QuPath"""

    NAME = "QuPath GeoJSON"
    DETECT_SUFFIXES = (".geojson",)
    FILE_EXT = "GEOJSON"

    def write(self, images: Iterable[ImageRecord], context: DatasetContext) -> None:
        for image in images:
            features = [_make_feature(record) for record in image.records]
            context.annotation_path(image, ".geojson").write_text(
                json.dumps(
                    {
                        "type": "FeatureCollection",
                        "features": [feature for feature in features if feature],
                    }
                ),
                encoding="utf-8",
            )

    def read(self, context: DatasetContext) -> Iterator[ImageRecord]:
        for image, path in context.iter_annotation_files(".geojson"):
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                data = data["features"] if data["type"] == "FeatureCollection" else [data]
            for feature in data:
                image.records.extend(_parse_feature(feature, image.size))
            yield image
