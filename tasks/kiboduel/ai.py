"""
KiboDuel Smart Auto-Battle Engine:
- Elemental counter matrix read directly from APC's `Element` (`kibo_restraint` / `restraint`) keywords.
- NPC stage & event duel roster planner backed by all 232 stages of `kibo_duel.json` and
  `game_events_kibo_duel.json` (bundled offline in `stage_data.py`, with live JSON loader support).
- Real-battle decision engine (`KiboDuelAI`): selects the highest-advantage summon card & lane,
  triggers off-cooldown skills, enables auto-battle when unlocked, and cleanly falls back to
  fast-forfeit when enemy power far exceeds squad level or defeat is unavoidable.
"""
import json
import time
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple, Union

from tasks.combat.keywords.element import Element
from tasks.kibo.keywords import KiboSpecies

from .stage_data import GAME_EVENT_DUEL_ROWS, KIBO_DUEL_ROLES, KIBO_DUEL_STAGE_ROWS

# Basis-point denominator (10000‱ = 100%)
BP_SCALE = 10000.0
# Default 1280x720 battlefield lane drop targets (measured against collection/kiboduel/battle.webp).
# Front = melee/tank clash line, mid = balanced deployment, back = safe ranged/healer line.
LANE_DROP_POINTS: Dict[str, Tuple[int, int]] = {
    'front': (640, 385),
    'mid': (540, 405),
    'back': (440, 425),
}
ROLE_DEFAULT_LANE: Dict[str, str] = {
    'tank': 'front',
    'melee': 'front',
    'support': 'mid',
    'ranged': 'back',
    'healer': 'back',
}


@dataclass(frozen=True)
class DuelStage:
    id: int
    recommend_level: int
    enemy_species: Tuple[int, ...]
    kibo_number: int = 3
    minimum_kibo: int = 8
    is_auto: bool = False
    auto_condition: str = ''
    duel_mode: int = 1
    stage_type: int = 1
    area_type: int = 0
    area_level: int = 0
    world_spawner_id: int = 0
    name: str = ''

    @property
    def enemy_elements(self) -> Tuple[Tuple[int, ...], ...]:
        return tuple(species_elements(sid) for sid in self.enemy_species)


@dataclass(frozen=True)
class EventDuelStage:
    id: int
    group_id: int
    prev_id: int
    kibo_duel_id: int
    name: str
    desc: str = ''


@dataclass(frozen=True)
class RosterCandidate:
    """A kibo card in the player's box eligible for a duel team."""
    species_id: int
    level: int
    elements: Tuple[int, ...] = ()
    role: str = ''
    rarity: int = 0
    name: str = ''
    slot_key: str = ''

    def resolved_elements(self) -> Tuple[int, ...]:
        return self.elements if self.elements else species_elements(self.species_id)

    def resolved_role(self) -> str:
        return self.role if self.role else species_duel_role(self.species_id)

    def resolved_rarity(self) -> int:
        if self.rarity > 0:
            return self.rarity
        sp = KiboSpecies.instances.get(self.species_id)
        return sp.rarity if sp is not None else 1


@dataclass
class RosterPlan:
    stage_id: int
    recommend_level: int
    selected: List[RosterCandidate]
    recommended_elements: Tuple[int, ...]
    element_scores: Dict[int, float]
    average_squad_level: float
    level_deficit: float
    should_forfeit: bool
    reason: str = ''


@dataclass
class DuelCard:
    """One playable summon card currently in the player's battle hand."""
    slot_index: int
    species_id: int = 0
    name: str = ''
    level: int = 1
    elements: Tuple[int, ...] = ()
    cost: int = 2
    role: str = ''
    ready: bool = True
    recommended: bool = False
    button: object = None

    def resolved_elements(self) -> Tuple[int, ...]:
        return self.elements if self.elements else species_elements(self.species_id)

    def resolved_role(self) -> str:
        return self.role if self.role else species_duel_role(self.species_id)


@dataclass(frozen=True)
class FieldUnit:
    """An active kibo currently fighting on the duel battlefield."""
    species_id: int = 0
    elements: Tuple[int, ...] = ()
    lane: str = 'front'
    hp_ratio: float = 1.0
    is_enemy: bool = True

    def resolved_elements(self) -> Tuple[int, ...]:
        return self.elements if self.elements else species_elements(self.species_id)


