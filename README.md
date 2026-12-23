# Match-generated Tank Royale bots

A portable Robocode Tank Royale 1.7.0 project using the official Python Bot API and OpenAI Agents SDK 0.29.0. Each bot requests one Python strategy when a **match** starts, uses a local fallback while waiting, then executes its generated method locally. A match contains multiple rounds. No model calls happen per round or per turn.

## Setup

Requires an **existing Java 11+ and Python 3.10+**, internet access for initial downloads, and a desktop for the GUI. Nothing installs Java, Python, or Tank Royale system-wide. Python packages stay in `.venv`; JARs stay in `.runtime`. Run from this repository:

```sh
java -version
python3 --version
python3 scripts/setup.py
.venv/bin/python scripts/download.py gui server
cp .env.example .env
```

If `python3` is older than 3.10, invoke setup with a compatible Python already on your machine. On the development machine, the existing runtime was:

```sh
/Users/marktutkowski/.local/share/uv/python/cpython-3.12.11-macos-aarch64-none/bin/python3 scripts/setup.py
```

On Windows, use an existing compatible interpreter, for example `py -3.12 scripts/setup.py`, then `.venv\Scripts\python.exe` in place of `.venv/bin/python`. Bot `.cmd` launchers are included. Windows execution has not been tested.

`requirements.txt` declares the main dependencies; `requirements.lock.txt` pins the full tested environment used by setup. Release JAR downloads verify pinned official SHA-256 digests and reuse valid files.

## Run a battle without credentials

```sh
.venv/bin/python scripts/smoke.py
```

This downloads the official server JAR if needed, launches it with `java -jar`, starts the Aggressive, Defensive, and Evasive bot launchers, and plays **two matches of two rounds in the same three processes**. It asserts no prefetch, one SDK model request and activation per bot per match, and both fallback and generated turns. All child processes are stopped afterward.

Exercise the model comparison profiles offline:

```sh
.venv/bin/python scripts/battle.py --mock --strict --matches 2 --rounds 2
```

`--mock` overrides every selected bot's provider; no key or network model access is needed. Mock comparisons verify plumbing and reporting, not model quality.

## Run the portable GUI

For offline play, set `LLM_PROVIDER=mock` in `.env`, then:

```sh
.venv/bin/python scripts/launch.py
```

The launcher runs `java -jar .runtime/robocode-tankroyale-gui-1.7.0.jar` from the dedicated runtime directory. The official GUI stores its preferences/recordings in its normal per-user data directory; this is not a system installation.

1. Start the local server from the GUI's Server menu if it is not already running.
2. Choose **Config → Bot Root Directories**, add this repository's absolute `bots` directory.
3. Open **Battle → Start Battle**, select a melee or custom game, and use Setup Rules to choose the number of rounds.
4. Select bots in **Bot Directories**, click **Boot**, then move the connected entries from **Joined Bots** into **Selected Bots**.
5. Click **Start Battle**. Start another battle with the same booted bots to generate fresh strategies.

Every bot directory has matching JSON metadata and executable `.sh` / `.cmd` launch files. Keep the directories inside this checkout: the launchers resolve the shared package, prompts, and `.venv` relative to the repository. The GUI must be restarted if its inherited environment changes. `.env` is read by each bot at process startup; restart bots after changing it.

For an external server you can launch bots directly, for example `bots/GPTMini/GPTMini.sh`. Set `SERVER_URL` and, when authentication is enabled, the Bot API's `SERVER_SECRET`. Booter-provided environment variables take precedence over `.env`.

## Compare models and providers

All comparison bots use the identical `balanced` prompt and strategy contract. Their names and model routing are configured in `profiles.json`:

| Bot | SDK provider | Model | OpenRouter inference provider |
| --- | --- | --- | --- |
| GPTMini | OpenRouter | `openai/gpt-4.1-mini` | `openai` |
| GPTAzure | OpenRouter | `openai/gpt-4.1-mini` | `azure` |
| ClaudeHaiku | OpenRouter | `anthropic/claude-haiku-4.5` | `anthropic` |
| GeminiFlash | OpenRouter | `google/gemini-2.5-flash-lite` | `google-ai-studio` |
| OpenAIDirect | OpenAI directly | `gpt-4.1-mini` | — |

The default headless comparison selects the first four. Set `OPENROUTER_API_KEY` in `.env` and leave `LLM_PROVIDER`, `LLM_MODEL`, and `OPENROUTER_ROUTE` unset to preserve individual profile settings:

```sh
.venv/bin/python scripts/battle.py --matches 5 --rounds 3
```

To include direct OpenAI access, also set `OPENAI_API_KEY`:

```sh
.venv/bin/python scripts/battle.py --bots GPTMini OpenAIDirect ClaudeHaiku --matches 5 --rounds 3
```

Each selected live bot can incur one paid request per match, even if strategy validation fails or it dies before activation. Requests never retry. OpenRouter automatic provider fallback is disabled, and explicit routes use `provider.only`, preventing silent changes to the hosting provider. Unavailable routes fail to the local fallback.

