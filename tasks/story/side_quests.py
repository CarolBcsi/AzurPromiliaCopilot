"""
70 Side Quests (长路余音, task.type == 2) prerequisite DAG, exploration/reward value
tagger, and safe step-type classifier for ``StoryQuest``.

Uses APC's existing generated ``Quest`` / ``QuestStep`` / ``QuestTarget`` keywords and
``assets/story/quest/quest_nodes.json`` so the side-quest graph stays 100% synchronized
with APC game data and requires zero runtime access to ``AzurPromiliaData``.

Canonical step types returned by ``classify_objective`` / ``classify_step``:
- ``navigate``          outdoor go-to / follow / chase movement
- ``talk``              NPC dialogue / cutscene / story trigger
- ``interact``          world object investigation, gather, switch, check, kibo skill
- ``time_adjust``       game clock window adjustment (``ClientTriggerTime`` / NPC hours)
- ``deliver``           item hand-in (``TaskSubmitItem`` / ``TaskSubChooseItem``)
- ``cook``              cooking a ``HomeCooking`` dish (``12041|<dish_item>|<count>``)
- ``quest_combat``      field enemy group battle (``TaskEnemiesGroupCreateBattle``)
- ``story_dungeon``     instanced story dungeon clear (``DungeonClear``)
- ``indoor_multifloor`` indoor / no-minimap / multi-floor scene (e.g. 弗利斯领主家 263000)

Additional explicit blocker classifications so ``StoryQuest`` never hangs:
- ``photo``             camera / photography check (``TaskPhotoSceneCheck``, form 15000)
- ``kibo_duel``         KiboDuel match (``50002|<stage>``)
- ``minigame``          mini-game / chest / custom status check (form 16200)
- ``level_gate``        星识等级 requirement gate (form 14700)
- ``homestead_task``    homestead construction / shop / farming / gather-craft condition
- ``unknown``           unrecognized objective form or internal test quest
"""
from __future__ import annotations

import heapq
from dataclasses import dataclass
from functools import lru_cache
from typing import Iterable, Mapping

from tasks.story.craft import cooking_of, have_item
from tasks.story.keywords import Quest, QuestObjective, QuestStep, QuestTarget
from tasks.story.objective import form_name, step_objectives

SIDE_QUEST_TYPE = 2
MAIN_QUEST_TYPE = 1

# Outdoor planes with full world minimap & walk navmesh
OUTDOOR_PLANES = frozenset({100000, 101000, 200000, 701001})
# Known indoor / multi-floor / no-minimap scenes:
# 250000 村长家, 251000 璐璐卡家, 263000 弗利斯领主家, 269000 弗利斯对战场馆
INDOOR_MULTIFLOOR_PLANES = frozenset({250000, 251000, 263000, 269000})

# Canonical step types documented for StoryQuest scheduling
CORE_STEP_TYPES = frozenset({
    'navigate',
    'talk',
    'interact',
    'time_adjust',
    'deliver',
    'cook',
    'quest_combat',
    'story_dungeon',
    'indoor_multifloor',
})

# High-value reward IDs
_GACHA_TICKET_ITEMS = frozenset({501000, 501001, 501002})  # 纯粹忆痕, 璀璨忆痕, 析光忆痕
_RUNE_BOX_ITEMS = frozenset({1520001, 1520002, 1520003, 1520004, 1520005, 1520032, 1520033})
_INTERACT_BUTTONS = frozenset({'调查', '查看', '收集', '采集', '拾取', '开启', '启动', '触碰', '放置', '检查', '阅读'})
_TALK_BUTTONS = frozenset({'交谈', '对话', '询问', '汇报', '打招呼', '商量'})


@dataclass(frozen=True)
class StepClassification:
    """Safe classification of a single quest objective or quest step."""
    step_type: str
    auto_safe: bool
    blocker_reason: str = ''
    plane: int = 0
    underlying_type: str = ''
    form: int = 0
    kind: str = ''
    step_id: int = 0
    details: str = ''


