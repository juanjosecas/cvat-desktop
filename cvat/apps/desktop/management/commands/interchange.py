# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

import json
import time
from argparse import ArgumentParser
from pathlib import Path
from typing import Any
from uuid import UUID

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db.models import Model

from cvat.apps.dataset_manager.bindings import CvatExportError, CvatImportError
from cvat.apps.dataset_manager.formats.capabilities import Kind
from cvat.apps.dataset_manager.interchange.compatibility import describe_issues
from cvat.apps.dataset_manager.interchange.dataset_io import unpack_source
from cvat.apps.dataset_manager.interchange.detection import detect_formats
from cvat.apps.dataset_manager.interchange.formats_info import describe_formats, make_matrix
from cvat.apps.dataset_manager.interchange.operations import (
    IncompatibleDatasetError,
    Report,
    convert,
    export_instance,
    inspect_source,
)
from cvat.apps.dataset_manager.interchange.pipeline import PipelineOptions
from cvat.apps.desktop import interchange_jobs
from cvat.apps.engine.models import Project, Task
from cvat.apps.iam.models import User

_POLL_INTERVAL = 0.5


def _parse_mapping(entries: list[str]) -> dict[str, str | None]:
    mapping = {}
    for entry in entries:
        old, separator, new = entry.partition("=")
        if not separator or not old:
            raise CommandError(f"'{entry}': expected OLD=NEW, or OLD= to exclude the class")
        mapping[old] = new or None
    return mapping


def _parse_split(value: str | None) -> dict[str, float]:
    if not value:
        return {}
    try:
        pairs = [entry.partition("=") for entry in value.split(",")]
        return {name: float(ratio) for name, _, ratio in pairs}
    except ValueError as ex:
        raise CommandError(f"'{value}': expected a list like train=0.8,val=0.2") from ex


