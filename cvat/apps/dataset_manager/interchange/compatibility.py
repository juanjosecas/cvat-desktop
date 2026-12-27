# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

"""
Summarizes the contents of a dataset, checks them, and compares them with what a format can store.
"""

import math
import re
from collections import Counter
from collections.abc import Iterable, Mapping
from enum import StrEnum
from typing import Any

import datumaro as dm
import numpy as np
from attrs import asdict, define, field, frozen

from cvat.apps.dataset_manager.formats.capabilities import CAPABILITIES, Kind, Property
from cvat.apps.dataset_manager.formats.records import (
    Record,
    RecordType,
    annotation_to_record,
)

_KIND_NAMES = {
    Kind.TAG: "tags",
    Kind.RECTANGLE: "rectangles",
    Kind.ROTATED_RECTANGLE: "rotated rectangles",
    Kind.ELLIPSE: "ellipses",
    Kind.POLYGON: "polygons",
    Kind.POLYLINE: "polylines",
    Kind.POINTS: "points",
    Kind.MASK: "masks",
    Kind.SKELETON: "skeletons",
    Kind.CUBOID: "cuboids",
}
_PROPERTY_NAMES = {
    Property.ATTRIBUTES: "attributes",
    Property.TRACKS: "track numbers",
    Property.GROUPS: "groups",
    Property.Z_ORDER: "Z order",
    Property.OCCLUDED: '"occluded" flags',
    Property.INSTANCES: "separation of the objects of one class",
}
_COORDINATE_TOLERANCE = 1.0
# The names that the frames of videos have in datasets
_FRAME_NAME = re.compile(r"(frame_)?\d+")


class IssueKind(StrEnum):
    DROPPED = "dropped"
    CONVERTED = "converted"
    PROPERTY = "property"
    INVALID = "invalid"


@frozen
class Issue:
    kind: IssueKind
    message: str
    count: int


@define
class DatasetSummary:
    images: int = 0
    images_with_media: int = 0
    unannotated_images: int = 0
    named_images: int = 0
    """Images that are not video frames"""
    subsets: Counter[str] = field(factory=Counter)
    labels: Counter[str] = field(factory=Counter)
    """The number of annotations of each class, including the unused classes"""
    kinds: Counter[Kind] = field(factory=Counter)
    properties: Counter[Property] = field(factory=Counter)
    """The number of annotations that have the property"""
    attribute_names: set[str] = field(factory=set)
    tracks: int = 0
    problems: Counter[str] = field(factory=Counter)

    def to_json(self) -> dict[str, Any]:
        data = asdict(self, recurse=False)
        for name in ("subsets", "labels", "kinds", "properties", "problems"):
            data[name] = {str(key): count for key, count in data[name].items()}
        data["attribute_names"] = sorted(self.attribute_names)
        return data


def get_kind(record: Record) -> Kind:
    if record.type is RecordType.RECTANGLE and record.rotation:
        return Kind.ROTATED_RECTANGLE
    return Kind(record.type.value)


def _find_problem(record: Record, size: tuple[int, int] | None) -> str | None:
    if record.type is RecordType.TAG:
        return None
    if record.type is RecordType.MASK:
        if not record.mask.any():
            return "empty masks"
        if size and record.mask.shape != tuple(size):
            return "masks with another size than the image"
        return None
    if record.type is RecordType.SKELETON:
        points = [v for element in record.elements for v in element.points]
    else:
        points = record.points
    if not points or len(points) % 2 or not all(map(math.isfinite, points)):
        return "shapes with invalid coordinates"
    minimum = {RecordType.POLYGON: 6, RecordType.POLYLINE: 4}.get(record.type, 2)
    if len(points) < minimum:
        return "shapes with too few points"
    vertices = np.reshape(points, (-1, 2))
    if record.type in (RecordType.RECTANGLE, RecordType.ELLIPSE):
        if (vertices[1] <= vertices[0]).any():
            return "shapes without an area"
    if size and not record.rotation:
        height, width = size
        limits = np.array([width, height]) + _COORDINATE_TOLERANCE
        if (vertices < -_COORDINATE_TOLERANCE).any() or (vertices > limits).any():
            return "shapes outside of the image"
    return None