@dataclass(frozen=True)
class SideQuestInfo:
    """Indexed metadata, prerequisite DAG links, reward value, and step safety for one side quest."""
    quest_id: int
    name: str
    prev_side_quests: tuple[int, ...]
    prev_main_quests: tuple[int, ...]
    prev_step_conditions: tuple[tuple[int, int], ...]
    required_level: int
    other_conditions: tuple[str, ...]
    auto_accept: bool
    # Reward / exploration value metrics
    star_exp: int
    premium_currency: int
    gacha_tickets: int
    gold: int
    reward_tags: tuple[str, ...]
    exploration_value: float
    # Step classification summary
    step_count: int
    step_types: tuple[str, ...]
    step_classifications: tuple[StepClassification, ...]
    auto_completable: bool
    blockers: tuple[str, ...]
    planes: tuple[int, ...]
    has_combat: bool
    has_dungeon: bool
    has_indoor: bool
    has_cook: bool
    has_time_adjust: bool


def is_indoor_plane(plane: int) -> bool:
    """Return True if ``plane`` is an indoor / multi-floor / no-minimap scene."""
    if not plane:
        return False
    if plane in INDOOR_MULTIFLOOR_PLANES:
        return True
    if plane in OUTDOOR_PLANES:
        return False
    return 250000 <= plane < 300000


def _objective_plane(objective: QuestObjective) -> int:
    for p in (objective.scene_plane, objective.plane, objective.npc_plane, objective.landing_plane):
        if p:
            return int(p)
    if objective.enemies:
        return int(objective.enemies[0][1])
    return 0


def _step_button_hints(quest: Quest | None, step: QuestStep | None) -> tuple[str, ...]:
    if step is not None:
        return tuple(t.button for t in step.target_keywords if t.button and t.button != '-')
    if quest is not None:
        return ()
    return ()


def _classify_condition_objective(
    objective: QuestObjective,
    plane: int,
) -> StepClassification:
    cond = objective.condition or ''
    prefix = cond.split('|', 1)[0] if cond else ''

    # 12041|<item_id>|<count>: HaveCommonItem (cook if a HomeCooking dish, else gather/craft)
    item_req = have_item(cond)
    if item_req is not None:
        item_id, count = item_req
        recipe = cooking_of(item_id)
        if recipe is not None:
            return StepClassification(
                step_type='cook',
                auto_safe=True,
                blocker_reason='',
                plane=plane,
                underlying_type='cook',
                form=objective.form,
                kind=objective.kind,
                step_id=objective.step,
                details=f'cook:{recipe.cn}x{count}',
            )
        return StepClassification(
            step_type='homestead_task',
            auto_safe=False,
            blocker_reason='gather_or_craft_item',
            plane=plane,
            underlying_type='condition',
            form=objective.form,
            kind=objective.kind,
            step_id=objective.step,
            details=f'have_item:{item_id}x{count}',
        )

    if prefix == '50002':
        return StepClassification(
            step_type='kibo_duel',
            auto_safe=False,
            blocker_reason='kibo_duel',
            plane=plane,
            underlying_type='kibo_duel',
            form=objective.form,
            kind=objective.kind,
            step_id=objective.step,
            details=cond,
        )

    return StepClassification(
        step_type='homestead_task',
        auto_safe=False,
        blocker_reason='homestead_condition',
        plane=plane,
        underlying_type='condition',
        form=objective.form,
        kind=objective.kind,
        step_id=objective.step,
        details=cond,
    )