Every run prints an artifact directory containing `scores.csv`, `report.json`, server/bot logs, and per-match strategies. Reports include score, rank, damage, wins, request/activation counts, generation latency, SDK usage, and fallback/generated turn counts. Compare GPTMini with GPTAzure to hold the model fixed while changing the inference provider. Comparisons across different models and providers measure their combined effect. Fallback time, generation failures, random arena placement, and small sample sizes affect results; inspect telemetry alongside scores.

Configuration precedence is **per-bot environment > global environment > profile defaults**. Prefixes use uppercase bot names, for example:

```dotenv
BOT_GPTMINI_PROVIDER=openrouter
BOT_GPTMINI_MODEL=openai/gpt-4.1-mini
BOT_GPTMINI_ROUTE=azure
```

Supported providers: `openrouter`, `openai`, `compatible`, and `mock`. A `compatible` profile uses the SDK's OpenAI Chat Completions adapter with an explicit endpoint and credential variable name:

```dotenv
BOT_GPTMINI_PROVIDER=compatible
BOT_GPTMINI_MODEL=your-model-id
BOT_GPTMINI_BASE_URL=https://your-provider.example/v1
BOT_GPTMINI_API_KEY_ENV=YOUR_PROVIDER_API_KEY
YOUR_PROVIDER_API_KEY=your-key
```

The endpoint must support Chat Completions and JSON-schema structured output. For global defaults use `LLM_PROVIDER`, `LLM_MODEL`, `OPENROUTER_ROUTE`, `LLM_BASE_URL`, and `LLM_API_KEY_ENV`. `LLM_TIMEOUT` controls request timeout in seconds (default 30). Credentials are read only from environment variables or the ignored literal `KEY=value` `.env` file. Environment variables override `.env`. Tracing is disabled; credentials and exception bodies are never archived or logged by this application.

## Strategy interface and lifecycle

`StrategyBot.agent_arguments()` supplies the SDK `Agent` name, required instructions, Pydantic output schema, empty tools/handoffs, token limit, timeout, and zero retry policy. Each bot's provider supplies its model adapter. `Runner.run(..., max_turns=1)` runs once in a background worker for each game-start event. Mock mode uses a custom SDK `Model`, so it exercises the same Agent, Runner, and output-schema path.

The complete model-facing contract is `tank_llm/strategy.py::INTERFACE`. The only generated method is:

```python
def decide(self, observation):
    self.strategy_state["turns"] = self.strategy_state.get("turns", 0) + 1
    return {"speed": 6, "turn": 3, "gun_turn": 20, "radar_turn": 45, "fire": 0}
```

The response is exactly `{"version": 1, "source": "def decide(...)..."}`. The loader validates JSON, signature, method name, source size, and a small loop-free Python syntax subset. It forbids imports, arbitrary attribute access, decorators, extra methods, and general function calls. Observations include position, headings, energy, movement, arena dimensions, recent wall/bullet hits, and the latest scanned target with distance and relative bearings. Numeric action ranges are documented in the contract and clamped; invalid outputs or exceptions permanently select fallback for that match.

The shared class owns the official API connection, event callbacks, observations, command setters, and `go()` loop. The generated function is attached only to that instance using `types.MethodType`. Activation occurs between method executions. Each new match clears strategy memory and observation state and starts a new request; rounds clear transient observations while preserving the strategy. Old request workers use separate result queues and cannot patch a newer match. No optional mid-match adaptation is implemented.

Artifacts live at `artifacts/<bot>/<match-id>/` (or `LLM_ARTIFACT_DIR`): `prompt.txt`, `request.json`, `response.json`, `strategy.py`, `generation.json`, and `runtime.json`; failures add `error.json` with an error type only. Battle runs put these under their own `strategies` directory. `prompt.txt` includes the full interface, intended style, and arena setup. Load a saved `response.json` with `load_strategy()`, bind the returned method to a fresh instance, and replay observation dictionaries to reproduce its local decisions.

The restricted loader reduces accidental misuse; it is **not an OS security sandbox or a hard CPU/memory limit**. Run only model outputs you trust on this machine. For hostile strategy sources, add process isolation before expanding the allowed Python subset.

## Verification

```sh
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m pip check
.venv/bin/python scripts/smoke.py
.venv/bin/python scripts/battle.py --mock --strict --matches 2 --rounds 2
```

See `VERIFICATION.md` for the actual tested environment, battle evidence, and limits. Live paid model calls and native GUI interaction require separate verification; mocked transport tests verify SDK request formatting and the single-request error path without credentials.

Official references checked during implementation:

- [Portable JAR and Java requirements](https://robocode.dev/articles/running-the-gui.html)
- [Python Bot API tutorial and launch conventions](https://robocode.dev/tutorial/python/my-first-bot-for-python.html)
- [Pinned official release](https://github.com/robocode-dev/tank-royale/releases/tag/v1.7.0)
- [GUI battle setup](https://robocode.dev/articles/gui-battle-setup.html)
- [Agents SDK models and custom endpoints](https://openai.github.io/openai-agents-python/models/)
- [Agents SDK structured outputs](https://openai.github.io/openai-agents-python/agents/#output-types)
- [OpenRouter routing](https://openrouter.ai/docs/guides/routing/provider-selection)
