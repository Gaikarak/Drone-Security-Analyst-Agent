"""Perceiver interface shared by text scripts, OpenRouter VLMs, and future detectors."""

from typing import Protocol

from analyst.memory.working import SceneState
from analyst.models import Frame, Observation, Telemetry


class Perceiver(Protocol):
    async def perceive(
        self,
        frame: Frame,
        telemetry: Telemetry | None,
        scene_state: SceneState,
    ) -> Observation: ...
