# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

"""
The operations of the import/export manager. The command line and the REST API only call these.
"""

import base64
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import Any
from xml.sax.saxutils import quoteattr

import cv2
import datumaro as dm
import numpy as np
from attrs import define, evolve, field, frozen
from datumaro.components.errors import DatasetError, DatasetImportError
from django.db import transaction

from cvat.apps.dataset_manager.bindings import (
    CommonData,
    CvatDatasetNotFoundError,
    CvatExportError,
    CvatImportError,
    GetCVATDataExtractor,
    ProjectData,
    import_dm_annotations,
)
from cvat.apps.dataset_manager.formats.capabilities import (
    CAPABILITIES,
    Kind,
    get_import_format,
)
from cvat.apps.dataset_manager.formats.records import RecordType, annotation_to_record
from cvat.apps.dataset_manager.formats.registry import EXPORT_FORMATS, IMPORT_FORMATS, make_exporter
from cvat.apps.dataset_manager.project import ProjectAnnotation
from cvat.apps.dataset_manager.task import AnnotationImportMode, TaskAnnotation
from cvat.apps.dataset_manager.util import format_import_exception
from cvat.apps.engine import models
from cvat.apps.engine.serializers import ProjectWriteSerializer
from cvat.utils.paths import join_untrusted_path

from .compatibility import (
    DatasetSummary,
    Issue,
    IssueKind,
    describe_issues,
    find_issues,
    summarize,
)
from .dataset_io import open_dataset, save_dataset, unpack_source, write_with_adapter
from .detection import detect_formats
from .pipeline import PipelineOptions, TransformedDataset, prepare_export, prepare_import

Progress = Callable[[str, float], None]
"""Receives the description of the current step and its completed fraction"""

_PREVIEW_IMAGES = 6
_PREVIEW_SIZE = 320

_SKELETON_RADIUS = 40

_RENAMED_IMAGES_DIR = "renamed_images"


class IncompatibleDatasetError(Exception):
    """Raised in the strict mode instead of losing data"""

    def __init__(self, issues: list[Issue]) -> None:
        super().__init__(f"The operation would change the dataset:\n{describe_issues(issues)}")
        self.issues = issues


@frozen
class Report:
    format: str
    summary: DatasetSummary
    issues: list[Issue]


def _ignore_progress(message: str, fraction: float) -> None:
    pass


@define
class _Tracked(dm.DatasetBase):
    """Reports how many items were read"""

    _dataset: dm.IDataset
    _message: str
    _progress: Progress = field(repr=False)

    def __attrs_post_init__(self) -> None:
        super().__init__(length=len(self._dataset), subsets=None, media_type=dm.Image)

    def __iter__(self) -> Iterator[dm.DatasetItem]:
        total = max(len(self._dataset), 1)
        for index, item in enumerate(self._dataset):
            self._progress(self._message, index / total)
            yield item

    def categories(self) -> dm.CategoriesInfo:
        return self._dataset.categories()

    def subsets(self) -> Any:
        return self._dataset.subsets()

    @property
    def is_stream(self) -> bool:
        return True


def _import_capabilities(format_name: str):
    return next(
        (
            capabilities
            for export_format, capabilities in CAPABILITIES.items()
            if get_import_format(export_format) == format_name
        ),
        None,
    )


def resolve_import_format(source: Path, format_name: str | None) -> str:
    """Check the format or detect it"""
    if not source.exists():
        raise CvatImportError(f"'{source}' does not exist")
    if format_name is None:
        with unpack_source(source) as directory:
            detected = detect_formats(directory)
        if not detected:
            raise CvatImportError(f"The format of '{source.name}' was not recognized")
        format_name = detected[0]
    if format_name not in IMPORT_FORMATS:
        raise CvatImportError(f"Unknown import format '{format_name}'")
    if not IMPORT_FORMATS[format_name].ENABLED:
        raise CvatImportError(f"The format '{format_name}' needs an additional Python package")
    if _import_capabilities(format_name) is None:
        raise CvatImportError(f"'{format_name}' can only be imported on the original import page")
    return format_name


