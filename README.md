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

## Run a provider-backed smoke battle

Set `OPENROUTER_API_KEY` in `.env` before launching bots. Every bot uses its configured provider endpoint; missing credentials stop startup with a clear error.

```sh
.venv/bin/python scripts/smoke.py
```

This downloads the official server JAR if needed, launches it with `java -jar`, starts the Aggressive, Defensive, and Evasive bot launchers, and plays **two matches of two rounds in the same three processes**. It makes up to six paid model requests and checks no prefetch, one SDK model request and activation per bot per match, and both fallback and generated turns. All child processes are stopped afterward. Provider errors, invalid output, or a bot dying before activation can fail this strict check; inspect the saved artifacts.

## Run the portable GUI

Configure the selected bots' API keys in `.env`, then:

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

All comparison bots use the identical `balanced` prompt and strategy contract. Each bot owns its URL, model, credential variable, and optional routing in `bots/<name>/agent.json`:

| Bot | SDK provider | Model | OpenRouter inference provider |
| --- | --- | --- | --- |
| GPTMini | OpenRouter | `openai/gpt-4.1-mini` | `openai` |
| GPTAzure | OpenRouter | `openai/gpt-4.1-mini` | `azure` |
| ClaudeHaiku | OpenRouter | `anthropic/claude-haiku-4.5` | `anthropic` |
| GeminiFlash | OpenRouter | `google/gemini-2.5-flash-lite` | `google-ai-studio` |
| OpenAIDirect | OpenAI directly | `gpt-4.1-mini` | — |

The default headless comparison selects the first four. Set `OPENROUTER_API_KEY` in `.env` and leave global overrides unset to preserve the settings in each bot folder:

```sh
.venv/bin/python scripts/battle.py --matches 5 --rounds 3
```

To include direct OpenAI access, also set `OPENAI_API_KEY`:

```sh
.venv/bin/python scripts/battle.py --bots GPTMini OpenAIDirect ClaudeHaiku --matches 5 --rounds 3
```

Each selected live bot can incur one paid request per match, even if strategy validation fails or it dies before activation. Requests never retry. OpenRouter automatic provider fallback is disabled, and explicit routes use `provider.only`, preventing silent changes to the hosting provider. Unavailable routes fail to the local fallback.

Every run prints an artifact directory containing `scores.csv`, `report.json`, server/bot logs, and per-match strategies. Reports include score, rank, damage, wins, request/activation counts, generation latency, SDK usage, and fallback/generated turn counts. Compare GPTMini with GPTAzure to hold the model fixed while changing the inference provider. Comparisons across different models and providers measure their combined effect. Fallback time, generation failures, random arena placement, and small sample sizes affect results; inspect telemetry alongside scores.

`--match-timeout` limits each match even while observer messages keep arriving. Before collecting reports, the launcher waits up to five seconds for every bot's final runtime metrics; missing metrics fail with a diagnostic pointing to the artifacts. JSON metrics are published atomically so reporting cannot read partially written files. Strict lifecycle checks remain active under `python -O`.

Each bot folder defines its own connection. For example, `bots/GPTMini/agent.json` contains:

```json
{
  "style": "balanced",
  "provider_url": "https://openrouter.ai/api/v1",
  "api_key_env": "OPENROUTER_API_KEY",
  "model": "openai/gpt-4.1-mini",
  "route": "openai"
}
```

`api_key_env` names an environment variable; never put the credential itself in JSON. `OpenAIDirect/agent.json` instead specifies `https://api.openai.com/v1`, `OPENAI_API_KEY`, and `gpt-4.1-mini`. A custom OpenAI-compatible service needs only its URL, credential variable name, and model ID. Its endpoint must support Chat Completions and JSON-schema structured output.

The live provider has exactly three constructor parameters:

```python
from tank_llm.providers import ModelProvider

provider = ModelProvider(provider_url, api_key, model)
```

Configuration loading resolves the credential before constructing this adapter. The provider opens and closes model connections; it does not load environment variables, construct agents, run agents, or select routing. The shared base supplies the required SDK arguments, including optional OpenRouter routing. Agent execution and background generation have their own modules.

Configuration precedence is **per-bot environment > global environment > bot-folder JSON**. Optional per-bot overrides use uppercase names:

```dotenv
BOT_GPTMINI_PROVIDER_URL=https://your-provider.example/v1
BOT_GPTMINI_API_KEY_ENV=YOUR_PROVIDER_API_KEY
BOT_GPTMINI_MODEL=your-model-id
YOUR_PROVIDER_API_KEY=your-key
```

