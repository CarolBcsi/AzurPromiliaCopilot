"""
Day-1 Future Mode Hooks for Fishing & Roguelike (``fish_*`` / ``rogue_*`` / ``newrogue_*``).

Pre-distilled live client rows shipped in ``assets/future/hooks_data.json``:
- ``fish_qte`` (90 rows across 10 QTE sequence teams: 101, 102, 201..205, 301..303)
- ``fish_group`` (77 rows across 11 pond fish pools)
- ``fish_event_group`` (76 rows across 10 salvaging/encounter event pools)
- Tracked table schemas for dormant tables (``fish``, ``fish_pond``, ``fish_rod``, ``fish_bait``,
  ``rogue_graph``, ``rogue_graph_node``, ``rogue_carp``, ``rogue_dragon``, ``rogue_activity``, etc.)

Provides clean, zero-UI data models, state-machine skeletons, and Day-1 table hydration checks
so live automation can activate immediately the moment Manjuu flips those tables live.
"""
from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass, field
from enum import Enum
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable, Mapping

HOOKS_DATA_FILE = 'assets/future/hooks_data.json'

# Unity UI reference canvas dimensions used by fish_qte centered offsets
_DESIGN_WIDTH = 1920.0
_DESIGN_HEIGHT = 1080.0


def _data_path() -> Path:
    try:
        from alasio.ext import env
        candidate = Path(str(env.PROJECT_ROOT)) / HOOKS_DATA_FILE
        if candidate.exists():
            return candidate
    except Exception:
        pass
    return Path(__file__).resolve().parent.parent.parent / HOOKS_DATA_FILE


@lru_cache(maxsize=None)
def load_future_hooks_data(path: str | os.PathLike[str] | None = None) -> dict[str, Any]:
    target = Path(path) if path is not None else _data_path()
    with open(target, encoding='utf-8') as f:
        return json.load(f)


# ---------------------------------------------------------------------------
# 1. Fishing QTE Profiles, Pools, and State Machine
# ---------------------------------------------------------------------------

class FishingState(str, Enum):
    IDLE = 'idle'
    CASTING = 'casting'
    WAITING_BITE = 'waiting_bite'
    HOOKED = 'hooked'
    QTE_ACTIVE = 'qte_active'
    CAUGHT = 'caught'
    ESCAPED = 'escaped'
    EVENT_POPUP = 'event_popup'


@dataclass(frozen=True)
class FishingQTEStep:
    """One ring step from ``fish_qte.json``."""
    id: int
    team_id: int
    order: int
    x: int
    y: int
    disappear_ms: int
    interval_ms: int

    def screen_point(
        self,
        width: int = 1280,
        height: int = 720,
        *,
        design_width: float = _DESIGN_WIDTH,
        design_height: float = _DESIGN_HEIGHT,
    ) -> tuple[int, int]:
        """
        Map Unity centered UI offset ``(x, y)`` (y-up) to APC screenshot pixel ``(px, py)`` (y-down),
        clamped safely inside ``[0, width - 1] x [0, height - 1]``.
        """
        scale_x = width / design_width
        scale_y = height / design_height
        px = int(round((width / 2.0) + self.x * scale_x))
        py = int(round((height / 2.0) - self.y * scale_y))
        px = max(0, min(width - 1, px))
        py = max(0, min(height - 1, py))
        return (px, py)


@dataclass(frozen=True)
class FishingQTEProfile:
    """Complete ordered QTE sequence for one ``fish_qte.teamId`` (9 steps per team)."""
    team_id: int
    steps: tuple[FishingQTEStep, ...]

    @property
    def step_count(self) -> int:
        return len(self.steps)

    @property
    def min_disappear_ms(self) -> int:
        return min((s.disappear_ms for s in self.steps), default=0)

    @property
    def avg_interval_ms(self) -> float:
        if not self.steps:
            return 0.0
        return round(sum(s.interval_ms for s in self.steps) / len(self.steps), 1)

    @property
    def total_duration_ms(self) -> int:
        if not self.steps:
            return 0
        return sum(s.interval_ms for s in self.steps[:-1]) + self.steps[-1].disappear_ms

    @property
    def difficulty_tier(self) -> str:
        """Derived tier from ring lifetime: 100s=easy (>=1300ms), 200s=normal (>=1050ms), 300s=hard."""
        md = self.min_disappear_ms
        if md >= 1300:
            return 'easy'
        if md >= 1050:
            return 'normal'
        return 'hard'

    def step_by_order(self, order: int) -> FishingQTEStep | None:
        for step in self.steps:
            if step.order == order:
                return step
        return None