@dataclass
class SkillSlot:
    """A player/kibo active skill button during KiboDuel."""
    skill_id: int
    slot_index: int
    cooldown_sec: float = 10.0
    ready: bool = True
    last_used_at: float = -1e9
    priority: int = 0
    button: object = None


@dataclass
class BattleState:
    stage_id: int = 0
    recommend_level: int = 0
    squad_avg_level: float = 0.0
    elapsed_sec: float = 0.0
    time_remaining_sec: float = 300.0
    player_hp_ratio: float = 1.0
    enemy_hp_ratio: float = 1.0
    cost: float = 0.0
    deployed_count: int = 0
    max_deployed: int = 3
    hand: List[DuelCard] = field(default_factory=list)
    enemies_on_field: List[FieldUnit] = field(default_factory=list)
    allies_on_field: List[FieldUnit] = field(default_factory=list)
    skills: List[SkillSlot] = field(default_factory=list)
    auto_unlocked: bool = False
    auto_enabled: bool = False


@dataclass(frozen=True)
class BattleDecision:
    action: str  # 'forfeit' | 'enable_auto' | 'cast_skill' | 'summon' | 'wait'
    card: Optional[DuelCard] = None
    lane: str = ''
    target_point: Optional[Tuple[int, int]] = None
    skill: Optional[SkillSlot] = None
    reason: str = ''
    score: float = 0.0


# ---------------------------------------------------------------------------
# Elemental counter matrix (read dynamically from APC's Element keywords)
# ---------------------------------------------------------------------------

@lru_cache(maxsize=2)
def build_element_matrix(use_kibo_restraint: bool = True) -> Dict[int, Dict[int, int]]:
    """
    Build attacker_element -> defender_element -> damage modifier in ‱ (basis points)
    strictly from `tasks.combat.keywords.element.Element.instances`.

    In KiboDuel (`use_kibo_restraint=True`), advantage is +3300 (+33%) and
    disadvantage is -3300 (-33%).
    """
    matrix: Dict[int, Dict[int, int]] = {}
    for el_id, el in sorted(Element.instances.items()):
        pairs = el.kibo_restraint if (use_kibo_restraint and el.kibo_restraint) else el.restraint
        matrix[el_id] = {int(defender): int(val) for defender, val in pairs}
    return matrix


def species_elements(species_id: int) -> Tuple[int, ...]:
    """Return tuple of `Element` IDs for `species_id` (empty tuple if unknown)."""
    if not species_id:
        return ()
    sp = KiboSpecies.instances.get(int(species_id))
    return tuple(sp.element) if (sp is not None and sp.element) else ()


def species_duel_role(species_id: int) -> str:
    """Return primary KiboDuel battle role ('tank'|'melee'|'ranged'|'healer'|'support')."""
    if not species_id:
        return 'melee'
    return KIBO_DUEL_ROLES.get(int(species_id), 'melee')


def element_offense_bp(
    attacker_elements: Sequence[int],
    defender_elements: Sequence[int],
    use_kibo_restraint: bool = True,
) -> float:
    """
    Offensive damage modifier in ‱ when a kibo with `attacker_elements` hits `defender_elements`.
    Dual-element attackers use their best element against the defender's element average.
    """
    atk = [int(e) for e in attacker_elements if int(e) > 0]
    dfn = [int(e) for e in defender_elements if int(e) > 0]
    if not atk or not dfn:
        return 0.0
    matrix = build_element_matrix(use_kibo_restraint=use_kibo_restraint)
    best = None
    for a in atk:
        row = matrix.get(a, {})
        val = sum(row.get(d, 0) for d in dfn) / len(dfn)
        if best is None or val > best:
            best = val
    return float(best or 0.0)


def element_matchup_score(
    attacker_elements: Sequence[int],
    defender_elements: Sequence[int],
    use_kibo_restraint: bool = True,
) -> float:
    """
    Net elemental advantage in ‱: offensive bonus dealt minus offensive bonus taken.
    Positive = favorable counter, negative = unfavorable, 0 = neutral.
    """
    off = element_offense_bp(attacker_elements, defender_elements, use_kibo_restraint=use_kibo_restraint)
    inc = element_offense_bp(defender_elements, attacker_elements, use_kibo_restraint=use_kibo_restraint)
    return off - inc


