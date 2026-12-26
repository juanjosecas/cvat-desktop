# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

import re
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from urllib.parse import unquote

from asgiref.sync import sync_to_async
from django.conf import settings
from django.http import HttpRequest, HttpResponse, HttpResponseBase, StreamingHttpResponse

_CHUNK_SIZE = 1024 * 1024
_REDIRECT_HEADER = "X-Accel-Redirect"


async def _read_file(path: Path, start: int, stop: int) -> AsyncIterator[bytes]:
    file = await sync_to_async(path.open, thread_sensitive=False)("rb")
    try:
        file.seek(start)
        remaining = stop - start
        while remaining:
            chunk = await sync_to_async(file.read, thread_sensitive=False)(
                min(_CHUNK_SIZE, remaining)
            )
            if not chunk:
                raise EOFError(f"{path} was truncated while being sent")
            remaining -= len(chunk)
            yield chunk
    finally:
        file.close()


def _parse_range(header: str, size: int) -> tuple[int, int] | None:
    """
    Parse a Range header with one byte range into a half-open interval.
    Returns None for headers that have to be ignored, including multiple ranges,
    which a server is allowed not to support.
    The interval is empty if the range is not satisfiable.
    """
    match = re.fullmatch(r"bytes=(\d*)-(\d*)", header.strip())
    if not match or not any(match.groups()):
        return None

    first, last = match.groups()
    if not first:
        return max(size - int(last), 0), size
    if last and int(last) < int(first):
        return None

    start = min(int(first), size)
    return start, min(int(last) + 1, size) if last else size


class InternalRedirectMiddleware:
    """
    Sends the file named by the X-Accel-Redirect response header,
    like nginx does in the server deployment.
    """

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponseBase:
        response = self.get_response(request)
        if not response.has_header(_REDIRECT_HEADER):
            return response

        relative_path = unquote(response.headers[_REDIRECT_HEADER]).lstrip("/")
        del response.headers[_REDIRECT_HEADER]
        return self._make_file_response(
            request, response, Path(settings.SENDFILE_ROOT, relative_path)
        )

    @staticmethod
    def _make_file_response(
        request: HttpRequest, original: HttpResponse, path: Path
    ) -> HttpResponseBase:
        if not path.is_file():
            return HttpResponse(status=404)

        size = path.stat().st_size
        requested_range = _parse_range(request.headers.get("Range", ""), size)
        start, stop = requested_range or (0, size)

        if requested_range and start >= stop:
            return HttpResponse(status=416, headers={"Content-Range": f"bytes */{size}"})

        response = StreamingHttpResponse(
            _read_file(path, start, stop),
            status=206 if requested_range else original.status_code,
            headers={
                **dict(original.items()),
                "Accept-Ranges": "bytes",
                "Content-Length": str(stop - start),
            },
        )
        response.cookies = original.cookies
        if requested_range:
            response["Content-Range"] = f"bytes {start}-{stop - 1}/{size}"

        return response
