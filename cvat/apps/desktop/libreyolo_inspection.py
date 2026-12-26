# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

"""
Prints the task and class names of LibreYOLO weights as JSON.

Runs as a separate process, because loading the weights imports PyTorch,
which would stay in the memory of the server.
"""

import json
import sys

from libreyolo import LibreYOLO


def main(weights: str) -> None:
    model = LibreYOLO(weights, device="cpu")
    print(json.dumps({"task": model.task, "names": list(model.names.values())}))


if __name__ == "__main__":
    main(sys.argv[1])