def classify_objective(
    objective: QuestObjective,
    step: QuestStep | None = None,
    quest: Quest | None = None,
) -> StepClassification:
    """
    Classify a single ``QuestObjective`` into a canonical step type with safety metadata
    so ``StoryQuest`` knows whether it can safely auto-execute or must flag a blocker.
    """
    form = int(objective.form)
    fname = form_name(form)
    kind = objective.kind or ''
    plane = _objective_plane(objective)

    # 1. Explicit hard-blocked forms first
    if form == 15000 or kind == 'TaskPhotoSceneCheck':
        return StepClassification(
            step_type='photo',
            auto_safe=False,
            blocker_reason='photo_minigame',
            plane=plane,
            underlying_type='photo',
            form=form,
            kind=kind,
            step_id=objective.step,
        )
    if form == 14700 or kind == 'Level':
        return StepClassification(
            step_type='level_gate',
            auto_safe=False,
            blocker_reason='level_gate',
            plane=plane,
            underlying_type='level_gate',
            form=form,
            kind=kind,
            step_id=objective.step,
            details=f'level>={objective.level}',
        )
    if form == 14400 or kind == 'DungeonClear' or objective.dungeon > 0:
        return StepClassification(
            step_type='story_dungeon',
            auto_safe=False,
            blocker_reason='story_dungeon',
            plane=plane,
            underlying_type='story_dungeon',
            form=form,
            kind=kind,
            step_id=objective.step,
            details=f'dungeon:{objective.dungeon}',
        )
    if form == 16200 or kind == 'TaskCheckGameStatus':
        return StepClassification(
            step_type='minigame',
            auto_safe=False,
            blocker_reason='minigame',
            plane=plane,
            underlying_type='minigame',
            form=form,
            kind=kind,
            step_id=objective.step,
        )
    if form == 15920 or kind == 'TaskGuidedAchievementFinish':
        return _classify_condition_objective(objective, plane)

    # 2. Time adjustment steps (form 15600 / ClientTriggerTime or explicit NPC time window)
    if form == 15600 or kind == 'ClientTriggerTime':
        return StepClassification(
            step_type='time_adjust',
            auto_safe=True,
            blocker_reason='',
            plane=plane,
            underlying_type='time_adjust',
            form=form,
            kind=kind,
            step_id=objective.step,
            details=f'window:{objective.time}',
        )

    # 3. Determine base semantic type before indoor/multifloor wrapping
    base_type: str
    auto_safe = True
    blocker = ''

    if form == 15400 or kind == 'TaskSubmitItem':
        base_type = 'deliver'
    elif form == 15300 or kind == 'TaskSubChooseItem':
        base_type = 'deliver'
        auto_safe = False
        blocker = 'choose_item'
    elif form == 16000 or kind == 'TaskEnemiesGroupCreateBattle':
        base_type = 'quest_combat'
    elif fname in ('goto', 'follow', 'chase'):
        base_type = 'navigate'
    elif fname in ('interact', 'switch', 'gather', 'check', 'entity'):
        base_type = 'interact'
    elif fname == 'kibo_skill':
        base_type = 'interact'
        auto_safe = False
        blocker = 'kibo_skill'
    elif fname == 'talk' or kind == 'TaskAliveNpcInteractive':
        if form == 16350:
            base_type = 'unknown'
            auto_safe = False
            blocker = 'unknown_form'
        else:
            buttons = _step_button_hints(quest, step)
            if (
                buttons
                and not objective.story
                and all(any(h in b for h in _INTERACT_BUTTONS) for b in buttons)
                and not any(any(t in b for t in _TALK_BUTTONS) for b in buttons)
            ):
                base_type = 'interact'
            else:
                base_type = 'talk'
    elif fname == 'event':
        base_type = 'talk'
    else:
        base_type = 'unknown'
        auto_safe = False
        blocker = f'unknown_form:{form}'

    # 4. Indoor / multi-floor scene check (no outdoor minimap/navmesh -> flag cleanly)
    if is_indoor_plane(plane):
        return StepClassification(
            step_type='indoor_multifloor',
            auto_safe=False,
            blocker_reason=blocker or 'indoor_multifloor',
            plane=plane,
            underlying_type=base_type,
            form=form,
            kind=kind,
            step_id=objective.step,
            details=f'plane:{plane}',
        )

    # 5. If an otherwise outdoor talk/interact has a time window, note it in details
    details = f'window:{objective.time}' if objective.time else ''
    return StepClassification(
        step_type=base_type,
        auto_safe=auto_safe,
        blocker_reason=blocker,
        plane=plane,
        underlying_type=base_type,
        form=form,
        kind=kind,
        step_id=objective.step,
        details=details,
    )


def classify_step(
    quest: Quest,
    step: QuestStep | None,
    target: QuestTarget | None = None,
) -> StepClassification:
    """
    Classify the active ``QuestStep`` / ``QuestTarget`` of a quest using its graph node.
    """
    if not quest.cn:
        return StepClassification(
            step_type='unknown',
            auto_safe=False,
            blocker_reason='unnamed_internal',
            step_id=step.id if step is not None else 0,
        )
    objectives = step_objectives(quest, step, target)
    if not objectives:
        return StepClassification(
            step_type='unknown',
            auto_safe=False,
            blocker_reason='no_objectives',
            step_id=step.id if step is not None else 0,
        )
    return classify_objective(objectives[0], step=step, quest=quest)