@dataclass(frozen=True)
class FishGroupEntry:
    id: int
    group_id: int
    fish_id: int
    weight: int


@dataclass(frozen=True)
class FishGroupPool:
    """Weighted fish pool from ``fish_group.json``."""
    group_id: int
    entries: tuple[FishGroupEntry, ...]

    @property
    def total_weight(self) -> int:
        return sum(e.weight for e in self.entries)

    def probabilities(self) -> dict[int, float]:
        total = self.total_weight
        if total <= 0:
            return {}
        out: dict[int, float] = {}
        for entry in self.entries:
            out[entry.fish_id] = round(out.get(entry.fish_id, 0.0) + entry.weight / total, 6)
        return out


@dataclass(frozen=True)
class ScheduledTap:
    step_order: int
    appear_ms: int
    optimal_tap_ms: int
    deadline_ms: int
    screen_xy: tuple[int, int]


@dataclass(frozen=True)
class FishingQTEActionResult:
    outcome: str  # 'perfect' | 'good' | 'miss' | 'invalid'
    step_order: int
    remaining_strength: int
    errors_used: int
    state: FishingState


@lru_cache(maxsize=None)
def all_fishing_qte_profiles() -> dict[int, FishingQTEProfile]:
    raw = load_future_hooks_data()['fish_qte']
    grouped: dict[int, list[FishingQTEStep]] = {}
    for row in raw:
        step = FishingQTEStep(
            id=int(row['id']),
            team_id=int(row['team_id']),
            order=int(row['order']),
            x=int(row['x']),
            y=int(row['y']),
            disappear_ms=int(row['disappear_ms']),
            interval_ms=int(row['interval_ms']),
        )
        grouped.setdefault(step.team_id, []).append(step)
    return {
        tid: FishingQTEProfile(
            team_id=tid,
            steps=tuple(sorted(steps, key=lambda s: (s.order, s.id))),
        )
        for tid, steps in sorted(grouped.items())
    }


@lru_cache(maxsize=None)
def all_fish_group_pools() -> dict[int, FishGroupPool]:
    raw = load_future_hooks_data()['fish_groups']
    grouped: dict[int, list[FishGroupEntry]] = {}
    for row in raw:
        entry = FishGroupEntry(
            id=int(row['id']),
            group_id=int(row['group_id']),
            fish_id=int(row['fish_id']),
            weight=int(row['weight']),
        )
        grouped.setdefault(entry.group_id, []).append(entry)
    return {
        gid: FishGroupPool(group_id=gid, entries=tuple(entries))
        for gid, entries in sorted(grouped.items())
    }


