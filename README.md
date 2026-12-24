# Round-generated Tank Royale bots

A portable Robocode Tank Royale 1.7.0 project using the official Python Bot API and OpenAI Agents SDK 0.29.0. Each bot chooses its own playing style and starts every **round** with an empty strategy and memory, requests a fresh Python strategy, then executes the generated method locally. No strategy is prefetched at match start: the bot stays idle while generation runs, and request latency is part of the challenge. Strategies can request unlimited LLM revisions, at most once every 10 real seconds, while continuing to play until a verified replacement is ready. Failures can trigger up to five recovery retries per match, separate from revisions. Bots remain idle when no usable strategy is available; there is no fallback strategy. A match contains multiple rounds. Revisions are requested by the strategy rather than automatically on a timer or turn; each new round always requires a fresh strategy.

## Demo

![GPTSol, GPTAstra, and GPTMini maneuvering and firing in a Tank Royale battle](docs/media/battle-demo.gif)

More five-second clips at original speed:

**Movement through crossfire**

![GPTMini, DeepSeekFlash, and Qwen35B moving through crossfire](docs/media/crossfire-demo.gif)

**Four-bot exchange**

![DeepSeekFlash, GPTMini, GeminiFlash, and Qwen35B exchanging fire](docs/media/four-bot-demo.gif)

**Close-range fight and elimination**

![A close-range battle ending in an elimination](docs/media/elimination-demo.gif)

## Setup

Requires an **existing Java 11+ and Python 3.10+**, internet access for initial downloads, and a desktop for the GUI. Nothing installs Java, Python, or Tank Royale system-wide. Python packages stay in `.venv`; JARs stay in `.runtime`. Run from this repository:

```sh
java -version
python3 --version
python3 scripts/setup.py
.venv/bin/python scripts/download.py gui server
cp .env.example .env
```

All included bots use OpenRouter. Set `OPENROUTER_API_KEY` in `.env`; it is the only model-provider credential needed for this setup.

If `python3` is older than 3.10, invoke setup with a compatible Python already on your machine. On the development machine, the existing runtime was:

```sh
python3 scripts/setup.py
```

On Windows, use an existing compatible interpreter, for example `py -3.12 scripts/setup.py`, then `.venv\Scripts\python.exe` in place of `.venv/bin/python`. Bot `.cmd` launchers are included. Windows execution has not been tested.

`requirements.txt` declares the main dependencies; `requirements.lock.txt` pins the full tested environment used by setup. Release JAR downloads verify pinned official SHA-256 digests and reuse valid files.

## Run a provider-backed smoke battle

Set `OPENROUTER_API_KEY` in `.env` before launching bots. Every bot uses its configured provider endpoint; missing credentials stop startup with a clear error.

```sh
.venv/bin/python scripts/smoke.py
```

This downloads the official server JAR if needed, launches it with `java -jar`, starts the GPTMini, ClaudeHaiku, and GeminiFlash bot launchers, and plays **two matches of two rounds in the same three processes**. Without strategy-requested revisions, it can make up to 42 paid model requests; revisions add requests subject to the 10-second cooldown. It checks no prefetch, bounded failure retries, successful strategy activation, and generated turns in every match. All child processes are stopped afterward. Exhausted retries or a bot dying before activation can fail this strict check; inspect the saved artifacts. The arena continues running while a bot waits for generation.

## Run the portable GUI

Set `OPENROUTER_API_KEY` in `.env`, then:

```sh
.venv/bin/python scripts/launch.py
```

The launcher runs `java -jar .runtime/robocode-tankroyale-gui-1.7.0.jar` from the dedicated runtime directory. The official GUI stores its preferences/recordings in its normal per-user data directory; this is not a system installation.

1. Start the local server from the GUI's Server menu if it is not already running.
2. Choose **Config → Bot Root Directories**, add this repository's absolute `bots` directory.
3. Open **Battle → Start Battle**, select a melee or custom game, and use Setup Rules to choose the number of rounds.
4. Select bots in **Bot Directories**, click **Boot**, then move the connected entries from **Joined Bots** into **Selected Bots**.
5. Click **Start Battle**. Start another battle with the same booted bots to generate fresh strategies.

Every bot directory has matching JSON metadata and executable `.sh` / `.cmd` launch files. Keep the directories inside this checkout: the launchers resolve the shared package and `.venv` relative to the repository. The GUI must be restarted if its inherited environment changes. `.env` is read by each bot at process startup; restart bots after changing it.

