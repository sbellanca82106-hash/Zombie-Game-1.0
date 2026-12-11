"""One sector's simulation, with no database and no visualisers.

Everything a sector visit does lives here, so the single-threaded path and the
worker paths run *exactly* the same code.  The engine only mutates the agent
objects it is handed and returns a report plus (optionally) the frames that
were generated, which the caller replays on the main thread.

The randomness is seeded per sector visit via :func:`derive_seed`.  That is
what makes a run reproducible regardless of how many workers execute it: a
sector always sees the same random stream whether it ran first, last, alone or
in a pool.

Parallelism inside a sector is deliberately limited to *planning*: workers
compute movement deltas and attack targets from a read-only snapshot, and the
engine applies them in canonical order.  RNG draws and damage resolution stay
on one thread, so chunking cannot change a seeded run.
"""

from __future__ import annotations

import hashlib
import math
import random
from dataclasses import dataclass, field
from functools import partial
from typing import Mapping

from config import simulation_config as cfg
from src import mutation, survivor_group
from src.agent import Agent
from src.tick_executor import chunked, make_executor
from src.zombie import Zombie
from utils.spatial import SpatialIndex

_U64 = 0xFFFF_FFFF_FFFF_FFFF


def derive_seed(round_seed: int, sector_index: int, salt: int = 0) -> int:
    """Stable 64-bit seed for one sector visit.

    ``hashlib`` is used instead of :func:`hash` because the built-in hash of a
    tuple is salted per process and would break reproducibility across worker
    processes.
    """
    digest = hashlib.blake2b(digest_size=8)
    digest.update(int(round_seed & _U64).to_bytes(8, "big"))
    digest.update(int(sector_index & _U64).to_bytes(8, "big"))
    digest.update(int(salt & _U64).to_bytes(8, "big"))
    return int.from_bytes(digest.digest(), "big")


# --------------------------------------------------------------------------- #
# Reports
# --------------------------------------------------------------------------- #
@dataclass
class SectorReport:
    index: int
    bounds: tuple[float, float, float, float]
    humans_start: int
    zombies_start: int
    humans_end: int
    zombies_end: int
    iterations: int
    attacks: int
    stop_reason: str
    round_index: int = 1


@dataclass
class SectorOutcome:
    """What a sector visit leaves behind for the orchestrator."""

    report: SectorReport
    moved: float = 0.0
    frames: list = field(default_factory=list)
    # Humans that rose as zombies during the visit. The database needs them to
    # move the row from the ``humans`` subtable to ``zombies``.
    converted: list = field(default_factory=list)
    # (agent_id, agent_type, x, y, is_alive) for every agent the visit owned.
    # The orchestrator can cluster the next round from these instead of doing
    # another full SELECT, as long as the values match what was written to the
    # database (see ``Simulation._next_rows``).
    final_states: list = field(default_factory=list)


@dataclass(frozen=True)
class MovePlan:
    """A movement computed from a snapshot, not yet applied."""

    agent_id: int
    new_x: float
    new_y: float
    moved: float
    gap: float


@dataclass(frozen=True)
class AttackPlan:
    """The nearest enemy of one attacker, computed from a snapshot."""

    attacker_id: int
    target_id: int
    distance: float


def _flatten(chunks):
    for chunk in chunks:
        yield from chunk


def shard_parts(count: int, shards: int, chunk_size: int = 0) -> int:
    """How many chunks to split ``count`` agents into.

    ``chunk_size`` is a load-balancing cap: it can raise the chunk count but
    never lowers it below the requested shard count.
    """
    parts = max(1, int(shards or 1))
    if chunk_size:
        parts = max(parts, math.ceil(count / chunk_size))
    return max(1, min(parts, max(1, count)))


def _retreat_radius() -> float:
    """Distance inside which a faster human backs away (0.0 = retreat is off).

    Read once per planning call, not once per agent: the check in the planners'
    hot loops is then a single float comparison.
    """
    return float(cfg.HUMAN_RETREAT_DISTANCE) if cfg.HUMAN_RETREAT_ENABLED else 0.0


