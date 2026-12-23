# Verification record

Verified locally on 2026-12-23 using existing macOS arm64 runtimes: OpenJDK 24.0.1 and Python 3.12.11. The default system Python 3.9.6 was rejected with a clear prerequisite message; no runtime or system package was installed. Dependencies are in `.venv`.

Pinned official Tank Royale GUI and server 1.7.0 JARs downloaded successfully and matched the recorded official SHA-256 digests. The headless server was launched with `java -jar`. Setup was rerun successfully against the existing virtual environment; `pip check` reported no broken requirements.

## Automated tests

`python -m unittest discover -s tests -v`: **12 tests passed**. These cover:

- No generation before the game-start callback; one call on each new match for all three play-style bots.
- No extra requests from repeated round-start callbacks or turns.
- Fresh request and reset memory on a reused bot instance; memory retained between rounds.
- Instance-specific `MethodType` binding without modifying another bot or the shared class.
- Rejection of invalid JSON, signatures, unsupported methods, and disallowed syntax.
- Fallback while generation is pending, on generation/loading failure, and on execution/action failure.
- Stale workers cannot activate after a match ends.
- Real Agents SDK Agent/Runner execution with an offline custom model and serializable archived usage.
- Mock HTTP transport through the actual OpenAI client and SDK Chat Completions adapter: model, authentication, structured output, routing, and token arguments; exactly one HTTP request on a 429 error.
- Every bot folder owns `agent.json` with its URL, API-key environment variable name, and model; bot discovery needs no central registry.
- Credentials are resolved outside the provider adapter, including different keys for OpenRouter and direct OpenAI bots.
- The live provider constructor accepts exactly URL, API key, and model. Keys are absent from representations and archived provider metadata.
- Independent per-bot configuration overrides, including direct OpenAI selection.

## Real local battles with mock generation

Each run used **two matches, two rounds per match**, with the same bot processes retained across both matches. Real server physics, WebSocket connections, bot launch scripts, movement, combat scoring, and generated Python execution were exercised. Every bot made two requests and activated two strategies, with exactly one SDK model request recorded in each match archive. Runtime telemetry recorded both fallback and generated turns, with zero strategy failures.

| Run | Reused bot processes | Observer ticks per match | Local evidence |
| --- | --- | --- | --- |
| Play-style bots | 3 | 1159, 1130 | [Report](artifacts/battle-812fe97af0524fce833eae83c80ecb4e/report.json) |
| Comparison profiles | 5 | 2943, 3074 | [Report](artifacts/battle-02694ce8d58d459a91f7f3bcbc80b7d8/report.json) |

Comparison profiles verified: GPTMini, GPTAzure, ClaudeHaiku, GeminiFlash, and OpenAIDirect. These runs deliberately forced mock mode; their scores do **not** measure live model quality. Reports retain scores, process IDs, per-match configuration, latency, token usage, and fallback/generated turn counts. Detailed artifacts are ignored by Git and remain available in this checkout.

An end-to-end run exposed SDK token-detail objects that were not JSON serializable; archival now extracts numeric usage fields, and the regression is tested. Another run exposed a Tank Royale 1.7.0 cleanup race when starting the next match immediately after its end event. The headless launcher waits two seconds between matches because that server emits the end event before clearing participants. The final three-bot run passed with this delay.

The refactor split configuration, live/mock model adapters, SDK execution, background generation, artifacts, observations, and strategy validation into focused modules. The headless tooling separately owns controller protocol, process cleanup, reporting, and CLI parsing. The play-style run verified the refactored runtime; the comparison run additionally verified the split battle tooling.

`ruff check tank_llm scripts tests` and `ruff format --check tank_llm scripts tests` both passed using the pinned project-local development tool. Compilation and `pip check` passed as well. Production dependency pins are unchanged; the formatter/linter is declared separately in `requirements-dev.txt`.

## Not verified

- Paid OpenRouter, direct OpenAI, or custom endpoint calls: no real API credentials were used. Provider/model identifiers and endpoint routing were checked against OpenRouter's public catalog, but account access, billing, model availability, and live output quality remain untested.
- Native GUI interaction and discovery through its built-in booter. The official portable GUI JAR is present and verified; the launch scripts were exercised directly in the headless battles.
- Windows launchers, Linux, Java 11, or Python 3.10 specifically. The documented version floors come from upstream requirements; the runtime combination listed above is the one actually exercised.
- Hostile generated Python resource isolation. The AST restrictions are not an operating-system sandbox.
