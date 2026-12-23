# Verification record

Verified locally on 2026-12-23 using existing macOS arm64 runtimes: OpenJDK 24.0.1 and Python 3.12.11. The default system Python 3.9.6 was rejected with a clear prerequisite message; no runtime or system package was installed. Dependencies are in `.venv`.

Pinned official Tank Royale GUI and server 1.7.0 JARs downloaded successfully and matched the recorded official SHA-256 digests. The headless server was launched with `java -jar`. Setup was rerun successfully against the existing virtual environment; `pip check` reported no broken requirements.

## Automated tests

`python -m unittest discover -s tests -v`: **31 tests passed**, also verified with `python -O -m unittest discover -s tests -v`. These cover:

- No generation before the game-start callback; one call on each new match for all three play-style bots.
- No extra requests from repeated round-start callbacks or turns.
- Fresh request and reset memory on a reused bot instance; memory retained between rounds.
- Instance-specific `MethodType` binding without modifying another bot or the shared class.
- Rejection of invalid JSON, signatures, unsupported methods, and disallowed syntax.
- Fallback while generation is pending, on generation/loading failure, and on execution/action failure.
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

The current 31-test suite uses HTTP response fixtures under `tests/` to exercise the actual provider adapter, OpenAI client, and Agents SDK without external model requests. Lifecycle, stale-worker handling, strategy validation, usage archival, routing, and no-retry coverage remain in place. Normal and optimized test runs, lint, formatting, compilation, and dependency consistency checks passed. The wheel was rebuilt in `/private/tmp/agenticrobocode-provider-wheels` and inspected to confirm the removed provider is absent; generated build files were cleaned up. The updated provider-backed smoke battle and live GUI generation have not been run.

## OpenRouter-only setup verification

All seven bundled bots use `https://openrouter.ai/api/v1` with `OPENROUTER_API_KEY`. The direct OpenAI bot and its launchers have been removed from discovery and GUI setup. `.env.example` contains only the OpenRouter model-provider credential and optional OpenRouter model/routing overrides; setup now points users to that key. Configuration tests verify the endpoint and shared credential for every bundled bot. The 31-test suite passed normally and under optimized Python; setup reran successfully with all pinned dependencies already installed. Lint, formatting, compilation, and dependency checks passed. No paid model calls were made.

## Not verified

- Paid OpenRouter calls: no real API credentials were used. Provider/model identifiers and endpoint routing were checked against OpenRouter's public catalog, but account access, billing, model availability, and live output quality remain untested.
- Native GUI interaction and discovery through its built-in booter. The official portable GUI JAR is present and verified; the launch scripts were exercised directly in the headless battles.
- Windows launchers, Linux, Java 11, or Python 3.10 specifically. The documented version floors come from upstream requirements; the runtime combination listed above is the one actually exercised.
- Hostile generated Python resource isolation. The AST restrictions are not an operating-system sandbox.
