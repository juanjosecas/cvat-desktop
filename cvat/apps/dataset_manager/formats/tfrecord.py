# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

import re
import struct
from collections.abc import Iterable, Iterator, Mapping, Sequence
from functools import cache
from pathlib import Path
from typing import Any, BinaryIO

import google_crc32c
from google.protobuf import descriptor_pb2, descriptor_pool, message_factory

from .file_format import DatasetContext, FileFormat, register, split_file_name
from .records import AREA_TYPES, ImageRecord, Record, RecordType

_SUFFIXES = (".tfrecord", ".tfrecords", ".record")
_LABEL_MAP_FILE = "label_map.pbtxt"
_LABEL_MAP_ITEM = re.compile(r"item\s*\{(.*?)\}", re.DOTALL)
_LABEL_MAP_ID = re.compile(r"\bid\s*:\s*(\d+)")
_LABEL_MAP_NAME = re.compile(r"\b(?:display_name|name)\s*:\s*(['\"])(.*?)\1")

_CRC_MASK_DELTA = 0xA282EAD8


@cache
def _get_example_class() -> type:
    """
    Declare the messages of tensorflow/core/example/example.proto,
    because the TensorFlow package is too large to be required for one file format
    """
    field_type = descriptor_pb2.FieldDescriptorProto
    file = descriptor_pb2.FileDescriptorProto(
        name="cvat/tf_example.proto", package="cvat.tf_example", syntax="proto3"
    )

    def add_message(name: str, fields: Sequence[tuple[str, int, int, str | None]]) -> Any:
        message = file.message_type.add(name=name)
        for number, (field_name, label, kind, type_name) in enumerate(fields, start=1):
            message.field.add(
                name=field_name, number=number, label=label, type=kind, type_name=type_name
            )
        return message

    repeated, optional = field_type.LABEL_REPEATED, field_type.LABEL_OPTIONAL
    message_type = field_type.TYPE_MESSAGE
    add_message("BytesList", [("value", repeated, field_type.TYPE_BYTES, None)])
    add_message("FloatList", [("value", repeated, field_type.TYPE_FLOAT, None)])
    add_message("Int64List", [("value", repeated, field_type.TYPE_INT64, None)])
    feature = add_message(
        "Feature",
        [
            ("bytes_list", optional, message_type, ".cvat.tf_example.BytesList"),
            ("float_list", optional, message_type, ".cvat.tf_example.FloatList"),
            ("int64_list", optional, message_type, ".cvat.tf_example.Int64List"),
        ],
    )
    feature.oneof_decl.add(name="kind")
    for field in feature.field:
        field.oneof_index = 0
    features = add_message(
        "Features", [("feature", repeated, message_type, ".cvat.tf_example.Features.FeatureEntry")]
    )
    entry = features.nested_type.add(name="FeatureEntry")
    entry.options.map_entry = True
    entry.field.add(name="key", number=1, label=optional, type=field_type.TYPE_STRING)
    entry.field.add(
        name="value",
        number=2,
        label=optional,
        type=message_type,
        type_name=".cvat.tf_example.Feature",
    )
    add_message("Example", [("features", optional, message_type, ".cvat.tf_example.Features")])

    pool = descriptor_pool.DescriptorPool()
    pool.Add(file)
    return message_factory.GetMessageClass(pool.FindMessageTypeByName("cvat.tf_example.Example"))


def _checksum(data: bytes) -> bytes:
    # https://www.tensorflow.org/tutorials/load_data/tfrecord#tfrecords_format_details
    crc = google_crc32c.value(data)
    return struct.pack("<I", (((crc >> 15) | (crc << 17)) + _CRC_MASK_DELTA) & 0xFFFFFFFF)


def _write_example(file: BinaryIO, features: Mapping[str, Sequence[bytes | float | int]]) -> None:
    example = _get_example_class()()
    for name, values in features.items():
        feature = example.features.feature[name]
        kind = type(values[0]) if values else float
        target = {bytes: feature.bytes_list, float: feature.float_list, int: feature.int64_list}
        target[kind].value.extend(values)
    data = example.SerializeToString()
    length = struct.pack("<Q", len(data))
    file.write(length + _checksum(length) + data + _checksum(data))


def _read_examples(path: Path) -> Iterator[dict[str, list]]:
    with path.open("rb") as file:
        while header := file.read(12):
            if len(header) < 12 or _checksum(header[:8]) != header[8:]:
                raise ValueError(f"'{path.name}' is not a TFRecord file")
            (length,) = struct.unpack("<Q", header[:8])
            data = file.read(length)
            if len(data) < length or _checksum(data) != file.read(4):
                raise ValueError(f"'{path.name}' is damaged")
            features = {}
            for name, feature in _get_example_class().FromString(data).features.feature.items():
                kind = feature.WhichOneof("kind")
                features[name] = list(getattr(feature, kind).value) if kind else []
            yield features


