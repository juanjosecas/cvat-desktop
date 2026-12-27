# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

"""
What each format keeps when annotations are exported to it and imported back.

The table describes the measured behavior of the adapters, and tests/test_interchange.py
repeats the measurement for every 2D format. docs/FORMATS.md is generated from it.
"""

from collections.abc import Mapping
from enum import StrEnum

from attrs import frozen

from .registry import IMPORT_FORMATS


class Kind(StrEnum):
    TAG = "tag"
    RECTANGLE = "rectangle"
    ROTATED_RECTANGLE = "rotated_rectangle"
    ELLIPSE = "ellipse"
    POLYGON = "polygon"
    POLYLINE = "polyline"
    POINTS = "points"
    MASK = "mask"
    SKELETON = "skeleton"
    CUBOID = "cuboid"


class Property(StrEnum):
    ATTRIBUTES = "attributes"
    TRACKS = "tracks"
    GROUPS = "groups"
    Z_ORDER = "z_order"
    OCCLUDED = "occluded"
    INSTANCES = "instances"
    """Objects of the same class are kept apart"""


@frozen(kw_only=True)
class FormatCapabilities:
    kinds: Mapping[Kind, Kind]
    """The kind an annotation has after the import. The missing kinds are not exported."""
    properties: frozenset[Property]
    detector: str | None = None
    """The Datumaro importer that recognizes the format"""
    notes: tuple[str, ...] = ()
    frame_numbers: bool = False
    """Images are identified by their numbers, so their names are lost"""
    first_frame: int = 0
    """The number of the first frame in the names of items"""
    import_format: str | None = None
    """Set if the importer has another name than the exporter"""


def _describe(
    kinds: str,
    properties: str,
    detector: str | None = None,
    *notes: str,
    frame_numbers: bool = False,
    first_frame: int = 0,
    import_format: str | None = None,
) -> FormatCapabilities:
    """Kinds are written as "kind", if they are kept, or "kind>result" """
    pairs = [entry.partition(">") for entry in kinds.split()]
    return FormatCapabilities(
        kinds={Kind(kind): Kind(result or kind) for kind, _, result in pairs},
        properties=frozenset(map(Property, properties.split())),
        detector=detector,
        notes=notes,
        frame_numbers=frame_numbers,
        first_frame=first_frame,
        import_format=import_format,
    )


_ALL_VECTORS = "tag rectangle rotated_rectangle ellipse polygon polyline points"
_ALL_KINDS = f"{_ALL_VECTORS} mask skeleton"
_ALL_PROPERTIES = "attributes tracks groups z_order occluded instances"
_AREAS_TO_MASKS = "rectangle>mask rotated_rectangle>mask ellipse>mask polygon>mask mask"
_AREAS_TO_BOXES = (
    "rectangle rotated_rectangle>rectangle ellipse>rectangle polygon>rectangle mask>rectangle"
)
_AREAS_TO_POLYGONS = "rectangle rotated_rectangle>polygon ellipse>polygon polygon"

_GROUPS_ARE_OBJECTS = "The shapes of a group are merged into one object."
_ROTATION_IS_AN_ATTRIBUTE = (
    "The rotation is only stored as an attribute, so other applications can ignore it."
)
ROTATION_IS_IGNORED = (
    "Rotated boxes are exported without the rotation. Convert the shapes to get enclosing boxes."
)
_LAST_CLASS_WINS = "Where objects overlap, only the class of the top one is kept."