def check_export_format(format_name: str) -> None:
    if format_name not in EXPORT_FORMATS:
        raise CvatExportError(f"Unknown export format '{format_name}'")
    if not EXPORT_FORMATS[format_name].ENABLED:
        raise CvatExportError(f"The format '{format_name}' needs an additional Python package")
    if format_name not in CAPABILITIES:
        raise CvatExportError(f"'{format_name}' can only be exported from the original dialog")


def _raise_if_strict(issues: list[Issue], *, strict: bool) -> None:
    if strict and issues:
        raise IncompatibleDatasetError(issues)


def _make_preview(dataset: Iterable[dm.DatasetItem], categories: dm.CategoriesInfo) -> list[dict]:
    """Describe the first annotated images: a thumbnail and the outlines of the objects"""
    labels = categories.get(dm.AnnotationType.label, dm.LabelCategories())
    images = []
    for item in dataset:
        media = item.media if isinstance(item.media, dm.Image) else None
        if not item.annotations or not media or not media.size:
            continue
        height, width = media.size
        shapes = []
        for annotation in item.annotations:
            record = annotation_to_record(annotation, labels)
            shape: dict[str, Any] = {"type": record.type.value, "label": record.label}
            match record.type:
                case RecordType.TAG:
                    rings = []
                case RecordType.SKELETON:
                    rings = [np.reshape([e.points for e in record.elements], (-1, 2))]
                case RecordType.POLYLINE | RecordType.POINTS:
                    rings = [np.reshape(record.points, (-1, 2))]
                case _:
                    rings = [ring for part in record.rings() for ring in part]
            shape["rings"] = [np.round(ring, 1).tolist() for ring in rings]
            shapes.append(shape)
        images.append(
            {
                "name": item.id,
                "subset": item.subset,
                "width": width,
                "height": height,
                "thumbnail": _make_thumbnail(media) if media.has_data else None,
                "shapes": shapes,
            }
        )
        if len(images) == _PREVIEW_IMAGES:
            break
    return images