class FishingQTEController:
    """
    Day-1 state-machine & timing controller skeleton for ``fish_qte`` mini-games.

    Tracks fishing lifecycle transitions (``IDLE -> CASTING -> WAITING_BITE -> HOOKED ->
    QTE_ACTIVE -> CAUGHT / ESCAPED / EVENT_POPUP``), schedules optimal tap timestamps from
    a ``FishingQTEProfile``, and evaluates hit timing/accuracy against fish strength & error caps.
    """

    def __init__(
        self,
        profiles: Mapping[int, FishingQTEProfile] | None = None,
        *,
        screen_width: int = 1280,
        screen_height: int = 720,
    ):
        self.profiles: dict[int, FishingQTEProfile] = (
            dict(profiles) if profiles is not None else dict(all_fishing_qte_profiles())
        )
        self.screen_width = screen_width
        self.screen_height = screen_height

        self.state: FishingState = FishingState.IDLE
        self.active_profile: FishingQTEProfile | None = None
        self.remaining_strength: int = 0
        self.rod_strength: int = 1
        self.max_errors: int = 3
        self.errors_used: int = 0
        self.completed_orders: set[int] = set()

    def reset(self) -> None:
        self.state = FishingState.IDLE
        self.active_profile = None
        self.remaining_strength = 0
        self.errors_used = 0
        self.completed_orders.clear()

    def cast(self) -> FishingState:
        self.reset()
        self.state = FishingState.CASTING
        return self.state

    def on_bobber_settled(self) -> FishingState:
        if self.state != FishingState.CASTING:
            raise ValueError(f'Cannot settle bobber from state {self.state.value}')
        self.state = FishingState.WAITING_BITE
        return self.state

    def on_bite(self) -> FishingState:
        if self.state not in (FishingState.CASTING, FishingState.WAITING_BITE):
            raise ValueError(f'Unexpected bite in state {self.state.value}')
        self.state = FishingState.HOOKED
        return self.state

    def on_event_popup(self) -> FishingState:
        self.state = FishingState.EVENT_POPUP
        return self.state

    def complete_event(self) -> FishingState:
        self.state = FishingState.IDLE
        return self.state

    def start_qte(
        self,
        profile_or_team_id: int | FishingQTEProfile,
        *,
        fish_strength: int = 3,
        max_errors: int = 3,
        rod_strength: int = 1,
    ) -> FishingQTEProfile:
        if isinstance(profile_or_team_id, FishingQTEProfile):
            profile = profile_or_team_id
        else:
            if int(profile_or_team_id) not in self.profiles:
                raise KeyError(f'Unknown fish_qte team_id: {profile_or_team_id}')
            profile = self.profiles[int(profile_or_team_id)]

        self.active_profile = profile
        self.remaining_strength = max(1, int(fish_strength))
        self.max_errors = max(1, int(max_errors))
        self.rod_strength = max(1, int(rod_strength))
        self.errors_used = 0
        self.completed_orders.clear()
        self.state = FishingState.QTE_ACTIVE
        return profile

    def build_tap_schedule(self, *, sweet_spot_ratio: float = 0.55) -> list[ScheduledTap]:
        """Pre-compute appearance, optimal tap, deadline timestamps, and 1280x720 coordinates."""
        if self.active_profile is None:
            return []
        ratio = max(0.1, min(0.9, float(sweet_spot_ratio)))
        schedule: list[ScheduledTap] = []
        cursor_ms = 0
        for idx, step in enumerate(self.active_profile.steps):
            if idx > 0:
                cursor_ms += step.interval_ms
            appear = cursor_ms
            deadline = appear + step.disappear_ms
            optimal = appear + int(round(step.disappear_ms * ratio))
            schedule.append(
                ScheduledTap(
                    step_order=step.order,
                    appear_ms=appear,
                    optimal_tap_ms=optimal,
                    deadline_ms=deadline,
                    screen_xy=step.screen_point(self.screen_width, self.screen_height),
                )
            )
        return schedule

    def next_scheduled_tap(self, current_ms: int) -> ScheduledTap | None:
        """Return the next uncompleted tap whose deadline has not passed."""
        if self.state != FishingState.QTE_ACTIVE or self.active_profile is None:
            return None
        for tap in self.build_tap_schedule():
            if tap.step_order in self.completed_orders:
                continue
            if current_ms <= tap.deadline_ms:
                return tap
        return None

    def evaluate_hit(
        self,
        step_order: int,
        elapsed_ms: int,
        *,
        hit_xy: tuple[float, float] | None = None,
        tolerance_px: float = 80.0,
    ) -> FishingQTEActionResult:
        """
        Evaluate a tap against one active QTE step, updating remaining fish strength,
        error budget, and terminal state (``CAUGHT`` or ``ESCAPED``).
        """
        if self.state != FishingState.QTE_ACTIVE or self.active_profile is None:
            return FishingQTEActionResult(
                outcome='invalid',
                step_order=step_order,
                remaining_strength=self.remaining_strength,
                errors_used=self.errors_used,
                state=self.state,
            )

        step = self.active_profile.step_by_order(step_order)
        if step is None or step_order in self.completed_orders:
            return FishingQTEActionResult(
                outcome='invalid',
                step_order=step_order,
                remaining_strength=self.remaining_strength,
                errors_used=self.errors_used,
                state=self.state,
            )

        self.completed_orders.add(step_order)
        in_time = 0 <= elapsed_ms <= step.disappear_ms
        in_space = True
        if hit_xy is not None:
            expected_xy = step.screen_point(self.screen_width, self.screen_height)
            in_space = math.dist(expected_xy, hit_xy) <= tolerance_px

        if in_time and in_space:
            ratio = elapsed_ms / max(step.disappear_ms, 1)
            outcome = 'perfect' if 0.35 <= ratio <= 0.75 else 'good'
            self.remaining_strength = max(0, self.remaining_strength - self.rod_strength)
            if self.remaining_strength == 0:
                self.state = FishingState.CAUGHT
        else:
            outcome = 'miss'
            self.errors_used += 1
            if self.errors_used >= self.max_errors:
                self.state = FishingState.ESCAPED

        return FishingQTEActionResult(
            outcome=outcome,
            step_order=step_order,
            remaining_strength=self.remaining_strength,
            errors_used=self.errors_used,
            state=self.state,
        )


