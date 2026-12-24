"""Verify match lifecycle using configured providers and the portable server."""

from battle import main

if __name__ == "__main__":
    main(
        [
            "--bots",
            "GPTMini",
            "ClaudeHaiku",
            "GeminiFlash",
            "--matches",
            "2",
            "--rounds",
            "2",
            "--strict",
        ]
    )
