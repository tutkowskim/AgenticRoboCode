"""Execute one SDK agent turn, independent of Bot API events and file storage."""

import asyncio
from dataclasses import dataclass

from agents import Agent, RunConfig, Runner

from .providers import ModelSource


@dataclass(frozen=True)
class Generation:
    content: str
    metadata: dict


def run_agent(provider: ModelSource, prompt: str, agent_arguments: dict) -> Generation:
    """Each invocation owns an event loop and provider connection."""

    async def run() -> Generation:
        async with provider.open_model() as model:
            agent = Agent(model=model, **agent_arguments)
            result = await Runner.run(
                agent, prompt, max_turns=1, run_config=RunConfig(tracing_disabled=True)
            )
            usage = result.context_wrapper.usage
            return Generation(
                result.final_output.model_dump_json(),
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
                },
            )

    return asyncio.run(run())