def classify_quest_steps(quest: Quest) -> tuple[StepClassification, ...]:
    """Classify every objective in play order across ``quest.graph``."""
    if not quest.cn:
        return (
            StepClassification(
                step_type='unknown',
                auto_safe=False,
                blocker_reason='unnamed_internal',
            ),
        )
    graph = quest.graph
    if graph is None:
        return ()

    step_by_id = {s.id: s for s in quest.step_keywords}
    target_to_step = {
        tid: s for s in quest.step_keywords for tid in s.targets
    }

    out: list[StepClassification] = []
    for node in graph.nodes:
        for obj in node.objectives:
            st = step_by_id.get(obj.step) or target_to_step.get(obj.step)
            out.append(classify_objective(obj, step=st, quest=quest))
    return tuple(out)


def _parse_prerequisites(
    quest: Quest,
    side_ids: set[int],
    main_ids: set[int],
) -> tuple[tuple[int, ...], tuple[int, ...], tuple[tuple[int, int], ...], int, tuple[str, ...]]:
    prev_side: list[int] = []
    prev_main: list[int] = []
    prev_steps: list[tuple[int, int]] = []
    other: list[str] = []
    req_level = int(quest.level or 0)

    def _add_quest_dep(qid: int) -> None:
        if qid == quest.id:
            return
        if qid in side_ids and qid not in prev_side:
            prev_side.append(qid)
        elif qid in main_ids and qid not in prev_main:
            prev_main.append(qid)

    for p in quest.prev:
        _add_quest_dep(int(p))

    for raw_part in (quest.condition or '').split('|'):
        part = raw_part.strip()
        if not part:
            continue
        segs = part.split('#')
        code = segs[0]
        if code == '2007' and len(segs) >= 2 and segs[1].isdigit():
            _add_quest_dep(int(segs[1]))
        elif code == '2004' and len(segs) >= 2 and segs[1].isdigit():
            req_level = max(req_level, int(segs[1]))
        elif code == '12045' and len(segs) >= 3 and segs[1].isdigit() and segs[2].isdigit():
            qid, node_id = int(segs[1]), int(segs[2])
            pair = (qid, node_id)
            if pair not in prev_steps:
                prev_steps.append(pair)
            _add_quest_dep(qid)
        else:
            other.append(part)

    return tuple(prev_side), tuple(prev_main), tuple(prev_steps), req_level, tuple(other)


def _reward_summary(quest: Quest) -> tuple[int, int, int, int, tuple[str, ...], float]:
    star_exp = int(quest.exp or 0)
    premium = 0
    gacha = 0
    gold = 0
    tags: list[str] = []

    def _add_tag(t: str) -> None:
        if t not in tags:
            tags.append(t)

    for table, item_id, amount in quest.rewards:
        amt = int(amount)
        if table == 'currency':
            if item_id == 1:
                premium += amt
                _add_tag('premium')
            elif item_id == 2:
                gold += amt
                _add_tag('gold')
            elif item_id == 10:
                star_exp = max(star_exp, amt)
                _add_tag('exp')
            elif item_id == 705:
                _add_tag('forge_currency')
        elif table == 'common_item':
            if item_id in _GACHA_TICKET_ITEMS:
                gacha += amt
                _add_tag('gacha')
            elif item_id in _RUNE_BOX_ITEMS:
                _add_tag('rune_box')
            elif item_id in (400001, 400002):
                _add_tag('char_exp')
            elif item_id in (402001, 402002):
                _add_tag('kibo_exp')

    if star_exp > 0:
        _add_tag('exp')

    # Exploration value: gacha tickets & premium currency dominate, followed by rune boxes & star exp
    value = (
        gacha * 120.0
        + premium * 1.2
        + (40.0 if 'rune_box' in tags else 0.0)
        + star_exp * 0.05
        + gold * 0.001
    )
    return star_exp, premium, gacha, gold, tuple(tags), round(value, 2)