class Command(BaseCommand):
    help = "Import, export and convert datasets without the graphical interface."

    def add_arguments(self, parser: ArgumentParser) -> None:
        commands = parser.add_subparsers(dest="command", required=True)

        command = commands.add_parser("list", help="List the formats")
        command.add_argument("--json", action="store_true")
        command.add_argument("--markdown", action="store_true", help="Print the full matrix")

        command = commands.add_parser("detect", help="Find the format of datasets")
        command.add_argument("sources", nargs="+", type=Path)

        command = commands.add_parser("inspect", help="Describe a dataset as JSON")
        command.add_argument("source", type=Path)
        command.add_argument("--from", dest="source_format")

        command = commands.add_parser("convert", help="Convert one or several datasets")
        command.add_argument("sources", nargs="+", type=Path)
        command.add_argument("--from", dest="source_format", help="Detected by default")
        command.add_argument("--to", dest="target_format", required=True)
        command.add_argument(
            "-o", "--output", type=Path, help="The result, for one source: a ZIP or a directory"
        )
        command.add_argument("--output-dir", type=Path, help="Where to put the results")
        command.add_argument(
            "--unpacked", action="store_true", help="Make directories instead of archives"
        )
        command.add_argument("--dry-run", action="store_true", help="Only report the losses")
        self._add_options(command, exports=True)

        command = commands.add_parser("export", help="Export a project or a task")
        self._add_target(command)
        command.add_argument("--to", dest="target_format", required=True)
        command.add_argument("-o", "--output", type=Path, required=True)
        command.add_argument("--dry-run", action="store_true", help="Only report the losses")
        self._add_options(command, exports=True)

        command = commands.add_parser(
            "import", help="Import a dataset. The application must be running."
        )
        command.add_argument("source", type=Path)
        command.add_argument("--from", dest="source_format", help="Detected by default")
        target = self._add_target(command)
        target.add_argument("--new-project", metavar="NAME")
        command.add_argument(
            "--append", action="store_true", help="Keep the current annotations of the task"
        )
        self._add_options(command, exports=False)

    @staticmethod
    def _add_target(parser: ArgumentParser) -> Any:
        group = parser.add_mutually_exclusive_group(required=True)
        group.add_argument("--project", type=int, metavar="ID")
        group.add_argument("--task", type=int, metavar="ID")
        return group

    @staticmethod
    def _add_options(parser: ArgumentParser, *, exports: bool) -> None:
        parser.add_argument(
            "--map",
            action="append",
            default=[],
            metavar="OLD=NEW",
            help="Rename a class. An empty new name excludes it. Can be repeated.",
        )
        parser.add_argument("--label", action="append", help="Only use this class")
        parser.add_argument("--kind", action="append", choices=[str(kind) for kind in Kind])
        parser.add_argument("--subset", action="append", help="Only use this subset")
        parser.add_argument(
            "--image", action="append", default=[], help='Only use the images like "dir/*.png"'
        )
        parser.add_argument("--first-frame", type=int)
        parser.add_argument("--last-frame", type=int)
        parser.add_argument("--skip-unannotated", action="store_true")
        parser.add_argument("--split", metavar="NAME=RATIO,...", help="Make random subsets")
        parser.add_argument("--seed", type=int, default=0, help="For --split")
        parser.add_argument(
            "--pixel-centers",
            action="store_true",
            help="The origin of the coordinates is at the center of the first pixel",
        )
        parser.add_argument("--strict", action="store_true", help="Fail instead of losing data")
        if exports:
            parser.add_argument(
                "--convert-shapes",
                action="store_true",
                help="Replace the shapes that the format does not support, e.g. masks with boxes",
            )
            parser.add_argument("--no-images", action="store_true")

    @staticmethod
    def _get_options(options: dict[str, Any]) -> dict[str, Any]:
        """Get the JSON form of PipelineOptions"""
        return {
            "label_mapping": _parse_mapping(options["map"]),
            "labels": options["label"],
            "kinds": options["kind"],
            "subsets": options["subset"],
            "images": options["image"],
            "first_frame": options["first_frame"],
            "last_frame": options["last_frame"],
            "skip_unannotated": options["skip_unannotated"],
            "split": _parse_split(options["split"]),
            "seed": options["seed"],
            "convert_shapes": options.get("convert_shapes", False),
            "pixel_centers": options["pixel_centers"],
        }

    def handle(self, *args: Any, **options: Any) -> None:
        try:
            getattr(self, f"_{options['command']}")(options)
        except (CvatExportError, CvatImportError, IncompatibleDatasetError, ValueError) as ex:
            raise CommandError(str(ex)) from ex

    def _print_report(self, name: str, report: Report) -> None:
        summary = report.summary
        self.stdout.write(
            f"{name}: {summary.images} images, {sum(summary.kinds.values())} annotations"
        )
        if report.issues:
            self.stderr.write(self.style.WARNING(describe_issues(report.issues)))

    def _list(self, options: dict[str, Any]) -> None:
        if options["json"]:
            self.stdout.write(json.dumps(describe_formats(), indent=2))
        elif options["markdown"]:
            self.stdout.write(make_matrix(), ending="")
        else:
            for info in describe_formats():
                missing = "" if info["enabled"] else f" (needs the package {info['package']})"
                self.stdout.write(info["name"] + missing)

    def _detect(self, options: dict[str, Any]) -> None:
        for source in options["sources"]:
            if not source.exists():
                raise CommandError(f"'{source}' does not exist")
            with unpack_source(source) as directory:
                formats = detect_formats(directory)
            self.stdout.write(f"{source}: {', '.join(formats) or 'unknown'}")

    def _inspect(self, options: dict[str, Any]) -> None:
        result = inspect_source(options["source"], options["source_format"])
        for image in result.get("preview", []):
            del image["thumbnail"]
        self.stdout.write(json.dumps(result, indent=2))

    def _convert(self, options: dict[str, Any]) -> None:
        sources: list[Path] = options["sources"]
        if bool(options["output"]) == bool(options["output_dir"]):
            raise CommandError("Either --output or --output-dir is required")
        if options["output"] and len(sources) > 1:
            raise CommandError("Use --output-dir to convert several datasets")
        suffix = "" if options["unpacked"] else ".zip"
        targets = [
            options["output"] or options["output_dir"] / f"{source.stem}{suffix}"
            for source in sources
        ]
        if len(set(targets)) < len(targets):
            raise CommandError("Some of the sources have the same name")

        pipeline_options = PipelineOptions.from_json(self._get_options(options))
        failed = 0
        for source, target in zip(sources, targets):
            try:
                report = convert(
                    source,
                    target,
                    options["target_format"],
                    import_format=options["source_format"],
                    options=pipeline_options,
                    save_media=not options["no_images"],
                    strict=options["strict"],
                    dry_run=options["dry_run"],
                )
            except Exception as ex:  # pylint: disable=broad-except
                # One damaged dataset must not stop the batch
                failed += 1
                self.stderr.write(self.style.ERROR(f"{source}: {ex}"))
                continue
            self._print_report(f"{source} -> {target}", report)
        if failed:
            raise CommandError(f"{failed} of {len(sources)} datasets were not converted")

    @staticmethod
    def _find_target(options: dict[str, Any]) -> Project | Task:
        model: type[Model] = Project if options["project"] else Task
        try:
            return model.objects.get(pk=options["project"] or options["task"])
        except model.DoesNotExist as ex:
            raise CommandError(str(ex)) from ex

    def _export(self, options: dict[str, Any]) -> None:
        report = export_instance(
            self._find_target(options),
            None if options["dry_run"] else options["output"],
            options["target_format"],
            options=PipelineOptions.from_json(self._get_options(options)),
            save_media=not options["no_images"],
            strict=options["strict"],
        )
        self._print_report(str(options["output"]), report)

    def _import(self, options: dict[str, Any]) -> None:
        if not settings.REDIS_SOCKET.exists():
            raise CommandError("Start the application first, it creates the tasks")
        params = {
            "source": str(options["source"].resolve()),
            "format": options["source_format"],
            "new_project_name": options["new_project"],
            "project_id": options["project"],
            "task_id": options["task"],
            "options": self._get_options(options),
            "append": options["append"],
            "strict": options["strict"],
        }
        user = User.objects.get(username=settings.DESKTOP_USERNAME)
        job_id = interchange_jobs.submit(interchange_jobs.Operation.IMPORT, user, params)
        while True:
            state = interchange_jobs.describe(interchange_jobs.find(UUID(job_id)))
            if state["status"] != "running":
                break
            time.sleep(_POLL_INTERVAL)
        for issue in state.get("issues") or state.get("result", {}).get("issues", []):
            self.stderr.write(self.style.WARNING(f"- {issue['message']} ({issue['count']})"))
        if state["status"] == "failed":
            raise CommandError(state["error"])
        result = state["result"]
        target = "project_id" if "project_id" in result else "task_id"
        self.stdout.write(f"Imported to the {target.removesuffix('_id')} {result[target]}")
