"""Survivor weapon kinds and modifiers, rolled at spawn.

Tables live in ``config.simulation_config``. Both rolls always consume the same
number of values from the generator, whether or not the roll has an effect, so
a seeded run stays aligned for every agent spawned after it.
"""

from __future__ import annotations

import random

from config import simulation_config as cfg


def roll_weapon_kind(rng: random.Random) -> str:
    """One draw: a weapon kind for a human."""
    names = sorted(cfg.HUMAN_WEAPON_KINDS)
    return names[rng.randrange(len(names))]


def roll_modifier(rng: random.Random) -> str | None:
    """Two draws: a modifier name with ``HUMAN_MODIFIER_CHANCE``, else ``None``."""
    chance_roll = rng.random()
    names = sorted(cfg.HUMAN_MODIFIERS)
    pick = names[rng.randrange(len(names))]
    return pick if chance_roll < cfg.HUMAN_MODIFIER_CHANCE else None


def modified_stats(health: int, speed: int, name: str | None) -> tuple[int, int]:
    """Health and speed after applying modifier ``name`` (``None`` = unchanged)."""
    if name is None:
        return health, speed
    try:
        d_health, d_speed = cfg.HUMAN_MODIFIERS[name]
    except KeyError:
        raise ValueError(f"unknown modifier: {name!r}") from None
    return health + d_health, max(1, speed + d_speed)