class SideQuestGraph:
    """
    Complete prerequisite DAG & step-safety index over all 70 ``长路余音`` (type=2) side quests.
    """

    def __init__(self, entries: Mapping[int, SideQuestInfo]):
        self._entries: dict[int, SideQuestInfo] = dict(entries)
        self._children: dict[int, tuple[int, ...]] = {}
        child_map: dict[int, list[int]] = {qid: [] for qid in self._entries}
        for qid, info in self._entries.items():
            for pre in info.prev_side_quests:
                if pre in child_map:
                    child_map[pre].append(qid)
        for qid, kids in child_map.items():
            self._children[qid] = tuple(sorted(kids))

    @property
    def quests(self) -> dict[int, SideQuestInfo]:
        return dict(self._entries)

    def __len__(self) -> int:
        return len(self._entries)

    def get(self, quest_id: int) -> SideQuestInfo | None:
        return self._entries.get(int(quest_id))

    def children_of(self, quest_id: int) -> tuple[int, ...]:
        return self._children.get(int(quest_id), ())

    def topological_order(self) -> tuple[SideQuestInfo, ...]:
        """
        Return all indexed side quests in deterministic topological prerequisite order
        (every ``prev_side_quests`` dependency appears strictly before its dependent),
        breaking ties by auto-completability and exploration value.
        """
        indegree: dict[int, int] = {
            qid: sum(1 for p in info.prev_side_quests if p in self._entries)
            for qid, info in self._entries.items()
        }
        heap: list[tuple[int, float, int, int]] = []
        for qid, deg in indegree.items():
            if deg == 0:
                info = self._entries[qid]
                heapq.heappush(
                    heap,
                    (0 if info.auto_completable else 1, -info.exploration_value, info.required_level, qid),
                )

        ordered: list[SideQuestInfo] = []
        while heap:
            _, _, _, qid = heapq.heappop(heap)
            ordered.append(self._entries[qid])
            for nxt in self._children.get(qid, ()):
                indegree[nxt] -= 1
                if indegree[nxt] == 0:
                    info = self._entries[nxt]
                    heapq.heappush(
                        heap,
                        (0 if info.auto_completable else 1, -info.exploration_value, info.required_level, nxt),
                    )

        if len(ordered) != len(self._entries):
            raise ValueError('Side quest prerequisite graph contains a cycle')
        return tuple(ordered)

    def is_unlocked(
        self,
        quest_id: int,
        completed_quests: Iterable[int],
        player_level: int = 99,
        completed_steps: Iterable[tuple[int, int]] = (),
    ) -> bool:
        """Check whether all main/side quest, step, and 星识等级 prerequisites are met."""
        info = self._entries.get(int(quest_id))
        if info is None:
            return False
        done_q = {int(q) for q in completed_quests}
        if info.quest_id in done_q:
            return False
        if info.required_level > player_level:
            return False
        if any(pre not in done_q for pre in info.prev_side_quests):
            return False
        if any(pre not in done_q for pre in info.prev_main_quests):
            return False
        if info.prev_step_conditions:
            done_s = {(int(q), int(n)) for q, n in completed_steps}
            for qid, node_id in info.prev_step_conditions:
                if qid not in done_q and (qid, node_id) not in done_s:
                    return False
        return True

    def available_quests(
        self,
        completed_quests: Iterable[int],
        player_level: int = 99,
        *,
        completed_steps: Iterable[tuple[int, int]] = (),
        safe_only: bool = False,
        sort_by_value: bool = True,
    ) -> list[SideQuestInfo]:
        """
        Return currently unlocked side quests, optionally restricted to safe auto-completable
        quests and sorted by exploration/reward value (respecting prerequisite order).
        """
        done_q = {int(q) for q in completed_quests}
        done_s = {(int(q), int(n)) for q, n in completed_steps}
        avail = [
            info
            for info in self.topological_order()
            if self.is_unlocked(info.quest_id, done_q, player_level, done_s)
            and (not safe_only or info.auto_completable)
        ]
        if sort_by_value:
            avail.sort(
                key=lambda q: (
                    0 if q.auto_completable else 1,
                    -q.exploration_value,
                    -len(self.children_of(q.quest_id)),
                    q.step_count,
                    q.quest_id,
                )
            )
        return avail

    def safe_auto_quests(self) -> list[SideQuestInfo]:
        """All side quests with zero blocked steps, ordered topologically with highest value first."""
        return [q for q in self.topological_order() if q.auto_completable]

    def blocked_quests(self) -> list[SideQuestInfo]:
        """All side quests containing at least one blocked step."""
        return [q for q in self.topological_order() if not q.auto_completable]