# ---------------------------------------------------------------------------
# 2. Roguelike Mode Data Models, State Machine, and Node/Relic Advisor
# ---------------------------------------------------------------------------

class RoguePhase(str, Enum):
    LOBBY = 'lobby'
    SELECT_DIFFICULTY = 'select_difficulty'
    NAVIGATING_GRAPH = 'navigating_graph'
    IN_COMBAT = 'in_combat'
    IN_EVENT = 'in_event'
    IN_SHOP = 'in_shop'
    RELIC_DRAFT = 'relic_draft'
    BOSS = 'boss'
    COMPLETED = 'completed'
    FAILED = 'failed'


class RogueNodeType(str, Enum):
    COMBAT = 'combat'
    ELITE = 'elite'
    EVENT = 'event'
    SHOP_BLESSING = 'shop_blessing'  # rogue_npc.npctype == 2 (圣纹商店)
    SHOP_RELIC = 'shop_relic'        # rogue_npc.npctype == 3 (圣器商店)
    REST = 'rest'
    TREASURE = 'treasure'
    BOSS = 'boss'
    UNKNOWN = 'unknown'


_ALLOWED_ROGUE_TRANSITIONS: dict[RoguePhase, frozenset[RoguePhase]] = {
    RoguePhase.LOBBY: frozenset({RoguePhase.SELECT_DIFFICULTY, RoguePhase.NAVIGATING_GRAPH}),
    RoguePhase.SELECT_DIFFICULTY: frozenset({RoguePhase.NAVIGATING_GRAPH, RoguePhase.LOBBY}),
    RoguePhase.NAVIGATING_GRAPH: frozenset({
        RoguePhase.IN_COMBAT, RoguePhase.IN_EVENT, RoguePhase.IN_SHOP,
        RoguePhase.RELIC_DRAFT, RoguePhase.BOSS, RoguePhase.COMPLETED, RoguePhase.FAILED,
    }),
    RoguePhase.IN_COMBAT: frozenset({RoguePhase.RELIC_DRAFT, RoguePhase.NAVIGATING_GRAPH, RoguePhase.FAILED}),
    RoguePhase.IN_EVENT: frozenset({
        RoguePhase.RELIC_DRAFT, RoguePhase.IN_COMBAT, RoguePhase.NAVIGATING_GRAPH, RoguePhase.FAILED,
    }),
    RoguePhase.IN_SHOP: frozenset({RoguePhase.NAVIGATING_GRAPH}),
    RoguePhase.RELIC_DRAFT: frozenset({RoguePhase.NAVIGATING_GRAPH, RoguePhase.COMPLETED}),
    RoguePhase.BOSS: frozenset({RoguePhase.COMPLETED, RoguePhase.FAILED}),
    RoguePhase.COMPLETED: frozenset({RoguePhase.LOBBY}),
    RoguePhase.FAILED: frozenset({RoguePhase.LOBBY}),
}