def element_damage_multiplier(
    attacker_elements: Sequence[int],
    defender_elements: Sequence[int],
    use_kibo_restraint: bool = True,
) -> float:
    """Damage multiplier (e.g. 1.33, 1.0, 0.67) for attacker vs defender."""
    bp = element_offense_bp(attacker_elements, defender_elements, use_kibo_restraint=use_kibo_restraint)
    return max(0.1, 1.0 + bp / BP_SCALE)


def recommended_counter_elements(
    enemy_species_ids: Iterable[int],
    top_k: int = 2,
    use_kibo_restraint: bool = True,
) -> List[Tuple[int, float]]:
    """
    Rank elements 1..9 by cumulative net matchup score against `enemy_species_ids`.
    Returns up to `top_k` positively-scoring elements (or best available if all <= 0).
    """
    enemy_els = [species_elements(sid) for sid in enemy_species_ids]
    enemy_els = [els for els in enemy_els if els]
    if not enemy_els:
        return []
    matrix = build_element_matrix(use_kibo_restraint=use_kibo_restraint)
    scored: List[Tuple[int, float]] = []
    for el_id in sorted(el for el in matrix if el > 0):
        total = sum(
            element_matchup_score((el_id,), def_els, use_kibo_restraint=use_kibo_restraint)
            for def_els in enemy_els
        )
        scored.append((el_id, round(total, 1)))
    scored.sort(key=lambda kv: (-kv[1], kv[0]))
    positive = [pair for pair in scored if pair[1] > 0]
    if positive:
        return positive[:top_k]
    return scored[:top_k]


# ---------------------------------------------------------------------------
# Stage catalog & roster planner (kibo_duel.json + game_events_kibo_duel.json)
# ---------------------------------------------------------------------------

@lru_cache(maxsize=1)
def _builtin_duel_stages() -> Dict[int, DuelStage]:
    return {row[0]: DuelStage(*row) for row in KIBO_DUEL_STAGE_ROWS}


@lru_cache(maxsize=1)
def _builtin_event_duel_stages() -> Dict[int, EventDuelStage]:
    return {row[0]: EventDuelStage(*row) for row in GAME_EVENT_DUEL_ROWS}


def load_duel_stages(table_path: Optional[Union[str, Path]] = None) -> Dict[int, DuelStage]:
    """
    Load all KiboDuel NPC/event stages.
    When `table_path` is omitted, returns the distilled built-in catalog (232 stages from
    `kibo_duel.json`) with zero runtime dependency on AzurPromiliaData.
    """
    if table_path is None:
        return dict(_builtin_duel_stages())
    raw = json.loads(Path(table_path).read_text(encoding='utf-8'))
    texts = raw.get('texts', {}).get('zh-CN', {})
    stages: Dict[int, DuelStage] = {}
    for row in raw.get('rows', ()):
        enemies = tuple(int(tok) for tok in (row.get('enemy') or '').split('|') if tok.isdigit())
        sid = int(row['id'])
        stages[sid] = DuelStage(
            id=sid,
            recommend_level=int(row.get('recommendLevel', 1) or 1),
            enemy_species=enemies,
            kibo_number=int(row.get('KiboNumber', 3) or 3),
            minimum_kibo=int(row.get('minimumKibo', 8) or 8),
            is_auto=bool(row.get('isAuto', False)),
            auto_condition=str(row.get('autoCondition', '') or ''),
            duel_mode=int(row.get('duelMode', 1) or 1),
            stage_type=int(row.get('type', 1) or 1),
            area_type=int(row.get('areaType', 0) or 0),
            area_level=int(row.get('areaLevel', 0) or 0),
            world_spawner_id=int(row.get('worldSpawnerId', 0) or 0),
            name=texts.get(str(row.get('levelName', '')), ''),
        )
    return stages


def load_event_duel_stages(table_path: Optional[Union[str, Path]] = None) -> Dict[int, EventDuelStage]:
    """Load `game_events_kibo_duel` stages (built-in distilled catalog or live JSON file)."""
    if table_path is None:
        return dict(_builtin_event_duel_stages())
    raw = json.loads(Path(table_path).read_text(encoding='utf-8'))
    texts = raw.get('texts', {}).get('zh-CN', {})
    out: Dict[int, EventDuelStage] = {}
    for row in raw.get('rows', ()):
        eid = int(row['id'])
        out[eid] = EventDuelStage(
            id=eid,
            group_id=int(row.get('groupId', 0) or 0),
            prev_id=int(row.get('exId', 0) or 0),
            kibo_duel_id=int(row.get('kiboDuelId', 0) or 0),
            name=texts.get(str(row.get('name', '')), ''),
            desc=texts.get(str(row.get('desc', '')), ''),
        )
    return out