def _make_thumbnail(media: dm.Image) -> str:
    data = np.asarray(media.data)
    if data.dtype != np.uint8:
        # Scientific images usually only use a part of the range
        low, high = float(data.min()), float(data.max())
        data = (data.astype(float) - low) * (255 / max(high - low, 1e-9))
    scale = min(_PREVIEW_SIZE / max(data.shape[:2]), 1)
    data = cv2.resize(data.astype(np.uint8), None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    _, encoded = cv2.imencode(".jpg", data)
    return "data:image/jpeg;base64," + base64.b64encode(encoded.tobytes()).decode("ascii")


def inspect_source(
    source: Path, format_name: str | None = None, *, progress: Progress = _ignore_progress
) -> dict[str, Any]:
    """Detect the format of a dataset, and describe the contents without importing it"""
    progress("Detecting the format", 0)
    if not source.exists():
        raise CvatImportError(f"'{source}' does not exist")
    with unpack_source(source) as directory:
        detected = detect_formats(directory)
    result: dict[str, Any] = {"detected_formats": detected, "format": None}
    if format_name is None and not detected:
        return result

    format_name = resolve_import_format(source, format_name or detected[0])
    with _readable_errors(), open_dataset(source, format_name) as dataset:
        tracked = _Tracked(dataset, "Reading the dataset", progress)
        summary = summarize(tracked, dataset.categories())
        return {
            **result,
            "format": format_name,
            "summary": summary.to_json(),
            "issues": [
                {"kind": IssueKind.INVALID, "message": f"The dataset has {problem}", "count": count}
                for problem, count in summary.problems.items()
            ],
            "preview": _make_preview(dataset, dataset.categories()),
        }


class _readable_errors:
    """Datumaro hides the reason of an error in the exception chain"""

    def __enter__(self) -> None:
        pass

    def __exit__(self, _, error: BaseException | None, __) -> None:
        if isinstance(error, CvatDatasetNotFoundError):
            raise CvatImportError(str(error)) from error
        if isinstance(error, DatasetError | DatasetImportError):
            raise CvatImportError(format_import_exception(error)) from error


def convert(
    source: Path,
    target: Path,
    export_format: str,
    *,
    import_format: str | None = None,
    options: PipelineOptions = PipelineOptions(),
    save_media: bool = True,
    strict: bool = False,
    dry_run: bool = False,
    progress: Progress = _ignore_progress,
) -> Report:
    """Convert dataset files without a project"""
    progress("Opening the dataset", 0)
    check_export_format(export_format)
    import_format = resolve_import_format(source, import_format)
    with _readable_errors(), open_dataset(source, import_format) as dataset:
        capabilities = CAPABILITIES[export_format]
        prepared = prepare_export(dataset, options, capabilities)
        summary = summarize(
            _Tracked(prepared, "Checking the dataset", progress), prepared.categories()
        )
        issues = find_issues(summary, export_format)
        _raise_if_strict(issues, strict=strict)
        if not dry_run:
            save_dataset(
                _Tracked(prepared, "Writing the dataset", progress),
                export_format,
                target,
                save_media=save_media,
            )
    return Report(import_format, summary, issues)


def _count_cuboids(instance: models.Project | models.Task) -> int:
    """The datasets for export do not include cuboids, so they have to be counted separately"""
    if isinstance(instance, models.Project):
        jobs = models.Job.objects.filter(segment__task__project=instance)
    else:
        jobs = models.Job.objects.filter(segment__task=instance)
    jobs = jobs.exclude(type=models.JobType.GROUND_TRUTH)
    cuboid = models.ShapeType.CUBOID
    return (
        models.LabeledShape.objects.filter(job__in=jobs, type=cuboid).count()
        + models.TrackedShape.objects.filter(track__job__in=jobs, type=cuboid).count()
    )


@transaction.atomic
def export_instance(
    instance: models.Project | models.Task,
    target: Path | None,
    export_format: str,
    *,
    options: PipelineOptions = PipelineOptions(),
    save_media: bool = False,
    strict: bool = False,
    progress: Progress = _ignore_progress,
) -> Report:
    """
    Export a project or a task.

    :param target: Not set to only get the report
    """
    check_export_format(export_format)
    annotation: ProjectAnnotation | TaskAnnotation
    if isinstance(instance, models.Project):
        annotation = ProjectAnnotation(instance.pk)
    else:
        annotation = TaskAnnotation(instance.pk)
    progress("Loading the annotations", 0)
    annotation.init_from_db()

    report: Report | None = None
    capabilities = CAPABILITIES[export_format]
    # Only the original adapter can write tracks
    is_cvat_video = export_format == "CVAT for video 1.1"
    if is_cvat_video and options.changes_dataset:
        raise CvatExportError(
            f"'{export_format}' always contains the complete project. "
            "Choose another format to export a part of it."
        )

    def write_dataset(
        file: Any, temp_dir: str, instance_data: ProjectData | CommonData, **_: Any
    ) -> None:
        nonlocal report
        with GetCVATDataExtractor(instance_data, include_images=save_media) as extractor:
            dataset = extractor
            if options.changes_dataset:
                dataset = prepare_export(extractor, options, capabilities)
            summary = summarize(
                _Tracked(dataset, "Checking the project", progress), dataset.categories()
            )
            if cuboids := _count_cuboids(instance):
                summary.kinds[Kind.CUBOID] = cuboids
            issues = find_issues(summary, export_format)
            if options.changes_dataset and cuboids and export_format.startswith("CVAT"):
                issues.append(
                    Issue(IssueKind.DROPPED, "Cuboids will not be exported with filters", cuboids)
                )
            report = Report(export_format, summary, issues)
            _raise_if_strict(issues, strict=strict)
            if target is None:
                return
            if options.changes_dataset:
                save_dataset(
                    _Tracked(dataset, "Writing the dataset", progress),
                    export_format,
                    target,
                    save_media=save_media,
                )
                return
        progress("Writing the dataset", 0)
        write_with_adapter(
            lambda archive, archive_dir: make_exporter(export_format)(
                archive, archive_dir, instance_data, save_images=save_media
            ),
            target,
        )

    # The adapters expect an open file, but the archive is written separately
    annotation.export(None, write_dataset)
    return report


def _make_skeleton(label: dm.LabelCategories.Category, points: Any) -> dict[str, Any]:
    """Describe a skeleton label. The template of a dataset is not known, so it is a circle."""
    names = points.labels
    angles = np.linspace(0, 2 * np.pi, len(names), endpoint=False)
    positions = [
        (round(50 + _SKELETON_RADIUS * np.sin(a), 1), round(50 - _SKELETON_RADIUS * np.cos(a), 1))
        for a in angles
    ]
    svg = []
    for start, stop in sorted(points.joints):
        (x1, y1), (x2, y2) = positions[start - 1], positions[stop - 1]
        svg.append(
            f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="black" data-type="edge" '
            f'data-node-from="{start}" stroke-width="0.5" data-node-to="{stop}"></line>'
        )
    for index, (name, (x, y)) in enumerate(zip(names, positions), start=1):
        svg.append(
            f'<circle r="1.5" stroke="black" fill="#b3b3b3" cx="{x}" cy="{y}" stroke-width="0.1" '
            f'data-type="element node" data-element-id="{index}" data-node-id="{index}" '
            f"data-label-name={quoteattr(name)}></circle>"
        )
    return {
        "name": label.name,
        "type": models.LabelType.SKELETON,
        "attributes": [],
        "svg": "".join(svg),
        "sublabels": [
            {"name": name, "type": models.LabelType.POINTS, "attributes": []} for name in names
        ],
    }


def _create_project(name: str, categories: dm.CategoriesInfo, owner: Any) -> models.Project:
    points = categories[dm.AnnotationType.points].items
    labels = [
        (
            _make_skeleton(label, points[index])
            if index in points and points[index].labels
            else {"name": label.name, "attributes": []}
        )
        for index, label in enumerate(categories[dm.AnnotationType.label].items)
        if not label.parent
    ]
    serializer = ProjectWriteSerializer(data={"name": name, "labels": labels})
    serializer.is_valid(raise_exception=True)
    return serializer.save(owner=owner)


def _load(prepared: TransformedDataset, source_path: str) -> dm.Dataset:
    """Make a dataset with the interface that the project import needs"""
    dataset = dm.Dataset.from_extractors(prepared)
    dataset._format = prepared.format
    dataset._source_path = source_path
    return dataset


def _restore_image_names(dataset: dm.Dataset) -> None:
    """
    Name the image files like the dataset items, because the tasks get the names of the files.
    Datumaro, for example, replaces the directories in the names with underscores.
    """
    images_dir = Path(dataset.data_path, _RENAMED_IMAGES_DIR)
    for item in list(dataset):
        if not isinstance(item.media, dm.Image) or not item.media.has_data:
            continue
        path = Path(item.media.path)
        if path.with_suffix("").as_posix().endswith(f"/{item.id}"):
            continue
        new_path = join_untrusted_path(
            join_untrusted_path(images_dir, item.subset), item.id + path.suffix
        )
        new_path.parent.mkdir(parents=True, exist_ok=True)
        # Images can be shared between items, so they are not moved
        new_path.hardlink_to(path)
        media = dm.Image.from_file(path=str(new_path), size=item.media.size)
        dataset.put(item.wrap(media=media))


def _find_import_issues(summary: DatasetSummary, task: models.Task | None) -> list[Issue]:
    issues = [
        Issue(IssueKind.INVALID, f"The dataset has {problem}", count)
        for problem, count in summary.problems.items()
    ]
    if task:
        # Tasks only accept the attributes they already have, unlike projects
        known = set(
            models.AttributeSpec.objects.filter(label__in=task.get_labels(prefetch=True))
            .values_list("name", flat=True)
            .distinct()
        )
        if unknown := sorted(summary.attribute_names - known):
            names = ", ".join(unknown)
            issues.append(
                Issue(
                    IssueKind.PROPERTY,
                    f"The task has no attributes with these names: {names}",
                    len(unknown),
                )
            )
    return issues


def _match_labels(
    options: PipelineOptions,
    dataset: dm.IDataset,
    summary: DatasetSummary,
    instance: models.Project | models.Task,
) -> PipelineOptions:
    """Exclude the classes that neither have annotations nor exist in the project"""
    known = {label.name for label in instance.get_labels(prefetch=True) if not label.parent_id}
    if missing := sorted(set(+summary.labels) - known):
        raise CvatImportError(
            f"There are no classes {', '.join(map(repr, missing))} in '{instance.name}'. "
            "Rename or exclude them in the class mapping."
        )
    mapping = dict(options.label_mapping)
    for label in dataset.categories()[dm.AnnotationType.label].items:
        if not label.parent and mapping.get(label.name, label.name) not in known:
            mapping[label.name] = None
    return evolve(options, label_mapping=mapping)


@transaction.atomic
def import_source(
    source: Path,
    *,
    owner: Any = None,
    project: models.Project | None = None,
    task: models.Task | None = None,
    new_project_name: str | None = None,
    import_format: str | None = None,
    options: PipelineOptions = PipelineOptions(),
    append: bool = False,
    strict: bool = False,
    progress: Progress = _ignore_progress,
) -> tuple[Report, models.Project | models.Task]:
    """
    Import a dataset with images to a project, or only the annotations to a task.
    Has to be called in a worker job, because it creates tasks.
    """
    if sum(bool(target) for target in (project, task, new_project_name)) != 1:
        raise ValueError("Exactly one target is required")
    progress("Opening the dataset", 0)
    import_format = resolve_import_format(source, import_format)
    capabilities = _import_capabilities(import_format)
    report: Report | None = None

    def import_to_project(_, __, project_data: ProjectData, load_data_callback: Callable) -> None:
        nonlocal report
        with open_dataset(source, import_format, project_data) as dataset:
            prepared, report = prepare(dataset)
            if not report.summary.images_with_media:
                raise CvatImportError(
                    "The dataset has no images. Import it to an existing task with the same images."
                )
            loaded = _load(prepared, dataset.data_path)
            _restore_image_names(loaded)
            progress("Creating the tasks", 0)
            load_data_callback(loaded, project_data)
            progress("Saving the annotations", 0)
            import_dm_annotations(loaded, project_data)

    def import_to_task(_, __, task_data: CommonData) -> None:
        nonlocal report
        with open_dataset(source, import_format, task_data) as dataset:
            prepared, report = prepare(dataset)
            progress("Saving the annotations", 0)
            import_dm_annotations(_load(prepared, dataset.data_path), task_data)

    def prepare(dataset: dm.IDataset) -> tuple[TransformedDataset, Report]:
        prepared = prepare_import(dataset, options, capabilities)
        summary = summarize(
            _Tracked(prepared, "Reading the dataset", progress), prepared.categories()
        )
        issues = _find_import_issues(summary, task)
        matching_options = _match_labels(options, dataset, summary, project or task)
        _raise_if_strict(issues, strict=strict)
        if matching_options != options:
            prepared = prepare_import(dataset, matching_options, capabilities)
        return prepared, Report(import_format, summary, issues)

    with _readable_errors():
        if task:
            mode = AnnotationImportMode.APPEND if append else AnnotationImportMode.REPLACE
            TaskAnnotation(task.pk, write_only=True).import_annotations(
                None, import_to_task, import_mode=mode
            )
        else:
            if new_project_name:
                with open_dataset(source, import_format) as dataset:
                    categories = prepare_import(dataset, options, capabilities).categories()
                project = _create_project(new_project_name, categories, owner)
            ProjectAnnotation(project.pk).import_dataset(None, import_to_project)
    return report, project or task
