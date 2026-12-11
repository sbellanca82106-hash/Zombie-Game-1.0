"""Zombie mutations: random stat modifiers and debuffs applied at spawn.

The table lives in ``config.simulation_config.ZOMBIE_MUTATIONS``. A roll always
consumes exactly two values from the generator, whether or not the zombie
mutates, so a seeded run stays aligned for every agent spawned after it.
"""

from __future__ import annotations

import random

from config import simulation_config as cfg


def roll_mutation(rng: random.Random) -> str | None:
    """Return a mutation name, or ``None`` for an unmutated zombie."""
    chance_roll = rng.random()
    names = sorted(cfg.ZOMBIE_MUTATIONS)
    pick = names[rng.randrange(len(names))]
    return pick if chance_roll < cfg.ZOMBIE_MUTATION_CHANCE else None


def mutated_stats(
    health: int, speed: int, strength: int, name: str | None
) -> tuple[int, int, int]:
    """Stats after applying ``name`` (unchanged for ``None``)."""
    if name is None:
        return health, speed, strength
    try:
        d_health, d_speed, d_strength = cfg.ZOMBIE_MUTATIONS[name]
    except KeyError:
        raise ValueError(f"unknown mutation: {name!r}") from None
    floor = cfg.MUTATION_MIN_STAT
    return (
        max(floor, health + d_health),
        max(floor, speed + d_speed),
        max(floor, strength + d_strength),
    )


def apply_mutation(zombie, name: str | None) -> None:
    """Apply ``name`` to a zombie object and record it on ``zombie.mutation``."""
    zombie.health, zombie.speed, zombie.strength = mutated_stats(
        zombie.health, zombie.speed, zombie.strength, name
    )
    zombie.mutation = name
