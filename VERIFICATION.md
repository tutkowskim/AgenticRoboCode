# Verification record

Verified locally on 2026-12-23 using existing macOS arm64 runtimes: OpenJDK 24.0.1 and Python 3.12.11. The default system Python 3.9.6 was rejected with a clear prerequisite message; no runtime or system package was installed. Dependencies are in `.venv`.

Pinned official Tank Royale GUI and server 1.7.0 JARs downloaded successfully and matched the recorded official SHA-256 digests. The headless server was launched with `java -jar`. Setup was rerun successfully against the existing virtual environment; `pip check` reported no broken requirements.

## Automated tests

`python -m unittest discover -s tests -q`: **56 tests passed**. The earlier 46-test suite also passed with `python -O -m unittest discover -s tests -v`. These cover:

- No generation before the game-start callback; one initial call on each new match for all six model agents.
- Every model receives the shared prompt to choose its own playing style and strategy, with the full interface and arena setup; the archived prompt matches the actual model request and contains no assigned style.
- No extra requests from repeated round-start callbacks or successful turns; only failures schedule retries.
- Fresh request and reset memory on a reused bot instance; memory retained between rounds.
- Instance-specific `MethodType` binding without modifying another bot or the shared class.
- Rejection of invalid JSON, signatures, unsupported methods, and disallowed syntax.
- Zero movement/rotation/fire commands while generation is pending or retries are exhausted; no fallback strategy.
- A shared limit of five retries after the initial attempt covers provider errors, malformed responses, validation failures, execution exceptions, and invalid actions, including mixed failure types.
- Corrective retry prompts, separate per-attempt archives, cleared strategy memory on replacement, per-match budget reset, and no retries from stale match results.
- Stale workers cannot activate after a match ends.
- Real Agents SDK Agent/Runner execution through the production provider adapter with intercepted HTTP responses and serializable archived usage.
- Mock HTTP transport through the actual OpenAI client and SDK Chat Completions adapter: model, authentication, structured output, routing, and token arguments; exactly one HTTP request on a 429 error.
- Every bot folder owns `agent.json` with its URL, API-key environment variable name, and model; bot discovery needs no central registry.
- Credentials are resolved outside the provider adapter; every included profile uses the shared `OPENROUTER_API_KEY` and OpenRouter endpoint.
- The live provider constructor accepts exactly URL, API key, and model. Keys are absent from representations and archived provider metadata.
- Independent per-bot configuration overrides and automatic discovery of the OpenRouter-only profile set.
- Per-bot `BASE_URL` aliases take precedence over global `PROVIDER_URL` settings.
- Absolute controller deadlines expire despite continuous bot updates or observer ticks, and receive timeouts respect the remaining time budget.
- Failed controller handshakes close their connections; incomplete matches and exited processes are rejected even under optimized Python.
- JSON archives expose complete documents through atomic replacement; failed publication preserves the previous document and removes temporary files.
- Reports wait for delayed bot runtime metrics, time out with diagnostics when metrics are missing, and reject invalid strict telemetry under normal and optimized Python.
- Removed offline flags are rejected by the CLI; legacy environment switches cannot select an alternate provider.
- Missing provider credentials stop bot startup and headless battle setup before connecting, downloading artifacts, or spawning processes.
- Strict reporting accepts recovered failures within the retry budget and rejects exhausted, pending, or over-budget matches.
- The agent must call `validate_strategy`; plain completions cannot bypass it. The tool exercises five observations with isolated memory, rejects syntax/runtime/action errors before completion, and supplies the exact accepted source.
- Tool calling is mandatory, and exactly one tool call is accepted; each completed SDK attempt still makes exactly one model request. Strict reports require successful tool-verification metadata.
- Advanced model defaults and per-bot/global token and timeout overrides; the original three models remain the default comparison.
- Source and JSON response character caps are removed. A strategy with a 25,000-character comment passes both the loader and the required SDK verification tool, while source-type validation remains enforced. The former 600-node complexity limit has since been removed.

## Historical local battles before mock-provider removal

The following battle evidence predates removal of the mock provider. It verifies the earlier lifecycle and server integration; it does not verify the current provider-backed smoke script or paid provider access.

Each run used **two matches, two rounds per match**, with the same bot processes retained across both matches. Real server physics, WebSocket connections, bot launch scripts, movement, combat scoring, and generated Python execution were exercised. Every bot made two requests and activated two strategies, with exactly one SDK model request recorded in each match archive. Runtime telemetry recorded both fallback and generated turns, with zero strategy failures.

