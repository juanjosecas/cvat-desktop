# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

"""
Changes a dataset between reading and writing: selects a part of it, renames classes,
splits it into subsets, and replaces the shapes that the target format does not support.
"""

from collections.abc import Iterator, Mapping
from fnmatch import fnmatchcase
from random import Random
from typing import Any

import datumaro as dm
import numpy as np
from attrs import field, frozen

from cvat.apps.dataset_manager.bindings import RECORDS_DATASET_FORMAT
from cvat.apps.dataset_manager.formats.capabilities import FormatCapabilities, Kind
from cvat.apps.dataset_manager.formats.records import (
    AREA_TYPES,
    Record,
    RecordType,
    annotation_to_record,
    record_to_annotation,
)

from .compatibility import get_kind

# Pixel (0, 0) covers the area from 0 to 1. Some applications use the coordinates of pixel centers.
_PIXEL_CENTER_OFFSET = 0.5

# What to replace an unsupported area with, from the best option to the worst
_AREA_REPLACEMENTS = (Kind.POLYGON, Kind.MASK, Kind.ROTATED_RECTANGLE, Kind.RECTANGLE)


@frozen(kw_only=True)
class PipelineOptions:
    label_mapping: Mapping[str, str | None] = field(factory=dict)
    """New names of classes. None excludes a class. The other classes are kept."""
    labels: frozenset[str] | None = None
    """The classes to keep, by their original names"""
    kinds: frozenset[Kind] | None = None
    subsets: frozenset[str] | None = None
    images: tuple[str, ...] = ()
    """Patterns of image names, like "dir/*.png" """
    first_frame: int | None = None
    last_frame: int | None = None
    """The positions of images in the dataset, starting from 0. The last one is included."""
    skip_unannotated: bool = False
    split: Mapping[str, float] = field(factory=dict)
    """The proportions of the new subsets"""
    seed: int = 0
    convert_shapes: bool = False
    """Replace the shapes that the target format cannot store, if possible"""
    pixel_centers: bool = False
    """The file to read or write has the origin at the center of the first pixel"""

    def __attrs_post_init__(self) -> None:
        if any(ratio < 0 for ratio in self.split.values()) or (
            self.split and not sum(self.split.values())
        ):
            raise ValueError("The proportions of subsets must be positive")

    @classmethod
    def from_json(cls, data: Mapping[str, Any]) -> "PipelineOptions":
        """Raises ValueError or TypeError if there are unknown options or invalid values"""
        fields = dict(data)
        for name in ("labels", "subsets"):
            if fields.get(name) is not None:
                fields[name] = frozenset(fields[name])
        if fields.get("kinds") is not None:
            fields["kinds"] = frozenset(map(Kind, fields["kinds"]))
        if "images" in fields:
            fields["images"] = tuple(fields["images"])
        return cls(**fields)

    @property
    def changes_dataset(self) -> bool:
        return self != PipelineOptions(seed=self.seed)


def assign_subsets(
    ids: list[tuple[str, str]], proportions: Mapping[str, float], seed: int
) -> dict[tuple[str, str], str]:
    """Split items randomly. The result only depends on the ids, the proportions and the seed."""
    ids = sorted(ids)
    Random(seed).shuffle(ids)
    total = sum(proportions.values())
    result = {}
    position = 0.0
    start = 0
    for subset, proportion in proportions.items():
        position += proportion
        stop = round(len(ids) * position / total)
        result.update(dict.fromkeys(ids[start:stop], subset))
        start = stop
    return result


def _make_enclosing_box(record: Record) -> Record:
    points = list(record.bounds())
    return record.replace(type=RecordType.RECTANGLE, points=points, rotation=0, mask=None)


def replace_record(record: Record, capabilities: FormatCapabilities) -> list[Record]:
    """Convert a record of an unsupported kind, or return it as is, if there is nothing similar"""
    kind = get_kind(record)
    if kind is Kind.ROTATED_RECTANGLE and capabilities.kinds.get(kind) is Kind.RECTANGLE:
        # Some of the adapters just ignore the rotation
        return [_make_enclosing_box(record)]
    if kind in capabilities.kinds or record.type not in AREA_TYPES:
        return [record]
    if record.type is RecordType.MASK and not record.mask.any():
        return []
    target = next((kind for kind in _AREA_REPLACEMENTS if kind in capabilities.kinds), None)
    match target:
        case Kind.POLYGON:
            return record.to_polygons()
        case Kind.ROTATED_RECTANGLE | Kind.RECTANGLE:
            return [_make_enclosing_box(record)]
    # Boxes and polygons are drawn by the adapters of mask formats
    return [record]


def _shift(record: Record, offset: float) -> Record:
    return record.replace(
        points=(np.asarray(record.points, dtype=float) + offset).tolist(),
        elements=[_shift(element, offset) for element in record.elements],
    )


