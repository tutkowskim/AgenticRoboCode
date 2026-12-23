"""Responsive built-in behavior while generation is pending or has failed."""


def fallback(self, observation):
    target = observation.get('target')
    return {'speed': -6 if observation.get('hit_wall') else 6,
            'turn': 9 if observation.get('hit_wall') else 3,
            'gun_turn': target['gun_bearing'] if target else 20,
            'radar_turn': 45,
            'fire': 1 if target and abs(target['gun_bearing']) < 8 else 0}