@register
class TfRecord(FileFormat):
    """Boxes and images in the layout of the TensorFlow Object Detection API"""

    NAME = "TFRecord"
    DETECT_SUFFIXES = _SUFFIXES

    def write(self, images: Iterable[ImageRecord], context: DatasetContext) -> None:
        names = context.label_names
        items = [
            f"item {{\n  id: {index}\n  name: '{name}'\n}}\n"
            for index, name in enumerate(names, start=1)
        ]
        (context.directory / _LABEL_MAP_FILE).write_text("\n".join(items), encoding="utf-8")

        files: dict[str, BinaryIO] = {}
        try:
            for image in images:
                if image.subset not in files:
                    files[image.subset] = context.resolve(image.subset + _SUFFIXES[0]).open("wb")
                media_path = context.directory / self.media_path(image)
                _write_example(files[image.subset], self._make_features(image, names, media_path))
        finally:
            for file in files.values():
                file.close()

    @staticmethod
    def _make_features(image: ImageRecord, names: list[str], media_path: Path) -> dict[str, list]:
        height, width = image.require_size()
        records = [
            record
            for record in image.records
            if record.type in AREA_TYPES
            and (record.type is not RecordType.MASK or record.mask.any())
        ]
        boxes = [record.bounds() for record in records]
        file_name = image.file_name.encode("utf-8")
        features: dict[str, list] = {
            "image/height": [height],
            "image/width": [width],
            "image/filename": [file_name],
            "image/source_id": [file_name],
            "image/object/bbox/xmin": [box[0] / width for box in boxes],
            "image/object/bbox/ymin": [box[1] / height for box in boxes],
            "image/object/bbox/xmax": [box[2] / width for box in boxes],
            "image/object/bbox/ymax": [box[3] / height for box in boxes],
            "image/object/class/text": [record.label.encode("utf-8") for record in records],
            "image/object/class/label": [names.index(record.label) + 1 for record in records],
        }
        if media_path.is_file():
            features["image/encoded"] = [media_path.read_bytes()]
            features["image/format"] = [image.ext.lstrip(".").lower().encode("ascii")]
        return features

    def read(self, context: DatasetContext) -> Iterator[ImageRecord]:
        names = {}
        for path in context.directory.rglob("*.pbtxt"):
            for item in _LABEL_MAP_ITEM.findall(path.read_text(encoding="utf-8")):
                label_id, name = _LABEL_MAP_ID.search(item), _LABEL_MAP_NAME.search(item)
                if label_id and name:
                    names[int(label_id[1])] = name[2]

        for path in sorted(context.directory.rglob("*")):
            if path.suffix in _SUFFIXES and path.is_file():
                for features in _read_examples(path):
                    yield self._parse_features(context, features, path.stem, names)

    def _parse_features(
        self, context: DatasetContext, features: dict[str, list], subset: str, names: dict[int, str]
    ) -> ImageRecord:
        image_id, ext = split_file_name(features["image/filename"][0].decode("utf-8"))
        height, width = features["image/height"][0], features["image/width"][0]
        image = ImageRecord(id=image_id, ext=ext, subset=subset, size=(height, width))
        if encoded := features.get("image/encoded"):
            image.ext = ext or "." + features["image/format"][0].decode("ascii")
            media_path = context.resolve(self.media_path(image))
            if not media_path.exists():
                media_path.parent.mkdir(parents=True, exist_ok=True)
                media_path.write_bytes(encoded[0])
            context.media[media_path.relative_to(context.directory).with_suffix("").as_posix()] = (
                media_path
            )

        boxes = zip(
            *(features.get(f"image/object/bbox/{n}", []) for n in ("xmin", "ymin", "xmax", "ymax"))
        )
        texts = features.get("image/object/class/text", [])
        label_ids = features.get("image/object/class/label", [])
        for index, (x1, y1, x2, y2) in enumerate(boxes):
            if index < len(texts):
                label = texts[index].decode("utf-8")
            else:
                label = names.get(label_ids[index], f"class_{label_ids[index]}")
            image.records.append(
                Record(
                    type=RecordType.RECTANGLE,
                    label=label,
                    points=[x1 * width, y1 * height, x2 * width, y2 * height],
                )
            )
        return image
