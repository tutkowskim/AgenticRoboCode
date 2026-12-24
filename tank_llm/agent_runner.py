"""Execute one SDK agent turn, independent of Bot API events and file storage."""

import asyncio
import json
from dataclasses import dataclass

from agents import Agent, RunConfig, Runner
from agents.items import ToolCallItem, ToolCallOutputItem

from .providers import ModelSource


@dataclass(frozen=True)
class Generation:
    content: str
    metadata: dict
    validation_error: str | None = None


def run_agent(provider: ModelSource, prompt: str, agent_arguments: dict) -> Generation:
    """Each invocation owns an event loop and provider connection."""

    async def run() -> Generation:
        async with provider.open_model() as model:
            agent = Agent(model=model, **agent_arguments)
            result = await Runner.run(
                agent, prompt, max_turns=1, run_config=RunConfig(tracing_disabled=True)
            )
            usage = result.context_wrapper.usage
            calls = [
                item for item in result.new_items if isinstance(item, ToolCallItem)
            ]
            outputs = [
                item
                for item in result.new_items
                if isinstance(item, ToolCallOutputItem)
            ]
            if (
                len(calls) == 1
                and calls[0].raw_item.name == "validate_strategy"
                and len(outputs) == 1
                and outputs[0].output == result.final_output
            ):
                verified = json.loads(outputs[0].output)
                content = json.dumps(verified["response"])
                validation_error = verified["reason"]
                verification = {
                    "tool": "validate_strategy",
                    "passed": verified["passed"],
                    "checks_run": verified["checks_run"],
                    "reason": validation_error,
                }
            else:
                content = str(result.final_output)
                validation_error = (
                    "Call validate_strategy successfully before completing the strategy"
                )
                verification = {
                    "tool": "validate_strategy",
                    "passed": False,
                    "checks_run": 0,
                    "reason": validation_error,
                }
            return Generation(
                content,
                {
                    "sdk_requests": usage.requests,
                    "usage": {
                        key: getattr(usage, key)
                        for key in (
                            "requests",
                            "input_tokens",
                            "output_tokens",
                            "total_tokens",
                        )
                    },
                    "response_ids": [
                        response.response_id for response in result.raw_responses
                    ],
                    "raw_usage": [
                        response.raw_usage for response in result.raw_responses
                    ],
                    "verification": verification,
                },
                validation_error,
            )

    return asyncio.run(run())