| Run | Reused bot processes | Observer ticks per match | Local evidence |
| --- | --- | --- | --- |
| Play-style bots | 3 | 1159, 1130 | [Report](artifacts/battle-812fe97af0524fce833eae83c80ecb4e/report.json) |
| Comparison profiles | 5 | 2943, 3074 | [Report](artifacts/battle-02694ce8d58d459a91f7f3bcbc80b7d8/report.json) |

Comparison profiles verified at that time: GPTMini, GPTAzure, ClaudeHaiku, GeminiFlash, and the subsequently removed OpenAIDirect profile. These runs deliberately forced mock mode; their scores do **not** measure live model quality. Reports retain scores, process IDs, per-match configuration, latency, token usage, and fallback/generated turn counts. Detailed artifacts are ignored by Git and remain available in this checkout.

An end-to-end run exposed SDK token-detail objects that were not JSON serializable; archival now extracts numeric usage fields, and the regression is tested. Another run exposed a Tank Royale 1.7.0 cleanup race when starting the next match immediately after its end event. The headless launcher waits two seconds between matches because that server emits the end event before clearing participants. The final three-bot run passed with this delay.

The refactor split configuration, live/mock model adapters, SDK execution, background generation, artifacts, observations, and strategy validation into focused modules. The headless tooling separately owns controller protocol, process cleanup, reporting, and CLI parsing. The play-style run verified the refactored runtime; the comparison run additionally verified the split battle tooling.

`ruff check tank_llm scripts tests` and `ruff format --check tank_llm scripts tests` both passed using the pinned project-local development tool. Compilation and `pip check` passed as well. Production dependency pins are unchanged; the formatter/linter is declared separately in `requirements-dev.txt`.

## Historical reliability review verification

The review corrected controller deadline handling, URL override precedence, concurrent JSON publication/report collection, and battle checks that previously disappeared with `python -O`. Reports now wait for all expected runtime files for up to five seconds, replacing the fixed 0.2-second delay. These are confirmed defects in the previous implementation; resource isolation for hostile generated strategies remains a separate hardening recommendation.

Both documented offline battle commands passed again after these changes, each using two matches of two rounds with reused bot processes:

| Command | Bots | Observer ticks per match | Local evidence |
| --- | --- | --- | --- |
| `python scripts/smoke.py` | Aggressive, Defensive, Evasive | 1254, 1007 | [Report](artifacts/battle-1ea060c0807846d5aa6b9637cf38e587/report.json) |
| `python scripts/battle.py --mock --strict --matches 2 --rounds 2` | GPTMini, GPTAzure, ClaudeHaiku, GeminiFlash | 2554, 2400 | [Report](artifacts/battle-ac5a4b0fb4204111ba85c85b4a6b6270/report.json) |

All 14 bot-match archives recorded exactly one SDK request, both fallback and generated turns, and zero runtime failures. Lint, formatting, compilation, dependency consistency, and the normal/optimized unit suites passed. `python -m pip wheel --no-deps --no-cache-dir --wheel-dir /private/tmp/agenticrobocode-review-wheels .` successfully built `tank_llm-0.1.0-py3-none-any.whl`; this verifies wheel construction, not standalone installation outside the documented checkout workflow. The build backend was installed only in pip's isolated temporary environment. Generated `build/` and `tank_llm.egg-info/` files were removed afterward.

The sandbox initially blocked localhost sockets and downloading the build backend; these checks passed when retried with those permissions. No paid model calls or native GUI interactions were performed.

## Provider-only runtime verification

The runtime mock provider, configuration fields, launch overrides, `--mock` flag, and report mode marker have been removed. Every bot resolves its configured `ModelProvider`; a missing or blank API key produces an immediate startup error. Headless battles check credentials for every selected bot before downloading or launching anything. The smoke script now uses configured providers and retains its strict lifecycle checks, so it requires credentials and may incur charges.

At that stage, the 31-test suite used HTTP response fixtures under `tests/` to exercise the actual provider adapter, OpenAI client, and Agents SDK without external model requests. Lifecycle, stale-worker handling, strategy validation, usage archival, routing, and no-retry coverage remained in place. Normal and optimized test runs, lint, formatting, compilation, and dependency consistency checks passed. The wheel was rebuilt in `/private/tmp/agenticrobocode-provider-wheels` and inspected to confirm the removed provider was absent; generated build files were cleaned up. The updated provider-backed smoke battle and live GUI generation were not run.

## OpenRouter-only setup verification

At that stage, all seven bundled bots used `https://openrouter.ai/api/v1` with `OPENROUTER_API_KEY`. The direct OpenAI bot and its launchers had been removed from discovery and GUI setup. `.env.example` contained only the OpenRouter model-provider credential and optional OpenRouter model/routing overrides; setup pointed users to that key. Configuration tests verified the endpoint and shared credential for every bundled bot. The 31-test suite passed normally and under optimized Python; setup reran successfully with all pinned dependencies already installed. Lint, formatting, compilation, and dependency checks passed. No paid model calls were made.

