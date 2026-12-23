"""One generate() call equals one HTTP request; no automatic retries."""
import json
import os
import time
from typing import Protocol
from urllib.request import Request, urlopen


class Provider(Protocol):
    def generate(self, prompt: str) -> str: ...


class MockProvider:
    def generate(self, prompt):
        time.sleep(float(os.getenv('MOCK_DELAY', '0.1')))
        speed, turn, power = (8, 3, 3) if 'STYLE: aggressive' in prompt else (4, 5, 1)
        if 'STYLE: evasive' in prompt:
            speed, turn, power = 8, 9, 1
        source = f'''def decide(self, observation):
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
        return json.dumps({'version': 1, 'source': source})


class OpenRouterProvider:
    def __init__(self):
        self.model = os.getenv('LLM_MODEL', 'openai/gpt-4.1-mini')
        self.key = os.getenv('OPENROUTER_API_KEY', '')
        self.timeout = float(os.getenv('LLM_TIMEOUT', '30'))

    def generate(self, prompt):
        if not self.key:
            raise ValueError('OPENROUTER_API_KEY is required')
        body = json.dumps({'model': self.model, 'messages': [
            {'role': 'system', 'content': 'Write a Tank Royale strategy using the exact supplied JSON interface.'},
            {'role': 'user', 'content': prompt}], 'max_tokens': 3000,
            'response_format': {'type': 'json_object'}, 'stream': False}).encode()
        request = Request('https://openrouter.ai/api/v1/chat/completions', data=body,
                          headers={'Authorization': f'Bearer {self.key}',
                                   'Content-Type': 'application/json', 'X-Title': 'Tank LLM'})
        with urlopen(request, timeout=self.timeout) as response:
            data = response.read(100001)
        if len(data) > 100000:
            raise ValueError('Provider response too large')
        return json.loads(data)['choices'][0]['message']['content']


def create_provider():
    name = os.getenv('LLM_PROVIDER', 'mock')
    if name == 'mock':
        return MockProvider()
    if name == 'openrouter':
        return OpenRouterProvider()
    raise ValueError('LLM_PROVIDER must be mock or openrouter')