def get_duel_stage(stage_id: int, stages: Optional[Dict[int, DuelStage]] = None) -> Optional[DuelStage]:
    table = stages if stages is not None else _builtin_duel_stages()
    return table.get(int(stage_id))


def find_stages_by_spawner(spawner_id: int, stages: Optional[Dict[int, DuelStage]] = None) -> List[DuelStage]:
    table = stages if stages is not None else _builtin_duel_stages()
    return sorted(
        (s for s in table.values() if s.world_spawner_id == int(spawner_id)),
        key=lambda s: (s.recommend_level, s.id),
    )


def plan_stage_roster(
    stage_or_id: Union[int, DuelStage],
    candidates: Sequence[RosterCandidate],
    team_size: Optional[int] = None,
    max_level_deficit: int = 15,
    stages: Optional[Dict[int, DuelStage]] = None,
) -> RosterPlan:
    """
    Plan the best counter-element duel roster for an NPC/event stage.

    Balances:
    1. Elemental advantage against the stage's enemy species (`Element.kibo_restraint`)
    2. Kibo level margin relative to `stage.recommend_level`
    3. Role diversity (ensuring front-line tank/melee presence plus ranged/support/healer mix)
    4. Rarity tie-breaker
    """
    if isinstance(stage_or_id, DuelStage):
        stage = stage_or_id
    else:
        stage = get_duel_stage(int(stage_or_id), stages=stages)
        if stage is None:
            raise KeyError(f'Unknown KiboDuel stage id: {stage_or_id}')

    limit = max(1, int(team_size or stage.minimum_kibo or 8))
    rec_pairs = recommended_counter_elements(stage.enemy_species, top_k=3)
    rec_elements = tuple(el for el, _ in rec_pairs[:2])
    el_scores = {el: score for el, score in rec_pairs}
    enemy_els = [els for els in stage.enemy_elements if els]

    def base_score(cand: RosterCandidate) -> float:
        c_els = cand.resolved_elements()
        if enemy_els and c_els:
            avg_matchup = sum(element_matchup_score(c_els, e) for e in enemy_els) / len(enemy_els)
        else:
            avg_matchup = 0.0
        # Normalize matchup (~[-6600, +6600]) to ~[-66, +66]
        matchup_pts = avg_matchup / 100.0
        level_margin = cand.level - stage.recommend_level
        # Level weighs strongly when severely underleveled, tapers slightly once overleveled
        level_pts = level_margin * 2.5 if level_margin < 0 else min(level_margin, 25) * 1.4
        rarity_pts = cand.resolved_rarity() * 2.0
        return matchup_pts + level_pts + rarity_pts

    pool = list(candidates)
    selected: List[RosterCandidate] = []
    role_counts: Dict[str, int] = {}

    while pool and len(selected) < limit:
        best_idx = 0
        best_val = -1e18
        for idx, cand in enumerate(pool):
            role = cand.resolved_role()
            score = base_score(cand)
            # Encourage at least 2 frontliners (tank/melee) and 1 healer/support when available
            front_have = role_counts.get('tank', 0) + role_counts.get('melee', 0)
            if front_have < 2 and role in ('tank', 'melee'):
                score += 12.0
            elif role_counts.get('healer', 0) == 0 and role == 'healer':
                score += 8.0
            elif role_counts.get(role, 0) == 0:
                score += 4.0
            elif role_counts.get(role, 0) >= 4:
                score -= 6.0

            if score > best_val:
                best_val = score
                best_idx = idx

        chosen = pool.pop(best_idx)
        selected.append(chosen)
        r = chosen.resolved_role()
        role_counts[r] = role_counts.get(r, 0) + 1

    avg_lv = sum(c.level for c in selected) / len(selected) if selected else 0.0
    deficit = float(stage.recommend_level) - avg_lv
    should_forfeit = False
    reason = ''
    if not selected:
        should_forfeit = True
        reason = 'no_available_kibos'
    elif deficit >= max_level_deficit:
        should_forfeit = True
        reason = f'squad_underleveled (avg={avg_lv:.1f}, rec={stage.recommend_level}, deficit={deficit:.1f})'

    return RosterPlan(
        stage_id=stage.id,
        recommend_level=stage.recommend_level,
        selected=selected,
        recommended_elements=rec_elements,
        element_scores=el_scores,
        average_squad_level=round(avg_lv, 2),
        level_deficit=round(deficit, 2),
        should_forfeit=should_forfeit,
        reason=reason,
    )


