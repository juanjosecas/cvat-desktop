# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

from __future__ import annotations

import json
import re
import struct
import zipfile
from collections import Counter
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np

from .file_format import UNKNOWN_LABEL, DatasetContext, FileFormat, register
from .geometry import Ring, rotate
from .records import ImageRecord, Record, RecordType, area_from_parts

if TYPE_CHECKING:
    from roifile import ImagejRoi

_ROI_SET_SUFFIX = ".roi.zip"
_THIRD_PARTY_SUFFIXES = ("_roiset.zip", "_rois.zip", ".zip", ".roi")

# The name of the ROI property with the record fields that have no counterparts in ImageJ
_PROPERTY = "cvat"
_PROPERTY_FIELDS = ("label", "group", "z_order", "occluded", "track_id", "keyframe", "attributes")

# ROI Manager names unnamed ROIs by their position, e.g. 0012-0345
_DEFAULT_NAME = re.compile(r"\d{4,}(-\d{4,})+")
_NAME_NUMBER = re.compile(r"[-_ #]\d+$")

# Java shape path segments, see java.awt.geom.PathIterator
_SEGMENT_MOVE, _SEGMENT_LINE, _SEGMENT_CLOSE = 0, 1, 4


def _make_path(rings: Iterable[Ring]) -> np.ndarray:
    path: list[float] = []
    for ring in rings:
        for index, (x, y) in enumerate(ring.tolist()):
            path.extend((_SEGMENT_LINE if index else _SEGMENT_MOVE, x, y))
        path.append(_SEGMENT_CLOSE)
    return np.array(path, dtype=np.float32)


def _make_box(record: Record) -> ImagejRoi:
    from roifile import ROI_OPTIONS, ROI_SUBTYPE, ROI_TYPE, ImagejRoi

    x1, y1, x2, y2 = record.points
    width, height = x2 - x1, y2 - y1
    is_ellipse = record.type is RecordType.ELLIPSE
    if not record.rotation:
        return ImagejRoi(
            roitype=ROI_TYPE.OVAL if is_ellipse else ROI_TYPE.RECT,
            options=ROI_OPTIONS.SUB_PIXEL_RESOLUTION,
            left=int(x1),
            top=int(y1),
            right=int(np.ceil(x2)),
            bottom=int(np.ceil(y2)),
            xd=x1,
            yd=y1,
            widthd=width,
            heightd=height,
        )

    # Both shapes are defined by an axis. A rectangle also stores the length of the other side,
    # and an ellipse stores the ratio of the axes, where the main one is the longest.
    center = ((x1 + x2) / 2, (y1 + y2) / 2)
    is_vertical = is_ellipse and height > width
    axis = [(center[0], y1), (center[0], y2)] if is_vertical else [(x1, center[1]), (x2, center[1])]
    axis = rotate(np.array(axis), record.rotation, center)

    roi = ImagejRoi.frompoints(record.rings()[0][0].astype(np.float32))
    roi.subtype = ROI_SUBTYPE.ELLIPSE if is_ellipse else ROI_SUBTYPE.ROTATED_RECT
    (roi.x1, roi.y1), (roi.x2, roi.y2) = axis.tolist()
    size = min(width, height) / max(width, height) if is_ellipse else height
    # ImageJ reuses the bytes of 3 other fields for this number
    (
        roi.arrow_style_or_aspect_ratio,
        roi.arrow_head_size,
        roi.rounded_rect_arc_size,
    ) = struct.unpack(">BBh", struct.pack(">f", size))
    return roi


def _parse_box(roi: ImagejRoi) -> tuple[list[float], float]:
    from roifile import ROI_SUBTYPE

    (size,) = struct.unpack(
        ">f",
        struct.pack(
            ">BBh",
            roi.arrow_style_or_aspect_ratio,
            roi.arrow_head_size,
            roi.rounded_rect_arc_size,
        ),
    )
    axis = np.array([(roi.x1, roi.y1), (roi.x2, roi.y2)], dtype=float)
    center = axis.mean(axis=0)
    dx, dy = axis[1] - axis[0]
    length = np.hypot(dx, dy)
    other = size * length if roi.subtype is ROI_SUBTYPE.ELLIPSE else size
    half = np.array([length, other]) / 2
    points = [float(v) for v in (*(center - half), *(center + half))]
    return points, float(np.degrees(np.arctan2(dy, dx)) % 360)


