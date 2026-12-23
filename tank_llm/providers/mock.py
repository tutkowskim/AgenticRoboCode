"""Offline model implementing the same Agents SDK interface as live providers."""

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from agents import Model, ModelResponse, Usage
from openai.types.responses import ResponseOutputMessage, ResponseOutputText


def mock_source(prompt):
    speed, turn, power = (8, 3, 3) if "STYLE: aggressive" in prompt else (4, 5, 1)
    if "STYLE: evasive" in prompt:
        speed, turn, power = 8, 9, 1
    return f"""def decide(self, observation):
    self.strategy_state["turns"] = self.strategy_state.get("turns", 0) + 1
    target = observation.get("target")
    speed = {speed}
    turn = {turn}
    if observation["hit_wall"]:
        speed = -6
        turn = 10
    if target:
        return {{"speed": speed, "turn": turn, "gun_turn": target["gun_bearing"], "radar_turn": 45, "fire": {power} if abs(target["gun_bearing"]) < 8 else 0}}
    return {{"speed": speed, "turn": turn, "gun_turn": 20, "radar_turn": 45}}
"""


class MockModel(Model):
    """Offline SDK model; exercises the same Agent/Runner/structured-output path."""

    def __init__(self, delay: float = 0.1):
        self.delay = delay

    async def get_response(self, system_instructions, input, *args, **kwargs):
        await asyncio.sleep(self.delay)
        text = input if isinstance(input, str) else json.dumps(input)
        content = json.dumps({"version": 1, "source": mock_source(text)})
        return ModelResponse(
            output=[
                ResponseOutputMessage(
                    id="mock-message",
                    type="message",
                    role="assistant",
                    status="completed",
                    content=[
                        ResponseOutputText(
                            type="output_text", text=content, annotations=[]
                        )
                    ],
                )
            ],
            usage=Usage(requests=1),
            response_id="mock-response",
        )

    async def stream_response(self, *args, **kwargs):
        raise NotImplementedError("Strategies use non-streaming generation")
        yield  # async iterator required by the SDK Model interface


class MockProvider:
    def __init__(self, delay: float = 0.1):
        self.delay = delay

    @asynccontextmanager
    async def open_model(self) -> AsyncIterator[Model]:
        yield MockModel(self.delay)

    def describe(self) -> dict[str, str]:
        return {"provider_url": "mock://local", "model": "mock"}
