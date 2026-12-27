# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

"""
The local API of the import/export manager.
Unlike the server API, it uses the paths of the files on this computer instead of uploads.
"""

from pathlib import Path
from typing import Any
from uuid import UUID

from django.http import Http404
from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from cvat.apps.dataset_manager.interchange.formats_info import describe_formats
from cvat.apps.dataset_manager.interchange.pipeline import PipelineOptions

from . import interchange_jobs
from .interchange_jobs import Operation


class _PathField(serializers.CharField):
    def to_internal_value(self, data: Any) -> str:
        path = Path(super().to_internal_value(data)).expanduser()
        if not path.is_absolute():
            raise serializers.ValidationError("The path must be absolute")
        return str(path)


class _OptionsField(serializers.DictField):
    def to_internal_value(self, data: Any) -> dict[str, Any]:
        options = super().to_internal_value(data)
        try:
            PipelineOptions.from_json(options)
        except (ValueError, TypeError) as ex:
            raise serializers.ValidationError(str(ex)) from ex
        return options


class _InspectSerializer(serializers.Serializer):
    source = _PathField()
    format = serializers.CharField(required=False)


class _TargetSerializer(serializers.Serializer):
    project_id = serializers.IntegerField(required=False)
    task_id = serializers.IntegerField(required=False)
    options = _OptionsField(required=False)
    strict = serializers.BooleanField(default=False)

    TARGETS: tuple[str, ...] = ("project_id", "task_id")

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if sum(name in attrs for name in self.TARGETS) != 1:
            raise serializers.ValidationError(f"One of {', '.join(self.TARGETS)} is required")
        return attrs


class _ImportSerializer(_TargetSerializer):
    source = _PathField()
    format = serializers.CharField(required=False)
    new_project_name = serializers.CharField(required=False)
    append = serializers.BooleanField(default=False)

    TARGETS = ("project_id", "task_id", "new_project_name")


class _ExportSerializer(_TargetSerializer):
    format = serializers.CharField()
    target = _PathField(required=False)
    save_media = serializers.BooleanField(default=False)


class _ConvertSerializer(serializers.Serializer):
    source = _PathField()
    source_format = serializers.CharField(required=False)
    target = _PathField()
    format = serializers.CharField()
    options = _OptionsField(required=False)
    save_media = serializers.BooleanField(default=True)
    strict = serializers.BooleanField(default=False)
    dry_run = serializers.BooleanField(default=False)


_SERIALIZERS: dict[Operation, type[serializers.Serializer]] = {
    Operation.INSPECT: _InspectSerializer,
    Operation.IMPORT: _ImportSerializer,
    Operation.EXPORT: _ExportSerializer,
    Operation.CONVERT: _ConvertSerializer,
}


class _InterchangeView(APIView):
    # There is one local user, so the policies of the server do not apply
    permission_classes = [IsAuthenticated]


class FormatsView(_InterchangeView):
    def get(self, request: Request) -> Response:
        return Response(describe_formats())


class JobsView(_InterchangeView):
    def post(self, request: Request) -> Response:
        data = dict(request.data)
        try:
            operation = Operation(data.pop("operation", ""))
        except ValueError as ex:
            raise serializers.ValidationError({"operation": str(ex)}) from ex
        serializer = _SERIALIZERS[operation](data=data)
        serializer.is_valid(raise_exception=True)
        job_id = interchange_jobs.submit(operation, request.user, dict(serializer.validated_data))
        return Response({"id": job_id}, status=status.HTTP_202_ACCEPTED)


class JobView(_InterchangeView):
    @staticmethod
    def _get_job(job_id: UUID) -> Any:
        job = interchange_jobs.find(job_id)
        if job is None:
            raise Http404
        return job

    def get(self, request: Request, job_id: UUID) -> Response:
        return Response(interchange_jobs.describe(self._get_job(job_id)))

    def delete(self, request: Request, job_id: UUID) -> Response:
        interchange_jobs.cancel(self._get_job(job_id))
        return Response(status=status.HTTP_204_NO_CONTENT)
