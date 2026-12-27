# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

import json
from collections.abc import Iterable, Iterator, Sequence
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import numpy as np

from .file_format import (
    IMAGES_DIR,
    MANIFEST_NAME,
    DatasetContext,
    FileFormat,
    find_first_json,
    register,
    split_file_name,
)
from .geometry import rectangle_to_ring, rotate
from .records import ImageRecord, Record, RecordType

_TASKS_FILE = "tasks.json"
_CONFIG_FILE = "labeling_config.xml"
_META_KEY = "cvat"
_META_FIELDS = ("group", "z_order", "occluded", "track_id", "keyframe", "attributes")

# The parameters of the brush encoding
_CHANNELS = 4
_WORD_BITS = 8
_LENGTH_BITS = (3, 4, 8, 16)


class _BitReader:
    def __init__(self, data: bytes) -> None:
        self._bits = np.unpackbits(np.frombuffer(data, dtype=np.uint8))
        self._position = 0

    def read(self, count: int) -> int:
        bits = self._bits[self._position : self._position + count]
        if len(bits) < count:
            raise ValueError("The brush data is truncated")
        self._position += count
        return int("".join(map(str, bits)), 2)


def decode_brush(data: list[int], size: tuple[int, int]) -> np.ndarray:
    """
    Decode the RLE of the Label Studio brush: a stream of bits
    with the values of an RGBA image, where all the channels are the same
    https://github.com/HumanSignal/label-studio-sdk/blob/master/src/label_studio_sdk/converter/brush.py
    """
    reader = _BitReader(bytes(data))
    count = reader.read(32)
    word_bits = reader.read(5) + 1
    length_bits = [reader.read(4) + 1 for _ in _LENGTH_BITS]
    if count != size[0] * size[1] * _CHANNELS:
        raise ValueError("The size of the brush data does not match the image")
    values = np.zeros(count, dtype=np.uint8)
    index = 0
    while index < count:
        is_run = reader.read(1)
        end = index + 1 + reader.read(length_bits[reader.read(2)])
        if is_run:
            values[index:end] = reader.read(word_bits)
        else:
            for position in range(index, end):
                values[position] = reader.read(word_bits)
        index = end
    return values.reshape(*size, _CHANNELS)[..., _CHANNELS - 1] > 0


def encode_brush(mask: np.ndarray) -> list[int]:
    values = np.repeat(mask.astype(np.uint8).reshape(-1) * 255, _CHANNELS)
    bits = [f"{len(values):032b}", f"{_WORD_BITS - 1:05b}", *(f"{n - 1:04b}" for n in _LENGTH_BITS)]
    borders = np.flatnonzero(np.diff(values)) + 1
    max_length = 1 << _LENGTH_BITS[-1]
    for start, stop in zip([0, *borders], [*borders, len(values)]):
        for run_start in range(start, stop, max_length):
            length = min(stop - run_start, max_length) - 1
            index = next(i for i, n in enumerate(_LENGTH_BITS) if length < 1 << n)
            bits.append(f"1{index:02b}{length:0{_LENGTH_BITS[index]}b}{values[start]:08b}")
    stream = np.array(list("".join(bits)), dtype=np.uint8)
    return np.packbits(stream).tolist()


def _make_regions(record: Record, size: tuple[int, int]) -> list[tuple[str, dict[str, Any]]]:
    """Get the control types and the values. Coordinates are in percents of the image size."""
    scale = 100 / np.array([size[1], size[0]])
    points = np.reshape(record.points, (-1, 2))
    match record.type:
        case RecordType.RECTANGLE:
            # The position is the first corner after the rotation
            x, y = rectangle_to_ring(record.points, record.rotation)[0] * scale
            width, height = (points[1] - points[0]) * scale
            value = {
                "x": x,
                "y": y,
                "width": width,
                "height": height,
                "rotation": record.rotation,
            }
            return [("rectanglelabels", value)]
        case RecordType.ELLIPSE:
            x, y = points.mean(axis=0) * scale
            radius_x, radius_y = (points[1] - points[0]) / 2 * scale
            value = {
                "x": x,
                "y": y,
                "radiusX": radius_x,
                "radiusY": radius_y,
                "rotation": record.rotation,
            }
            return [("ellipselabels", value)]
        case RecordType.POLYGON:
            return [("polygonlabels", {"points": (points * scale).tolist(), "closed": True})]
        case RecordType.POINTS:
            return [
                ("keypointlabels", {"x": x, "y": y, "width": 0.5})
                for x, y in (points * scale).tolist()
            ]
        case RecordType.MASK:
            return [("brushlabels", {"format": "rle", "rle": encode_brush(record.mask)})]
        case RecordType.TAG:
            return [("choices", {})]
    return []


