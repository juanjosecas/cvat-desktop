# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

import json
from abc import abstractmethod
from collections.abc import Iterable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any, ClassVar

import datumaro as dm
import numpy as np
import pandas as pd

from .file_format import (
    UNKNOWN_LABEL,
    DatasetContext,
    FileFormat,
    register,
    split_file_name,
)
from .records import ImageRecord, Record, RecordType

_COLUMNS = [
    "image",
    "subset",
    "frame",
    "image_width",
    "image_height",
    "track_id",
    "keyframe",
    "label",
    "type",
    "x",
    "y",
    "width",
    "height",
    "center_x",
    "center_y",
    "rotation",
    "points",
    "group",
    "z_order",
    "occluded",
    "attributes",
    "shape",
]
_INTEGER_COLUMNS = ["frame", "image_width", "image_height", "track_id", "group", "z_order"]

# The names of the columns in the tables made by other applications
_COLUMN_ALIASES = {
    "filename": "image",
    "file_name": "image",
    "image_id": "image",
    "image_path": "image",
    "class": "label",
    "class_name": "label",
    "category": "label",
    "xmin": "x1",
    "ymin": "y1",
    "xmax": "x2",
    "ymax": "y2",
    "w": "width",
    "h": "height",
    "id": "track_id",
}


def _make_row(record: Record) -> dict[str, Any]:
    row = {
        "track_id": record.track_id,
        "keyframe": record.keyframe if record.track_id is not None else None,
        "label": record.label,
        "type": record.type.value,
        "group": record.group,
        "z_order": record.z_order,
        "occluded": record.occluded,
        "attributes": json.dumps(record.attributes) if record.attributes else None,
    }
    if record.type is RecordType.TAG:
        return row

    box = record.points
    if record.type not in (RecordType.RECTANGLE, RecordType.ELLIPSE):
        has_extent = record.type is not RecordType.MASK or record.mask.any()
        box = record.bounds() if has_extent else (0, 0, 0, 0)
    row.update(
        x=box[0],
        y=box[1],
        width=box[2] - box[0],
        height=box[3] - box[1],
        center_x=(box[0] + box[2]) / 2,
        center_y=(box[1] + box[3]) / 2,
    )
    match record.type:
        case RecordType.RECTANGLE | RecordType.ELLIPSE:
            row["rotation"] = record.rotation
        case RecordType.MASK | RecordType.SKELETON:
            data = record.to_json()
            row["shape"] = json.dumps(data.get("rle") or data["elements"])
        case _:
            row["points"] = json.dumps(record.points)
    return row


def _parse_points(value: Any) -> list[float]:
    """Accept a JSON list, a list of pairs, and numbers separated by spaces, commas or semicolons"""
    if isinstance(value, str) and not value.lstrip().startswith("["):
        value = value.replace(",", " ").replace(";", " ").split()
    elif isinstance(value, str):
        value = json.loads(value)
    return np.asarray(value, dtype=float).reshape(-1).tolist()


def _parse_row(row: Mapping[str, Any]) -> Record:
    fields: dict[str, Any] = {
        "label": str(row.get("label", UNKNOWN_LABEL)),
        "rotation": float(row.get("rotation", 0)),
        "attributes": json.loads(row.get("attributes", "{}")),
    }
    for name in ("group", "z_order", "track_id"):
        if name in row:
            fields[name] = int(row[name])
    for name in ("occluded", "keyframe"):
        if name in row:
            fields[name] = str(row[name]).lower() in ("true", "1", "1.0")

    has_box = {"x", "y", "width", "height"} <= row.keys()
    has_corners = {"x1", "y1", "x2", "y2"} <= row.keys()
    if "type" in row:
        record_type = RecordType(str(row["type"]).lower())
    elif "points" in row:
        record_type = RecordType.POLYGON
    elif has_box or has_corners:
        record_type = RecordType.RECTANGLE
    elif {"x", "y"} <= row.keys():
        record_type = RecordType.POINTS
    else:
        record_type = RecordType.TAG

    match record_type:
        case RecordType.MASK | RecordType.SKELETON:
            key = "rle" if record_type is RecordType.MASK else "elements"
            return Record.from_json({"type": record_type, key: json.loads(row["shape"]), **fields})
        case RecordType.TAG:
            points = []
        case RecordType.RECTANGLE | RecordType.ELLIPSE if has_box:
            x, y = float(row["x"]), float(row["y"])
            points = [x, y, x + float(row["width"]), y + float(row["height"])]
        case RecordType.RECTANGLE | RecordType.ELLIPSE:
            points = [float(row[name]) for name in ("x1", "y1", "x2", "y2")]
        case RecordType.POINTS if "points" not in row:
            points = [float(row["x"]), float(row["y"])]
        case _:
            points = _parse_points(row["points"])
    return Record(type=record_type, points=points, **fields)