def _retreat_move(agent, target, distance, bounds):
    """A retreating human's move: one full step directly away from the zombie.

    Pure function of the snapshot values, so both planners (scalar and
    accelerated) call it and cannot disagree. The caller has already checked
    that the agent is a human, ``0 < distance < radius`` and that it is faster.
    """
    step = float(agent.speed)
    away_x = agent.x_pos - (target.x_pos - agent.x_pos) / distance * step
    away_y = agent.y_pos - (target.y_pos - agent.y_pos) / distance * step
    return agent.planned_move(away_x, away_y, stop_distance=0.0, bounds=bounds)


def _human_groups(humans_list, enabled: bool):
    """Grouped humans for this tick, or ``None`` when the feature is off or idle."""
    if not enabled:
        return None
    groups = survivor_group.build_groups(
        humans_list, float(cfg.GROUP_CELL), int(cfg.GROUP_MIN_SIZE)
    )
    return groups or None


_UNSET = object()


def _tick_groups(humans, iteration: int, previous):
    """The groups for this tick: rebuilt every ``GROUP_REFRESH_TICKS`` ticks.

    Between rebuilds the previous groups are reused. Membership and centres are
    then a few ticks old, which is fine for what they drive (where to regroup and
    which zombie to focus): reach is always checked on current positions, and a
    member that has since died or turned simply never plans an attack.
    """
    if not _grouping_wanted():
        return None
    if (iteration - 1) % max(1, int(cfg.GROUP_REFRESH_TICKS)):
        return previous
    return _human_groups(list(humans.values()), True)


def _grouping_wanted() -> bool:
    return bool(cfg.GROUPING_ENABLED or cfg.FOCUS_FIRE_ENABLED)


def _cohesion_point(agent, group, spread):
    """Where a grouped human regroups to, or ``None`` if it should just advance.

    The caller has checked that no zombie is within the cohesion range; the
    member walks to the group centre only if it stands more than ``spread``
    from it.
    """
    cx, cy = group[1], group[2]
    if math.hypot(cx - agent.x_pos, cy - agent.y_pos) <= spread:
        return None
    return cx, cy


# --------------------------------------------------------------------------- #
# Plan functions (safe to run on a worker thread)
# --------------------------------------------------------------------------- #
def _plan_moves(agents, index: SpatialIndex, bounds, groups=None):
    plans = []
    radius = _retreat_radius()
    cohesion_range = float(cfg.GROUP_COHESION_DISTANCE) if groups else 0.0
    spread = float(cfg.GROUP_SPREAD)
    for agent in agents:
        if not agent.is_alive:
            continue
        target, distance = index.nearest(agent.x_pos, agent.y_pos)
        if target is None:
            continue
        if (
            0.0 < distance < radius
            and agent.agent_type == "human"
            and agent.speed > target.speed
        ):
            new_x, new_y, moved = _retreat_move(agent, target, distance, bounds)
        else:
            point = None
            if groups:
                group = groups.get(agent.agent_id)
                if group is not None and distance > cohesion_range:
                    point = _cohesion_point(agent, group, spread)
            if point is not None:
                new_x, new_y, moved = agent.planned_move(
                    point[0], point[1], stop_distance=0.0, bounds=bounds
                )
            else:
                new_x, new_y, moved = agent.planned_move(
                    target.x_pos,
                    target.y_pos,
                    stop_distance=min(agent.hold_distance, distance),
                    bounds=bounds,
                )
        plans.append(MovePlan(agent.agent_id, new_x, new_y, moved, distance))
    return plans


def _plan_attacks(agents, index: SpatialIndex, groups=None, focus=None):
    plans = []
    for agent in agents:
        if not agent.is_alive:
            continue
        target, distance = index.nearest(agent.x_pos, agent.y_pos)
        if target is None:
            continue
        if focus:
            group = groups.get(agent.agent_id)
            if group is not None:
                wanted = focus.get(group[3])
                if wanted is not None and wanted is not target:
                    target, distance = survivor_group.pick_target(
                        agent, target, distance, wanted
                    )
        plans.append(AttackPlan(agent.agent_id, target.agent_id, distance))
    return plans