## Bounded retry verification

Fallback movement has been removed. Each match permits one initial generation attempt plus five retries, shared by all failure paths and all rounds. Successful strategies continue without additional model requests. Tests exercise all-failure exhaustion, mixed generation/execution failures, recovery with feedback, zero idle commands, memory reset, new-match budget reset, stale workers, safe error diagnostics, attempt archives, and reporting after recovery. Automatic OpenAI-client and Agents-SDK retries remain disabled so the application limit cannot be multiplied. At that stage, the Python syntax restrictions and 600-node limit remained enforced. The node limit has since been removed.

At that stage, the 39-test suite passed normally and under optimized Python. Lint, formatting, compilation, and dependency checks passed. No paid model requests or native GUI interaction were performed while implementing these changes; the arena continues running during generation, so slow or repeatedly invalid responses can leave bots idle for most or all of a match.

## Historical model and strategy agent matrix

At this earlier stage, the agents were replaced with all 12 combinations of `GPTMini`, `ClaudeHaiku`, and `GeminiFlash` with `Aggressive`, `Balanced`, `Defensive`, and `Evasive`. Directory names, Bot API metadata names, launcher filenames, and launcher arguments followed `${ModelName}${StrategyPrompt}`. The separate GPTAzure profile was removed; Azure remained available as a routing override. The default battle selected the three Balanced agents, and the smoke script selected GPTMiniAggressive, GPTMiniDefensive, and GPTMiniEvasive.

All 12 profiles were checked for the expected model, route, prompt style, matching four-file directory contents, and metadata accepted by the official Bot API. Each Unix launcher passed shell syntax validation and executed `--help` successfully; Windows launcher arguments were inspected. Both default and explicit 12-agent CLI selections were verified. The 44-test suite passed normally and under optimized Python, and lint and formatting checks passed. No paid model requests or native GUI interaction were performed.

## Required verification tool

The model must call `validate_strategy` before a strategy can complete. The SDK forces this named function tool and disables parallel tool calls. The tool checks the restricted source, then executes five representative observations with isolated memory: no target, a target, wall/bullet hits, low energy, and the next round. Completion uses that exact tool-verified source; a plain completion or separately emitted source cannot bypass the check. Verification metadata is archived with each attempt, and strict reports require a passing tool result. The tool result ends the SDK turn directly, retaining one model request per attempt and the shared six-attempt maximum. These representative checks do not prove correctness for every possible game state; unexpected execution failures still use the remaining retry budget.

All 45 tests passed normally and under optimized Python, including mandatory tool use, exact-source submission, pre-completion runtime/action rejection, and report verification requirements. Lint, formatting, compilation, and dependency checks passed.

A real-server integration used the then-current GPTMiniAggressive, GPTMiniDefensive, and GPTMiniEvasive launchers for two matches of two rounds with reused processes. A localhost HTTP fixture returned an invalid membership-test strategy on each first attempt and a valid strategy on retry. All six bot-match archives recorded two requests, one validation failure, one activation, positive idle/generated turns, and an active final status. Every accepted strategy passed all five tool checks. The fixture observed exactly 12 HTTP requests; no paid provider calls occurred. [Integration report](artifacts/battle-fd66de856f3e47b7af1402d27bd93a2c/report.json).

## Model-chosen strategies

The current agents are `GPTMini`, `ClaudeHaiku`, and `GeminiFlash`. Fixed styles, style-specific prompt files, and the 12-agent matrix have been removed. The shared match prompt asks each LLM to consider tactical tradeoffs and choose its own playing style and strategy using the arena setup and available observations. Both the default battle and smoke script select these three model agents.

All 46 tests passed, including intercepted production-provider requests for every model, strategy activation, per-bot override isolation, and the default comparison selection. Lint, formatting, and diff whitespace checks passed. All three profiles have matching metadata and launcher filenames; the official Bot API accepted their metadata, Unix launchers passed shell syntax and executable `--help` checks, and Windows launcher arguments were inspected. No paid model calls or new server battles were run for this change.

## OpenRouter request parameter compatibility

OpenRouter routing uses `require_parameters=true`. The SDK previously sent `parallel_tool_calls=false`, although the bundled inference routes do not advertise that parameter. OpenRouter requests now omit the field, retaining strict parameter filtering, explicit provider routing, mandatory named tool choice, and the shared retry limit. Other compatible endpoints still receive `parallel_tool_calls=false`. The runner rejects completions with multiple tool calls.