def _make_roi(record: Record) -> ImagejRoi | None:
    from roifile import ROI_TYPE, ImagejRoi

    match record.type:
        case RecordType.RECTANGLE | RecordType.ELLIPSE:
            return _make_box(record)
        case RecordType.MASK if record.mask.any():
            path = _make_path(ring for part in record.rings() for ring in part)
            left, top, right, bottom = map(int, record.bounds())
            return ImagejRoi(
                roitype=ROI_TYPE.RECT,
                left=left,
                top=top,
                right=right,
                bottom=bottom,
                multi_coordinates=path,
                shape_roi_size=len(path),
            )
        case RecordType.POLYGON:
            roi_type = ROI_TYPE.POLYGON
        case RecordType.POLYLINE:
            roi_type = ROI_TYPE.POLYLINE
        case RecordType.POINTS:
            roi_type = ROI_TYPE.POINT
        case _:
            return None

    roi = ImagejRoi.frompoints(np.reshape(record.points, (-1, 2)).astype(np.float32))
    roi.roitype = roi_type
    return roi


def _parse_label(name: str) -> str:
    if not name or _DEFAULT_NAME.fullmatch(name):
        return UNKNOWN_LABEL
    return _NAME_NUMBER.sub("", name)


def _parse_roi(roi: ImagejRoi, file_name: str, size: tuple[int, int] | None) -> Record:
    from roifile import ROI_SUBTYPE, ROI_TYPE

    fields: dict[str, Any]
    if data := roi.properties.get(_PROPERTY):
        fields = json.loads(data)
    else:
        fields = {
            "label": _parse_label(roi.name or Path(file_name).stem),
            "group": roi.group,
            "attributes": {"text": roi.text} if roi.text else {},
        }

    if roi.composite:
        rings = [
            ring[:-1] if (ring[0] == ring[-1]).all() else ring
            for ring in roi.coordinates(multi=True)
        ]
        return area_from_parts([rings], size, source_type=RecordType.MASK, **fields)

    match roi.roitype:
        case ROI_TYPE.RECT | ROI_TYPE.OVAL as roi_type:
            if roi.subpixelrect:
                points = [roi.xd, roi.yd, roi.xd + roi.widthd, roi.yd + roi.heightd]
            else:
                points = [roi.left, roi.top, roi.right, roi.bottom]
            return Record(
                type=RecordType.RECTANGLE if roi_type is ROI_TYPE.RECT else RecordType.ELLIPSE,
                points=[float(v) for v in points],
                **fields,
            )
        case ROI_TYPE.FREEHAND if roi.subtype in (ROI_SUBTYPE.ELLIPSE, ROI_SUBTYPE.ROTATED_RECT):
            points, rotation = _parse_box(roi)
            is_ellipse = roi.subtype is ROI_SUBTYPE.ELLIPSE
            return Record(
                type=RecordType.ELLIPSE if is_ellipse else RecordType.RECTANGLE,
                points=points,
                rotation=rotation,
                **fields,
            )
        case ROI_TYPE.POLYGON | ROI_TYPE.FREEHAND | ROI_TYPE.TRACED:
            record_type = RecordType.POLYGON
        case ROI_TYPE.POLYLINE | ROI_TYPE.FREELINE | ROI_TYPE.ANGLE | ROI_TYPE.LINE:
            record_type = RecordType.POLYLINE
        case ROI_TYPE.POINT:
            record_type = RecordType.POINTS
        case other:
            raise ValueError(f"{file_name}: ImageJ ROIs of type {other.name} are not supported")
    return Record(
        type=record_type,
        points=np.asarray(roi.coordinates(), dtype=float).reshape(-1).tolist(),
        **fields,
    )


@register
class ImageJRoi(FileFormat):
    """One ROI set per image, readable with ROI Manager in ImageJ and Fiji"""

    NAME = "ImageJ ROI"
    DETECT_SUFFIXES = (".roi", ".zip")
    PACKAGE = "roifile"

    def write(self, images: Iterable[ImageRecord], context: DatasetContext) -> None:
        for image in images:
            numbers: Counter[str] = Counter()
            with zipfile.ZipFile(context.annotation_path(image, _ROI_SET_SUFFIX), "w") as archive:
                for record in image.records:
                    roi = _make_roi(record)
                    if roi is None:
                        continue
                    numbers[record.label] += 1
                    roi.name = f"{record.label}#{numbers[record.label]}"
                    roi.properties = {
                        _PROPERTY: json.dumps({k: getattr(record, k) for k in _PROPERTY_FIELDS})
                    }
                    archive.writestr(roi.name.replace("/", "_") + ".roi", roi.tobytes())

    def read(self, context: DatasetContext) -> Iterator[ImageRecord]:
        from roifile import ImagejRoi

        for image, path in context.iter_annotation_files(_ROI_SET_SUFFIX, *_THIRD_PARTY_SUFFIXES):
            if path.suffix.lower() == ".roi":
                files = {path.name: path.read_bytes()}
            else:
                with zipfile.ZipFile(path) as archive:
                    files = {
                        name: archive.read(name)
                        for name in archive.namelist()
                        if name.lower().endswith(".roi")
                    }
            image.records = [
                _parse_roi(ImagejRoi.frombytes(data), name, image.size)
                for name, data in files.items()
            ]
            yield image
