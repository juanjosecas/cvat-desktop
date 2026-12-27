# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

"""
Reads and writes dataset files with the registered adapters, without a project in the database.
"""

import shutil
import time
import zipfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO

import datumaro as dm
from datumaro.util.image import IMAGE_EXTENSIONS

from cvat.apps.dataset_manager.bindings import (
    CommonData,
    CvatExportError,
    DatasetInstance,
    ProjectData,
)
from cvat.apps.dataset_manager.formats.registry import make_exporter, make_importer
from cvat.apps.dataset_manager.util import TmpDirManager

_TMP_PREFIX = "interchange-"
_ARCHIVE_NAME = "dataset.zip"
_DATASET_DIR = "dataset"
# The pixels without annotations are read as an object of this class
_BACKGROUND_LABEL = "background"
_BACKGROUND_FORMATS = frozenset({"Cityscapes 1.0"})


class _DatasetIsRead(Exception):
    """Stops an adapter before it matches the dataset with a project"""


def pack_source(source: Path, archive_path: Path) -> None:
    """
    Make the archive that the adapters expect from a directory or a single file.
    A ZIP archive with only ROIs is a single file as well: it is the ROI set of one image.
    """
    if source.is_dir():
        files = {path.relative_to(source): path for path in source.rglob("*") if path.is_file()}
    elif zipfile.is_zipfile(source):
        with zipfile.ZipFile(source) as archive:
            names = [name for name in archive.namelist() if not name.endswith("/")]
        if not names or not all(name.lower().endswith(".roi") for name in names):
            shutil.copyfile(source, archive_path)
            return
        files = {Path(source.name): source}
    else:
        files = {Path(source.name): source}

    with zipfile.ZipFile(archive_path, "w") as archive:
        for name, path in files.items():
            archive.write(path, name)


@contextmanager
def unpack_source(source: Path) -> Iterator[Path]:
    """Get a directory with the files of a dataset"""
    if source.is_dir():
        yield source
        return
    with TmpDirManager.get_tmp_directory(prefix=_TMP_PREFIX) as temp_dir:
        archive_path = Path(temp_dir, _ARCHIVE_NAME)
        pack_source(source, archive_path)
        dataset_dir = Path(temp_dir, _DATASET_DIR)
        with zipfile.ZipFile(archive_path) as archive:
            archive.extractall(dataset_dir)
        archive_path.unlink()
        yield dataset_dir


@contextmanager
def open_dataset(
    source: Path,
    format_name: str,
    instance_data: ProjectData | CommonData | DatasetInstance | None = None,
) -> Iterator[dm.Dataset]:
    """
    Read a dataset from an archive, a directory or an annotation file.
    The dataset is lazy, and can only be used inside of the context.

    :param instance_data: Where the dataset will be imported to. It provides
        the image sizes to the formats that do not store them.
    """

    def receive_dataset(dataset: dm.Dataset, _) -> None:
        nonlocal result
        result = dataset
        raise _DatasetIsRead

    result = None
    with TmpDirManager.get_tmp_directory(prefix=_TMP_PREFIX) as temp_dir:
        archive_path = Path(temp_dir, _ARCHIVE_NAME)
        pack_source(source, archive_path)
        dataset_dir = Path(temp_dir, _DATASET_DIR)
        dataset_dir.mkdir()
        with archive_path.open("rb") as archive:
            try:
                make_importer(format_name)(
                    archive,
                    str(dataset_dir),
                    instance_data or DatasetInstance(),
                    load_data_callback=receive_dataset,
                    conv_mask_to_poly=False,
                )
            except _DatasetIsRead:
                pass
        assert result is not None, f"The importer of '{format_name}' did not provide a dataset"
        if format_name in _BACKGROUND_FORMATS:
            result.transform("remap_labels", mapping={_BACKGROUND_LABEL: ""}, default="keep")
        yield result


def save_dataset(
    dataset: dm.IDataset,
    format_name: str,
    target: Path,
    *,
    save_media: bool = False,
) -> None:
    """Write a dataset to an archive"""
    write_with_adapter(
        lambda file, temp_dir: make_exporter(format_name)(
            file, temp_dir, DatasetInstance(dataset), save_images=save_media
        ),
        target,
    )


def write_with_adapter(write: Callable[[BinaryIO, str], None], target: Path) -> None:
    """Write an archive, or a directory if the target has no .zip extension"""
    if target.suffix.lower() != ".zip" and target.exists() and any(target.iterdir()):
        raise CvatExportError(f"The directory '{target}' is not empty")
    target.parent.mkdir(parents=True, exist_ok=True)

    with TmpDirManager.get_tmp_directory(prefix=_TMP_PREFIX) as temp_dir:
        archive_path = Path(temp_dir, _ARCHIVE_NAME)
        dataset_dir = Path(temp_dir, _DATASET_DIR)
        dataset_dir.mkdir()
        with archive_path.open("wb") as file:
            write(file, str(dataset_dir))

        if target.suffix.lower() != ".zip":
            with zipfile.ZipFile(archive_path) as archive:
                archive.extractall(target)
            return
        # The target is only replaced by a complete file
        partial_path = target.with_name(f".{target.name}.part")
        try:
            _compress(archive_path, partial_path)
            partial_path.replace(target)
        finally:
            partial_path.unlink(missing_ok=True)


def _compress(source: Path, target: Path) -> None:
    """Compress annotations. Images are already compressed."""
    with (
        zipfile.ZipFile(source) as source_archive,
        zipfile.ZipFile(target, "w") as target_archive,
    ):
        for name in source_archive.namelist():
            is_image = Path(name).suffix.lower() in IMAGE_EXTENSIONS
            with (
                source_archive.open(name) as source_file,
                target_archive.open(
                    _make_zip_info(name, compress=not is_image), "w", force_zip64=True
                ) as target_file,
            ):
                shutil.copyfileobj(source_file, target_file)


def _make_zip_info(name: str, *, compress: bool) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name, date_time=time.localtime()[:6])
    info.compress_type = zipfile.ZIP_DEFLATED if compress else zipfile.ZIP_STORED
    return info