def summarize(dataset: Iterable[dm.DatasetItem], categories: dm.CategoriesInfo) -> DatasetSummary:
    summary = DatasetSummary()
    labels = categories.get(dm.AnnotationType.label, dm.LabelCategories())
    summary.labels.update({label.name: 0 for label in labels.items if not label.parent})
    tracks: set[Any] = set()

    for item in dataset:
        media = item.media if isinstance(item.media, dm.Image) else None
        size = media.size if media else None
        summary.images += 1
        summary.images_with_media += bool(media and media.has_data)
        summary.subsets[item.subset] += 1
        summary.unannotated_images += not item.annotations
        summary.named_images += _FRAME_NAME.fullmatch(item.id) is None
        if not size:
            summary.problems["images of unknown size"] += 1

        labels_in_image: Counter[str] = Counter()
        tracks_in_image: Counter[Any] = Counter()
        for annotation in item.annotations:
            if annotation.label is None:
                summary.problems["annotations without a class"] += 1
                continue
            if annotation.type == dm.AnnotationType.cuboid_3d:
                summary.kinds[Kind.CUBOID] += 1
                summary.labels[labels[annotation.label].name] += 1
                continue
            record = annotation_to_record(annotation, labels)
            summary.labels[record.label] += 1
            summary.kinds[get_kind(record)] += 1
            if record.attributes:
                summary.properties[Property.ATTRIBUTES] += 1
                summary.attribute_names.update(record.attributes)
            if record.track_id is not None:
                summary.properties[Property.TRACKS] += 1
                tracks_in_image[record.track_id] += 1
            summary.properties[Property.GROUPS] += bool(record.group)
            summary.properties[Property.Z_ORDER] += bool(record.z_order)
            summary.properties[Property.OCCLUDED] += record.occluded
            labels_in_image[record.label] += 1
            if problem := _find_problem(record, size):
                summary.problems[problem] += 1
        tracks.update(tracks_in_image)
        summary.problems["tracks with several shapes in one image"] += sum(
            count > 1 for count in tracks_in_image.values()
        )
        summary.properties[Property.INSTANCES] += sum(
            count for count in labels_in_image.values() if count > 1
        )

    summary.tracks = len(tracks)
    # Counters keep the zeros
    summary.properties = +summary.properties
    summary.problems = +summary.problems
    return summary


def find_issues(summary: DatasetSummary, export_format: str) -> list[Issue]:
    """List everything that would be lost or changed by exporting a dataset, and invalid data"""
    capabilities = CAPABILITIES[export_format]
    issues = []
    remaining = 0
    for kind, count in summary.kinds.items():
        result = capabilities.kinds.get(kind)
        name = _KIND_NAMES[kind]
        if result is None:
            issues.append(
                Issue(IssueKind.DROPPED, f"{name.capitalize()} will not be exported", count)
            )
            continue
        remaining += count
        if result is not kind:
            issues.append(
                Issue(
                    IssueKind.CONVERTED,
                    f"{name.capitalize()} will be converted to {_KIND_NAMES[result]}",
                    count,
                )
            )

    if remaining:
        for prop, count in summary.properties.items():
            if prop not in capabilities.properties:
                name = _PROPERTY_NAMES[prop]
                issues.append(
                    Issue(IssueKind.PROPERTY, f"{name[0].upper()}{name[1:]} will be lost", count)
                )
    if capabilities.frame_numbers and summary.named_images:
        issues.append(
            Issue(
                IssueKind.PROPERTY,
                "Names of images will be replaced with frame numbers",
                summary.named_images,
            )
        )
    issues += [
        Issue(IssueKind.INVALID, f"The dataset has {problem}", count)
        for problem, count in summary.problems.items()
    ]
    return issues


def describe_issues(issues: Iterable[Issue]) -> str:
    return "\n".join(f"- {issue.message} ({issue.count})" for issue in issues)


def issue_to_json(issue: Issue) -> Mapping[str, Any]:
    return asdict(issue)
