# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

"""
A flat representation of annotations for the file formats that have no Datumaro plugin.
Labels are referenced by name, all coordinates are absolute, in pixels,
and the origin is the top left corner of the top left pixel.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from enum import StrEnum
from typing import Any

import datumaro as dm
import numpy as np
from attrs import define, evolve, field
from pycocotools import mask as mask_utils

from .geometry import (
    Ring,
    ellipse_to_ring,
    is_rectangle,
    mask_to_polygons,
    rectangle_to_ring,
    ring_to_ellipse,
    ring_to_rotated_rectangle,
    rings_extent,
    rings_to_mask,
)


class RecordType(StrEnum):
    TAG = "tag"
    RECTANGLE = "rectangle"
    ELLIPSE = "ellipse"
    POLYGON = "polygon"
    POLYLINE = "polyline"
    POINTS = "points"
    MASK = "mask"
    SKELETON = "skeleton"


AREA_TYPES = frozenset(
    {RecordType.RECTANGLE, RecordType.ELLIPSE, RecordType.POLYGON, RecordType.MASK}
)

_SIMPLE_SHAPES = {
    dm.AnnotationType.bbox: RecordType.RECTANGLE,
    dm.AnnotationType.ellipse: RecordType.ELLIPSE,
    dm.AnnotationType.polygon: RecordType.POLYGON,
    dm.AnnotationType.polyline: RecordType.POLYLINE,
    dm.AnnotationType.points: RecordType.POINTS,
}

# Datumaro attributes that are fields of a record
_FIELD_ATTRIBUTES = ("occluded", "rotation", "track_id", "keyframe")


@define(kw_only=True)
class Record:
    type: RecordType
    label: str
    points: list[float] = field(factory=list)
    """
    Rectangles and ellipses: the corners x1, y1, x2, y2 of the box before the rotation.
    Polygons, polylines and points: x1, y1, x2, y2, ...
    """
    rotation: float = 0
    """Clockwise, in degrees, around the center"""
    mask: np.ndarray | None = field(default=None, eq=False)
    """The boolean mask of the whole image"""
    outside: bool = False
    """The skeleton point is absent"""
    occluded: bool = False
    group: int = 0
    z_order: int = 0
    track_id: int | None = None
    keyframe: bool = True
    attributes: dict[str, Any] = field(factory=dict)
    elements: list[Record] = field(factory=list)

    def rings(self) -> list[list[Ring]]:
        """The borders of an area: for each part, its outer ring followed by the holes"""
        match self.type:
            case RecordType.RECTANGLE:
                return [[rectangle_to_ring(self.points, self.rotation)]]
            case RecordType.ELLIPSE:
                return [[ellipse_to_ring(self.points, self.rotation)]]
            case RecordType.POLYGON:
                return [[np.reshape(self.points, (-1, 2))]]
            case RecordType.MASK:
                return mask_to_polygons(self.mask)
        raise ValueError(f"{self.type} has no area")

    def to_mask(self, height: int, width: int) -> np.ndarray:
        if self.type is RecordType.MASK:
            return self.mask
        return rings_to_mask((ring for part in self.rings() for ring in part), height, width)

    def bounds(self) -> tuple[float, float, float, float]:
        """The enclosing axis-aligned box as x1, y1, x2, y2"""
        match self.type:
            case RecordType.MASK:
                rows = np.flatnonzero(self.mask.any(axis=1))
                columns = np.flatnonzero(self.mask.any(axis=0))
                return (
                    float(columns[0]),
                    float(rows[0]),
                    float(columns[-1] + 1),
                    float(rows[-1] + 1),
                )
            case RecordType.RECTANGLE | RecordType.ELLIPSE if not self.rotation:
                x1, y1, x2, y2 = self.points
                return x1, y1, x2, y2
            case RecordType.RECTANGLE | RecordType.ELLIPSE:
                vertices = self.rings()[0][0]
            case RecordType.SKELETON:
                vertices = np.reshape([e.points for e in self.elements if not e.outside], (-1, 2))
            case _:
                vertices = np.reshape(self.points, (-1, 2))
        return (*vertices.min(axis=0).tolist(), *vertices.max(axis=0).tolist())

    def to_polygons(self) -> list[Record]:
        """Split an area into polygons, one for each connected part. The holes get filled."""
        return [
            self.replace(
                type=RecordType.POLYGON, points=part[0].reshape(-1).tolist(), mask=None, rotation=0
            )
            for part in self.rings()
        ]

    def replace(self, **changes: Any) -> Record:
        return evolve(self, **changes)

    def to_json(self) -> dict[str, Any]:
        """Convert to a JSON object without the default values, except for the keyframe flag"""
        result: dict[str, Any] = {"type": self.type.value, "label": self.label}
        if self.type is RecordType.MASK:
            rle = mask_utils.encode(np.asfortranarray(self.mask.astype(np.uint8)))
            result["rle"] = {"size": rle["size"], "counts": rle["counts"].decode("ascii")}
        elif self.type is RecordType.SKELETON:
            result["elements"] = [element.to_json() for element in self.elements]
        elif self.type is not RecordType.TAG:
            result["points"] = list(self.points)
        for name in ("rotation", "outside", "occluded", "group", "z_order", "attributes"):
            if value := getattr(self, name):
                result[name] = value
        if self.track_id is not None:
            result["track_id"] = self.track_id
            result["keyframe"] = self.keyframe
        return result

    @classmethod
    def from_json(cls, data: Mapping[str, Any]) -> Record:
        fields = dict(data)
        if rle := fields.pop("rle", None):
            fields["mask"] = decode_rle(rle)
        fields["elements"] = [cls.from_json(element) for element in fields.get("elements", [])]
        fields["type"] = RecordType(fields["type"])
        return cls(**fields)


@define(kw_only=True)
class ImageRecord:
    id: str
    """The path of the image inside of the subset, without the extension"""
    ext: str = ""
    subset: str = dm.DEFAULT_SUBSET_NAME
    size: tuple[int, int] | None = None
    """Height, width"""
    frame: int | None = None
    records: list[Record] = field(factory=list)

    @property
    def file_name(self) -> str:
        return self.id + self.ext

    def require_size(self) -> tuple[int, int]:
        if self.size is None:
            raise ValueError(
                f"The size of the image '{self.id}' is unknown. Add the images to the dataset."
            )
        return self.size


def decode_rle(rle: Mapping[str, Any]) -> np.ndarray:
    """Decode a COCO RLE, compressed or not"""
    if isinstance(rle["counts"], list):
        rle = mask_utils.frPyObjects(rle, *rle["size"])
    return mask_utils.decode(rle).astype(bool)


def area_from_parts(
    parts: Sequence[Sequence[Ring]],
    size: tuple[int, int] | None,
    *,
    source_type: RecordType | None = None,
    **fields: Any,
) -> Record:
    """
    Make a polygon, or a mask if there are holes or several parts,
    because polygons in CVAT consist of one ring.
    The original type is restored, if it is known and the contours still have such a shape.
    """
    rings = [np.asarray(ring, dtype=float) for part in parts for ring in part]
    if not rings:
        raise ValueError("The area has no contours")
    if len(rings) == 1 and source_type is not RecordType.MASK:
        fitted = None
        if source_type is RecordType.RECTANGLE and is_rectangle(rings[0]):
            fitted = ring_to_rotated_rectangle(rings[0])
        elif source_type is RecordType.ELLIPSE:
            fitted = ring_to_ellipse(rings[0])
        if fitted:
            return Record(type=source_type, points=fitted[0], rotation=fitted[1], **fields)
        return Record(type=RecordType.POLYGON, points=rings[0].reshape(-1).tolist(), **fields)
    return Record(
        type=RecordType.MASK, mask=rings_to_mask(rings, *(size or rings_extent(rings))), **fields
    )


def annotation_to_record(annotation: dm.Annotation, labels: dm.LabelCategories) -> Record:
    attributes = dict(annotation.attributes)
    special = {name: attributes.pop(name, None) for name in _FIELD_ATTRIBUTES}
    if annotation.label is None:
        raise ValueError("The annotation has no label")
    keyframe = special["keyframe"]
    record = Record(
        type=RecordType.TAG,
        label=labels[annotation.label].name,
        occluded=bool(special["occluded"]),
        rotation=float(special["rotation"] or 0),
        # Some of the Datumaro formats read it as text
        track_id=None if special["track_id"] is None else int(special["track_id"]),
        keyframe=True if keyframe is None else bool(keyframe),
        group=annotation.group,
        z_order=getattr(annotation, "z_order", 0),
        attributes=attributes,
    )

    if annotation.type == dm.AnnotationType.label:
        pass
    elif annotation.type == dm.AnnotationType.mask:
        record.type = RecordType.MASK
        record.mask = np.asarray(annotation.image, dtype=bool)
    elif annotation.type == dm.AnnotationType.skeleton:
        record.type = RecordType.SKELETON
        for element in annotation.elements:
            element_record = annotation_to_record(element, labels)
            element_record.outside = element.visibility[0] == dm.Points.Visibility.absent
            element_record.occluded = element.visibility[0] == dm.Points.Visibility.hidden
            record.elements.append(element_record)
    elif annotation.type in _SIMPLE_SHAPES:
        record.type = _SIMPLE_SHAPES[annotation.type]
        record.points = [float(v) for v in annotation.points]
    else:
        raise ValueError(f"Annotations of type '{annotation.type.name}' are not supported")
    return record


def record_to_annotation(
    record: Record, labels: dm.LabelCategories, parent: str = ""
) -> dm.Annotation:
    label, _ = labels.find(record.label, parent)
    attributes = dict(record.attributes)
    if record.track_id is not None:
        attributes.update(track_id=record.track_id, keyframe=record.keyframe)
    fields: dict[str, Any] = {
        "label": label,
        "attributes": attributes,
        "group": record.group,
    }
    if record.type is RecordType.TAG:
        return dm.Label(**fields)

    fields["z_order"] = record.z_order
    if parent:
        visibility = dm.Points.Visibility
        return dm.Points(
            record.points,
            [
                (
                    visibility.absent
                    if record.outside
                    else visibility.hidden if record.occluded else visibility.visible
                )
            ],
            **fields,
        )

    attributes["occluded"] = record.occluded
    match record.type:
        case RecordType.RECTANGLE:
            attributes["rotation"] = record.rotation
            x1, y1, x2, y2 = record.points
            return dm.Bbox(x1, y1, x2 - x1, y2 - y1, **fields)
        case RecordType.ELLIPSE:
            attributes["rotation"] = record.rotation
            return dm.Ellipse(*record.points, **fields)
        case RecordType.POLYGON:
            return dm.Polygon(record.points, **fields)
        case RecordType.POLYLINE:
            return dm.PolyLine(record.points, **fields)
        case RecordType.POINTS:
            return dm.Points(record.points, **fields)
        case RecordType.MASK:
            return dm.RleMask(
                mask_utils.encode(np.asfortranarray(record.mask.astype(np.uint8))), **fields
            )
        case RecordType.SKELETON:
            return dm.Skeleton(
                [record_to_annotation(e, labels, parent=record.label) for e in record.elements],
                **fields,
            )
    raise ValueError(f"Unexpected record type {record.type}")