class TransformedDataset(dm.DatasetBase):
    def __init__(
        self,
        source: dm.IDataset,
        options: PipelineOptions,
        *,
        target: FormatCapabilities | None = None,
        coordinate_offset: float = 0,
        first_frame: int | None = None,
    ) -> None:
        """
        :param target: The format that the shapes are converted for
        :param coordinate_offset: Added to all the coordinates, except for masks
        :param first_frame: Set if item ids are the frame numbers of a video, starting from it
        """
        self._source = source
        self._options = options
        self._target = target
        self._offset = coordinate_offset
        self._first_frame = first_frame
        self._subsets_by_item = self._select_items()
        self._categories = self._make_categories()
        super().__init__(
            length=len(self._subsets_by_item),
            subsets=list(dict.fromkeys(self._subsets_by_item.values())) or None,
            media_type=dm.Image,
        )

    @property
    def is_stream(self) -> bool:
        return True

    @property
    def format(self) -> str:
        return RECORDS_DATASET_FORMAT

    def categories(self) -> dm.CategoriesInfo:
        return self._categories

    def _read_source(self) -> Iterator[dm.DatasetItem]:
        for item in self._source:
            # The annotations of a project are read from a stream, so no image can be left out
            item.annotations  # pylint: disable=pointless-statement
            yield item

    def _select_items(self) -> dict[tuple[str, str], str]:
        """Get the new subsets of the items to keep, by their ids and subsets"""
        options = self._options
        last_frame = float("inf") if options.last_frame is None else options.last_frame
        items = self._read_source() if options.skip_unannotated else self._source
        keys = [
            (item.id, item.subset)
            for index, item in enumerate(items)
            if (options.first_frame or 0) <= index <= last_frame
            and (options.subsets is None or item.subset in options.subsets)
            and (
                not options.images
                or any(
                    fnmatchcase(name, pattern)
                    for pattern in options.images
                    for name in (item.id, item.id + (getattr(item.media, "ext", None) or ""))
                )
            )
            and not (options.skip_unannotated and not self._convert_annotations(item))
        ]
        if options.split:
            subsets = assign_subsets(keys, options.split, options.seed)
            return {key: subsets[key] for key in keys}
        return {key: key[1] for key in keys}

    def _rename(self, label: str) -> str | None:
        if self._options.labels is not None and label not in self._options.labels:
            return None
        return self._options.label_mapping.get(label, label)

    def _make_categories(self) -> dm.CategoriesInfo:
        source = self._source.categories()
        source_labels = source.get(dm.AnnotationType.label, dm.LabelCategories())
        source_points = source.get(dm.AnnotationType.points, dm.PointsCategories())
        labels = dm.LabelCategories(attributes=set(source_labels.attributes))
        points = dm.PointsCategories()
        for index, label in enumerate(source_labels.items):
            name = label.name if label.parent else self._rename(label.name)
            parent = self._rename(label.parent) if label.parent else ""
            if name is None or parent is None or labels.find(name, parent)[0] is not None:
                continue
            new_index = labels.add(name, parent, set(label.attributes))
            if skeleton := source_points.items.get(index):
                points.add(new_index, skeleton.labels, skeleton.joints)
        return {dm.AnnotationType.label: labels, dm.AnnotationType.points: points}

    def _convert_annotations(self, item: dm.DatasetItem) -> list[Record]:
        labels = self._source.categories()[dm.AnnotationType.label]
        records = []
        for annotation in item.annotations:
            if annotation.label is None:
                raise ValueError(f"{item.id}: an annotation has no class")
            record = annotation_to_record(annotation, labels)
            name = self._rename(record.label)
            if name is None or (
                self._options.kinds is not None and get_kind(record) not in self._options.kinds
            ):
                continue
            record.label = name
            if self._offset:
                record = _shift(record, self._offset)
            if self._target and self._options.convert_shapes:
                records += replace_record(record, self._target)
            else:
                records.append(record)
        return records

    def __iter__(self) -> Iterator[dm.DatasetItem]:
        labels = self._categories[dm.AnnotationType.label]
        for item in self._read_source():
            subset = self._subsets_by_item.get((item.id, item.subset))
            if subset is None:
                continue
            attributes: dict[str, Any] = dict(item.attributes)
            if self._first_frame is not None and item.id.isdecimal():
                attributes["frame"] = int(item.id) - self._first_frame
            yield item.wrap(
                subset=subset,
                attributes=attributes,
                annotations=[
                    record_to_annotation(record, labels)
                    for record in self._convert_annotations(item)
                ],
            )


def prepare_import(
    dataset: dm.IDataset, options: PipelineOptions, source: FormatCapabilities
) -> TransformedDataset:
    return TransformedDataset(
        dataset,
        options,
        coordinate_offset=_PIXEL_CENTER_OFFSET if options.pixel_centers else 0,
        first_frame=source.first_frame or None,
    )


def prepare_export(
    dataset: dm.IDataset, options: PipelineOptions, target: FormatCapabilities
) -> TransformedDataset:
    return TransformedDataset(
        dataset,
        options,
        target=target,
        coordinate_offset=-_PIXEL_CENTER_OFFSET if options.pixel_centers else 0,
    )