class _TableFormat(FileFormat):
    """
    One row per annotation, or per visible position of a track.
    An image without annotations has one row with an empty type.
    """

    SUFFIX: ClassVar[str]

    @abstractmethod
    def write_table(self, table: pd.DataFrame, path: Path) -> None: ...

    @abstractmethod
    def read_table(self, path: Path) -> pd.DataFrame: ...

    def write(self, images: Iterable[ImageRecord], context: DatasetContext) -> None:
        rows = []
        for image in images:
            height, width = image.size or (None, None)
            image_fields = {
                "image": image.file_name,
                "subset": image.subset,
                "frame": image.frame,
                "image_width": width,
                "image_height": height,
            }
            rows.extend(image_fields | _make_row(record) for record in image.records)
            if not image.records:
                rows.append(image_fields)
        table = pd.DataFrame(rows, columns=_COLUMNS)
        # Missing values turn integers into floats, unless the nullable type is used
        table = table.astype(dict.fromkeys(_INTEGER_COLUMNS, "Int64"))
        self.write_table(table, context.directory / f"annotations{self.SUFFIX}")

    def read(self, context: DatasetContext) -> Iterator[ImageRecord]:
        for path in sorted(context.directory.rglob(f"*{self.SUFFIX}")):
            table = self.read_table(path)
            table.columns = [str(name).strip().lower() for name in table.columns]
            table = table.rename(
                columns={
                    alias: name
                    for alias, name in _COLUMN_ALIASES.items()
                    if alias in table.columns and name not in table.columns
                }
            )
            if "image" not in table.columns:
                raise ValueError(f"'{path.name}' has no 'image' column")
            table["subset"] = (
                table["subset"].fillna(dm.DEFAULT_SUBSET_NAME)
                if "subset" in table.columns
                else dm.DEFAULT_SUBSET_NAME
            )
            for (subset, file_name), rows in table.groupby(["subset", "image"], sort=False):
                yield self._read_image(context, str(file_name), str(subset), rows)

    @staticmethod
    def _read_image(
        context: DatasetContext, file_name: str, subset: str, rows: pd.DataFrame
    ) -> ImageRecord:
        image_id, ext = split_file_name(file_name)
        image = ImageRecord(id=image_id, ext=ext, subset=subset)
        for index, values in rows.iterrows():
            row = {name: value for name, value in values.items() if pd.notna(value)}
            if "frame" in row:
                image.frame = int(row["frame"])
            if {"image_width", "image_height"} <= row.keys():
                image.size = int(row["image_height"]), int(row["image_width"])
            if "type" in values and "type" not in row:
                continue
            try:
                image.records.append(_parse_row(row))
            except (ValueError, KeyError) as ex:
                raise ValueError(f"row {index}: {ex}") from ex
        return context.fill_size(image)


class _TextTableFormat(_TableFormat):
    SEPARATOR: ClassVar[str]

    def detect(self, paths: Sequence[Path]) -> bool:
        path = next((path for path in paths if path.name.lower().endswith(self.SUFFIX)), None)
        if path is None:
            return False
        with path.open(encoding="utf-8", errors="replace") as file:
            columns = {
                name.strip(' "').lower() for name in file.readline().strip().split(self.SEPARATOR)
            }
        return any(_COLUMN_ALIASES.get(name, name) == "image" for name in columns)

    def write_table(self, table: pd.DataFrame, path: Path) -> None:
        table.to_csv(path, sep=self.SEPARATOR, index=False)

    def read_table(self, path: Path) -> pd.DataFrame:
        return pd.read_csv(
            path,
            sep=self.SEPARATOR,
            dtype={"image": str, "label": str},
            keep_default_na=False,
            na_values=[""],
        )


@register
class CsvTable(_TextTableFormat):
    NAME = "CSV Table"
    FILE_EXT = "CSV"
    SUFFIX = ".csv"
    SEPARATOR = ","


@register
class TsvTable(_TextTableFormat):
    NAME = "TSV Table"
    FILE_EXT = "TSV"
    SUFFIX = ".tsv"
    SEPARATOR = "\t"


@register
class ParquetTable(_TableFormat):
    NAME = "Parquet Table"
    FILE_EXT = "PARQUET"
    PACKAGE = "pyarrow"
    SUFFIX = ".parquet"
    DETECT_SUFFIXES = (SUFFIX,)

    def write_table(self, table: pd.DataFrame, path: Path) -> None:
        table.to_parquet(path, index=False)

    def read_table(self, path: Path) -> pd.DataFrame:
        return pd.read_parquet(path)