# --------------------------------------------------------------------------- #
# Plan functions for an accelerator (numpy)
# --------------------------------------------------------------------------- #
# These produce the same objects as the scalar planners above, in the same
# order, so the merge loops below cannot tell which backend answered.  Only the
# nearest-target lookup is batched; movement arithmetic and RNG stay untouched.
def _plan_moves_accel(agents, targets, bounds, accel, groups=None):
    movers = [agent for agent in agents if agent.is_alive]
    living = [agent for agent in targets if agent.is_alive]
    if not movers or not living:
        return []

    indices, distances = accel.nearest_cross(
        [(agent.x_pos, agent.y_pos) for agent in movers],
        [(agent.x_pos, agent.y_pos) for agent in living],
    )
    plans = []
    radius = _retreat_radius()
    cohesion_range = float(cfg.GROUP_COHESION_DISTANCE) if groups else 0.0
    spread = float(cfg.GROUP_SPREAD)
    for agent, index, distance in zip(movers, indices, distances):
        if index < 0:
            continue
        target = living[index]
        if (
            0.0 < distance < radius
            and agent.agent_type == "human"
            and agent.speed > target.speed
        ):
            new_x, new_y, moved = _retreat_move(agent, target, distance, bounds)
        else:
            point = None
            if groups:
                group = groups.get(agent.agent_id)
                if group is not None and distance > cohesion_range:
                    point = _cohesion_point(agent, group, spread)
            if point is not None:
                new_x, new_y, moved = agent.planned_move(
                    point[0], point[1], stop_distance=0.0, bounds=bounds
                )
            else:
                new_x, new_y, moved = agent.planned_move(
                    target.x_pos,
                    target.y_pos,
                    stop_distance=min(agent.hold_distance, distance),
                    bounds=bounds,
                )
        plans.append(MovePlan(agent.agent_id, new_x, new_y, moved, distance))
    return plans


def _plan_attacks_accel(agents, targets, accel, groups=None):
    attackers = [agent for agent in agents if agent.is_alive]
    living = [agent for agent in targets if agent.is_alive]
    if not attackers or not living:
        return []

    queries = [(agent.x_pos, agent.y_pos) for agent in attackers]
    keys = ()
    if groups:
        # Focus fire: the group centres ride along in the same batched lookup,
        # so finding every group's focus target costs no extra call.
        centres = survivor_group.group_centres(groups)
        keys = list(centres)
        queries.extend(centres[key] for key in keys)
    indices, distances = accel.nearest_cross(
        queries,
        [(agent.x_pos, agent.y_pos) for agent in living],
        exact=len(attackers),   # the centres only need an index, not a distance
    )
    if not keys:
        return [
            AttackPlan(agent.agent_id, living[index].agent_id, distance)
            for agent, index, distance in zip(attackers, indices, distances)
            if index >= 0
        ]

    count = len(attackers)
    focus = {
        key: living[index]
        for key, index in zip(keys, indices[count:])
        if index >= 0
    }
    plans = []
    for agent, index, distance in zip(attackers, indices[:count], distances):
        if index < 0:
            continue
        target = living[index]
        group = groups.get(agent.agent_id)
        if group is not None:
            wanted = focus.get(group[3])
            if wanted is not None and wanted is not target:
                target, distance = survivor_group.pick_target(
                    agent, target, distance, wanted
                )
        plans.append(AttackPlan(agent.agent_id, target.agent_id, distance))
    return plans


def _apply_moves(agents, plans):
    """Apply planned positions in plan order, returning distance and gap."""
    moved_total = 0.0
    closest_gap = float("inf")
    for plan in plans:
        agent = agents[plan.agent_id]
        agent.x_pos = plan.new_x
        agent.y_pos = plan.new_y
        moved_total += plan.moved
        if plan.gap < closest_gap:
            closest_gap = plan.gap
    return moved_total, closest_gap


