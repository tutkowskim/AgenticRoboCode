"""Tank Royale controller protocol for reusable, multi-match battles."""

import json
import time

from websockets.sync.client import connect


def connect_controller(url, server):
    deadline = time.monotonic() + 15
    while True:
        try:
            connection = connect(url, open_timeout=1)
            break
        except OSError:
            if time.monotonic() > deadline or server.poll() is not None:
                raise RuntimeError("Server did not start; see server.log")
            time.sleep(0.1)
    try:
        hello = json.loads(connection.recv(timeout=5))
        connection.send(
            json.dumps(
                {
                    "type": "ControllerHandshake",
                    "sessionId": hello["sessionId"],
                    "name": "Tank LLM Comparison",
                    "version": "1.0",
                }
            )
        )
    except BaseException:
        # Ownership only transfers to the caller after a successful handshake.
        connection.close()
        raise
    return connection


def wait_for_bots(connection, count):
    deadline = time.monotonic() + 15
    while True:
        message = receive(connection, deadline)
        if message["type"] == "BotListUpdate" and len(message["bots"]) == count:
            return message["bots"]


def receive(connection, deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("Timed out waiting for battle controller events")
    return json.loads(connection.recv(timeout=remaining))


def game_setup(participants, rounds):
    setup = {
        "gameType": "custom",
        "arenaWidth": 800,
        "arenaHeight": 600,
        "minNumberOfParticipants": participants,
        "maxNumberOfParticipants": participants,
        "numberOfRounds": rounds,
        "gunCoolingRate": 0.1,
        "maxInactivityTurns": 40,
        "turnTimeout": 100000,
        "readyTimeout": 10000000,
        "defaultTurnsPerSecond": 100,
    }
    for key in list(setup):
        if key not in ("gameType", "defaultTurnsPerSecond"):
            setup["is" + key[0].upper() + key[1:] + "Locked"] = False
    return setup


def play_matches(connection, bots, matches, rounds, timeout):
    results = []
    for match in range(matches):
        connection.send(
            json.dumps(
                {
                    "type": "StartGame",
                    "gameSetup": game_setup(len(bots), rounds),
                    "botAddresses": [
                        {"host": bot["host"], "port": bot["port"]} for bot in bots
                    ],
                }
            )
        )
        ticks = started_rounds = 0
        deadline = time.monotonic() + timeout
        while True:
            message = receive(connection, deadline)
            kind = message["type"]
            if kind == "TickEventForObserver":
                ticks += 1
            elif kind == "RoundStartedEvent":
                started_rounds += 1
            elif kind == "GameEndedEventForObserver":
                if started_rounds != rounds or ticks == 0:
                    raise RuntimeError(
                        "Battle ended without the expected rounds and ticks"
                    )
                results.append(
                    {
                        "match": match + 1,
                        "ticks": ticks,
                        "rounds": started_rounds,
                        "scores": message["results"],
                    }
                )
                break
            elif kind in ("GameAbortedEvent", "Error"):
                raise RuntimeError(f"Battle failed: {kind}")
        bots = bots[1:] + bots[:1]
        # Server 1.7.0 broadcasts GameEnded before clearing participants/stopping timers.
        if match + 1 < matches:
            time.sleep(2)
    return results
