# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

import json
from collections.abc import Iterable, Iterator, Sequence
from pathlib import Path

from .file_format import DatasetContext, FileFormat, find_first_json, image_from_path, register
from .records import AREA_TYPES, ImageRecord, Record, RecordType

_LABELS_FILE = "labels.json"
_DATA_DIR = "data"


@register
class FiftyOneDetection(FileFormat):
    """The dataset type fiftyone.types.FiftyOneImageDetectionDataset"""

    NAME = "FiftyOne Image Detection"

    def detect(self, paths: Sequence[Path]) -> bool:
        labels_files = [path for path in paths if path.name == _LABELS_FILE]
        data = find_first_json(labels_files)
        return isinstance(data, dict) and isinstance(data.get("labels"), dict)

    def media_path(self, image: ImageRecord) -> str:
        return f"{_DATA_DIR}/{image.subset}/{image.file_name}"

    def write(self, images: Iterable[ImageRecord], context: DatasetContext) -> None:
        labels = {}
        for image in images:
            height, width = image.require_size()
            detections = []
            for record in image.records:
                if record.type not in AREA_TYPES or (
                    record.type is RecordType.MASK and not record.mask.any()
                ):
                    continue
                x1, y1, x2, y2 = record.bounds()
                attributes = dict(record.attributes)
                if record.track_id is not None:
                    attributes["track_id"] = record.track_id
                if record.occluded:
                    attributes["occluded"] = True
                detections.append(
                    {
                        "label": record.label,
                        "bounding_box": [
                            x1 / width,
                            y1 / height,
                            (x2 - x1) / width,
                            (y2 - y1) / height,
                        ],
                        "attributes": attributes,
                    }
                )
            labels[f"{image.subset}/{image.id}"] = detections
        data = {"classes": context.label_names, "labels": labels}
        (context.directory / _LABELS_FILE).write_text(json.dumps(data), encoding="utf-8")

    def read(self, context: DatasetContext) -> Iterator[ImageRecord]:
        images = {f"{image.subset}/{image.id}": image for image in context.images or []}
        for path in sorted(context.directory.rglob(_LABELS_FILE)):
            data = json.loads(path.read_text(encoding="utf-8"))
            classes = data.get("classes")
            for uuid, detections in data["labels"].items():
                image = images.get(uuid) or image_from_path(uuid)
                context.fill_size(image)
                if detections:
                    height, width = image.require_size()
                for detection in detections or []:
                    label = detection["label"]
                    if classes and isinstance(label, int):
                        label = classes[label]
                    x, y, box_width, box_height = detection["bounding_box"]
                    attributes = dict(detection.get("attributes") or {})
                    if "confidence" in detection:
                        attributes["score"] = detection["confidence"]
                    image.records.append(
                        Record(
                            type=RecordType.RECTANGLE,
                            label=str(label),
                            points=[
                                x * width,
                                y * height,
                                (x + box_width) * width,
                                (y + box_height) * height,
                            ],
                            track_id=attributes.pop("track_id", None),
                            occluded=attributes.pop("occluded", False),
                            attributes=attributes,
                        )
                    )
                yield image
