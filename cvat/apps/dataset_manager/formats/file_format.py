# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

"""
The common part of the formats that are implemented without a Datumaro plugin.

A format only converts records to files and back. Media, labels, image sizes and the registration
of the exporter and the importer are handled here.

Exported archives contain a manifest with the label definitions and the image list,
which most of the formats cannot represent. It is optional for the import.
"""

from __future__ import annotations

import json
import shutil
import zipfile
from abc import ABC, abstractmethod
from collections.abc import Iterable, Iterator, Sequence
from functools import lru_cache
from importlib.util import find_spec
from pathlib import Path, PurePosixPath
from typing import Any, ClassVar

import datumaro as dm
from attrs import define, field
from datumaro.util.image import IMAGE_EXTENSIONS

from cvat.apps.dataset_manager.bindings import (
    RECORDS_DATASET_FORMAT,
    CvatExportError,
    CvatImportError,
    GetCVATDataExtractor,
    NoMediaInAnnotationFileError,
    import_dm_annotations,
)
from cvat.apps.dataset_manager.util import make_zip_archive

from .records import ImageRecord, Record, RecordType, annotation_to_record, record_to_annotation
from .registry import exporter, importer

MANIFEST_NAME = "cvat_dataset.json"
MANIFEST_VERSION = 1
IMAGES_DIR = "images"
ANNOTATIONS_DIR = "annotations"
UNKNOWN_LABEL = "object"
"""The label of the objects in the files without classes"""

_ANNOTATION_DIRS = frozenset({ANNOTATIONS_DIR, "labels", "masks"})
_DATASET_DIRS = _ANNOTATION_DIRS | {IMAGES_DIR}
_SUBSET_NAMES = frozenset({"train", "training", "val", "valid", "validation", "test", "testing"})


@define(kw_only=True)
class DatasetContext:
    """What a format knows about the dataset it writes or reads"""

    directory: Path
    labels: list[dict[str, Any]] = field(factory=list)
    """Like in the manifest: name, and either the parent or the skeleton structure, if any"""
    images: list[ImageRecord] | None = None
    """The images listed in the manifest, if there is one"""
    media: dict[str, Path] = field(factory=dict)
    """The images found in the dataset by their path without the extension"""

    @property
    def label_names(self) -> list[str]:
        return [label["name"] for label in self.labels if not label.get("parent")]

    def resolve(self, *parts: str) -> Path:
        """Get a path inside of the dataset directory. The parts can come from untrusted files."""
        path = self.directory.joinpath(*parts)
        if not path.resolve().is_relative_to(self.directory.resolve()):
            raise CvatImportError(f"The path '{path}' is outside of the dataset")
        return path

    def annotation_path(self, image: ImageRecord, suffix: str) -> Path:
        path = self.resolve(ANNOTATIONS_DIR, image.subset, image.id + suffix)
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def find_media(self, image: ImageRecord) -> Path | None:
        for key in (f"{IMAGES_DIR}/{image.subset}/{image.id}", image.id):
            if path := self.media.get(key):
                return path
        suffix = "/" + image.id
        matches = [path for key, path in self.media.items() if key.endswith(suffix)]
        return matches[0] if len(matches) == 1 else None

    def fill_size(self, image: ImageRecord) -> ImageRecord:
        """Read the image size from the image, if the annotation file does not have it"""
        if image.size is None and (path := self.find_media(image)):
            image.size = dm.Image.from_file(path=str(path)).size
        return image

    def iter_annotation_files(self, *suffixes: str) -> Iterator[tuple[ImageRecord, Path]]:
        """
        Find the files that describe one image each.
        Without a manifest, the image name is the file name.
        """
        if self.images is not None:
            for image in self.images:
                for suffix in suffixes:
                    path = self.resolve(ANNOTATIONS_DIR, image.subset, image.id + suffix)
                    if path.exists():
                        yield image, path
            return

        for path in sorted(self.directory.rglob("*")):
            suffix = next((s for s in suffixes if path.name.lower().endswith(s)), None)
            if suffix:
                image = image_from_path(path.relative_to(self.directory).as_posix()[: -len(suffix)])
                yield self.fill_size(image), path


def image_from_path(path: str) -> ImageRecord:
    """Guess the subset from the directories, e.g. annotations/train/dir/name"""
    parts = list(PurePosixPath(path).parts)
    if len(parts) > 1 and parts[0] in _DATASET_DIRS:
        parts.pop(0)
    subset = dm.DEFAULT_SUBSET_NAME
    if len(parts) > 1 and parts[0].lower() in _SUBSET_NAMES:
        subset = parts.pop(0)
    return ImageRecord(id="/".join(parts), subset=subset)


def split_file_name(file_name: str) -> tuple[str, str]:
    """Split a path or a URL into the image id and the extension"""
    path = PurePosixPath(file_name.replace("\\", "/"))
    ext = path.suffix if path.suffix.lower() in IMAGE_EXTENSIONS else ""
    name = str(path)
    return (name[: -len(ext)] if ext else name).lstrip("/"), ext


