"""Start-up check of config/simulation_config.py.

A few bad values crash a run deep inside the engine or the database with an
error that does not name the setting. This lists them up front, by name, so a
run refuses to start instead.
"""

from __future__ import annotations

from numbers import Real

CONFIG_FILE = "config/simulation_config.py"

# Ranges are (low, high), low first, spawn stats picked with randint.
RANGE_SETTINGS = (
    "HUMAN_HEALTH_RANGE",
    "HUMAN_SPEED_RANGE",
    "HUMAN_WEAPON_TIER_RANGE",
    "ZOMBIE_HEALTH_RANGE",
    "ZOMBIE_SPEED_RANGE",
    "ZOMBIE_STRENGTH_RANGE",
    "CHAMPION_STAT_UPGRADE_RANGE",
)
# The database refuses a weapon tier or a zombie strength below 1.
AT_LEAST_ONE = ("HUMAN_WEAPON_TIER_RANGE", "ZOMBIE_STRENGTH_RANGE")


def _value(settings, name):
    return getattr(settings, name, None)


def _check_range(settings, name, problems) -> None:
    value = _value(settings, name)
    if value is None:
        return                       # not in this config; nothing to check
    try:
        low, high = value
    except (TypeError, ValueError):
        problems.append(
            f"{name} = {value!r}: it needs a low and a high value, "
            f"low first (for example (1, 6))."
        )
        return
    if not (isinstance(low, Real) and isinstance(high, Real)):
        problems.append(f"{name} = {value!r}: both values must be numbers.")
        return
    if low > high:
        problems.append(
            f"{name} = {value!r}: the low value is above the high value; "
            f"put the smaller number first."
        )
        return
    if name in AT_LEAST_ONE and low < 1:
        problems.append(
            f"{name} = {value!r}: the low value must be at least 1 "
            f"(the database rejects 0)."
        )


def check_settings(settings=None) -> list[str]:
    """Every problem found, each naming its setting; empty when all is well."""
    if settings is None:
        from config import simulation_config as settings  # the live values
    problems: list[str] = []

    grouping = bool(_value(settings, "GROUPING_ENABLED")
                    or _value(settings, "FOCUS_FIRE_ENABLED"))
    cell = _value(settings, "GROUP_CELL")
    if grouping and cell is not None and not (
        isinstance(cell, Real) and cell > 0
    ):
        problems.append(
            f"GROUP_CELL = {cell!r}: the grouping cell size must be above 0 "
            f"(or turn off GROUPING_ENABLED and FOCUS_FIRE_ENABLED)."
        )

    if (_value(settings, "MUTATIONS_ENABLED")
            and (_value(settings, "ZOMBIE_MUTATION_CHANCE") or 0) > 0
            and not _value(settings, "ZOMBIE_MUTATIONS")):
        problems.append(
            "ZOMBIE_MUTATIONS is empty but ZOMBIE_MUTATION_CHANCE is above 0: "
            "add a mutation or set the chance to 0."
        )

    if _value(settings, "SURVIVOR_GEAR_ENABLED"):
        if not _value(settings, "HUMAN_WEAPON_KINDS"):
            problems.append(
                "HUMAN_WEAPON_KINDS is empty: add a weapon kind or set "
                "SURVIVOR_GEAR_ENABLED = False."
            )
        if ((_value(settings, "HUMAN_MODIFIER_CHANCE") or 0) > 0
                and not _value(settings, "HUMAN_MODIFIERS")):
            problems.append(
                "HUMAN_MODIFIERS is empty but HUMAN_MODIFIER_CHANCE is above 0: "
                "add a modifier or set the chance to 0."
            )

    for name in RANGE_SETTINGS:
        _check_range(settings, name, problems)
    return problems
