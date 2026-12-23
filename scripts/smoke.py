"""Verify match lifecycle in a real battle with the official portable server."""

from battle import main

if __name__ == "__main__":
    main(
        [
            "--bots",
            "Aggressive",
            "Defensive",
            "Evasive",
            "--matches",
            "2",
            "--rounds",
            "2",
            "--mock",
            "--strict",
        ]
    )
