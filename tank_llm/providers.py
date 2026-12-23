"""Provider adapters for one-turn OpenAI Agents SDK strategy generation."""
import asyncio
from dataclasses import dataclass, replace
import json
import os
from typing import Protocol

from agents import Agent, Model, ModelResponse, OpenAIChatCompletionsModel, RunConfig, Runner, Usage
from openai import AsyncOpenAI
from openai.types.responses import ResponseOutputMessage, ResponseOutputText


@dataclass
class Generation:
    content: str
    metadata: dict


class Provider(Protocol):
    def generate(self, prompt: str, *, agent_arguments: dict) -> Generation: ...


def mock_source(prompt):
    speed, turn, power = (8, 3, 3) if 'STYLE: aggressive' in prompt else (4, 5, 1)
    if 'STYLE: evasive' in prompt:
        speed, turn, power = 8, 9, 1
    return f'''def decide(self, observation):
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
'''


class MockModel(Model):
    """Offline SDK model; exercises the same Agent/Runner/structured-output path."""
    async def get_response(self, system_instructions, input, *args, **kwargs):
        await asyncio.sleep(float(os.getenv('MOCK_DELAY', '0.1')))
        text = input if isinstance(input, str) else json.dumps(input)
        content = json.dumps({'version': 1, 'source': mock_source(text)})
        return ModelResponse(output=[ResponseOutputMessage(
            id='mock-message', type='message', role='assistant', status='completed',
            content=[ResponseOutputText(type='output_text', text=content, annotations=[])])],
            usage=Usage(requests=1), response_id='mock-response')

    async def stream_response(self, *args, **kwargs):
        raise NotImplementedError('Strategies use non-streaming generation')
        yield  # async iterator required by the SDK Model interface


class AgentsProvider:
    def __init__(self, model, route='', provider='openrouter', base_url=None, api_key_env=None):
        self.model = model
        self.route = route
        self.provider = provider
        self.base_url = base_url or ('https://openrouter.ai/api/v1' if provider == 'openrouter' else 'https://api.openai.com/v1')
        self.api_key_env = api_key_env or ('OPENROUTER_API_KEY' if provider == 'openrouter' else 'OPENAI_API_KEY')
        self.timeout = float(os.getenv('LLM_TIMEOUT', '30'))

    def generate(self, prompt, *, agent_arguments):
        # Each worker gets its own event loop and client; never share clients across matches.
        async def run():
            client = None
            arguments = dict(agent_arguments)
            try:
                if self.provider == 'mock':
                    model = MockModel()
                else:
                    key = os.getenv(self.api_key_env, '')
                    if not key:
                        raise ValueError('Configured provider credential is missing')
                    client = AsyncOpenAI(api_key=key, base_url=self.base_url,
                                         max_retries=0, timeout=self.timeout)
                    model = OpenAIChatCompletionsModel(model=self.model, openai_client=client)
                    if self.provider == 'openrouter':
                        routing = {'allow_fallbacks': False, 'require_parameters': True}
                        if self.route:
                            routing['only'] = [self.route]
                        arguments['model_settings'] = replace(arguments['model_settings'],
                            extra_body={'provider': routing})
                agent = Agent(model=model, **arguments)
                result = await Runner.run(agent, prompt, max_turns=1,
                                          run_config=RunConfig(tracing_disabled=True))
                return Generation(result.final_output.model_dump_json(), {
                    'sdk_requests': result.context_wrapper.usage.requests,
                    'usage': {key: getattr(result.context_wrapper.usage, key) for key in
                              ('requests', 'input_tokens', 'output_tokens', 'total_tokens')},
                    'response_ids': [response.response_id for response in result.raw_responses],
                    'raw_usage': [response.raw_usage for response in result.raw_responses]})
            finally:
                if client:
                    await client.close()
        return asyncio.run(run())


class MockProvider(AgentsProvider):
    def __init__(self):
        super().__init__('mock', provider='mock')


class OpenRouterProvider(AgentsProvider):
    def __init__(self, model=None, route=None, **kwargs):
        super().__init__(model or os.getenv('LLM_MODEL', 'openai/gpt-4.1-mini'),
                         os.getenv('OPENROUTER_ROUTE', '') if route is None else route,
                         provider='openrouter', **kwargs)


def create_provider(name=None, model=None, route=None, base_url=None, api_key_env=None):
    name = name or os.getenv('LLM_PROVIDER', 'openrouter')
    if name == 'mock':
        return MockProvider()
    if name == 'openrouter':
        return OpenRouterProvider(model, route, base_url=base_url, api_key_env=api_key_env)
    if name in ('openai', 'compatible'):
        if name == 'compatible' and (not base_url or not api_key_env):
            raise ValueError('Compatible provider requires BASE_URL and API_KEY_ENV')
        return AgentsProvider(model or 'gpt-4.1-mini', provider=name, base_url=base_url, api_key_env=api_key_env)
    raise ValueError('LLM_PROVIDER must be mock, openrouter, openai, or compatible')