For an external server you can launch bots directly, for example `bots/GPTMini/GPTMini.sh`. Set `SERVER_URL` and, when authentication is enabled, the Bot API's `SERVER_SECRET`. Booter-provided environment variables take precedence over `.env`.

## Compare models and strategies

The ten bundled agents include `GPTMini`, `ClaudeHaiku`, `GeminiFlash`, `GPTAstra`, `GPTSol`, `ClaudeOpus`, `GeminiCarbon`, `DeepSeekFlash`, `MistralMedium`, and `Qwen35B`. All receive the same strategy contract and arena setup. The LLM chooses its own playing style, considers tactical tradeoffs, and designs movement, scanning, aiming, firing, and energy management that can adapt to observations. Each bot owns its URL, model, credential variable, and optional routing in `bots/<name>/agent.json`:

| Model name | OpenRouter model | OpenRouter inference provider |
| --- | --- | --- |
| GPTMini | `openai/gpt-4.1-mini` | `openai` |
| ClaudeHaiku | `anthropic/claude-haiku-4.5` | `anthropic` |
| GeminiFlash | `google/gemini-2.5-flash-lite` | `google-ai-studio` |
| GPTAstra | `openai/gpt-6.3-astra` | `openai` |
| GPTSol | `openai/gpt-6.2-sol` | `openai` |
| ClaudeOpus | `anthropic/claude-opus-5.6` | `anthropic` |
| GeminiCarbon | `google/gemini-4-carbon` | `google-ai-studio` |
| DeepSeekFlash | `deepseek/deepseek-v4.1-flash` | `deepinfra` |
| MistralMedium | `mistralai/mistral-medium-3-5` | `mistral` |
| Qwen35B | `qwen/qwen4-35b-a3b` | `deepinfra` |

The default headless comparison and smoke script select the original three smaller models. Set `OPENROUTER_API_KEY` in `.env` and leave global overrides unset to preserve the settings in each bot folder:

```sh
.venv/bin/python scripts/battle.py --matches 5 --rounds 3
```

To select a subset of models:

```sh
.venv/bin/python scripts/battle.py --bots GPTMini ClaudeHaiku --matches 5 --rounds 3
```

To compare the advanced models:

```sh
LLM_TIMEOUT=120 .venv/bin/python scripts/battle.py --bots GPTAstra GPTSol ClaudeOpus GeminiCarbon --matches 5 --rounds 3 --match-timeout 900
```