@lru_cache(maxsize=None)
def get_side_quest_graph() -> SideQuestGraph:
    """Build and cache the ``SideQuestGraph`` over all 70 ``type=2`` side quests."""
    side_quests = [q for q in Quest.instances.values() if q.type == SIDE_QUEST_TYPE]
    side_ids = {q.id for q in side_quests}
    main_ids = {q.id for q in Quest.instances.values() if q.type == MAIN_QUEST_TYPE}

    entries: dict[int, SideQuestInfo] = {}
    for q in sorted(side_quests, key=lambda item: item.id):
        prev_side, prev_main, prev_steps, req_level, other_conds = _parse_prerequisites(
            q, side_ids, main_ids
        )
        star_exp, premium, gacha, gold, reward_tags, base_value = _reward_summary(q)
        steps = classify_quest_steps(q)

        step_types = tuple(dict.fromkeys(s.step_type for s in steps))
        blockers = tuple(dict.fromkeys(s.blocker_reason for s in steps if not s.auto_safe and s.blocker_reason))
        planes = tuple(sorted({s.plane for s in steps if s.plane}))

        has_combat = any(s.step_type == 'quest_combat' for s in steps)
        has_dungeon = any(s.step_type == 'story_dungeon' for s in steps)
        has_indoor = any(s.step_type == 'indoor_multifloor' for s in steps)
        has_cook = any(s.step_type == 'cook' for s in steps)
        has_time_adjust = any(
            s.step_type == 'time_adjust' or s.details.startswith('window:') for s in steps
        )

        # Extra tags for quest characteristics
        extra_tags = list(reward_tags)
        if any(s.step_type == 'kibo_duel' for s in steps) and 'kibo_duel' not in extra_tags:
            extra_tags.append('kibo_duel')
        if has_dungeon and 'story_dungeon' not in extra_tags:
            extra_tags.append('story_dungeon')
        if has_indoor and 'indoor_multifloor' not in extra_tags:
            extra_tags.append('indoor_multifloor')

        auto_completable = bool(q.cn) and bool(steps) and all(s.auto_safe for s in steps)
        if not q.cn and 'unnamed_internal' not in blockers:
            blockers = (*blockers, 'unnamed_internal')
        elif not steps and 'empty_graph' not in blockers:
            blockers = (*blockers, 'empty_graph')

        entries[q.id] = SideQuestInfo(
            quest_id=q.id,
            name=q.cn,
            prev_side_quests=prev_side,
            prev_main_quests=prev_main,
            prev_step_conditions=prev_steps,
            required_level=req_level,
            other_conditions=other_conds,
            auto_accept=bool(q.auto_accept),
            star_exp=star_exp,
            premium_currency=premium,
            gacha_tickets=gacha,
            gold=gold,
            reward_tags=tuple(extra_tags),
            exploration_value=base_value,
            step_count=len(steps),
            step_types=step_types,
            step_classifications=steps,
            auto_completable=auto_completable,
            blockers=blockers,
            planes=planes,
            has_combat=has_combat,
            has_dungeon=has_dungeon,
            has_indoor=has_indoor,
            has_cook=has_cook,
            has_time_adjust=has_time_adjust,
        )

    return SideQuestGraph(entries)


def plan_side_quests(
    completed_quests: Iterable[int],
    player_level: int = 99,
    *,
    completed_steps: Iterable[tuple[int, int]] = (),
    safe_only: bool = True,
) -> list[SideQuestInfo]:
    """Convenience wrapper: prioritized available side quests for ``StoryQuest``."""
    return get_side_quest_graph().available_quests(
        completed_quests,
        player_level=player_level,
        completed_steps=completed_steps,
        safe_only=safe_only,
        sort_by_value=True,
    )
