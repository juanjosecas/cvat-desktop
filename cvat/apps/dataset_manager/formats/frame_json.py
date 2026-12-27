# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

import json
from collections.abc import Iterable, Iterator

from .file_format import DatasetContext, FileFormat, register, split_file_name
from .records import ImageRecord, Record

_FILE_NAME = "frames.json"


@register
class FrameJson(FileFormat):
    """All annotations of each frame in one file, including the interpolated positions of tracks"""

    NAME = "Frame JSON"
    DETECT_SUFFIXES = (_FILE_NAME,)

    def write(self, images: Iterable[ImageRecord], context: DatasetContext) -> None:
        frames = [
            {
                "image": image.file_name,
                "subset": image.subset,
                "frame": image.frame,
                "size": image.size,
                "annotations": [record.to_json() for record in image.records],
            }
            for image in images
        ]
        data = {"version": self.VERSION, "labels": context.labels, "frames": frames}
        (context.directory / _FILE_NAME).write_text(json.dumps(data), encoding="utf-8")

    def read(self, context: DatasetContext) -> Iterator[ImageRecord]:
        for path in context.directory.rglob(_FILE_NAME):
            for frame in json.loads(path.read_text(encoding="utf-8"))["frames"]:
                image_id, ext = split_file_name(frame["image"])
                yield ImageRecord(
                    id=image_id,
                    ext=ext,
                    subset=frame["subset"],
                    size=frame["size"] and tuple(frame["size"]),
                    frame=frame["frame"],
                    records=[Record.from_json(record) for record in frame["annotations"]],
                )
