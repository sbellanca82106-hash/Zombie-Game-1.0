"""Combat tuning helpers shared by the agent classes."""

from __future__ import annotations

import random

from config import simulation_config as cfg

_NEUTRAL_KIND = (1.0, 0.0, 1.0)  # (range multiplier, accuracy bonus, damage multiplier)


def _kind(weapon_kind: str | None) -> tuple[float, float, float]:
    if weapon_kind is None:
        return _NEUTRAL_KIND
    try:
        return cfg.HUMAN_WEAPON_KINDS[weapon_kind]
    except KeyError:
        raise ValueError(f"unknown weapon kind: {weapon_kind!r}") from None


def human_max_range(weapon_tier: int, weapon_kind: str | None = None) -> float:
    if weapon_kind is None:
        return weapon_tier * cfg.HUMAN_RANGE_PER_TIER
    return weapon_tier * cfg.HUMAN_RANGE_PER_TIER * _kind(weapon_kind)[0]


def kind_multipliers(weapon_kind: str | None) -> tuple[float, float, float]:
    """(range multiplier, accuracy bonus, damage multiplier) for a kind."""
    return _kind(weapon_kind)


def hit_chance_from(
    weapon_tier: int, distance: float, max_range: float, accuracy: float
) -> float:
    """The hit-chance formula given an already-known range and accuracy bonus."""
    if distance > max_range:
        return 0.0
    chance = cfg.HUMAN_HIT_BASE + accuracy - (cfg.HUMAN_HIT_FALLOFF * distance / weapon_tier)
    return max(cfg.HUMAN_HIT_FLOOR, min(cfg.HUMAN_HIT_BASE + max(0.0, accuracy), chance))


def human_hit_chance(
    weapon_tier: int, distance: float, weapon_kind: str | None = None
) -> float:
    """Higher tiers are more accurate at every distance and reach farther."""
    return hit_chance_from(
        weapon_tier,
        distance,
        human_max_range(weapon_tier, weapon_kind),
        _kind(weapon_kind)[1],
    )


def damage_from(
    weapon_tier: int, rng: random.Random, damage_multiplier: float | None
) -> int:
    """One damage roll; ``None`` multiplier means a plain weapon (no rounding)."""
    low_mult, high_mult = cfg.HUMAN_DAMAGE_PER_TIER
    damage = rng.randint(weapon_tier * low_mult, weapon_tier * high_mult)
    if damage_multiplier is None:
        return damage
    return round(damage * damage_multiplier)


def human_damage(
    weapon_tier: int, rng: random.Random, weapon_kind: str | None = None
) -> int:
    multiplier = None if weapon_kind is None else _kind(weapon_kind)[2]
    return damage_from(weapon_tier, rng, multiplier)


def zombie_damage(strength: int, rng: random.Random) -> int:
    low_mult, high_mult = cfg.ZOMBIE_DAMAGE_PER_STRENGTH
    return rng.randint(strength * low_mult, strength * high_mult)
