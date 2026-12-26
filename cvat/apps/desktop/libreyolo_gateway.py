# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

import base64
import functools
import hashlib
import importlib.metadata
import io
import json
import re
import subprocess
import sys
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np
import requests
from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist
from PIL import Image

from cvat.apps.engine.log import ServerLogManager
from cvat.apps.lambda_manager.views import LambdaFunction, LambdaGateway

slogger = ServerLogManager(__name__)

_FUNCTION_ID_PREFIX = "libreyolo."
_DEFAULT_THRESHOLD = 0.5
_MIN_POLYGON_POINTS = 3
_INSPECTION_TIMEOUT = 120
_INSPECTION_MODULE = "cvat.apps.desktop.libreyolo_inspection"

# LibreYOLO tasks that can be converted to CVAT annotations
_LABEL_TYPES = {"detect": "rectangle", "segment": "mask", "classify": "tag"}

# The loaded model is shared between the threads that handle requests
_inference_lock = threading.Lock()


def _get_libreyolo_version() -> str | None:
    try:
        return importlib.metadata.version("libreyolo")
    except importlib.metadata.PackageNotFoundError:
        return None


def _inspect(weights: Path) -> dict[str, Any]:
    """
    Get the task and class names of a model. The result is cached until the file or LibreYOLO changes,
    including errors, so that unusable files do not delay each request.
    """
    stat = weights.stat()
    key_parts = (_get_libreyolo_version(), weights, stat.st_size, stat.st_mtime_ns)
    key = hashlib.sha256("|".join(map(str, key_parts)).encode()).hexdigest()
    cache_file = settings.CACHE_ROOT / "libreyolo" / f"{key}.json"
    if cache_file.exists():
        return json.loads(cache_file.read_text())

    try:
        process = subprocess.run(
            [sys.executable, "-m", _INSPECTION_MODULE, weights],
            capture_output=True,
            text=True,
            timeout=_INSPECTION_TIMEOUT,
            check=True,
        )
        info = json.loads(process.stdout.splitlines()[-1])
    except (subprocess.SubprocessError, ValueError, IndexError) as ex:
        details = getattr(ex, "stderr", None) or str(ex)
        slogger.glob.error("Could not load the model %s: %s", weights, details)
        info = {"task": None, "names": []}

    cache_file.parent.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(json.dumps(info))
    return info


@functools.lru_cache(maxsize=1)
def _load_model(weights: Path, _mtime_ns: int):
    from libreyolo import LibreYOLO  # an optional dependency

    return LibreYOLO(str(weights))


def _convert_class(result, threshold: float) -> list[dict[str, Any]]:
    confidence = float(result.probs.top1conf)
    if confidence < threshold:
        return []
    return [
        {
            "type": "tag",
            "label": result.names[int(result.probs.top1)],
            "confidence": str(confidence),
        }
    ]


def _convert_objects(result) -> list[dict[str, Any]]:
    annotations = []
    contours = result.masks.xy if result.masks is not None else None
    for i, (box, confidence, class_id) in enumerate(
        zip(result.boxes.xyxy, result.boxes.conf, result.boxes.cls)
    ):
        annotation = {"label": result.names[int(class_id)], "confidence": str(confidence)}
        if contours is None:
            annotations.append({**annotation, "type": "rectangle", "points": box.tolist()})
            continue

        mask = np.asarray(result.masks.data[i]) > 0
        if not mask.any():
            continue

        ys, xs = np.nonzero(mask)
        left, top, right, bottom = (int(v) for v in (xs.min(), ys.min(), xs.max(), ys.max()))
        cropped = mask[top : bottom + 1, left : right + 1].astype(int)
        annotation["type"] = "mask"
        annotation["mask"] = [*cropped.flatten().tolist(), left, top, right, bottom]
        if len(contours[i]) >= _MIN_POLYGON_POINTS:
            # used instead of the mask if the user asks to convert masks to polygons
            annotation["points"] = contours[i].flatten().tolist()
        annotations.append(annotation)

    return annotations


class LibreYoloFunction(LambdaFunction):
    def __init__(self, gateway: LambdaGateway, weights: Path, info: dict[str, Any]) -> None:
        label_type = _LABEL_TYPES[info["task"]]
        # Some models have several classes with the same name
        labels = [{"name": name, "type": label_type} for name in dict.fromkeys(info["names"])]
        super().__init__(
            gateway,
            {
                "metadata": {
                    "name": self.make_id(weights),
                    "annotations": {
                        "name": weights.stem,
                        "type": "detector",
                        "spec": json.dumps(labels),
                    },
                },
                "spec": {"description": f"LibreYOLO model, runs locally ({info['task']})"},
                "status": {},
            },
        )
        self.weights = weights
        self.task = info["task"]

    @staticmethod
    def make_id(weights: Path) -> str:
        return _FUNCTION_ID_PREFIX + re.sub(r"[^a-zA-Z0-9_.-]", "_", weights.stem)


class DesktopLambdaGateway(LambdaGateway):
    """Adds the local LibreYOLO models to the functions of Nuclio. Both are optional."""

    @staticmethod
    def _find_weights() -> list[Path]:
        if _get_libreyolo_version() is None:
            return []
        return sorted(settings.DESKTOP_MODELS_ROOT.glob("*.pt"))

    def list(self) -> Iterator[LambdaFunction]:
        for weights in self._find_weights():
            info = _inspect(weights)
            if info["task"] in _LABEL_TYPES:
                yield LibreYoloFunction(self, weights, info)

        try:
            yield from super().list()
        except requests.ConnectionError:
            pass  # Nuclio is not running

    def get(self, func_id: str) -> LambdaFunction:
        if not func_id.startswith(_FUNCTION_ID_PREFIX):
            return super().get(func_id)

        for weights in self._find_weights():
            if LibreYoloFunction.make_id(weights) == func_id:
                info = _inspect(weights)
                if info["task"] in _LABEL_TYPES:
                    return LibreYoloFunction(self, weights, info)

        raise ObjectDoesNotExist(f"The model {func_id} is not available")

    def invoke(self, func: LambdaFunction, payload: dict[str, Any]) -> Any:
        if not isinstance(func, LibreYoloFunction):
            return super().invoke(func, payload)

        with Image.open(io.BytesIO(base64.b64decode(payload["image"]))) as image:
            rgb_image = image.convert("RGB")

        threshold = payload.get("threshold", _DEFAULT_THRESHOLD)
        with _inference_lock:
            model = _load_model(func.weights, func.weights.stat().st_mtime_ns)
            result = model(rgb_image, conf=threshold).cpu().numpy()

        if func.task == "classify":
            return _convert_class(result, threshold)
        return _convert_objects(result)
