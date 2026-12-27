# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

from pathlib import Path

from datumaro.components.errors import DatasetNotFoundError
from datumaro.components.format_detection import (
    FormatRequirementsUnmet,
    apply_format_detector,
)
from datumaro.util.image import IMAGE_EXTENSIONS
from defusedxml import ElementTree

from cvat.apps.dataset_manager.formats.capabilities import CAPABILITIES, get_import_format
from cvat.apps.dataset_manager.formats.file_format import FILE_FORMATS, read_manifest
from cvat.apps.dataset_manager.formats.registry import IMPORT_FORMATS, dm_env

_MASK_SUFFIXES = (".png", ".tif", ".tiff")
_MASK_DIRS = ("annotations", "masks", "labels")

_CVAT = "CVAT 1.1"
_INSTANCE_PNG_MASKS = "Instance PNG Masks 1.0"

# Any directory with images in subdirectories can be a classification dataset
_FALLBACK_FORMAT = "Ultralytics YOLO Classification 1.0"

# The PASCAL VOC layout with masks, but without the files for boxes
_VOC_SEGMENTATION = "Segmentation mask 1.1"

_YOLO_DETECTION = "Ultralytics YOLO Detection 1.0"
_YOLO_ORIENTED_BOXES = "Ultralytics YOLO Oriented Bounding Boxes 1.0"
_YOLO_SEGMENTATION = "Ultralytics YOLO Segmentation 1.0"


def _is_cvat_xml(path: Path) -> bool:
    try:
        _, root = next(ElementTree.iterparse(path, events=("start",)))
    except ElementTree.ParseError:
        return False
    # LabelMe and VOC use "annotation"
    return root.tag == "annotations"


def _find_yolo_format(label_files: list[Path]) -> str:
    """The files of these formats only differ in the number of values in a line"""
    counts = set()
    for path in label_files:
        with path.open(encoding="utf-8") as file:
            counts.update(len(line.split()) for line in file if line.strip())
        if counts:
            break
    # An optional track number can follow the class and the coordinates
    if counts <= {5, 6}:
        return _YOLO_DETECTION
    # Polygons can also have 4 vertices, but usually not all of them
    return _YOLO_ORIENTED_BOXES if counts <= {9, 10} else _YOLO_SEGMENTATION


def _detect(directory: Path) -> list[str]:
    paths = [path for path in sorted(directory.rglob("*")) if path.is_file()]
    annotation_files = []
    has_mask_images = False
    for path in paths:
        suffix = path.suffix.lower()
        top_directory = path.relative_to(directory).parts[0]
        if suffix not in IMAGE_EXTENSIONS or (
            suffix in _MASK_SUFFIXES and top_directory != "images"
        ):
            annotation_files.append(path)
        has_mask_images |= suffix == ".png" and top_directory in _MASK_DIRS

    confidences: dict[str, int] = {}
    for export_format, capabilities in CAPABILITIES.items():
        name = get_import_format(export_format)
        if capabilities.detector is None or name is None or name in confidences:
            continue
        try:
            confidences[name] = apply_format_detector(
                str(directory), dm_env.importers.get(capabilities.detector).detect
            )
        except (FormatRequirementsUnmet, DatasetNotFoundError):
            continue

    xml_file = next((path for path in annotation_files if path.suffix.lower() == ".xml"), None)
    if xml_file and not _is_cvat_xml(xml_file):
        confidences.pop(_CVAT, None)
    if _YOLO_SEGMENTATION in confidences:
        label_files = [path for path in annotation_files if "labels" in path.parts]
        confidences[_find_yolo_format(label_files)] += 1
    if _VOC_SEGMENTATION in confidences and not xml_file:
        confidences[_VOC_SEGMENTATION] += 1
    if _FALLBACK_FORMAT in confidences:
        confidences[_FALLBACK_FORMAT] = 0

    detected = [
        name
        for name, file_format in FILE_FORMATS.items()
        if IMPORT_FORMATS[name].ENABLED and file_format.detect(annotation_files)
    ]
    detected += sorted(confidences, key=confidences.__getitem__, reverse=True)
    if has_mask_images and detected in ([], [_FALLBACK_FORMAT]):
        detected.insert(0, _INSTANCE_PNG_MASKS)
    return detected


def detect_formats(directory: Path) -> list[str]:
    """List the enabled import formats that can read a dataset, starting from the most probable"""
    while True:
        if manifest := read_manifest(directory):
            name = manifest["format"]
            return [name] if name in IMPORT_FORMATS and IMPORT_FORMATS[name].ENABLED else []
        if detected := _detect(directory):
            return detected
        # The dataset can be packed together with its directory
        entries = list(directory.iterdir())
        if len(entries) != 1 or not entries[0].is_dir():
            return []
        (directory,) = entries
