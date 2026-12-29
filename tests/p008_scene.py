"""Читает реальный список звеньев модели в изолированном Gazebo Transport."""

import json
import sys
import time
from pathlib import Path

from bridge.environment import LIGHT_SCENE_SERVICE
from bridge.gazebo import Empty, Node, Scene
from bridge.telemetry import MODEL_NAME

TIMEOUT_S = 20.0
REQUEST_MS = 500
POLL_S = 0.1
MODEL_ERROR = "Модель wamv не обнаружена в сцене Gazebo"


def main(path):
    node = Node()
    deadline = time.monotonic() + TIMEOUT_S
    while time.monotonic() < deadline:
        ok, scene = node.request(LIGHT_SCENE_SERVICE, Empty(), Empty, Scene, REQUEST_MS)
        if ok:
            for model in scene.model:
                if model.name == MODEL_NAME:
                    path.write_text(json.dumps(sorted(link.name for link in model.link)))
                    return
        time.sleep(POLL_S)
    raise TimeoutError(MODEL_ERROR)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
