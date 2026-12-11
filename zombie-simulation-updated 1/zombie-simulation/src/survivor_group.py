"""Survivor grouping: who stands together, and what the group shoots at.

Everything here is a pure function of a snapshot, so it is safe to call from
planning threads and gives the scalar and accelerated planners one shared answer.

A group is the set of living humans in one ``cell``-sized map cell, provided the
cell holds at least ``min_size`` of them. This is a bucketing rule, not a
clustering algorithm: it costs one pass over the humans and gives the same groups
whatever the shard layout. A tight cluster split by a cell edge simply forms two
groups.
"""

from __future__ import annotations

import math

__all__ = [
    "build_groups",
    "focus_targets_index",
    "group_centres",
    "pick_target",
]


def build_groups(humans, cell: float, min_size: int) -> dict:
    """Map ``agent_id -> (size, centre_x, centre_y, cell_key)`` for grouped humans.

    Lone humans (and dead ones) are absent, so a planner's membership test is a
    single dict lookup.
    """
    cells: dict = {}
    for human in humans:
        if not human.is_alive:
            continue
        key = (human.x_pos // cell, human.y_pos // cell)
        entry = cells.get(key)
        if entry is None:
            cells[key] = [1, human.x_pos, human.y_pos, [human.agent_id]]
        else:
            entry[0] += 1
            entry[1] += human.x_pos
            entry[2] += human.y_pos
            entry[3].append(human.agent_id)

    groups: dict = {}
    for key, (size, sum_x, sum_y, members) in cells.items():
        if size < min_size:
            continue
        info = (size, sum_x / size, sum_y / size, key)
        for agent_id in members:
            groups[agent_id] = info
    return groups


def group_centres(groups: dict) -> dict:
    """``cell_key -> (centre_x, centre_y)``, one entry per group."""
    return {info[3]: (info[1], info[2]) for info in groups.values()}


def focus_targets_index(groups: dict, index) -> dict:
    """The enemy nearest each group's centre, via a spatial index."""
    focus = {}
    for key, (cx, cy) in group_centres(groups).items():
        target, _distance = index.nearest(cx, cy)
        if target is not None:
            focus[key] = target
    return focus


def pick_target(agent, target, distance, focus_target):
    """Swap ``target`` for the group's focus target when the agent can reach it.

    Returns ``(target, distance)``. Shared by both planners so they cannot
    disagree about when focus fire applies.
    """
    if focus_target is None or focus_target is target:
        return target, distance
    focus_distance = math.hypot(
        focus_target.x_pos - agent.x_pos, focus_target.y_pos - agent.y_pos
    )
    if agent.can_reach(focus_distance):
        return focus_target, focus_distance
    return target, distance