@dataclass(frozen=True)
class RogueGraphNode:
    """Node schema mirroring ``rogue_graph`` + ``rogue_graph_node`` + ``rogue_roomsubtype``."""
    node_index: int
    node_id: int
    node_type: RogueNodeType
    sub_type: int = 0
    pre_nodes: tuple[int, ...] = ()
    next_nodes: tuple[int, ...] = ()
    sort_order: int = 0
    content_ids: tuple[int, ...] = ()


@dataclass(frozen=True)
class RogueRelic:
    """Relic (圣物) schema mirroring ``rogue_carp`` / ``newrogue_carp``."""
    id: int
    carp_id: int
    name: str
    level: int = 1
    levelup_id: int = 0
    relic_type: int = 0
    sect: int = 0
    quality: int = 1  # 1=common, 2=rare, 3=epic
    cost: int = 0


@dataclass(frozen=True)
class RogueArtifact:
    """Set-bonus artifact (圣器) schema mirroring ``rogue_dragon`` / ``newrogue_dragon``."""
    id: int
    name: str
    quality: int = 1
    need_carp_type: int = 0
    need_carp_num: int = 0
    cost: int = 0


@dataclass
class RogueRunState:
    """Serializable run state-machine for a Roguelike expedition."""
    activity_id: int = 0
    difficulty: int = 1
    mode: int = 1  # 1=常驻, 2=轮替
    phase: RoguePhase = RoguePhase.LOBBY
    graph_id: int = 0
    floor: int = 1
    current_node_index: int | None = None
    visited_nodes: list[int] = field(default_factory=list)
    hp_ratio: float = 1.0
    currency: int = 0
    weekly_points: int = 0
    preferred_sect: int | None = None
    relics: list[RogueRelic] = field(default_factory=list)
    artifacts: list[RogueArtifact] = field(default_factory=list)
    graph_nodes: dict[int, RogueGraphNode] = field(default_factory=dict)

    def transition(self, next_phase: RoguePhase) -> RoguePhase:
        allowed = _ALLOWED_ROGUE_TRANSITIONS.get(self.phase, frozenset())
        if next_phase not in allowed:
            raise ValueError(
                f'Invalid RoguePhase transition: {self.phase.value} -> {next_phase.value}'
            )
        self.phase = next_phase
        return self.phase

    def available_next_nodes(self) -> list[RogueGraphNode]:
        """Return legal next graph nodes reachable from ``current_node_index``."""
        if not self.graph_nodes:
            return []
        if self.current_node_index is None:
            roots = [n for n in self.graph_nodes.values() if not n.pre_nodes]
            return sorted(roots, key=lambda n: (n.sort_order, n.node_index))
        cur = self.graph_nodes.get(self.current_node_index)
        if cur is None:
            return []
        return [
            self.graph_nodes[idx]
            for idx in cur.next_nodes
            if idx in self.graph_nodes
        ]

    def advance_to_node(self, node_index: int) -> RogueGraphNode:
        legal = {n.node_index: n for n in self.available_next_nodes()}
        if node_index not in legal:
            raise ValueError(
                f'Node {node_index} is not reachable from current_node_index={self.current_node_index}'
            )
        node = legal[node_index]
        self.current_node_index = node.node_index
        if node.node_index not in self.visited_nodes:
            self.visited_nodes.append(node.node_index)
        if node.node_type == RogueNodeType.BOSS:
            self.phase = RoguePhase.BOSS
        elif node.node_type in (RogueNodeType.COMBAT, RogueNodeType.ELITE):
            self.phase = RoguePhase.IN_COMBAT
        elif node.node_type in (RogueNodeType.SHOP_BLESSING, RogueNodeType.SHOP_RELIC):
            self.phase = RoguePhase.IN_SHOP
        elif node.node_type in (RogueNodeType.EVENT, RogueNodeType.REST, RogueNodeType.TREASURE):
            self.phase = RoguePhase.IN_EVENT
        return node

    def add_relic(self, relic: RogueRelic) -> None:
        for i, existing in enumerate(self.relics):
            if existing.carp_id == relic.carp_id and relic.level > existing.level:
                self.relics[i] = relic
                return
        self.relics.append(relic)

    def sect_counts(self) -> dict[int, int]:
        counts: dict[int, int] = {}
        for r in self.relics:
            if r.sect:
                counts[r.sect] = counts.get(r.sect, 0) + 1
        return counts