def _parse_region(region: dict[str, Any], fields: dict[str, Any]) -> Record:
    value = region["value"]
    height, width = region["original_height"], region["original_width"]
    scale = np.array([width, height]) / 100
    rotation = float(value.get("rotation") or 0)
    match region["type"]:
        case "rectanglelabels" | "rectangle":
            x, y = np.array([value["x"], value["y"]]) * scale
            w, h = np.array([value["width"], value["height"]]) * scale
            corner = np.array([x, y])
            center = rotate(np.array([[x + w / 2, y + h / 2]]), rotation, corner)[0]
            points = [*(center - (w / 2, h / 2)), *(center + (w / 2, h / 2))]
            record_type = RecordType.RECTANGLE
        case "ellipselabels" | "ellipse":
            center = np.array([value["x"], value["y"]]) * scale
            radii = np.array([value["radiusX"], value["radiusY"]]) * scale
            points = [*(center - radii), *(center + radii)]
            record_type = RecordType.ELLIPSE
        case "polygonlabels" | "polygon":
            points = (np.array(value["points"]) * scale).reshape(-1)
            record_type = RecordType.POLYGON
        case "keypointlabels" | "keypoint":
            points = np.array([value["x"], value["y"]]) * scale
            record_type = RecordType.POINTS
        case "brushlabels" | "brush":
            mask = decode_brush(value["rle"], (height, width))
            return Record(type=RecordType.MASK, mask=mask, **fields)
        case kind:
            raise ValueError(f"Label Studio regions of type '{kind}' are not supported")
    return Record(type=record_type, points=[float(v) for v in points], rotation=rotation, **fields)


def _parse_results(results: list[dict[str, Any]]) -> Iterator[Record]:
    points: dict[str, Record] = {}
    for region in results:
        kind = region["type"]
        labels = region["value"].get(kind) or region["value"].get("labels") or []
        meta = (region.get("meta") or {}).get(_META_KEY, {})
        for label in labels:
            fields = {name: meta[name] for name in _META_FIELDS if name in meta}
            if kind == "choices":
                yield Record(type=RecordType.TAG, label=label, **fields)
                continue
            record = _parse_region(region, {"label": label, **fields})
            points_id = meta.get("points_id")
            if points_id in points:
                points[points_id].points.extend(record.points)
                continue
            if points_id:
                points[points_id] = record
                continue
            yield record
    yield from points.values()


def _parse_image_path(image: str) -> str:
    """Get the path from a local storage link, an uploaded file name or a URL"""
    url = urlsplit(image)
    return parse_qs(url.query).get("d", [url.path])[0]


@register
class LabelStudioJson(FileFormat):
    """A list of tasks in the JSON export format, and the matching labeling configuration"""

    NAME = "Label Studio JSON"
    FILE_EXT = "JSON"

    def detect(self, paths: Sequence[Path]) -> bool:
        data = find_first_json(paths)
        return (
            isinstance(data, list)
            and bool(data)
            and isinstance(data[0], dict)
            and {"data", "annotations"} <= data[0].keys()
        )

    def write(self, images: Iterable[ImageRecord], context: DatasetContext) -> None:
        tasks = []
        for number, image in enumerate(images, start=1):
            size = image.require_size()
            results = []
            for record_index, record in enumerate(image.records):
                for index, (kind, value) in enumerate(_make_regions(record, size)):
                    meta = {n: getattr(record, n) for n in _META_FIELDS if getattr(record, n)}
                    if record.type is RecordType.POINTS:
                        meta["points_id"] = f"{number}-{record_index}"
                    results.append(
                        {
                            "id": f"{number}-{record_index}-{index}",
                            "type": kind,
                            "from_name": kind,
                            "to_name": "image",
                            "original_width": size[1],
                            "original_height": size[0],
                            "image_rotation": 0,
                            "value": {**value, kind: [record.label]},
                            "meta": {_META_KEY: meta},
                        }
                    )
            path = self.media_path(image)
            tasks.append(
                {
                    "id": number,
                    "data": {"image": f"/data/local-files/?d={path}"},
                    "annotations": [{"id": number, "result": results}],
                }
            )
        (context.directory / _TASKS_FILE).write_text(json.dumps(tasks), encoding="utf-8")
        self._write_config(context)

    @staticmethod
    def _write_config(context: DatasetContext) -> None:
        from lxml import etree

        root = etree.Element("View")
        etree.SubElement(root, "Image", name="image", value="$image")
        for control, option in {
            "RectangleLabels": "Label",
            "EllipseLabels": "Label",
            "PolygonLabels": "Label",
            "KeyPointLabels": "Label",
            "BrushLabels": "Label",
            "Choices": "Choice",
        }.items():
            element = etree.SubElement(root, control, name=control.lower(), toName="image")
            for name in context.label_names:
                etree.SubElement(element, option, value=name)
        etree.ElementTree(root).write(
            context.directory / _CONFIG_FILE, encoding="utf-8", pretty_print=True
        )

    def read(self, context: DatasetContext) -> Iterator[ImageRecord]:
        images = {f"{IMAGES_DIR}/{i.subset}/{i.id}": i for i in context.images or []}
        for path in sorted(context.directory.rglob("*.json")):
            if path.name == MANIFEST_NAME:
                continue
            for task in json.loads(path.read_text(encoding="utf-8")):
                image_path = next((v for v in task["data"].values() if isinstance(v, str)), None)
                if image_path is None:
                    raise ValueError("a task has no image")
                image_id, ext = split_file_name(_parse_image_path(image_path))
                image = images.get(image_id) or ImageRecord(id=image_id, ext=ext)
                # A task can be annotated by several people, and skipped annotations are kept
                for annotation in task["annotations"][:1]:
                    image.records.extend(_parse_results(annotation["result"]))
                    for region in annotation["result"]:
                        if "original_height" in region:
                            image.size = region["original_height"], region["original_width"]
                yield image
