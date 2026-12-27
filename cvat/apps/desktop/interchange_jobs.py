# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

"""Runs the import/export operations in the background worker"""

import time
from collections.abc import Callable
from enum import StrEnum
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import django_rq
import rq
from django.conf import settings
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import ValidationError
from rq.command import send_stop_job_command
from rq.exceptions import InvalidJobOperation
from rq.job import Job as RQJob
from rq.job import JobStatus

from cvat.apps.dataset_manager.bindings import CvatExportError, CvatImportError
from cvat.apps.dataset_manager.interchange.compatibility import issue_to_json
from cvat.apps.dataset_manager.interchange.operations import (
    IncompatibleDatasetError,
    Report,
    convert,
    export_instance,
    import_source,
    inspect_source,
)
from cvat.apps.dataset_manager.interchange.pipeline import PipelineOptions
from cvat.apps.engine.models import Project, Task
from cvat.apps.iam.models import User

_ID_PREFIX = "interchange-"
_META_KEY = "interchange"
_PROGRESS_INTERVAL = 0.3
_RESULT_TTL = 24 * 3600


class Operation(StrEnum):
    INSPECT = "inspect"
    IMPORT = "import"
    EXPORT = "export"
    CONVERT = "convert"


class JobError(Exception):
    """An expected failure, which is reported to the user without a traceback"""


def report_to_json(report: Report) -> dict[str, Any]:
    return {
        "format": report.format,
        "summary": report.summary.to_json(),
        "issues": [issue_to_json(issue) for issue in report.issues],
    }


def _get_queue() -> django_rq.queues.DjangoRQ:
    return django_rq.get_queue(settings.CVAT_QUEUES.IMPORT_DATA.value)


def submit(operation: Operation, user: User, params: dict[str, Any]) -> str:
    # The queue is shared with the requests of the server, which ignore the jobs without an owner
    job_id = uuid4()
    _get_queue().enqueue_call(
        run,
        args=(operation, user.pk, params),
        job_id=f"{_ID_PREFIX}{job_id}",
        result_ttl=_RESULT_TTL,
        failure_ttl=_RESULT_TTL,
    )
    return str(job_id)


def find(job_id: UUID) -> RQJob | None:
    return _get_queue().fetch_job(f"{_ID_PREFIX}{job_id}")


def describe(job: RQJob) -> dict[str, Any]:
    status = job.get_status()
    data = {"message": "Waiting", "progress": 0.0, **job.meta.get(_META_KEY, {})}
    result = job.return_value() if status == JobStatus.FINISHED else None
    if result:
        return {"status": "finished", **data, "progress": 1.0, **result}
    if status in (JobStatus.FAILED, JobStatus.STOPPED, JobStatus.CANCELED):
        lines = (
            (job.latest_result().exc_string or "").strip().splitlines()
            if (status == JobStatus.FAILED and job.latest_result())
            else []
        )
        return {"status": "failed", **data, "error": lines[-1] if lines else "Cancelled"}
    return {"status": "running", **data}


def cancel(job: RQJob) -> None:
    if job.get_status() == JobStatus.QUEUED:
        job.cancel()
        return
    try:
        send_stop_job_command(job.connection, job.id)
    except InvalidJobOperation:
        # The job has just finished
        pass


def _make_progress_callback() -> Callable[[str, float], None]:
    job = rq.get_current_job()
    last_update = 0.0
    last_message = ""

    def save_progress(message: str, fraction: float) -> None:
        nonlocal last_update, last_message
        now = time.monotonic()
        if message != last_message or now - last_update >= _PROGRESS_INTERVAL:
            job.meta[_META_KEY] = {"message": message, "progress": fraction}
            job.save_meta()
            last_message, last_update = message, now

    return save_progress


def run(operation: Operation, user_id: int, params: dict[str, Any]) -> dict[str, Any]:
    """Returns either the result, or the error that the user can fix"""
    try:
        return {"result": _RUNNERS[operation](user_id, params, _make_progress_callback())}
    except IncompatibleDatasetError as ex:
        return {
            "status": "failed",
            "error": "The strict mode does not allow to lose data",
            "issues": [issue_to_json(issue) for issue in ex.issues],
        }
    except ValidationError as ex:
        return {"status": "failed", "error": str(ex.detail)}
    except (CvatExportError, CvatImportError, ValueError, OSError) as ex:
        return {"status": "failed", "error": str(ex)}


def _get_target(params: dict[str, Any]) -> dict[str, Project | Task]:
    if project_id := params.get("project_id"):
        return {"project": get_object_or_404(Project, pk=project_id)}
    if task_id := params.get("task_id"):
        return {"task": get_object_or_404(Task, pk=task_id)}
    return {}


def _inspect(_: int, params: dict[str, Any], progress: Callable) -> dict[str, Any]:
    return inspect_source(Path(params["source"]), params.get("format"), progress=progress)


def _import(user_id: int, params: dict[str, Any], progress: Callable) -> dict[str, Any]:
    report, target = import_source(
        Path(params["source"]),
        owner=User.objects.get(pk=user_id),
        **_get_target(params),
        new_project_name=params.get("new_project_name"),
        import_format=params.get("format"),
        options=PipelineOptions.from_json(params.get("options", {})),
        append=params.get("append", False),
        strict=params.get("strict", False),
        progress=progress,
    )
    key = "project_id" if isinstance(target, Project) else "task_id"
    return {**report_to_json(report), key: target.pk}


def _export(_: int, params: dict[str, Any], progress: Callable) -> dict[str, Any]:
    (instance,) = _get_target(params).values()
    # Without a target, only the report is made
    target = params.get("target")
    report = export_instance(
        instance,
        Path(target) if target else None,
        params["format"],
        options=PipelineOptions.from_json(params.get("options", {})),
        save_media=params.get("save_media", False),
        strict=params.get("strict", False),
        progress=progress,
    )
    return {**report_to_json(report), "target": target}


def _convert(_: int, params: dict[str, Any], progress: Callable) -> dict[str, Any]:
    report = convert(
        Path(params["source"]),
        Path(params["target"]),
        params["format"],
        import_format=params.get("source_format"),
        options=PipelineOptions.from_json(params.get("options", {})),
        save_media=params.get("save_media", True),
        strict=params.get("strict", False),
        dry_run=params.get("dry_run", False),
        progress=progress,
    )
    return {**report_to_json(report), "target": params["target"]}


_RUNNERS = {
    Operation.INSPECT: _inspect,
    Operation.IMPORT: _import,
    Operation.EXPORT: _export,
    Operation.CONVERT: _convert,
}
