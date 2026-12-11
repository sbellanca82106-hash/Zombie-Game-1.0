"""Human agent: ranged attacker with a weapon tier."""

from __future__ import annotations

import random
from dataclasses import dataclass, field

from config import simulation_config as cfg
from src.agent import Agent
from utils import combat

# Stop a hair inside weapon range: parking on the exact boundary leaves a
# float residue of ~1e-14 outside it, and ``can_reach`` is a <= test, so the
# human would never fire (which is the old no-progress stall in disguise).
_RANGE_EPS = 1e-6


@dataclass
class Human(Agent):
    weapon_tier: int = 1
    # Weapon kind (alongside the tier) and survivor modifier; see
    # src/survivor_gear.py. None means a plain weapon / no modifier.
    weapon_kind: str | None = None
    modifier: str | None = None
    # Derived once from the tier and kind (the hot loops read these every tick).
    _range: float = field(default=0.0, init=False, repr=False, compare=False)
    _hit_start: float = field(default=0.0, init=False, repr=False, compare=False)
    _hit_cap: float = field(default=0.0, init=False, repr=False, compare=False)
    _damage_mult: float | None = field(default=None, init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        super().__post_init__()
        self.weapon_tier = max(1, int(self.weapon_tier))
        self._range = combat.human_max_range(self.weapon_tier, self.weapon_kind)
        accuracy = 0.0
        if self.weapon_kind is not None:
            _, accuracy, damage_mult = combat.kind_multipliers(self.weapon_kind)
            # A multiplier of exactly 1.0 changes nothing, so skip the rounding.
            self._damage_mult = None if damage_mult == 1.0 else damage_mult
        self._hit_start = cfg.HUMAN_HIT_BASE + accuracy
        self._hit_cap = cfg.HUMAN_HIT_BASE + max(0.0, accuracy)

    @property
    def max_range(self) -> float:
        return self._range

    @property
    def hold_distance(self) -> float:
        """Stand at the edge of weapon range and shoot from there."""
        return max(0.0, self._range - _RANGE_EPS)

    def can_reach(self, distance: float) -> bool:
        return distance <= self._range

    def hit_chance(self, distance: float) -> float:
        # Same formula as combat.hit_chance_from, with the per-human parts
        # (start value and cap) computed once at construction.
        if distance > self._range:
            return 0.0
        chance = self._hit_start - cfg.HUMAN_HIT_FALLOFF * distance / self.weapon_tier
        return max(cfg.HUMAN_HIT_FLOOR, min(self._hit_cap, chance))

    def roll_damage(self, rng: random.Random) -> int:
        return combat.damage_from(self.weapon_tier, rng, self._damage_mult)

    def snapshot(self) -> tuple:
        """Base snapshot plus a hashable detail: kind, speed, weapon tier, gear."""
        return super().snapshot() + (
            ("h", int(self.speed), int(self.weapon_tier),
             self.weapon_kind or "", self.modifier or ""),
        )
