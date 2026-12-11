"""Game-feature settings that the input form can change.

The form shows these as checkboxes and number boxes, pre-filled from
``config/simulation_config.py``. ``parse`` validates what was typed and
``apply`` writes it into the config for the run. Worker processes are spawned,
so they would otherwise re-read the file and miss the form's values; every
``SectorTask`` therefore carries a ``snapshot()`` that the worker applies.

This module has no GUI code, so it can be tested without a display.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from config import simulation_config as cfg


@dataclass(frozen=True)
class Setting:
    name: str          # attribute in simulation_config
    label: str         # shown on the form
    kind: str          # "bool" | "float" | "int"
    low: float = 0.0
    high: float = 0.0
    hint: str = ""
    section: str = "Zombies"


SETTINGS = (
    Setting("MUTATIONS_ENABLED", "Zombie mutations", "bool", section="Zombies"),
    Setting("ZOMBIE_MUTATION_CHANCE", "Mutation chance", "float", 0.0, 1.0,
            "0 to 1", "Zombies"),
    Setting("SURVIVOR_GEAR_ENABLED", "Weapon kinds and modifiers", "bool",
            section="Survivors"),
    Setting("HUMAN_MODIFIER_CHANCE", "Modifier chance", "float", 0.0, 1.0,
            "0 to 1", "Survivors"),
    Setting("HUMAN_RETREAT_ENABLED", "Retreat from close zombies", "bool",
            section="Survivors"),
    Setting("HUMAN_RETREAT_DISTANCE", "Retreat distance", "float", 0.0, 100.0,
            "map units", "Survivors"),
    Setting("GROUPING_ENABLED", "Grouping", "bool", section="Survivors"),
    Setting("GROUP_COHESION_DISTANCE", "Regroup when zombies are farther than",
            "float", 0.0, 200.0, "map units", "Survivors"),
    Setting("GROUP_SPREAD", "Group spread before regrouping", "float", 0.0, 100.0,
            "map units", "Survivors"),
    Setting("FOCUS_FIRE_ENABLED", "Focus fire", "bool", section="Survivors"),
    Setting("CHAMPION_HUMAN_TIER_UPGRADE", "Champion weapon tier upgrade", "int",
            0, 5, "tiers", "Champions"),
)

_BY_NAME = {setting.name: setting for setting in SETTINGS}


def snapshot() -> dict:
    """The current value of every form setting, read from the config."""
    return {setting.name: getattr(cfg, setting.name) for setting in SETTINGS}


def form_values() -> dict:
    """What the form shows: bools as bools, numbers as text."""
    return {
        name: value if isinstance(value, bool) else str(value)
        for name, value in snapshot().items()
    }


def _number(setting: Setting, raw) -> float | int:
    text = str(raw).strip()
    try:
        value = int(text) if setting.kind == "int" else float(text)
    except ValueError:
        kind = "a whole number" if setting.kind == "int" else "a number"
        raise ValueError(f"{setting.label} must be {kind}.") from None
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError(f"{setting.label} must be a finite number.")
    if not setting.low <= value <= setting.high:
        raise ValueError(
            f"{setting.label} must be between {setting.low:g} and {setting.high:g}."
        )
    return value


def parse(values: dict) -> dict:
    """Validate the form's values; a blank number box keeps the current value."""
    parsed = {}
    for setting in SETTINGS:
        raw = values.get(setting.name)
        if setting.kind == "bool":
            parsed[setting.name] = bool(getattr(cfg, setting.name) if raw is None else raw)
        elif raw is None or not str(raw).strip():
            parsed[setting.name] = getattr(cfg, setting.name)
        else:
            parsed[setting.name] = _number(setting, raw)
    return parsed


def apply(settings: dict) -> None:
    """Write validated settings into the config (all or nothing)."""
    unknown = [name for name in settings if name not in _BY_NAME]
    if unknown:
        raise KeyError(f"Not a form setting: {', '.join(unknown)}")
    for name, value in settings.items():
        setattr(cfg, name, value)