@lru_cache(maxsize=1)
def _load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None


def find_first_json(paths: Iterable[Path]) -> Any:
    """Read one of the JSON files, to detect its format. The formats share the last result."""
    path = next((path for path in paths if path.suffix.lower() == ".json"), None)
    return _load_json(path) if path else None


def convert_attribute(value: Any) -> Any:
    """Restore the type of an attribute stored as text"""
    if not isinstance(value, str):
        return value
    if value.lower() in ("true", "false"):
        return value.lower() == "true"
    try:
        return float(value)
    except ValueError:
        return value


class FileFormat(ABC):
    NAME: ClassVar[str]
    VERSION: ClassVar[str] = "1.0"
    PACKAGE: ClassVar[str | None] = None
    """The Python package that has to be installed to use the format"""
    FILE_EXT: ClassVar[str | None] = None
    """Set if annotations can be imported from a file of this type without an archive"""

    DETECT_SUFFIXES: ClassVar[tuple[str, ...]] = ()
    """The files that only this format uses"""

    @abstractmethod
    def write(self, images: Iterable[ImageRecord], context: DatasetContext) -> None: ...

    @abstractmethod
    def read(self, context: DatasetContext) -> Iterable[ImageRecord]: ...

    def media_path(self, image: ImageRecord) -> str:
        return f"{IMAGES_DIR}/{image.subset}/{image.file_name}"

    def detect(self, paths: Sequence[Path]) -> bool:
        """
        Check if a dataset without a manifest can belong to this format

        :param paths: All the files, except for the images
        """
        return any(path.name.lower().endswith(self.DETECT_SUFFIXES) for path in paths)

    def is_media(self, path: Path) -> bool:
        """Check if a file with an image extension, relative to the dataset, is not annotations"""
        return path.parts[0] not in _ANNOTATION_DIRS


def _labels_to_json(categories: dm.CategoriesInfo) -> list[dict[str, Any]]:
    labels = categories.get(dm.AnnotationType.label, dm.LabelCategories())
    skeletons = categories.get(dm.AnnotationType.points, dm.PointsCategories()).items
    result = []
    for index, label in enumerate(labels.items):
        entry: dict[str, Any] = {"name": label.name}
        if label.parent:
            entry["parent"] = label.parent
        if skeleton := skeletons.get(index):
            entry["skeleton"] = {
                "points": skeleton.labels,
                "joints": sorted(map(list, skeleton.joints)),
            }
        result.append(entry)
    return result


def _add_label(categories: dm.CategoriesInfo, record: Record) -> None:
    labels = categories[dm.AnnotationType.label]
    index, _ = labels.find(record.label)
    if index is None:
        index = labels.add(record.label)
        if record.type is RecordType.SKELETON:
            categories[dm.AnnotationType.points].add(index, [e.label for e in record.elements])
    for element in record.elements:
        if labels.find(element.label, record.label)[0] is None:
            labels.add(element.label, record.label)


def _make_categories(labels: list[dict[str, Any]]) -> dm.CategoriesInfo:
    label_categories = dm.LabelCategories()
    point_categories = dm.PointsCategories()
    for label in labels:
        index = label_categories.add(label["name"], label.get("parent"))
        if skeleton := label.get("skeleton"):
            point_categories.add(index, skeleton["points"], skeleton["joints"])
    return {
        dm.AnnotationType.label: label_categories,
        dm.AnnotationType.points: point_categories,
    }


def write_dataset(
    file_format: FileFormat, dataset: dm.IDataset, directory: Path, *, save_media: bool
) -> None:
    context = DatasetContext(directory=directory, labels=_labels_to_json(dataset.categories()))
    image_list = []

    def iter_images() -> Iterator[ImageRecord]:
        labels = dataset.categories()[dm.AnnotationType.label]
        for item in dataset:
            media = item.media if isinstance(item.media, dm.Image) else None
            image = ImageRecord(
                id=item.id,
                ext=media.ext if media and media.ext else "",
                subset=item.subset,
                size=media.size if media else None,
                frame=item.attributes.get("frame"),
            )
            if save_media and media and media.has_data:
                path = context.resolve(file_format.media_path(image))
                path.parent.mkdir(parents=True, exist_ok=True)
                media.save(str(path))
            image_list.append(
                {
                    "id": image.id,
                    "ext": image.ext,
                    "subset": image.subset,
                    "size": image.size,
                    "frame": image.frame,
                }
            )
            image.records = [
                annotation_to_record(annotation, labels) for annotation in item.annotations
            ]
            yield image

    file_format.write(iter_images(), context)
    manifest = {
        "version": MANIFEST_VERSION,
        "format": f"{file_format.NAME} {file_format.VERSION}",
        "labels": context.labels,
        "images": image_list,
    }
    (directory / MANIFEST_NAME).write_text(json.dumps(manifest, indent=1), encoding="utf-8")


