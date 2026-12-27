# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

"""
Formats that store objects as pixel values.

An instance image has the number of an object in each pixel, and 0 in the background. Overlapping
objects do not fit into one image, so there can be several of them, called planes here.
Objects without an area, and the properties of all objects, are stored next to the pixels as JSON.
"""

from __future__ import annotations

import json
from abc import abstractmethod
from collections.abc import Iterable, Iterator, Sequence
from contextlib import nullcontext
from pathlib import Path
from typing import Any, ClassVar

import cv2
import numpy as np
from attrs import define

from .file_format import (
    ANNOTATIONS_DIR,
    IMAGES_DIR,
    UNKNOWN_LABEL,
    DatasetContext,
    FileFormat,
    image_from_path,
    register,
)
from .records import AREA_TYPES, ImageRecord, Record, RecordType

_OBJECTS_KEY = "objects"
_INSTANCES_KEY = "instances"
_CLASSES_KEY = "classes"

_TIFF_SUFFIXES = (".tif", ".tiff")


@define
class LabelImages:
    instances: np.ndarray
    """Object numbers, shaped (planes, height, width)"""
    classes: np.ndarray
    """Class numbers, starting from 1 in the order of labels, in the same shape"""
    objects: list[dict[str, Any]]
    """JSON records. The objects drawn in the images have the "plane" and the "value" of pixels."""


def _smallest_type(maximum: int) -> type[np.unsignedinteger]:
    return next(t for t in (np.uint8, np.uint16, np.uint32) if maximum <= np.iinfo(t).max)


def add_to_planes(planes: list[np.ndarray], mask: np.ndarray, value: int) -> int:
    """Draw a mask in the first plane where nothing overlaps with it, returns the plane index"""
    index = next((i for i, plane in enumerate(planes) if not plane[mask].any()), len(planes))
    if index == len(planes):
        planes.append(np.zeros(mask.shape, dtype=np.uint32))
    planes[index][mask] = value
    return index


def encode(image: ImageRecord, label_names: list[str]) -> LabelImages:
    size = image.require_size()
    planes = [np.zeros(size, dtype=np.uint32)]
    classes_by_value = [0]
    objects = []
    value = 0
    for record in sorted(image.records, key=lambda record: record.z_order):
        mask = record.to_mask(*size) if record.type in AREA_TYPES else None
        if mask is None or not mask.any():
            # Tiny objects may not cover the center of any pixel
            objects.append(record.to_json())
            continue

        value += 1
        index = add_to_planes(planes, mask, value)
        classes_by_value.append(label_names.index(record.label) + 1)
        fields = record.replace(type=RecordType.MASK, mask=mask, rotation=0).to_json()
        del fields["rle"]
        objects.append({**fields, "plane": index, "value": value})

    instances = np.stack(planes)
    return LabelImages(
        instances=instances.astype(_smallest_type(value)),
        classes=np.array(classes_by_value, dtype=_smallest_type(len(label_names)))[instances],
        objects=objects,
    )


def decode(
    instances: np.ndarray,
    objects: list[dict[str, Any]],
    *,
    classes: np.ndarray | None = None,
    label_names: list[str] | None = None,
) -> list[Record]:
    """Pixels without a description become objects of the class image, or of an unknown class"""
    if instances.ndim == 2:
        instances = instances[np.newaxis]
    if instances.ndim != 3 or instances.dtype.kind not in "iub":
        raise ValueError(
            f"Expected integer label images, got {instances.dtype} shaped {instances.shape}"
        )
    if len(instances) > instances.shape[2] and instances.shape[2] in (3, 4):
        raise ValueError("Expected label images, got a color image")
    described = {}
    records = []
    for data in objects:
        data = dict(data)
        if "value" in data:
            described[data.pop("plane"), data.pop("value")] = data
        else:
            records.append(Record.from_json(data))

    for index, plane in enumerate(instances):
        for value in np.unique(plane):
            if value == 0:
                continue
            mask = plane == value
            fields = described.get((index, int(value)))
            if fields is None:
                label = UNKNOWN_LABEL
                if classes is not None:
                    label = _label_name(
                        int(classes.reshape(instances.shape)[index][mask][0]), label_names
                    )
                fields = {"type": RecordType.MASK, "label": label}
            records.append(Record.from_json(fields).replace(mask=mask))
    return records


def _label_name(value: int, label_names: list[str] | None) -> str:
    if label_names and value <= len(label_names):
        return label_names[value - 1]
    return f"class_{value}"


class _LabelImageFormat(FileFormat):
    def is_media(self, path: Path) -> bool:
        # Label images have the same extensions as the annotated images
        return path.parts[0] == IMAGES_DIR


