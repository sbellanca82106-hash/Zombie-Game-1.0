"""Zombie agent: short fixed-range melee attacker."""

from __future__ import annotations

import random
from dataclasses import dataclass

from config import simulation_config as cfg
from src.agent import Agent
from utils import combat


@dataclass
class Zombie(Agent):
    strength: int = 1
    # Name of the zombie's mutation (see src/mutation.py); None when unmutated.
    mutation: str | None = None

    def __post_init__(self) -> None:
        super().__post_init__()
        self.strength = max(1, int(self.strength))

    @property
    def attack_range(self) -> float:
        """Fixed reach - zombies cannot attack from farther away."""
        return cfg.ZOMBIE_ATTACK_RANGE

    @property
    def hold_distance(self) -> float:
        """How close a zombie closes before it stops."""
        return cfg.ZOMBIE_STOP_DISTANCE

    def can_reach(self, distance: float) -> bool:
        return distance <= self.attack_range

    def roll_damage(self, rng: random.Random) -> int:
        return combat.zombie_damage(self.strength, rng)

    @classmethod
    def from_human(cls, human) -> "Zombie":
        """The zombie a turned human becomes: stats carry, health is the floor.

        The human's weapon kind and modifier are dropped, and the modifier's
        speed bonus goes with it. The engine rolls a zombie mutation afterwards.
        """
        speed = human.speed
        modifier = getattr(human, "modifier", None)
        if modifier is not None:
            speed = max(1, speed - cfg.HUMAN_MODIFIERS[modifier][1])
        return cls(
            agent_id=human.agent_id,
            agent_type="zombie",
            is_alive=True,
            x_pos=human.x_pos,
            y_pos=human.y_pos,
            health=cfg.ZOMBIE_HEALTH_RANGE[0],
            speed=speed,
            strength=human.weapon_tier,
            is_super=human.is_super,
            is_champion=human.is_champion,
        )

    def snapshot(self) -> tuple:
        """Base snapshot plus a hashable detail: kind, speed, strength, mutation."""
        return super().snapshot() + (
            ("z", int(self.speed), int(self.strength), self.mutation or ""),
        )