def read_manifest(directory: Path) -> dict[str, Any] | None:
    path = directory / MANIFEST_NAME
    if not path.is_file():
        return None
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if manifest["version"] > MANIFEST_VERSION:
        raise CvatImportError(
            f"The dataset was exported by a newer application (version {manifest['version']})"
        )
    return manifest


def _find_root(directory: Path) -> Path:
    """Skip the directory that some archivers put all the files into"""
    entries = list(directory.iterdir())
    if (
        len(entries) == 1
        and entries[0].is_dir()
        and entries[0].name.lower() not in _DATASET_DIRS | _SUBSET_NAMES
    ):
        return _find_root(entries[0])
    return directory


def read_dataset(file_format: FileFormat, directory: Path) -> dm.Dataset:
    directory = _find_root(directory)
    context = DatasetContext(
        directory=directory,
        media={
            path.relative_to(directory).with_suffix("").as_posix(): path
            for path in sorted(directory.rglob("*"))
            if path.suffix.lower() in IMAGE_EXTENSIONS
            and file_format.is_media(path.relative_to(directory))
        },
    )
    images: dict[tuple[str, str], ImageRecord] = {}
    if manifest := read_manifest(directory):
        context.labels = manifest["labels"]
        context.images = [
            ImageRecord(**{**image, "size": image["size"] and tuple(image["size"])})
            for image in manifest["images"]
        ]
        images = {(image.subset, image.id): image for image in context.images}

    categories = _make_categories(context.labels)
    items: dict[tuple[str, str], dm.DatasetItem] = {}

    def add_item(image: ImageRecord) -> None:
        for record in image.records:
            _add_label(categories, record)
        path = context.find_media(image)
        media = None
        if path:
            media = dm.Image.from_file(path=str(path), size=image.size)
        elif image.size:
            media = dm.Image.from_file(path=image.file_name, ext=image.ext, size=image.size)
        key = (image.subset, image.id)
        annotations = [
            record_to_annotation(record, categories[dm.AnnotationType.label])
            for record in image.records
        ]
        if key in items:
            items[key].annotations.extend(annotations)
            return
        items[key] = dm.DatasetItem(
            id=image.id,
            subset=image.subset,
            media=media,
            annotations=annotations,
            attributes={} if image.frame is None else {"frame": image.frame},
        )

    for image in file_format.read(context):
        add_item(image)
    for key, image in images.items():
        if key not in items:
            add_item(image)
    if not items:
        raise CvatImportError(f"No '{file_format.NAME}' annotations were found in the dataset")

    dataset = dm.Dataset.from_iterable(items.values(), categories=categories)
    dataset._format = RECORDS_DATASET_FORMAT
    dataset._source_path = str(directory)
    return dataset


def is_available(package: str | None) -> bool:
    return package is None or find_spec(package) is not None


FILE_FORMATS: dict[str, FileFormat] = {}
"""By the display names in the registry"""


def register(format_class: type[FileFormat]) -> type[FileFormat]:
    """Class decorator that makes a format available for the export and import"""
    file_format = format_class()
    FILE_FORMATS[f"{file_format.NAME} {file_format.VERSION}"] = file_format
    enabled = is_available(file_format.PACKAGE)

    @exporter(name=file_format.NAME, ext="ZIP", version=file_format.VERSION, enabled=enabled)
    def _export(dst_file, temp_dir, instance_data, save_images=False):
        try:
            with GetCVATDataExtractor(instance_data, include_images=save_images) as extractor:
                write_dataset(file_format, extractor, Path(temp_dir), save_media=save_images)
        except ValueError as ex:
            raise CvatExportError(str(ex)) from ex
        make_zip_archive(temp_dir, dst_file)

    file_ext = file_format.FILE_EXT

    @importer(
        name=file_format.NAME,
        ext=f"{file_ext}, ZIP" if file_ext else "ZIP",
        version=file_format.VERSION,
        enabled=enabled,
    )
    def _import(src_file, temp_dir, instance_data, load_data_callback=None, **kwargs):
        if zipfile.is_zipfile(src_file):
            with zipfile.ZipFile(src_file) as archive:
                archive.extractall(temp_dir)
        elif not file_ext:
            raise CvatImportError(f"'{file_format.NAME}' has to be imported from a ZIP archive")
        elif load_data_callback:
            raise NoMediaInAnnotationFileError()
        else:
            shutil.copy(src_file.name, Path(temp_dir, f"annotations.{file_ext.lower()}"))

        try:
            dataset = read_dataset(file_format, Path(temp_dir))
        except (
            ValueError,
            KeyError,
            TypeError,
            IndexError,
            OSError,
            zipfile.BadZipFile,
        ) as ex:
            raise CvatImportError(
                f"Can't read the '{file_format.NAME}' annotations: {type(ex).__name__}: {ex}"
            ) from ex
        if load_data_callback is not None:
            load_data_callback(dataset, instance_data)
        import_dm_annotations(dataset, instance_data)

    return format_class