class _InstanceImageFormat(_LabelImageFormat):
    """An instance image and a JSON file with the objects, for each annotated image"""

    SUFFIXES: ClassVar[tuple[str, ...]]

    @abstractmethod
    def write_images(self, label_images: LabelImages, path: Path) -> None: ...

    @abstractmethod
    def read_images(self, path: Path) -> np.ndarray: ...

    def is_extra_plane(self, path: Path) -> bool:
        return False

    def write(self, images: Iterable[ImageRecord], context: DatasetContext) -> None:
        for image in images:
            label_images = encode(image, context.label_names)
            self.write_images(label_images, context.annotation_path(image, self.SUFFIXES[0]))
            context.annotation_path(image, ".json").write_text(
                json.dumps({_OBJECTS_KEY: label_images.objects}), encoding="utf-8"
            )

    def read(self, context: DatasetContext) -> Iterator[ImageRecord]:
        for image, path in context.iter_annotation_files(*self.SUFFIXES):
            if path.is_relative_to(context.directory / IMAGES_DIR) or self.is_extra_plane(path):
                continue
            instances = self.read_images(path)
            json_path = path.with_name(Path(image.id).name + ".json")
            objects = []
            if json_path.is_file():
                objects = json.loads(json_path.read_text(encoding="utf-8"))[_OBJECTS_KEY]
            image.size = image.size or instances.shape[-2:]
            image.records = decode(instances, objects)
            yield image


@register
class InstancePngMasks(_InstanceImageFormat):
    """Overlapping objects are in additional files with the suffixes .1.png, .2.png, etc."""

    NAME = "Instance PNG Masks"
    SUFFIXES = (".png",)

    @staticmethod
    def _plane_path(path: Path, index: int) -> Path:
        return path.with_name(f"{path.name[:-len('.png')]}.{index}.png") if index else path

    def is_extra_plane(self, path: Path) -> bool:
        name, _, index = path.stem.rpartition(".")
        return index.isdecimal() and path.with_name(f"{name}.png").is_file()

    def write_images(self, label_images: LabelImages, path: Path) -> None:
        for index, plane in enumerate(label_images.instances):
            if plane.dtype == np.uint32:
                raise ValueError("PNG images can only have 65535 objects")
            _write_png(self._plane_path(path, index), plane)

    def read_images(self, path: Path) -> np.ndarray:
        planes = []
        while (plane_path := self._plane_path(path, len(planes))).is_file():
            planes.append(_read_png(plane_path))
        return np.stack(planes)


class _TiffMasks(_InstanceImageFormat):
    PACKAGE = "tifffile"

    def read_images(self, path: Path) -> np.ndarray:
        import tifffile

        with tifffile.TiffFile(path) as file:
            series = file.series[0]
            data = series.asarray()
            if "C" in series.axes:
                # The other channels are derived from the first one
                data = data.take(0, axis=series.axes.index("C"))
        return data


@register
class InstanceTiffMasks(_TiffMasks):
    """Overlapping objects are in additional pages. Readable as labels in ImageJ and napari."""

    NAME = "Instance TIFF Masks"
    SUFFIXES = _TIFF_SUFFIXES

    def detect(self, paths: Sequence[Path]) -> bool:
        return any(
            path.name.lower().endswith(self.SUFFIXES)
            and not path.name.lower().endswith((*OmeTiffMasks.SUFFIXES, ".labels.tif"))
            for path in paths
        )

    def write_images(self, label_images: LabelImages, path: Path) -> None:
        import tifffile

        tifffile.imwrite(path, label_images.instances, photometric="minisblack", compression="zlib")


@register
class OmeTiffMasks(_TiffMasks):
    """The channels are the object numbers and the class numbers, the Z axis is for overlaps"""

    NAME = "OME-TIFF Masks"
    DETECT_SUFFIXES = (".ome.tif", ".ome.tiff")
    SUFFIXES = (".ome.tif", ".ome.tiff")

    def write_images(self, label_images: LabelImages, path: Path) -> None:
        import tifffile

        channels = [label_images.instances, label_images.classes]
        data = np.stack(channels, axis=1).astype(np.result_type(*channels))
        tifffile.imwrite(
            path,
            data,
            photometric="minisblack",
            compression="zlib",
            ome=True,
            metadata={"axes": "ZCYX", "Channel": {"Name": [_INSTANCES_KEY, _CLASSES_KEY]}},
        )