CAPABILITIES: Mapping[str, FormatCapabilities] = {
    # General
    "CVAT for images 1.1": _describe(
        f"{_ALL_KINDS} cuboid",
        "attributes groups z_order occluded instances",
        "cvat",
        "Coordinates are rounded to 2 decimal places.",
        import_format="CVAT 1.1",
    ),
    "CVAT for video 1.1": _describe(
        "rectangle rotated_rectangle ellipse polygon polyline points mask skeleton cuboid",
        "attributes tracks groups z_order occluded instances",
        "cvat",
        "Coordinates are rounded to 2 decimal places.",
        "Separate shapes become tracks with one frame.",
        frame_numbers=True,
        import_format="CVAT 1.1",
    ),
    "Datumaro 1.0": _describe(_ALL_KINDS, _ALL_PROPERTIES, "datumaro"),
    "COCO 1.0": _describe(
        "rectangle rotated_rectangle ellipse>mask polygon mask",
        "attributes tracks occluded instances",
        "coco_instances",
        _GROUPS_ARE_OBJECTS,
        _ROTATION_IS_AN_ATTRIBUTE,
    ),
    "COCO Keypoints 1.0": _describe(
        "skeleton", "attributes tracks occluded instances", "coco_person_keypoints"
    ),
    "COCO Panoptic 1.0": _describe(
        _AREAS_TO_MASKS,
        "instances",
        "coco_panoptic",
        "Where objects overlap, only the top one is kept.",
    ),
    "PASCAL VOC 1.1": _describe(
        "tag rectangle rotated_rectangle ellipse>mask mask",
        "attributes tracks occluded instances",
        "voc",
        _ROTATION_IS_AN_ATTRIBUTE,
    ),
    "LabelMe 3.0": _describe(
        "rectangle rotated_rectangle ellipse>mask polygon mask",
        "attributes tracks groups occluded instances",
        "label_me",
        _ROTATION_IS_AN_ATTRIBUTE,
    ),
    "LabelMe JSON 1.0": _describe(
        f"tag {_AREAS_TO_POLYGONS} polyline points mask", _ALL_PROPERTIES
    ),
    "Label Studio JSON 1.0": _describe(
        "tag rectangle rotated_rectangle ellipse polygon points mask", _ALL_PROPERTIES
    ),
    "VGG Image Annotator 1.0": _describe(
        "tag rectangle rotated_rectangle>polygon ellipse polygon polyline points mask>polygon",
        "attributes instances",
        None,
        "Holes in masks are filled, and each part of a mask becomes a polygon.",
        "Each point becomes a separate object.",
    ),
    "Supervisely 1.0": _describe(
        f"tag {_AREAS_TO_POLYGONS} polyline points mask",
        "attributes instances",
        None,
        "Each point becomes a separate object.",
    ),
    "Open Images V6 1.0": _describe(
        "tag rectangle rotated_rectangle>mask ellipse>mask polygon>mask mask",
        "occluded instances",
        "open_images",
        _GROUPS_ARE_OBJECTS,
    ),
    "TFRecord 1.0": _describe(_AREAS_TO_BOXES, "instances"),
    "FiftyOne Image Detection 1.0": _describe(
        _AREAS_TO_BOXES, "attributes tracks occluded instances"
    ),
    # YOLO
    "YOLO 1.1": _describe("rectangle", "instances", "yolo"),
    "Ultralytics YOLO Detection 1.0": _describe(
        "rectangle", "instances", "yolo_ultralytics_detection"
    ),
    "Ultralytics YOLO Detection Track 1.0": _describe(
        "rectangle",
        "tracks instances",
        "yolo_ultralytics_detection",
        import_format="Ultralytics YOLO Detection 1.0",
    ),
    "Ultralytics YOLO Segmentation 1.0": _describe(
        "ellipse>polygon polygon mask>polygon",
        "instances",
        "yolo_ultralytics_segmentation",
        "Holes in masks are filled, and each part of a mask becomes a polygon.",
    ),
    "Ultralytics YOLO Oriented Bounding Boxes 1.0": _describe(
        "rectangle rotated_rectangle", "instances", "yolo_ultralytics_oriented_boxes"
    ),
    "Ultralytics YOLO Pose 1.0": _describe("skeleton", "instances", "yolo_ultralytics_pose"),
    "Ultralytics YOLO Classification 1.0": _describe(
        "tag", "instances", "yolo_ultralytics_classification"
    ),
    # Video and tracking
    "MOT 1.1": _describe(
        "rectangle rotated_rectangle>rectangle",
        "tracks occluded instances",
        "mot_seq",
        "Tracks get new numbers.",
        ROTATION_IS_IGNORED,
        frame_numbers=True,
        first_frame=1,
    ),
    "MOTS PNG 1.0": _describe(
        "rectangle>mask rotated_rectangle>mask ellipse>mask polygon>mask mask",
        "tracks instances",
        "mots",
        "Only the shapes of tracks are exported.",
    ),
    "KITTI 1.0": _describe(
        "rectangle rotated_rectangle>mask ellipse>mask polygon>mask mask",
        "occluded instances",
        "kitti",
    ),
    "BDD100K 1.0": _describe(
        f"{_AREAS_TO_POLYGONS} polyline mask", "attributes tracks occluded instances"
    ),
    "Frame JSON 1.0": _describe(_ALL_KINDS, _ALL_PROPERTIES),
    "CSV Table 1.0": _describe(_ALL_KINDS, _ALL_PROPERTIES),
    "TSV Table 1.0": _describe(_ALL_KINDS, _ALL_PROPERTIES),
    "Parquet Table 1.0": _describe(_ALL_KINDS, _ALL_PROPERTIES),
    # Segmentation
    "Segmentation mask 1.1": _describe(
        _AREAS_TO_MASKS, "instances", "voc", _GROUPS_ARE_OBJECTS, _LAST_CLASS_WINS
    ),
    "Binary PNG Masks 1.0": _describe(_AREAS_TO_MASKS, "instances"),
    "Indexed PNG Masks 1.0": _describe(_AREAS_TO_MASKS, "", None, _LAST_CLASS_WINS),
    "CamVid 1.0": _describe(_AREAS_TO_MASKS, "", "camvid", _LAST_CLASS_WINS),
    "Cityscapes 1.0": _describe(
        _AREAS_TO_MASKS, "instances", "cityscapes", _GROUPS_ARE_OBJECTS, _LAST_CLASS_WINS
    ),
    **{
        name: _describe(f"tag {_AREAS_TO_MASKS} polyline points skeleton", _ALL_PROPERTIES)
        for name in (
            "Instance PNG Masks 1.0",
            "Instance TIFF Masks 1.0",
            "OME-TIFF Masks 1.0",
            "NumPy Masks 1.0",
            "HDF5 Annotations 1.0",
            "Zarr Annotations 1.0",
        )
    },
    # Scientific imaging
    "ImageJ ROI 1.0": _describe(
        "rectangle rotated_rectangle ellipse polygon polyline points mask", _ALL_PROPERTIES
    ),
    "QuPath GeoJSON 1.0": _describe(
        "rectangle rotated_rectangle ellipse polygon polyline points mask",
        _ALL_PROPERTIES,
        None,
        "QuPath shows ellipses as polygons.",
    ),
    "napari Layers 1.0": _describe(
        "rectangle rotated_rectangle ellipse polygon polyline points mask", "instances"
    ),
    # Classification, faces and text
    "ImageNet 1.0": _describe("tag", "", "imagenet"),
    "LFW 1.0": _describe("tag", "", "lfw", "Only one tag per image is kept."),
    "Market-1501 1.0": _describe(
        "tag",
        "",
        "market1501",
        'Only the tags of the class "market-1501" with its specific attributes are exported.',
    ),
    "VGGFace2 1.0": _describe(
        "tag rectangle rotated_rectangle>rectangle points>tag",
        "",
        "vgg_face2",
        "An image can only have one box.",
        "Only the points of facial landmarks are kept.",
        ROTATION_IS_IGNORED,
    ),
    "WiderFace 1.0": _describe(
        "tag rectangle rotated_rectangle>rectangle",
        "occluded instances",
        "wider_face",
        ROTATION_IS_IGNORED,
    ),
    "ICDAR Localization 1.0": _describe(
        "rectangle rotated_rectangle>rectangle polygon",
        "instances",
        "icdar_text_localization",
        'The classes are replaced with "icdar". Of the attributes, only "text" is kept.',
        ROTATION_IS_IGNORED,
    ),
    "ICDAR Recognition 1.0": _describe(
        " ".join(f"{kind}>tag" for kind in _ALL_KINDS.split()),
        "",
        "icdar_word_recognition",
        'Only the attribute "text" of the annotations that have it is exported.',
    ),
    "ICDAR Segmentation 1.0": _describe(
        _AREAS_TO_MASKS,
        "instances",
        "icdar_text_segmentation",
        'The classes are replaced with "icdar". Objects need the attributes of the format.',
    ),
}
"""By the display name of the exporter"""


def get_import_format(export_format: str) -> str | None:
    """Find the importer of the files made by an exporter"""
    name = CAPABILITIES[export_format].import_format or export_format
    return name if name in IMPORT_FORMATS else None
