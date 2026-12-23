"""Own the portable server and bot processes for one comparison run."""

import os
import socket
import subprocess
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from ..paths import BOT_ROOT, ROOT


def available_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@dataclass
class BattleProcesses:
    output: Path
    server: subprocess.Popen
    url: str
    bots: list = field(default_factory=list)
    logs: list = field(default_factory=list)

    def start_bot(self, name: str, mock: bool) -> None:
        log = (self.output / f"{name}.log").open("w", encoding="utf-8")
        self.logs.append(log)
        env = dict(
            os.environ,
            SERVER_URL=self.url,
            LLM_ARTIFACT_DIR=str(self.output / "strategies"),
        )
        if mock:
            env.update(LLM_PROVIDER="mock", MOCK_DELAY="0.3")
            env["BOT_" + name.upper() + "_PROVIDER"] = "mock"
        env.pop("SERVER_SECRET", None)
        launcher = BOT_ROOT / name / (name + (".cmd" if os.name == "nt" else ".sh"))
        command = ["cmd", "/c", str(launcher)] if os.name == "nt" else [str(launcher)]
        self.bots.append(
            subprocess.Popen(
                command,
                cwd=ROOT,
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
        )

    def assert_running(self) -> None:
        if any(process.poll() is not None for process in [self.server, *self.bots]):
            raise RuntimeError("Process exited unexpectedly; inspect battle logs")

    def stop(self) -> None:
        processes = [*reversed(self.bots), self.server]
        for process in processes:
            if process.poll() is None:
                process.terminate()
        for process in processes:
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        for log in self.logs:
            log.close()


@contextmanager
def start_processes(jar: Path, output: Path):
    port = available_port()
    with (output / "server.log").open("w", encoding="utf-8") as log:
        server = subprocess.Popen(
            ["java", "-jar", str(jar), "-p", str(port), "-t", "100"],
            cwd=output,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        processes = BattleProcesses(output, server, f"ws://127.0.0.1:{port}")
        try:
            yield processes
        finally:
            processes.stop()
