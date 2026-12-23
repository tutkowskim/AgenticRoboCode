"""Round-local event observations and normalized model inputs."""

import math
from dataclasses import dataclass


@dataclass
class ObservationTracker:
    target: dict | None = None
    wall_turn: int = -100
    hit_turn: int = -100

    def reset(self) -> None:
        self.target = None
        self.wall_turn = self.hit_turn = -100

    def scanned(self, event) -> None:
        self.target = {
            "id": event.scanned_bot_id,
            "x": event.x,
            "y": event.y,
            "energy": event.energy,
            "direction": event.direction,
            "speed": event.speed,
            "turn": event.turn_number,
        }

    def snapshot(self, bot) -> dict:
        target = dict(self.target) if self.target else None
        if target:
            angle = math.degrees(math.atan2(target["y"] - bot.y, target["x"] - bot.x))
            target.update(
                bearing=bot.calc_bearing(angle),
                gun_bearing=bot.calc_gun_bearing(angle),
                distance=math.hypot(target["x"] - bot.x, target["y"] - bot.y),
            )
        result = {
            key: getattr(bot, key)
            for key in (
                "x",
                "y",
                "direction",
                "gun_direction",
                "energy",
                "speed",
                "arena_width",
                "arena_height",
            )
        }
        return result | {
            "turn": bot.turn_number,
            "round": bot.round_number,
            "target": target,
            "hit_wall": bot.turn_number - self.wall_turn <= 12,
            "hit_by_bullet": bot.turn_number - self.hit_turn <= 12,
        }
