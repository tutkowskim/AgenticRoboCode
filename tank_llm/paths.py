"""Repository locations shared by bots and command-line tools."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BOT_ROOT = ROOT / "bots"
PROMPT_ROOT = ROOT / "prompts"