@dataclass(frozen=True)
class RogueNodeRecommendation:
    node: RogueGraphNode
    score: float
    reason: str


@dataclass(frozen=True)
class RogueRelicRecommendation:
    relic: RogueRelic
    score: float
    reason: str


class RogueNodeAdvisor:
    """
    Heuristic Day-1 pathing & relic-draft advisor over ``RogueRunState``.

    Balances survival (HP recovery when ``hp_ratio`` drops), shop economy (spending
    accumulated currency), elite/treasure snowballing when healthy, and sect/artifact
    synergy during ``rogue_carp`` relic drafts.
    """

    def __init__(
        self,
        *,
        low_hp_threshold: float = 0.45,
        shop_currency_threshold: int = 120,
    ):
        self.low_hp_threshold = low_hp_threshold
        self.shop_currency_threshold = shop_currency_threshold

    def _score_node(self, state: RogueRunState, node: RogueGraphNode) -> tuple[float, str]:
        hp = state.hp_ratio
        gold = state.currency
        nt = node.node_type

        if nt == RogueNodeType.BOSS:
            return 100.0, 'floor boss progression'

        if hp < self.low_hp_threshold:
            if nt == RogueNodeType.REST:
                return 95.0, f'low HP ({hp:.0%}) recovery priority'
            if nt == RogueNodeType.TREASURE:
                return 82.0, 'safe reward without combat damage'
            if nt == RogueNodeType.EVENT:
                return 74.0, 'event opportunity while low HP'
            if nt in (RogueNodeType.SHOP_BLESSING, RogueNodeType.SHOP_RELIC):
                return (78.0 if gold >= self.shop_currency_threshold else 60.0), 'safe shop stop while low HP'
            if nt == RogueNodeType.COMBAT:
                return 45.0, 'standard combat while low HP'
            if nt == RogueNodeType.ELITE:
                return 20.0, 'avoid elite while low HP'
            return 30.0, 'unknown node'

        # Healthy run: snowball relics/artifacts and convert surplus currency
        if nt == RogueNodeType.TREASURE:
            return 88.0, 'free relic/artifact snowball'
        if nt == RogueNodeType.ELITE:
            return 85.0, 'high-value elite relic drop while healthy'
        if nt in (RogueNodeType.SHOP_RELIC, RogueNodeType.SHOP_BLESSING):
            if gold >= self.shop_currency_threshold:
                return 84.0, f'convert surplus currency ({gold}) into upgrades'
            return 48.0, f'low currency ({gold}) for shop'
        if nt == RogueNodeType.EVENT:
            return 68.0, 'event / synergy roll'
        if nt == RogueNodeType.COMBAT:
            return 62.0, 'standard combat currency & relic roll'
        if nt == RogueNodeType.REST:
            return 35.0 if hp >= 0.8 else 65.0, 'rest node (healthy)'
        return 30.0, 'unknown node'

    def recommend_next_node(
        self,
        state: RogueRunState,
        candidates: Iterable[RogueGraphNode] | None = None,
    ) -> list[RogueNodeRecommendation]:
        nodes = list(candidates) if candidates is not None else state.available_next_nodes()
        scored: list[RogueNodeRecommendation] = []
        for node in nodes:
            base, reason = self._score_node(state, node)
            # Small 1-step lookahead bonus for downstream treasure/elite/shop/rest options
            lookahead = 0.0
            if node.next_nodes and state.graph_nodes:
                next_scores = [
                    self._score_node(state, state.graph_nodes[nid])[0]
                    for nid in node.next_nodes
                    if nid in state.graph_nodes
                ]
                if next_scores:
                    lookahead = round(0.15 * max(next_scores), 2)
            scored.append(
                RogueNodeRecommendation(
                    node=node,
                    score=round(base + lookahead, 2),
                    reason=reason,
                )
            )
        scored.sort(key=lambda r: (-r.score, r.node.sort_order, r.node.node_index))
        return scored

    def recommend_relic(
        self,
        state: RogueRunState,
        choices: Iterable[RogueRelic],
    ) -> list[RogueRelicRecommendation]:
        owned_by_carp = {r.carp_id: r for r in state.relics}
        sect_counts = state.sect_counts()
        dominant_sect = state.preferred_sect
        if dominant_sect is None and sect_counts:
            dominant_sect = max(sect_counts, key=lambda s: (sect_counts[s], -s))

        needed_types = {a.need_carp_type for a in state.artifacts if a.need_carp_type}
        recs: list[RogueRelicRecommendation] = []
        for relic in choices:
            score = relic.quality * 30.0 + relic.level * 10.0
            reasons: list[str] = [f'Q{relic.quality}']

            existing = owned_by_carp.get(relic.carp_id)
            if existing is not None and relic.level > existing.level:
                score += 28.0
                reasons.append(f'upgrade Lv{existing.level}->Lv{relic.level}')

            if dominant_sect is not None and relic.sect == dominant_sect:
                score += 25.0 + min(sect_counts.get(dominant_sect, 0), 5) * 3.0
                reasons.append(f'sect {dominant_sect} synergy')

            if relic.relic_type and relic.relic_type in needed_types:
                score += 18.0
                reasons.append('artifact set activation')

            if relic.cost > 0 and state.currency < relic.cost:
                score -= 50.0
                reasons.append('unaffordable')

            recs.append(
                RogueRelicRecommendation(
                    relic=relic,
                    score=round(score, 2),
                    reason=', '.join(reasons),
                )
            )

        recs.sort(key=lambda r: (-r.score, -r.relic.quality, r.relic.id))
        return recs