def _write_png(path: Path, image: np.ndarray) -> None:
    # imwrite() cannot open non-ASCII paths on Windows
    _, data = cv2.imencode(".png", image)
    path.write_bytes(data.tobytes())


def _read_png(path: Path) -> np.ndarray:
    data = cv2.imdecode(np.frombuffer(path.read_bytes(), np.uint8), cv2.IMREAD_UNCHANGED)
    if data is None:
        raise ValueError(f"'{path.name}' is not a valid image")
    if data.ndim == 3:
        raise ValueError(f"'{path.name}' is a color image, not a label image")
    return data


@register
class IndexedPngMasks(_LabelImageFormat):
    """
    Semantic segmentation: the pixels are the positions of classes in classes.txt, starting from 1.
    The next object in the Z order replaces the pixels of the previous ones.
    """

    NAME = "Indexed PNG Masks"
    _CLASSES_FILE = "classes.txt"
    DETECT_SUFFIXES = (_CLASSES_FILE,)

    def write(self, images: Iterable[ImageRecord], context: DatasetContext) -> None:
        names = context.label_names
        if len(names) > np.iinfo(np.uint8).max:
            raise ValueError("Indexed PNG images can only have 255 classes")
        (context.directory / self._CLASSES_FILE).write_text("\n".join(names), encoding="utf-8")
        for image in images:
            size = image.require_size()
            classes = np.zeros(size, dtype=np.uint8)
            for record in sorted(image.records, key=lambda record: record.z_order):
                if record.type in AREA_TYPES:
                    classes[record.to_mask(*size)] = names.index(record.label) + 1
            _write_png(context.annotation_path(image, ".png"), classes)

    def read(self, context: DatasetContext) -> Iterator[ImageRecord]:
        names = context.label_names
        classes_path = context.directory / self._CLASSES_FILE
        if classes_path.is_file():
            names = classes_path.read_text(encoding="utf-8").splitlines()
        for image, path in context.iter_annotation_files(".png"):
            if path.is_relative_to(context.directory / IMAGES_DIR):
                continue
            # OpenCV would expand the palette, which most of the applications use for the classes
            classes = _read_palette_png(path)
            image.size = image.size or classes.shape
            image.records = [
                Record(
                    type=RecordType.MASK,
                    label=_label_name(int(value), names),
                    mask=classes == value,
                )
                for value in np.unique(classes)
                if value
            ]
            yield image


def _read_palette_png(path: Path) -> np.ndarray:
    from PIL import Image

    with Image.open(path) as image:
        if image.mode not in ("1", "L", "P", "I;16", "I"):
            raise ValueError(f"'{path.name}' is a color image, not an indexed image")
        return np.asarray(image).astype(np.int32)


@register
class BinaryPngMasks(_LabelImageFormat):
    """One black and white image per object: annotations/subset/image/label/number.png"""

    NAME = "Binary PNG Masks"
    _FOREGROUND = 255

    def write(self, images: Iterable[ImageRecord], context: DatasetContext) -> None:
        for image in images:
            size = image.require_size()
            for index, record in enumerate(image.records):
                if record.type in AREA_TYPES:
                    path = context.annotation_path(image, f"/{record.label}/{index:04}.png")
                    _write_png(path, record.to_mask(*size).astype(np.uint8) * self._FOREGROUND)

    def read(self, context: DatasetContext) -> Iterator[ImageRecord]:
        if context.images is not None:
            for image in context.images:
                directory = context.resolve(ANNOTATIONS_DIR, image.subset, image.id)
                for label in context.label_names:
                    for path in sorted((directory / label).glob("*.png")):
                        image.records.append(self._read_mask(path, label))
                yield image
            return

        for path in sorted(context.directory.rglob("*.png")):
            relative_path = path.relative_to(context.directory)
            if not self.is_media(relative_path):
                if len(relative_path.parts) < 3:
                    raise ValueError(f"'{relative_path}': expected the path image/label/name.png")
                image = image_from_path(relative_path.parent.parent.as_posix())
                record = self._read_mask(path, relative_path.parent.name)
                image.size = record.mask.shape
                image.records = [record]
                yield image

    @staticmethod
    def _read_mask(path: Path, label: str) -> Record:
        mask = _read_png(path)
        values = np.unique(mask)
        if len(values) > 2:
            raise ValueError(f"'{path.name}' is not a binary mask, it has {len(values)} values")
        return Record(type=RecordType.MASK, label=label, mask=mask > 0)


