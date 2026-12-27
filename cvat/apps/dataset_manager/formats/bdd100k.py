# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

import json
from collections import defaultdict
from collections.abc import Iterable, Iterator, Sequence
from pathlib import Path, PurePosixPath
from typing import Any

import numpy as np

from .file_format import (
    MANIFEST_NAME,
    DatasetContext,
    FileFormat,
    find_first_json,
    register,
    split_file_name,
)
from .records import ImageRecord, Record, RecordType, decode_rle

_LABELS_DIR = "labels"
_SHAPE_ID_PREFIX = "shape-"


def _make_label(record: Record, shape_id: str) -> dict[str, Any] | None:
    label = {
        "id": shape_id if record.track_id is None else str(record.track_id),
        "category": record.label,
        "attributes": {**record.attributes, "occluded": record.occluded},
        "manualShape": record.keyframe,
    }
    match record.type:
        case RecordType.RECTANGLE if not record.rotation:
            label["box2d"] = dict(zip(("x1", "y1", "x2", "y2"), record.points))
        case RecordType.POLYGON | RecordType.POLYLINE | RecordType.RECTANGLE | RecordType.ELLIPSE:
            closed = record.type is not RecordType.POLYLINE
            points = record.rings()[0][0].tolist() if closed else None
            points = points or np.reshape(record.points, (-1, 2)).tolist()
            label["poly2d"] = [{"vertices": points, "types": "L" * len(points), "closed": closed}]
        case RecordType.MASK:
            label["rle"] = record.to_json()["rle"]
        case _:
            return None
    return label


def _parse_label(label: dict[str, Any]) -> Iterator[Record]:
    attributes = dict(label.get("attributes") or {})
    fields = {
        "label": label["category"],
        "occluded": bool(attributes.pop("occluded", False)),
        "attributes": attributes,
    }
    if box := label.get("box2d"):
        points = [float(box[name]) for name in ("x1", "y1", "x2", "y2")]
        yield Record(type=RecordType.RECTANGLE, points=points, **fields)
    if rle := label.get("rle"):
        yield Record(type=RecordType.MASK, mask=decode_rle(rle), **fields)
    for polygon in label.get("poly2d") or []:
        if "C" in polygon.get("types", ""):
            raise ValueError("BDD100K Bezier curves are not supported")
        yield Record(
            type=RecordType.POLYGON if polygon["closed"] else RecordType.POLYLINE,
            points=[float(v) for vertex in polygon["vertices"] for v in vertex],
            **fields,
        )


@register
class Bdd100k(FileFormat):
    """One list of frames per subset. The objects of a track have the same id in all the frames."""

    NAME = "BDD100K"

    def detect(self, paths: Sequence[Path]) -> bool:
        data = find_first_json(paths)
        frames = data.get("frames") if isinstance(data, dict) else data
        return (
            isinstance(frames, list)
            and bool(frames)
            and isinstance(frames[0], dict)
            and {"name", "labels"} <= frames[0].keys()
        )

    def write(self, images: Iterable[ImageRecord], context: DatasetContext) -> None:
        subsets = defaultdict(list)
        count = 0
        for image in images:
            labels = []
            for record in image.records:
                count += 1
                if label := _make_label(record, f"{_SHAPE_ID_PREFIX}{count}"):
                    labels.append(label)
            subsets[image.subset].append(
                {
                    "name": image.file_name,
                    "videoName": str(PurePosixPath(image.id).parent),
                    "frameIndex": image.frame,
                    "attributes": {},
                    "labels": labels,
                }
            )
        directory = context.directory / _LABELS_DIR
        directory.mkdir()
        for subset, frames in subsets.items():
            path = context.resolve(_LABELS_DIR, f"{subset}.json")
            path.write_text(json.dumps(frames), encoding="utf-8")

    def read(self, context: DatasetContext) -> Iterator[ImageRecord]:
        for path in sorted(context.directory.rglob("*.json")):
            if path.name != MANIFEST_NAME:
                data = json.loads(path.read_text(encoding="utf-8"))
                frames = data["frames"] if isinstance(data, dict) else data
                yield from self._read_frames(context, path, frames)

    @staticmethod
    def _read_frames(
        context: DatasetContext, path: Path, frames: list[dict[str, Any]]
    ) -> Iterator[ImageRecord]:
        # Ids are only unique inside of a video. In the image datasets, they are not related.
        objects = defaultdict(set)
        for index, frame in enumerate(frames):
            if frame.get("frameIndex") is not None:
                for label in frame.get("labels") or []:
                    objects[frame.get("videoName"), str(label["id"])].add(index)
        tracks = [
            key
            for key, indices in objects.items()
            if len(indices) > 1 or (context.images and not key[1].startswith(_SHAPE_ID_PREFIX))
        ]
        # Keep the original numbers, unless several videos use the same ones
        ids = {label_id for _, label_id in tracks if label_id.isdecimal()}
        has_unique_ids = len(ids) == len(tracks)
        track_ids = {
            key: int(key[1]) if has_unique_ids else index for index, key in enumerate(tracks)
        }

        for frame in frames:
            image_id, ext = split_file_name(frame["name"])
            image = ImageRecord(id=image_id, ext=ext, subset=path.stem)
            image.frame = frame.get("frameIndex")
            for label in frame.get("labels") or []:
                track_id = track_ids.get((frame.get("videoName"), str(label.get("id"))))
                for record in _parse_label(label):
                    record.track_id = track_id
                    record.keyframe = bool(label.get("manualShape", True))
                    image.records.append(record)
            yield context.fill_size(image)