# --------------------------------------------------------------------------- #
# Engine
# --------------------------------------------------------------------------- #
class SectorEngine:
    def __init__(
        self,
        max_ticks: int | None = None,
        capture_frames: bool = False,
        event_shards: int = 1,
        chunk_size: int | None = None,
        frame_interval: int | None = None,
        accel=None,
    ):
        if max_ticks is None:
            max_ticks = max(
                1, min(cfg.SECTOR_REFRESH_TICKS, cfg.MAX_ITERATIONS_PER_SECTOR)
            )
        self.max_ticks = int(max_ticks)
        self.capture_frames = bool(capture_frames)
        self.event_shards = max(1, int(event_shards or 1))
        # 0/None = split into at most ``event_shards`` even chunks.
        raw_chunk = cfg.EVENT_CHUNK_SIZE if chunk_size is None else chunk_size
        self.chunk_size = max(0, int(raw_chunk or 0))
        raw_interval = cfg.FRAME_INTERVAL if frame_interval is None else frame_interval
        self.frame_interval = max(1, int(raw_interval or 1))
        # ``None`` keeps the reference scalar path; numpy objects come from
        # runtime.accelerator and only change how the nearest enemy is found.
        self.accel = accel

    # ------------------------------------------------------------------ #
    def run(
        self,
        sector,
        humans: Mapping[int, Agent],
        zombies: Mapping[int, Agent],
        rng: random.Random,
        round_index: int = 1,
        sectors_in_round: int = 0,
    ) -> SectorOutcome:
        humans_start = len(humans)
        zombies_start = len(zombies)

        report = SectorReport(
            index=sector.index,
            bounds=sector.bounds,
            humans_start=humans_start,
            zombies_start=zombies_start,
            humans_end=humans_start,
            zombies_end=zombies_start,
            iterations=0,
            attacks=0,
            stop_reason="no_enemies",
            round_index=round_index,
        )
        frames: list = []
        context = (sector, humans, zombies, round_index, sectors_in_round, frames)

        if not humans_start or not zombies_start:
            self._emit(
                *context,
                0,
                [],
                False,
                ended=True,
                note=(
                    "sector contains only humans"
                    if humans_start
                    else "sector contains only zombies"
                    if zombies_start
                    else "sector empty"
                ),
            )
            return SectorOutcome(report=report, moved=0.0, frames=frames)

        # A visit is deliberately short: the map is re-clustered after this
        # many ticks, so no single sector can grind on for thousands of ticks.
        combat_started = False
        quiet_iterations = 0
        stall_iterations = 0
        best_gap = float("inf")
        moved_total = 0.0
        converted: list = []
        iteration = 0
        groups = None
        report.stop_reason = "tick budget"

        executor = make_executor(self.event_shards)
        try:
            while iteration < self.max_ticks:
                iteration += 1

                # Grouped once per tick; movement and combat share it. The
                # centres are those of the tick's start, which is all targeting
                # needs: reach is still checked on the post-move positions.
                groups = _tick_groups(humans, iteration, groups)

                moved, gap, human_index = self._movement_phase(
                    sector,
                    humans,
                    zombies,
                    executor,
                    self.event_shards,
                    self.chunk_size,
                    accel=self.accel,
                    groups=groups,
                )
                moved_total += moved
                events, attacks, turned = self._combat_phase(
                    sector,
                    humans,
                    zombies,
                    rng,
                    executor,
                    self.event_shards,
                    self.chunk_size,
                    collect_events=self.capture_frames,
                    human_index=human_index,
                    accel=self.accel,
                    groups=groups,
                )
                converted.extend(turned)

                alive_h = sum(1 for agent in humans.values() if agent.is_alive)
                alive_z = sum(1 for agent in zombies.values() if agent.is_alive)

                report.attacks += attacks
                if attacks:
                    combat_started = True
                    quiet_iterations = 0
                    stall_iterations = 0
                    best_gap = float("inf")
                else:
                    quiet_iterations += 1
                    # Has the closest human/zombie pair got any closer?
                    if gap < best_gap - 1e-9:
                        best_gap = gap
                        stall_iterations = 0
                    else:
                        stall_iterations += 1

                self._emit(*context, iteration, events, attacks > 0)

                if alive_h == 0 or alive_z == 0:
                    report.stop_reason = "one side eliminated"
                    break
                if attacks == 0 and moved < 1e-6:
                    report.stop_reason = "no combat, no movement"
                    break
                if attacks == 0 and stall_iterations >= cfg.STALL_PATIENCE:
                    report.stop_reason = "no progress"
                    break
                if combat_started and quiet_iterations >= cfg.NO_COMBAT_PATIENCE:
                    report.stop_reason = "no combat"
                    break
        finally:
            executor.close()

        report.humans_end = sum(1 for agent in humans.values() if agent.is_alive)
        report.zombies_end = sum(1 for agent in zombies.values() if agent.is_alive)
        report.iterations = iteration

        self._emit(*context, iteration, [], False, ended=True, note=report.stop_reason)
        return SectorOutcome(
            report=report, moved=moved_total, frames=frames, converted=converted
        )

    # ------------------------------------------------------------------ #
    # Phases
    # ------------------------------------------------------------------ #
    @staticmethod
    def _movement_phase(
        sector,
        humans: Mapping[int, Agent],
        zombies: Mapping[int, Agent],
        executor=None,
        shards: int = 1,
        chunk_size: int = 0,
        accel=None,
        groups=_UNSET,
    ) -> tuple[float, float, SpatialIndex | None]:
        """Every living agent walks toward its nearest living enemy.

        Humans move first against the pre-move zombie snapshot; zombies then
        move against the post-human snapshot.  That is the same order the
        serial loop always used, and it lets each group run in parallel because
        nobody in a group reads another mover's new position.

        Returns ``(total distance moved, distance to the closest enemy pair,
        post-move human index)``.  The gap feeds the stall detector, and the
        index is reused by the combat phase because humans do not move again.
        """
        bounds = getattr(sector, "bounds", None)
        humans_list = list(humans.values())
        zombies_list = list(zombies.values())
        if groups is _UNSET:
            groups = _human_groups(humans_list, _grouping_wanted())
        if not cfg.GROUPING_ENABLED:
            groups = None

        if accel is not None:
            # One batched lookup per group; the plans come back in exactly the
            # order (and with exactly the values) the scalar loop produces.
            moved_total = 0.0
            closest_gap = float("inf")
            moved, gap = _apply_moves(
                humans,
                _plan_moves_accel(humans_list, zombies_list, bounds, accel, groups),
            )
            moved_total += moved
            closest_gap = min(closest_gap, gap)
            moved, gap = _apply_moves(
                zombies, _plan_moves_accel(zombies_list, humans_list, bounds, accel)
            )
            moved_total += moved
            closest_gap = min(closest_gap, gap)
            return moved_total, closest_gap, None

        owned = executor is None
        if owned:
            executor = make_executor(shards)
        try:
            moved_total = 0.0
            closest_gap = float("inf")

            # Humans: read-only zombie positions from before this tick's moves.
            zombie_index = SpatialIndex(zombies_list, bounds=bounds)
            human_planner = partial(
                _plan_moves, index=zombie_index, bounds=bounds, groups=groups
            )
            for plans in executor.map(
                human_planner,
                chunked(humans_list, shard_parts(len(humans_list), shards, chunk_size)),
            ):
                for plan in plans:
                    human = humans[plan.agent_id]
                    human.x_pos = plan.new_x
                    human.y_pos = plan.new_y
                    moved_total += plan.moved
                    if plan.gap < closest_gap:
                        closest_gap = plan.gap

            # Zombies: humans have moved, so rebuild before planning their chase.
            human_index = SpatialIndex(humans_list, bounds=bounds)
            zombie_planner = partial(_plan_moves, index=human_index, bounds=bounds)
            for plans in executor.map(
                zombie_planner,
                chunked(zombies_list, shard_parts(len(zombies_list), shards, chunk_size)),
            ):
                for plan in plans:
                    zombie = zombies[plan.agent_id]
                    zombie.x_pos = plan.new_x
                    zombie.y_pos = plan.new_y
                    moved_total += plan.moved
                    if plan.gap < closest_gap:
                        closest_gap = plan.gap

            return moved_total, closest_gap, human_index
        finally:
            if owned:
                executor.close()

    @staticmethod
    def _combat_phase(
        sector,
        humans: dict[int, Agent],
        zombies: dict[int, Agent],
        rng: random.Random,
        executor=None,
        shards: int = 1,
        chunk_size: int = 0,
        collect_events: bool = True,
        human_index: SpatialIndex | None = None,
        accel=None,
        groups=_UNSET,
    ) -> tuple[list[str], int, list]:
        """Resolve every attack from the same snapshot (simultaneous).

        Targeting is planned in parallel; RNG rolls and damage application are
        merged in canonical order (humans, then zombies, ascending id) so the
        random stream is identical to the serial loop.  ``human_index`` is the
        post-move index from the movement phase; pass it to avoid rebuilding it.

        A human whose accumulated damage is lethal rolls ``HUMAN_TURN_CHANCE``
        and, if it hits, is moved from ``humans`` to ``zombies`` in place.  The
        turn rolls happen in the apply step, in the order the damage was
        accumulated (attack-plan order), after every attack roll of the tick.
        They stay on this one thread, so shards and workers cannot change them.
        Returns ``(events, attacks, turned)``.
        """
        owned = executor is None
        if owned:
            executor = make_executor(shards)
        try:
            bounds = getattr(sector, "bounds", None)
            humans_list = list(humans.values())
            zombies_list = list(zombies.values())

            # Focus fire: one lookup per group, not per human.
            if groups is _UNSET:
                groups = _human_groups(humans_list, _grouping_wanted())
            if not cfg.FOCUS_FIRE_ENABLED:
                groups = None

            if accel is not None:
                human_plans = _plan_attacks_accel(
                    humans_list, zombies_list, accel, groups
                )
                zombie_plans = _plan_attacks_accel(zombies_list, humans_list, accel)
            else:
                if human_index is None:
                    human_index = SpatialIndex(humans_list, bounds=bounds)
                zombie_index = SpatialIndex(zombies_list, bounds=bounds)
                focus = (
                    survivor_group.focus_targets_index(groups, zombie_index)
                    if groups
                    else None
                )

                human_plan_chunks = executor.map(
                    partial(
                        _plan_attacks, index=zombie_index, groups=groups, focus=focus
                    ),
                    chunked(
                        humans_list, shard_parts(len(humans_list), shards, chunk_size)
                    ),
                )
                zombie_plan_chunks = executor.map(
                    partial(_plan_attacks, index=human_index),
                    chunked(
                        zombies_list, shard_parts(len(zombies_list), shards, chunk_size)
                    ),
                )
                human_plans = _flatten(human_plan_chunks)
                zombie_plans = _flatten(zombie_plan_chunks)

            events: list[str] = []
            damage: dict[int, int] = {}
            attacks = 0
            human_by_id = {
                agent.agent_id: agent for agent in humans_list if agent.is_alive
            }
            zombie_by_id = {
                agent.agent_id: agent for agent in zombies_list if agent.is_alive
            }

            for plan in human_plans:
                human = human_by_id.get(plan.attacker_id)
                target = zombie_by_id.get(plan.target_id)
                if human is None or target is None or not human.can_reach(
                    plan.distance
                ):
                    continue

                attacks += 1
                if rng.random() <= human.hit_chance(plan.distance):
                    dealt = human.roll_damage(rng)
                    damage[target.agent_id] = damage.get(target.agent_id, 0) + dealt
                    if collect_events:
                        events.append(
                            f"H{human.agent_id} hit Z{target.agent_id} "
                            f"for {dealt} (tier {human.weapon_tier}, "
                            f"{plan.distance:.1f}u)"
                        )
                elif collect_events:
                    events.append(
                        f"H{human.agent_id} missed Z{target.agent_id} "
                        f"(tier {human.weapon_tier}, {plan.distance:.1f}u)"
                    )

            for plan in zombie_plans:
                zombie = zombie_by_id.get(plan.attacker_id)
                target = human_by_id.get(plan.target_id)
                if zombie is None or target is None or not zombie.can_reach(
                    plan.distance
                ):
                    continue

                attacks += 1
                dealt = zombie.roll_damage(rng)
                damage[target.agent_id] = damage.get(target.agent_id, 0) + dealt
                if collect_events:
                    events.append(
                        f"Z{zombie.agent_id} hit H{target.agent_id} "
                        f"for {dealt} (strength {zombie.strength}, "
                        f"{plan.distance:.1f}u)"
                    )

            # Apply simultaneously - nobody dies before swinging this iteration.
            turned: list = []
            if damage:
                by_id = {
                    agent.agent_id: agent
                    for agent in (*humans_list, *zombies_list)
                }
                for agent_id, total in damage.items():
                    agent = by_id[agent_id]
                    if (
                        agent.agent_type == "human"
                        and total >= agent.health
                        and rng.random() < cfg.HUMAN_TURN_CHANCE
                    ):
                        # Turned in place: is_alive must never flip to False.
                        zombie = Zombie.from_human(agent)
                        if cfg.MUTATIONS_ENABLED and not zombie.is_super:
                            # Its human gear is gone; it rises with a mutation
                            # of its own, drawn from this sector's seeded stream.
                            mutation.apply_mutation(
                                zombie, mutation.roll_mutation(rng)
                            )
                        del humans[zombie.agent_id]
                        zombies[zombie.agent_id] = zombie
                        turned.append(zombie)
                        if collect_events:
                            events.append(
                                f"H{agent.agent_id} turned into Z{zombie.agent_id}"
                            )
                        continue
                    agent.take_damage(total)

            if turned:
                # Planners break distance ties by position in the list, which
                # only matches the scalar grid's smallest-id rule while the
                # dict is in ascending id order. Converted humans keep their
                # (low) ids, so put them back in canonical order.
                ordered = sorted(zombies.items())
                zombies.clear()
                zombies.update(ordered)

            return events, attacks, turned
        finally:
            if owned:
                executor.close()

    # ------------------------------------------------------------------ #
    # Frames
    # ------------------------------------------------------------------ #
    def _emit(
        self,
        sector,
        humans: Mapping[int, Agent],
        zombies: Mapping[int, Agent],
        round_index: int,
        sectors_in_round: int,
        frames: list,
        iteration: int,
        events: list[str],
        combat: bool,
        ended: bool = False,
        note: str = "",
    ) -> None:
        if not self.capture_frames:
            return
        # Every Nth tick, plus the first frame and the closing one, keeps the
        # HTML payload bounded without losing the start/end state.
        if (
            self.frame_interval > 1
            and not ended
            and iteration > 1
            and iteration % self.frame_interval
        ):
            return

        # Dead agents stay in PostgreSQL, but never enter a frame: the player
        # only needs the living population.
        snapshot = [
            agent.snapshot()
            for agent in (*humans.values(), *zombies.values())
            if agent.is_alive
        ]
        meta = {
            "sector": sector.index,
            "sectors": sectors_in_round,
            "round": round_index,
            "iteration": iteration,
            "humans_alive": sum(1 for agent in humans.values() if agent.is_alive),
            "zombies_alive": sum(1 for agent in zombies.values() if agent.is_alive),
            "combat": combat,
            "ended": ended,
            "note": note,
            "bounds": [float(value) for value in sector.bounds],
            "events": events[:10],
        }
        frames.append((snapshot, meta))