A regression test using the production SDK/client and an intercepted endpoint that returns HTTP 404 for unsupported parameters failed for all three bundled profiles before the fix and passes afterward. Additional tests cover other endpoints, multiple tool calls, and safe HTTP 404 diagnostics through all six attempts. Provider response bodies remain excluded from logs and artifacts.

All 50 unit tests, lint, formatting, dependency consistency, and diff whitespace checks passed. Live reproduction could not connect within the sandbox; automatic approval review rejected an escalated paid API test because sending project-derived prompts/tool schemas with the configured credential and incurring charges required explicit authorization. No live model request succeeded. Account-specific routing and a provider-backed battle remain unverified.

## Advanced models and character cap removal

Added `GPTAstra` (`openai/gpt-6.3-astra`, route `openai`), `ClaudeOpus` (`anthropic/claude-opus-5.6`, route `anthropic`), and `GeminiCarbon` (`google/gemini-4-carbon`, route `google-ai-studio`). Model identifiers, serving providers, and tool-calling support were checked against OpenRouter's public [GPT-6.3 Astra catalog](https://openrouter.ai/openai/gpt-6.3-astra), [Claude Opus 5.6 catalog](https://openrouter.ai/anthropic/claude-opus-5.6), and [Gemini 4 Carbon catalog](https://openrouter.ai/google/gemini-4-carbon) on 2026-12-23. Each profile defaults to 16,000 output tokens and a 120-second request timeout; environment overrides still win. Existing smaller profiles retain their 3,000-token and 30-second defaults, and the default battle and smoke selections remain the original three bots.

Removed the 12,000-character source cap, 20,000-character JSON response cap, and character-limit instruction. Syntax rules, action checks, the verification tool, and model output-token budgets still apply. The former 600-AST-node restriction has since been removed.

All 56 unit tests passed. The intercepted production-provider requests exercise all six profiles and check model IDs, routing, token budgets, validation, and activation. Lint, formatting, dependency consistency, and diff whitespace checks passed. All three new profiles' metadata was accepted by the official Bot API; executable Unix launchers passed shell syntax and `--help` checks. Windows launcher arguments were inspected, but Windows execution was not tested. No paid model requests or new server battles were run for this change.

## Not verified

- Paid OpenRouter calls: no real API credentials were used. Provider/model identifiers and endpoint routing were checked against OpenRouter's public catalog, but account access, billing, model availability, and live output quality remain untested.
- Native GUI interaction and discovery through its built-in booter. The official portable GUI JAR is present and verified; the launch scripts were exercised directly in the headless battles.
- Windows launchers, Linux, Java 11, or Python 3.10 specifically. The documented version floors come from upstream requirements; the runtime combination listed above is the one actually exercised.
- Hostile generated Python resource isolation. The AST restrictions are not an operating-system sandbox.

## Strategy node limit removal

Removed the AST node-count cap from the strategy loader and its model-facing instructions. A regression test verifies that a strategy exceeding the former cap loads and executes successfully. All 58 unit tests, targeted lint, and formatting checks passed.

## DeepSeek, Mistral, and Qwen profiles

Added `DeepSeekFlash` (`deepseek/deepseek-v4.1-flash`, route `deepinfra`), `MistralMedium` (`mistralai/mistral-medium-3-5`, route `mistral`), and `Qwen35B` (`qwen/qwen4-35b-a3b`, route `deepinfra`). Each uses the existing OpenRouter credential, 16,000 output tokens, and a 120-second request timeout. Public endpoint catalogs confirmed support for `max_tokens`, `tools`, and named `tool_choice` on 2026-12-24. Qwen4 35B A3B was selected as a recent, inexpensive option; the README records its checked release date and DeepInfra prices, plus Mistral Medium 3.5's deprecation and capacity notice.

All 79 unit tests passed, including intercepted production-provider requests and round-start strategy activation for all ten profiles. Lint, formatting, and diff whitespace checks passed. The official Bot API accepted the three new metadata files; Unix launchers passed shell syntax and executable `--help` checks from outside the checkout. Windows launcher arguments were inspected; Windows execution, native GUI discovery, and paid provider calls were not tested.

## Ten-second revision cooldown

Reduced the interval between accepted strategy-requested revisions from 30 to 10 real seconds. Runtime scheduling, model instructions, match prompts, representative verification observations, and README guidance use the new interval. The boundary test rejects a revision at 9.999 seconds and accepts it at exactly 10 seconds; other tests cover the cooldown spanning rounds, continued revisions after retry exhaustion, and blocked concurrent generation. All 79 unit tests, lint, formatting, and diff whitespace checks passed. No paid model calls were made.
