# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

"""Describes the registered formats to people and to the user interface"""

from collections.abc import Iterable
from typing import Any

from cvat.apps.dataset_manager.formats.capabilities import (
    CAPABILITIES,
    FormatCapabilities,
    Kind,
    Property,
    get_import_format,
)
from cvat.apps.dataset_manager.formats.file_format import FILE_FORMATS
from cvat.apps.dataset_manager.formats.registry import EXPORT_FORMATS

_KIND_TITLES = {
    Kind.TAG: "Tag",
    Kind.RECTANGLE: "Box",
    Kind.ROTATED_RECTANGLE: "Rotated box",
    Kind.ELLIPSE: "Ellipse",
    Kind.POLYGON: "Polygon",
    Kind.POLYLINE: "Polyline",
    Kind.POINTS: "Points",
    Kind.MASK: "Mask",
    Kind.SKELETON: "Skeleton",
}
_PROPERTY_TITLES = {
    Property.ATTRIBUTES: "Attributes",
    Property.TRACKS: "Tracks",
    Property.GROUPS: "Groups",
    Property.Z_ORDER: "Z order",
    Property.OCCLUDED: "Occluded",
    Property.INSTANCES: "Instances",
}


def describe_formats() -> list[dict[str, Any]]:
    """List the 2D formats in the order of the capability table"""
    result = []
    for name, capabilities in CAPABILITIES.items():
        import_format = get_import_format(name)
        package = FILE_FORMATS[name].PACKAGE if name in FILE_FORMATS else None
        result.append(
            {
                "name": name,
                "import_format": import_format,
                "enabled": EXPORT_FORMATS[name].ENABLED,
                "package": package,
                "kinds": {str(kind): str(target) for kind, target in capabilities.kinds.items()},
                "properties": sorted(map(str, capabilities.properties)),
                "notes": list(capabilities.notes),
            }
        )
    return result


def _make_table(header: Iterable[str], rows: Iterable[Iterable[str]]) -> list[str]:
    lines = [list(header), *map(list, rows)]
    widths = [max(len(line[index]) for line in lines) for index in range(len(lines[0]))]
    text = ["| " + " | ".join(map(str.ljust, line, widths)) + " |" for line in lines]
    return [text[0], "| " + " | ".join("-" * width for width in widths) + " |", *text[1:]]


def _describe_kind(capabilities: FormatCapabilities, kind: Kind) -> str:
    target = capabilities.kinds.get(kind)
    if target is None:
        return ""
    return "yes" if target is kind else _KIND_TITLES[target].lower()


def make_matrix() -> str:
    """The Markdown tables for docs/FORMATS.md"""
    names = [f"{name}[^{n}]" if CAPABILITIES[name].notes else name for n, name in _numbered()]
    lines = _make_table(
        ["Format", *_KIND_TITLES.values()],
        (
            [title, *(_describe_kind(capabilities, kind) for kind in _KIND_TITLES)]
            for title, capabilities in zip(names, CAPABILITIES.values())
        ),
    )
    lines.append("")
    lines += _make_table(
        ["Format", "Import", *_PROPERTY_TITLES.values(), "Package"],
        (
            [
                name,
                _describe_import(name),
                *("yes" if prop in capabilities.properties else "" for prop in _PROPERTY_TITLES),
                (FILE_FORMATS[name].PACKAGE or "") if name in FILE_FORMATS else "",
            ]
            for name, capabilities in CAPABILITIES.items()
        ),
    )
    lines.append("")
    lines += [
        f"[^{number}]: {' '.join(CAPABILITIES[name].notes)}"
        for number, name in _numbered()
        if CAPABILITIES[name].notes
    ]
    return "\n".join(lines) + "\n"


def _numbered() -> Iterable[tuple[int, str]]:
    return enumerate(CAPABILITIES, start=1)


def _describe_import(name: str) -> str:
    import_format = get_import_format(name)
    if import_format is None:
        return ""
    return "yes" if import_format == name else f"as {import_format}"