# ---------------------------------------------------------------------------
# Real-battle decision helper (KiboDuelAI)
# ---------------------------------------------------------------------------

class KiboDuelAI:
    """
    Stateless-friendly real-battle tactical advisor for KiboDuel.

    Decision hierarchy:
    1. Clean forfeit fallback when enemy power far exceeds squad level or defeat is unavoidable.
    2. Enable in-game Auto Battle if unlocked and not yet active.
    3. Trigger ready off-cooldown kibo / master skills.
    4. Summon the highest-advantage affordable card onto the optimal tactical lane.
    5. Otherwise wait for cost / cooldown recovery.
    """

    def __init__(
        self,
        stage: Optional[DuelStage] = None,
        *,
        max_level_deficit: float = 15.0,
        forfeit_hp_threshold: float = 0.20,
        forfeit_enemy_hp_floor: float = 0.70,
        min_eval_sec: float = 20.0,
        max_battle_sec: float = 240.0,
        prefer_auto_when_unlocked: bool = True,
        lane_points: Optional[Dict[str, Tuple[int, int]]] = None,
    ):
        self.stage = stage
        self.max_level_deficit = float(max_level_deficit)
        self.forfeit_hp_threshold = float(forfeit_hp_threshold)
        self.forfeit_enemy_hp_floor = float(forfeit_enemy_hp_floor)
        self.min_eval_sec = float(min_eval_sec)
        self.max_battle_sec = float(max_battle_sec)
        self.prefer_auto_when_unlocked = bool(prefer_auto_when_unlocked)
        self.lane_points = dict(LANE_DROP_POINTS)
        if lane_points:
            self.lane_points.update(lane_points)
        self._skill_last_used: Dict[int, float] = {}

    def mark_skill_used(self, skill_id: int, now: Optional[float] = None):
        ts = time.monotonic() if now is None else float(now)
        self._skill_last_used[int(skill_id)] = ts

    def should_forfeit(self, state: BattleState) -> Tuple[bool, str]:
        """
        Detect when enemy power far exceeds squad level or the match is unrecoverable,
        so the caller can fall back cleanly to fast-forfeit.
        """
        rec_lv = state.recommend_level or (self.stage.recommend_level if self.stage is not None else 0)
        squad_lv = state.squad_avg_level
        if squad_lv <= 0 and state.hand:
            squad_lv = sum(c.level for c in state.hand) / len(state.hand)

        if rec_lv > 0 and squad_lv > 0:
            deficit = rec_lv - squad_lv
            if deficit >= self.max_level_deficit:
                return True, f'level_deficit ({squad_lv:.1f} vs rec Lv.{rec_lv}, gap {deficit:.1f})'

        # Unwinnable mid-battle collapse
        if state.elapsed_sec >= self.min_eval_sec:
            if (
                state.player_hp_ratio <= self.forfeit_hp_threshold
                and state.enemy_hp_ratio >= self.forfeit_enemy_hp_floor
            ):
                return (
                    True,
                    f'hp_collapse (player={state.player_hp_ratio:.0%}, enemy={state.enemy_hp_ratio:.0%})',
                )
            if not state.hand and not state.allies_on_field and state.enemy_hp_ratio >= 0.50:
                return True, 'no_units_remaining'

        if state.elapsed_sec >= self.max_battle_sec and state.enemy_hp_ratio > 0.60:
            return True, f'battle_timeout_no_progress ({state.elapsed_sec:.0f}s, enemy={state.enemy_hp_ratio:.0%})'

        return False, ''

    def _enemy_element_pool(self, state: BattleState) -> List[Tuple[int, ...]]:
        active = [u.resolved_elements() for u in state.enemies_on_field if u.is_enemy and u.resolved_elements()]
        if active:
            return active
        if self.stage is not None:
            return [els for els in self.stage.enemy_elements if els]
        if state.stage_id:
            stage = get_duel_stage(state.stage_id)
            if stage is not None:
                return [els for els in stage.enemy_elements if els]
        return []

    def score_card(self, card: DuelCard, state: BattleState) -> float:
        """
        Score a playable summon card in hand. Higher = better immediate summon choice.
        """
        score = 0.0
        c_els = card.resolved_elements()
        enemy_els = self._enemy_element_pool(state)
        if c_els and enemy_els:
            avg_bp = sum(element_matchup_score(c_els, e) for e in enemy_els) / len(enemy_els)
            score += avg_bp / 100.0  # ±33..±66 pts

        if card.recommended:
            score += 25.0

        rec_lv = state.recommend_level or (self.stage.recommend_level if self.stage is not None else 0)
        if rec_lv > 0:
            score += max(-30.0, min(30.0, (card.level - rec_lv) * 1.2))
        else:
            score += min(card.level, 100) * 0.3

        role = card.resolved_role()
        ally_front = sum(1 for a in state.allies_on_field if not a.is_enemy and a.lane == 'front')
        ally_low_hp = any(not a.is_enemy and a.hp_ratio < 0.65 for a in state.allies_on_field)
        if ally_front == 0 and role in ('tank', 'melee'):
            score += 18.0
        elif ally_low_hp and role == 'healer':
            score += 20.0
        elif ally_front >= 1 and role in ('ranged', 'support'):
            score += 10.0

        # Mild cost tempo tie-breaker: when board is empty prefer faster deployment
        if state.deployed_count == 0:
            score -= card.cost * 1.5
        else:
            score -= card.cost * 0.5
        return round(score, 3)

    def pick_lane(self, card: DuelCard, state: BattleState) -> Tuple[str, Tuple[int, int]]:
        """
        Choose tactical lane (`front`, `mid`, `back`) and drop point `(x, y)` for `card`.
        """
        role = card.resolved_role()
        lane = ROLE_DEFAULT_LANE.get(role, 'mid')

        # If no ally is holding the front line and we're dropping a support/ranged unit, hold mid
        ally_front = sum(1 for a in state.allies_on_field if not a.is_enemy and a.lane == 'front')
        if lane == 'back' and ally_front == 0 and role != 'healer':
            lane = 'mid'
        # If enemies pushed into backline and we summon a melee/tank, intercept on mid
        enemy_in_back = any(u.is_enemy and u.lane == 'back' for u in state.enemies_on_field)
        if enemy_in_back and role in ('tank', 'melee'):
            lane = 'mid'

        point = self.lane_points.get(lane, LANE_DROP_POINTS['mid'])
        return lane, point

    def pick_skill(self, state: BattleState, now: float) -> Optional[SkillSlot]:
        """Return the highest-priority ready skill whose cooldown has elapsed."""
        ready_skills = []
        for skill in state.skills:
            if not skill.ready:
                continue
            last_used = max(skill.last_used_at, self._skill_last_used.get(skill.skill_id, -1e9))
            if now - last_used < skill.cooldown_sec:
                continue
            ready_skills.append(skill)
        if not ready_skills:
            return None
        ready_skills.sort(key=lambda s: (-s.priority, s.slot_index))
        return ready_skills[0]

    def decide(self, state: BattleState, now: Optional[float] = None) -> BattleDecision:
        """Compute the next tactical action for the current KiboDuel frame."""
        ts = time.monotonic() if now is None else float(now)

        forfeit, reason = self.should_forfeit(state)
        if forfeit:
            return BattleDecision(action='forfeit', reason=reason)

        if self.prefer_auto_when_unlocked and state.auto_unlocked and not state.auto_enabled:
            return BattleDecision(action='enable_auto', reason='auto_battle_unlocked')

        skill = self.pick_skill(state, now=ts)
        if skill is not None:
            return BattleDecision(
                action='cast_skill',
                skill=skill,
                reason=f'skill_{skill.skill_id}_off_cooldown',
            )

        if state.deployed_count < state.max_deployed:
            affordable = [c for c in state.hand if c.ready and c.cost <= state.cost]
            if affordable:
                scored = [(self.score_card(c, state), c) for c in affordable]
                scored.sort(key=lambda pair: (-pair[0], pair[1].cost, pair[1].slot_index))
                best_score, best_card = scored[0]
                lane, point = self.pick_lane(best_card, state)
                return BattleDecision(
                    action='summon',
                    card=best_card,
                    lane=lane,
                    target_point=point,
                    reason=f'summon_{best_card.name or best_card.species_id}_lane_{lane}',
                    score=best_score,
                )

        return BattleDecision(action='wait', reason='waiting_cost_or_field_slot')