# ---------------------------------------------------------------------------
# 3. Day-1 Live Activation Readiness Checker
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class FutureLiveStatus:
    fishing_ready: bool
    rogue_ready: bool
    row_counts: dict[str, int]
    missing_tables: tuple[str, ...]


def check_future_tables_ready(tables_dir: str | os.PathLike[str]) -> FutureLiveStatus:
    """
    Inspect a game-data ``tables/`` directory to detect whether Manjuu has populated
    live Fishing (``fish``, ``fish_pond``) and Roguelike (``rogue_graph``, ``rogue_carp``)
    tables for Day-1 activation.
    """
    root = Path(tables_dir)
    key_tables = (
        'fish', 'fish_pond', 'fish_rod', 'fish_bait', 'fish_qte', 'fish_group',
        'rogue_activity', 'rogue_graph', 'rogue_graph_node', 'rogue_carp', 'rogue_dragon',
        'newrogue_activity', 'newrogue_carp', 'newrogue_dragon',
    )
    counts: dict[str, int] = {}
    missing: list[str] = []
    for name in key_tables:
        file_path = root / f'{name}.json'
        if not file_path.is_file():
            missing.append(name)
            counts[name] = 0
            continue
        with open(file_path, encoding='utf-8') as f:
            data = json.load(f)
        counts[name] = len(data.get('rows', []))

    fishing_ready = counts.get('fish', 0) > 0 and counts.get('fish_pond', 0) > 0 and counts.get('fish_qte', 0) > 0
    rogue_ready = (
        counts.get('rogue_graph', 0) > 0
        and (counts.get('rogue_carp', 0) > 0 or counts.get('newrogue_carp', 0) > 0)
    )
    return FutureLiveStatus(
        fishing_ready=fishing_ready,
        rogue_ready=rogue_ready,
        row_counts=counts,
        missing_tables=tuple(missing),
    )