@register
class NumpyMasks(_LabelImageFormat):
    """
    One .npz file per image with the arrays "instances" and "classes", and JSON text in "objects".
    Instance or binary masks can also be imported from .npy files.
    """

    NAME = "NumPy Masks"
    DETECT_SUFFIXES = (".npz", ".npy")

    def write(self, images: Iterable[ImageRecord], context: DatasetContext) -> None:
        for image in images:
            label_images = encode(image, context.label_names)
            np.savez_compressed(
                context.annotation_path(image, ".npz"),
                **{
                    _INSTANCES_KEY: label_images.instances,
                    _CLASSES_KEY: label_images.classes,
                    _OBJECTS_KEY: np.array(json.dumps(label_images.objects)),
                },
            )

    def read(self, context: DatasetContext) -> Iterator[ImageRecord]:
        for image, path in context.iter_annotation_files(".npz", ".npy"):
            # Pickled arrays can execute code
            data = np.load(path, allow_pickle=False)
            arrays = {_INSTANCES_KEY: data} if isinstance(data, np.ndarray) else dict(data)
            if _INSTANCES_KEY not in arrays:
                raise ValueError(f"'{path.name}' has no '{_INSTANCES_KEY}' array")
            instances = arrays[_INSTANCES_KEY]
            image.size = image.size or instances.shape[-2:]
            image.records = decode(
                instances,
                json.loads(str(arrays.get(_OBJECTS_KEY, "[]"))),
                classes=arrays.get(_CLASSES_KEY),
                label_names=context.label_names,
            )
            yield image


class _HierarchicalFormat(_LabelImageFormat):
    """One container: a group per image with "instances" and "classes", and the attribute "objects" """

    CONTAINER: ClassVar[str]

    @abstractmethod
    def open(self, path: Path, mode: str) -> Any: ...

    @abstractmethod
    def create_array(self, group: Any, name: str, data: np.ndarray) -> None: ...

    def write(self, images: Iterable[ImageRecord], context: DatasetContext) -> None:
        with self.open(context.directory / self.CONTAINER, "w") as root:
            root.attrs["version"] = self.VERSION
            root.attrs["labels"] = json.dumps(context.label_names)
            for index, image in enumerate(images):
                label_images = encode(image, context.label_names)
                # Image names can contain any characters, unlike group names
                group = root.create_group(f"{index:06}")
                group.attrs["image"] = image.file_name
                group.attrs["image_id"] = image.id
                group.attrs["subset"] = image.subset
                self.create_array(group, _INSTANCES_KEY, label_images.instances)
                self.create_array(group, _CLASSES_KEY, label_images.classes)
                # HDF5 limits the size of attributes, but not of arrays
                objects = json.dumps(label_images.objects).encode("utf-8")
                self.create_array(group, _OBJECTS_KEY, np.frombuffer(objects, dtype=np.uint8))

    def read(self, context: DatasetContext) -> Iterator[ImageRecord]:
        for path in sorted(context.directory.rglob("*" + Path(self.CONTAINER).suffix)):
            with self.open(path, "r") as root:
                label_names = json.loads(root.attrs["labels"])
                for name in sorted(root):
                    group = root[name]
                    image_id = group.attrs["image_id"]
                    instances = group[_INSTANCES_KEY][...]
                    yield ImageRecord(
                        id=image_id,
                        ext=group.attrs["image"][len(image_id) :],
                        subset=group.attrs["subset"],
                        size=instances.shape[-2:],
                        records=decode(
                            instances,
                            json.loads(group[_OBJECTS_KEY][...].tobytes()),
                            classes=group[_CLASSES_KEY][...],
                            label_names=label_names,
                        ),
                    )


@register
class Hdf5Annotations(_HierarchicalFormat):
    NAME = "HDF5 Annotations"
    DETECT_SUFFIXES = (".h5",)
    PACKAGE = "h5py"
    FILE_EXT = "H5"
    CONTAINER = "annotations.h5"

    def open(self, path: Path, mode: str) -> Any:
        import h5py

        return h5py.File(path, mode)

    def create_array(self, group: Any, name: str, data: np.ndarray) -> None:
        group.create_dataset(name, data=data, compression="gzip")


@register
class ZarrAnnotations(_HierarchicalFormat):
    NAME = "Zarr Annotations"
    PACKAGE = "zarr"
    CONTAINER = "annotations.zarr"

    def detect(self, paths: Sequence[Path]) -> bool:
        return any(part.endswith(".zarr") for path in paths for part in path.parts)

    def open(self, path: Path, mode: str) -> Any:
        import zarr

        # Unlike HDF5 files, directory stores do not have to be closed
        return nullcontext(zarr.open_group(path, mode=mode))

    def create_array(self, group: Any, name: str, data: np.ndarray) -> None:
        group.create_array(name, data=data)
