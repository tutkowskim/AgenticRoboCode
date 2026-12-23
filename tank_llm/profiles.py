import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def profiles():
    return json.loads((ROOT / 'profiles.json').read_text())


def settings(name):
    profile = profiles()[name]
    prefix = 'BOT_' + name.upper() + '_'
    return {
        'style': profile['style'],
        'provider': os.getenv(prefix + 'PROVIDER', os.getenv('LLM_PROVIDER', 'openrouter')),
        'model': os.getenv(prefix + 'MODEL', os.getenv('LLM_MODEL', profile.get('model', 'openai/gpt-4.1-mini'))),
        'route': os.getenv(prefix + 'ROUTE', os.getenv('OPENROUTER_ROUTE', profile.get('route', ''))),
    }
