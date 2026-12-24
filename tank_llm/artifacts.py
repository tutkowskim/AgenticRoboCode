"""Non-secret, match-scoped strategy and runtime archives."""

import json
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .agent_runner import Generation


@dataclass(frozen=True)
class MatchArtifacts:
    directory: Path

    def clear_generation(self) -> None:
        for name in ("generation.json", "response.json", "strategy.py", "error.json"):
            (self.directory / name).unlink(missing_ok=True)

    def write_json(self, name: str, value: dict) -> None:
        payload = json.dumps(value, indent=2)
        self.directory.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.directory,
                prefix=f".{name}.",
                suffix=".tmp",
                delete=False,
            ) as file:
                temporary = Path(file.name)
                file.write(payload)
            # The reporter may read while a bot's worker is publishing metrics.
            temporary.replace(self.directory / name)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def save_request(self, prompt: str, metadata: dict) -> None:
        self.write_json("request.json", metadata)
        (self.directory / "prompt.txt").write_text(prompt, encoding="utf-8")

    def save_generation(self, generation: Generation, latency_ms: float) -> None:
        self.write_json(
            "generation.json", {**generation.metadata, "latency_ms": latency_ms}
        )
        (self.directory / "response.json").write_text(
            generation.content, encoding="utf-8"
        )

    def save_source(self, response: str) -> None:
        (self.directory / "strategy.py").write_text(
            json.loads(response)["source"], encoding="utf-8"
        )