The corresponding global overrides are `LLM_PROVIDER_URL`, `LLM_API_KEY_ENV`, and `LLM_MODEL`; `BASE_URL` remains a compatibility alias for `PROVIDER_URL`. Both per-bot URL spellings take precedence over both global spellings; within the same scope, `PROVIDER_URL` wins over `BASE_URL`. Routing can be overridden with `BOT_GPTMINI_ROUTE` or `OPENROUTER_ROUTE`. Routing is applied only to the OpenRouter endpoint. Provider selection always comes from the URL. `LLM_TIMEOUT` controls request timeout in seconds (default 30).

The mock provider has been removed. Delete obsolete `LLM_PROVIDER`, `BOT_<NAME>_PROVIDER`, and `MOCK_DELAY` entries from existing environments or `.env` files; these settings are no longer used. The local movement fallback still runs while a provider request is pending or after a generation/strategy failure.

Credentials are read only from environment variables or the ignored literal `KEY=value` `.env` file. Environment variables override `.env`. API keys are excluded from configuration/provider representations and archived metadata. SDK tracing is disabled, and exception bodies are not logged.

## Strategy interface and lifecycle

`StrategyBot.agent_arguments()` supplies the SDK `Agent` name, required instructions, Pydantic output schema, empty tools/handoffs, token limit, timeout, and zero retry policy. Each bot's provider supplies its model adapter. `Runner.run(..., max_turns=1)` runs once in a background worker for each game-start event.

The complete model-facing contract is `tank_llm/strategies/contract.py::INTERFACE`. The only generated method is:

```python
def decide(self, observation):
    self.strategy_state["turns"] = self.strategy_state.get("turns", 0) + 1
    return {"speed": 6, "turn": 3, "gun_turn": 20, "radar_turn": 45, "fire": 0}
```

The response is exactly `{"version": 1, "source": "def decide(...)..."}`. The loader validates JSON, signature, method name, source size, and a small loop-free Python syntax subset. It forbids imports, arbitrary attribute access, decorators, extra methods, and general function calls. Observations include position, headings, energy, movement, arena dimensions, recent wall/bullet hits, and the latest scanned target with distance and relative bearings. Numeric action ranges are documented in the contract and clamped; invalid outputs or exceptions permanently select fallback for that match.

The shared class owns the official API connection, event callbacks, observations, command setters, and `go()` loop. The generated function is attached only to that instance using `types.MethodType`. Activation occurs between method executions. Each new match clears strategy memory and observation state and starts a new request; rounds clear transient observations while preserving the strategy. Old request workers use separate result queues and cannot patch a newer match. No optional mid-match adaptation is implemented.

Artifacts live at `artifacts/<bot>/<match-id>/` (or `LLM_ARTIFACT_DIR`): `prompt.txt`, `request.json`, `response.json`, `strategy.py`, `generation.json`, and `runtime.json`; failures add `error.json` with an error type only. Battle runs put these under their own `strategies` directory. `prompt.txt` includes the full interface, intended style, and arena setup. Load a saved `response.json` with `load_strategy()`, bind the returned method to a fresh instance, and replay observation dictionaries to reproduce its local decisions.

The restricted loader reduces accidental misuse; it is **not an OS security sandbox or a hard CPU/memory limit**. Run only model outputs you trust on this machine. For hostile strategy sources, add process isolation before expanding the allowed Python subset.

## Code organization

| Module | Responsibility |
| --- | --- |
| `base.py` | Bot API lifecycle, required agent arguments, instance patching, local game loop |
| `config.py` | Discover bot-folder definitions and resolve environment values |
| `providers/` | Three-argument provider adapter and provider protocol |
| `agent_runner.py`, `generation.py` | One SDK turn and asynchronous generation job |
| `artifacts.py` | Non-secret per-match archives |
| `observations.py`, `prompts.py` | Event tracking and match prompt construction |
| `strategies/` | Response contract, action validation, source loading, fallback |
| `battles/` | Controller protocol, process ownership, reporting, CLI |
| `scripts/` | Small checkout launch/bootstrap entry points |
| `tests/` | Separate configuration, provider, lifecycle, and strategy tests |

To add a bot, copy an existing bot folder, rename its metadata/launch files and update the bot name in their contents, then set its own `agent.json`. Discovery is automatic; there is no central registry to update.

## Verification

```sh
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m pip check
```

Unit tests intercept HTTP requests from the production provider adapter; they need no credentials or network access. Provider-backed battle checks require the selected bots' API keys and can incur charges:

```sh
.venv/bin/python scripts/smoke.py
.venv/bin/python scripts/battle.py --strict --matches 2 --rounds 2
```

Development formatting and lint checks use a project-local pinned tool:

```sh
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/ruff check tank_llm scripts tests
.venv/bin/ruff format --check tank_llm scripts tests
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