These profiles use [GPT-6.3 Astra](https://openrouter.ai/openai/gpt-6.3-astra), [Claude Opus 5.6](https://openrouter.ai/anthropic/claude-opus-5.6), and [Gemini 4 Carbon](https://openrouter.ai/google/gemini-4-carbon), checked against OpenRouter's public catalog on 2026-12-23. They share the existing `OPENROUTER_API_KEY`. Each has a 16,000-token output budget and a 120-second request timeout by default, allowing room for reasoning and the generated source. [Reasoning tokens count toward the output budget](https://openrouter.ai/docs/guides/best-practices/reasoning-tokens). Generation can take longer and cost more than the smaller profiles; bots remain idle while waiting. The longer match timeout gives generation and retries more time. Existing global overrides, including `LLM_TIMEOUT=30` in an older `.env`, still take precedence over profile defaults; the command above sets 120 seconds explicitly. On Windows, set `LLM_TIMEOUT=120` in the environment or `.env` before running the command without the inline assignment. Paid access and actual strategy quality require a live battle to verify.

`GPTSol` uses [GPT-6.2 Sol](https://openrouter.ai/openai/gpt-6.2-sol), checked on 2026-12-24, with the same OpenAI route, credential, 16,000-token budget, and 120-second timeout as `GPTAstra`. Launch it directly with `bots/GPTSol/GPTSol.sh` or select it with `--bots GPTSol GPTAstra`.

To compare the new DeepSeek, Mistral, and Qwen bots:

```sh
LLM_TIMEOUT=120 .venv/bin/python scripts/battle.py --bots DeepSeekFlash MistralMedium Qwen35B --matches 5 --rounds 3 --match-timeout 900
```

`DeepSeekFlash` uses [DeepSeek V4.1 Flash](https://openrouter.ai/deepseek/deepseek-v4.1-flash), `MistralMedium` uses [Mistral Medium 3.5](https://openrouter.ai/mistralai/mistral-medium-3-5), and `Qwen35B` uses [Qwen4 35B A3B](https://openrouter.ai/qwen/qwen4-35b-a3b). Their model IDs, routes, and named tool-calling support were checked against the public OpenRouter endpoint catalog on 2026-12-24. Each shares `OPENROUTER_API_KEY` and defaults to 16,000 output tokens and a 120-second timeout. Qwen4 35B A3B was released on December 4, 2026 and offers a recent, inexpensive option: the selected DeepInfra route lists $0.06 per million input tokens and $0.36 per million output tokens at verification time. OpenRouter marks Mistral Medium 3.5 as deprecated, with reduced capacity from December 14, 2026 and possible HTTP 429/503 errors under load. Launch any of these bots directly using its matching `bots/<name>/<name>.sh` or `.cmd` file.

Each selected bot makes a fresh paid request at the start of every round and can request unlimited paid revisions, accepted at most once every 10 real seconds with no concurrent generation. The first revision can be requested immediately. Mandatory round-start requests bypass the revision cooldown and never consume failure retries. Request errors, validation rejections, execution exceptions, and invalid actions share a separate budget of at most five recovery retries per match. Retries include safe failure feedback and the previous generated response when available, and retain revision context when retrying a revision. The retry budget and revision cooldown span all rounds and reset for a new match. A failed revision leaves the current usable strategy running; exhausting failure retries does not prevent later strategy-requested revisions. Client/SDK automatic retries stay disabled. OpenRouter automatic provider failover is disabled, and explicit routes use `provider.only`. Unavailable routes consume the same bounded retry budget.

Every run prints an artifact directory containing `scores.csv`, `report.json`, server/bot logs, and per-match strategies. Reports include score, rank, damage, wins, scheduled request/activation counts, per-attempt generation latency and SDK usage, idle/generated turn counts, and final status (`pending`, `active`, or `exhausted`). Strict checks accept recovered failures within the budget and require an active strategy with generated turns in every match. Compare the generated strategies to see the approaches each model chose. Comparisons across different models and providers measure their combined effect. Idle time, retries, generation failures, random arena placement, and small sample sizes affect results; inspect telemetry alongside scores.

`--match-timeout` limits each match even while observer messages keep arriving. Before collecting reports, the launcher waits up to five seconds for every bot's final runtime metrics; missing metrics fail with a diagnostic pointing to the artifacts. JSON metrics are published atomically so reporting cannot read partially written files. Strict lifecycle checks remain active under `python -O`.

Each bot folder defines its own connection. For example, `bots/GPTMini/agent.json` contains:

```json
{
  "provider_url": "https://openrouter.ai/api/v1",
  "api_key_env": "OPENROUTER_API_KEY",
  "model": "openai/gpt-4.1-mini",
  "route": "openai"
}
```

`api_key_env` names an environment variable; never put the credential itself in JSON. All included profiles use `https://openrouter.ai/api/v1` and `OPENROUTER_API_KEY`, including models hosted by OpenAI, Anthropic, and Google through OpenRouter.

The live provider has exactly three constructor parameters:

```python
from tank_llm.providers import ModelProvider

provider = ModelProvider(provider_url, api_key, model)
```

Configuration loading resolves the credential before constructing this adapter. The provider opens and closes model connections; it does not load environment variables, construct agents, run agents, or select routing. The shared base supplies the required SDK arguments, including optional OpenRouter routing. Agent execution and background generation have their own modules.

Configuration precedence is **per-bot environment > global environment > bot-folder JSON**. Optional per-bot overrides use uppercase names:

```dotenv
BOT_GPTMINI_MODEL=openai/gpt-4.1-mini
BOT_GPTMINI_ROUTE=azure
BOT_GPTASTRA_MAX_TOKENS=16000
BOT_GPTASTRA_TIMEOUT=120
```

The corresponding global overrides are `LLM_MODEL`, `OPENROUTER_ROUTE`, `LLM_MAX_TOKENS`, and `LLM_TIMEOUT`. The supplied setup keeps the endpoint and credential variable in each bot's `agent.json`; configure OpenRouter model IDs and inference routes through the optional overrides. Optional `max_tokens` and `timeout` profile fields set generation budgets; omitted fields default to 3,000 tokens and 30 seconds. Per-bot budget overrides take precedence over global overrides, which take precedence over profile defaults.

The style-specific agents and prompt files have been removed. Update existing launch commands and per-bot overrides to use the model-only names above. Azure routing remains available through the route override.

The mock provider has been removed. Delete obsolete `LLM_PROVIDER`, `BOT_<NAME>_PROVIDER`, and `MOCK_DELAY` entries from existing environments or `.env` files; these settings are no longer used. When no usable strategy is available, bots send zero movement/rotation commands and do not fire. A usable strategy keeps playing during revision generation and its recovery retries.

Credentials are read only from environment variables or the ignored literal `KEY=value` `.env` file. Environment variables override `.env`. API keys are excluded from configuration/provider representations and archived metadata. SDK tracing is disabled. Logs and retry feedback include controlled local validation messages; provider errors expose their type, failure stage, and HTTP status when available, without exception bodies. HTTP 404 diagnostics point to the provider URL, model ID, route, and supported request parameters.

## Sentry metrics, traces, and logs

Sentry is optional. Add your project DSN to the ignored `.env` file, then restart the bots and battle commands:

```dotenv
SENTRY_DSN=https://your-public-key@your-sentry-host/your-project-id
SENTRY_ENVIRONMENT=development
SENTRY_RELEASE=tank-llm@0.1.0
SENTRY_TRACES_SAMPLE_RATE=1.0
```

The DSN defines the ingestion endpoint for all three signals, including self-hosted Sentry. A missing or blank `SENTRY_DSN` leaves telemetry disabled. Environment variables override `.env`. Trace sampling accepts a number from 0 to 1; it does not sample logs or metrics. The pinned Python SDK uses Sentry's [metrics API](https://docs.sentry.io/platforms/python/metrics/).

Each background strategy attempt creates a `strategy.generate` transaction with provider-request and local-validation spans. Attempts record outcome, duration in seconds, and input/output/total token usage when available. Match completion records idle/generated turns, failures, attempt and activation counts by bot and final status. Headless battle commands also create a `battle.run` transaction and count completed battles. Worker attempts are independent transactions; they are not distributed traces across battle and bot processes. No per-turn telemetry is emitted.

Application logs at INFO and above are sent to Sentry, with generation-completion logs linked to their attempt trace. Each successfully validated and archived strategy logs its full Python source once, along with the bot, model, match ID, attempt number, and attempt-specific `strategy.py` path for review in bot logs and Sentry. Automatic SDK/provider integrations, breadcrumbs, exception-event capture, and outgoing trace-header propagation are disabled. Prompts, raw responses, provider URLs, and credentials are excluded from the instrumentation. OpenAI Agents SDK tracing remains disabled. Normal process exit flushes buffered telemetry for up to two seconds; forced termination can lose buffered data.

Install updated dependencies with `.venv/bin/python -m pip install -r requirements.lock.txt`. Offline tests capture real Sentry envelopes in memory and verify correlation, filtering, configuration, and successful/failed attempts. Delivery to your Sentry instance requires your DSN and a running bot or battle.

## Strategy interface and lifecycle

`StrategyBot.agent_arguments()` supplies the SDK `Agent` name, required instructions, the strict `validate_strategy` function tool, empty handoffs, token limit, timeout, and zero SDK retry policy. Tool choice is forced to `validate_strategy`, and the runner accepts exactly one tool call. OpenRouter requests omit `parallel_tool_calls`: even `false` can exclude endpoints that do not advertise this parameter when `require_parameters` is enabled. Other endpoints receive `parallel_tool_calls=false`. Each bot's provider supplies its model adapter. `Runner.run(..., max_turns=1)` runs once in a background worker per attempt. The verification tool's output ends that attempt directly, without a second model request. The bot schedules a fresh attempt at each round start, revisions on strategy request with a 10-second cooldown, and at most five recovery retries after failures.

The complete model-facing contract is `tank_llm/strategies/contract.py::INTERFACE`. The only generated method is:

```python
def decide(self, observation):
    self.strategy_state["turns"] = self.strategy_state.get("turns", 0) + 1
    return {"speed": 6, "turn": 3, "gun_turn": 20, "radar_turn": 45, "fire": 0}
```

To ask the LLM to revise the strategy, include a nonempty `revise_strategy` message alongside normal actions:

```python
def decide(self, observation):
    if observation["hit_wall"] and observation["revision_cooldown"] == 0 and not observation["revision_pending"]:
        return {"speed": -6, "revise_strategy": "Improve wall avoidance while keeping targets in radar range."}
    return {"speed": 6, "turn": 3, "radar_turn": 45}
```

`revision_cooldown` reports seconds remaining on the cooldown; `revision_pending` reports whether generation is in progress. Early or concurrent requests are ignored while their normal actions still apply. Accepted revision prompts include the full active strategy response, the requested improvements, the current observation, and strategy memory. The current strategy and its memory remain active until a replacement passes verification, then the replacement starts with empty memory. Verification checks revision messages locally without making LLM requests.

The model must call `validate_strategy` with exactly `{"version": 1, "source": "def decide(...)..."}` before its strategy can be complete. A plain-text completion is rejected, even if it contains valid-looking JSON. The tool validates the signature, method name, and a small loop-free Python syntax subset, then executes five representative observations against isolated strategy memory: no target, a scanned target, wall/bullet hits, low energy, and a new round. Strategy source and JSON responses have no character limit. There is no AST node-count limit; each model's output-token budget still applies. Only the exact source accepted by that tool can activate; separately emitted text cannot replace it. These checks catch common mistakes but do not prove correctness for every game state.

The loader forbids imports, arbitrary attribute access, decorators, extra methods, and general function calls. Membership tests (`in`/`not in`), tuples/unpacking, augmented assignment, and floor division are also unsupported; the prompt gives supported alternatives. Validation errors identify rejected constructs. Observations include position, headings, energy, movement, arena dimensions, recent wall/bullet hits, and the latest scanned target with distance and relative bearings. Numeric action ranges are documented in the contract and clamped. Invalid actions or execution exceptions disable the current method, clear its memory, and request another strategy if retries remain.

The shared class owns the official API connection, event callbacks, observations, command setters, and `go()` loop. The generated function is attached only to that instance using `types.MethodType`. Activation occurs between method executions. Each new match initializes bookkeeping without requesting a strategy. Each round start clears the active strategy, private memory, observations, and pending result queue, then schedules a fresh request with the round number and arena setup. Failure retry usage and the revision cooldown span rounds and reset at match start. Old workers use separate result queues and can only publish to their own attempt archives after being superseded; they cannot activate, retry, or overwrite current match files for a newer round or match. Mid-match generation handles strategy-requested revisions and failure recovery.

Artifacts live at `artifacts/<bot>/<match-id>/` (or `LLM_ARTIFACT_DIR`). Sequential directories starting at `attempts/01` retain each attempt's `prompt.txt`, `request.json`, returned `response.json`, `generation.json`, and accepted `strategy.py` when available, without a revision count limit. Request metadata identifies round-start, revision, and retry requests and their round numbers. Generation metadata records the verification tool, pass/fail result, number of checks run, and safe reason alongside SDK usage. Failures add `error.json` with a safe reason and attempt number. Match-root files describe the latest attempt, and `runtime.json` records total requests, round-start requests, failure retries, revision requests, superseded attempts, the active attempt, pending generation, activations, idle/generated turns, failures, and final status. Reports verify the active attempt even if a later revision failed or is still pending, and allow superseded round workers to finish independently. Battle runs put these under their own `strategies` directory. Each prompt includes the full interface, instructions to choose a playing style and strategy, and arena setup, plus revision context or corrective feedback when applicable. Load an accepted saved `response.json` with `load_strategy()`, bind the returned method to a fresh instance, and replay observation dictionaries to reproduce its local decisions, adding `revision_pending` and `revision_cooldown` to match runtime inputs.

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
| `strategies/` | Response contract, action validation, restricted source loading, verification tool |
| `battles/` | Controller protocol, process ownership, reporting, CLI |
| `scripts/` | Small checkout launch/bootstrap entry points |
| `tests/` | Separate configuration, provider, lifecycle, and strategy tests |

To add a bot, copy an existing bot folder, rename its metadata/launch files and update the bot name in their contents, then set its own `agent.json`. Discovery is automatic; there is no central registry to update.

## Verification

```sh
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m pip check
```

Unit tests intercept HTTP requests from the production provider adapter; they need no credentials or network access. Provider-backed battle checks require `OPENROUTER_API_KEY` and can incur charges:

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

See `VERIFICATION.md` for the actual tested environment, battle evidence, and limits. Live paid model calls and native GUI interaction require separate verification; intercepted HTTP tests verify SDK request formatting, corrective retries, retry exhaustion, and the absence of hidden SDK retries without credentials.

Official references checked during implementation:

- [Portable JAR and Java requirements](https://robocode.dev/articles/running-the-gui.html)
- [Python Bot API tutorial and launch conventions](https://robocode.dev/tutorial/python/my-first-bot-for-python.html)
- [Pinned official release](https://github.com/robocode-dev/tank-royale/releases/tag/v1.7.0)
- [GUI battle setup](https://robocode.dev/articles/gui-battle-setup.html)
- [Agents SDK models and custom endpoints](https://openai.github.io/openai-agents-python/models/)
- [Agents SDK structured outputs](https://openai.github.io/openai-agents-python/agents/#output-types)
- [OpenRouter routing](https://openrouter.ai/docs/guides/routing/provider-selection)
