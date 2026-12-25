"""
How far the main story is, as the conditions of the game ask it: a quest done (CompleteTask 2007#quest), a step of a
quest done (CompleteTaskStep 12045#quest#node). The main quests are one chain (Quest.prev); where the tracker stands is
the open step, so every quest before it in the chain is done, every quest after it is not, and in its own quest every
node before the open one in the graph's play order is done. A part of a story dungeon (type 11) stands where its
parent quest clears the dungeon (Quest.parent, parent_step).

    done = story_done(state)               # condition str -> True / False / None (unknown)
    closed_gates(100000, done)             # the walls still up for this account (tasks/map/keywords WorldGate)
"""
from dataclasses import asdict
from functools import lru_cache

from alasio.logger import logger

from tasks.story.keywords import Quest, QuestStep

# The first quest of the main story, the chain follows Quest.prev from it
FIRST_QUEST = 106001


@lru_cache(maxsize=None)
def main_chain():
    """
    Returns:
        tuple[int, ...]: Main quests (type 1) in story order, from 星轨起始之迹 on
    """
    following = {}
    for quest in Quest.instances.values():
        if quest.is_main:
            for prev in quest.prev:
                following.setdefault(prev, quest.id)
    chain = [FIRST_QUEST]
    while chain[-1] in following and following[chain[-1]] not in chain:
        chain.append(following[chain[-1]])
    return tuple(chain)


def node_order(quest):
    """
    Returns:
        dict[int, int]: Graph node id -> its place in the play order
    """
    graph = quest.graph
    if graph is None:
        return {}
    return {node.id: index for index, node in enumerate(graph.nodes)}


def open_node(quest, step):
    """
    Returns:
        int | None: The graph node of the step, None if the graph does not show it
    """
    if quest.graph is None or step is None:
        return None
    for ident in [step.id, *step.targets]:
        node = quest.graph.node_of_step(ident)
        if node is not None:
            return node.id
    return None


def _story_done_at(current, order=None, node=None):
    chain = main_chain()

    def done(condition):
        parts = (condition or '').split('#')
        if len(parts) < 2 or not parts[1].isdigit() or int(parts[1]) not in chain:
            return None
        index = chain.index(int(parts[1]))
        if parts[0] == '2007':
            return index < current
        if parts[0] == '12045' and len(parts) >= 3 and parts[2].isdigit():
            if index != current:
                return index < current
            if node is None or not order or int(parts[2]) not in order:
                return None
            return order[int(parts[2])] < order[node]
        return None

    return done


def _state_quest_step(state):
    chain = main_chain()
    quest, step = state.quest, state.step
    if quest.id not in chain and quest.parent:
        # Inside a story dungeon: the parent quest stands at the step that clears it
        quest, step = Quest.instances.get(quest.parent), QuestStep.instances.get(quest.parent_step)
    if quest is None or quest.id not in chain:
        return None, None
    return quest, step


def story_done(state):
    """
    Args:
        state (QuestState): Where the main story stands: a main quest (type 1) or a part of a story dungeon, and its
            open step

    Returns:
        callable: condition str -> True (met), False (not met), None (cannot tell: another kind of condition, a quest
            outside the main chain, a node the graph does not order), as WorldGate.is_up takes it
    """
    quest, step = _state_quest_step(state)
    if quest is None:
        return lambda condition: None
    current = main_chain().index(quest.id)
    return _story_done_at(current, order=node_order(quest), node=open_node(quest, step))


def story_done_all():
    """
    Returns:
        callable: condition str -> True for every quest and step in the released main_chain(), None for everything else
            (e.g. quests added in later updates, side quests, unknown condition types)
    """
    return _story_done_at(len(main_chain()))


@lru_cache(maxsize=None)
def _plane_first_index():
    """
    Returns:
        dict[int, int]: MapPlane id -> earliest index in main_chain() whose objectives reach that plane
    """
    first = {}
    for index, quest_id in enumerate(main_chain()):
        graph = Quest.instances[quest_id].graph
        if graph is None:
            continue
        for graph_node in graph.nodes:
            for obj in graph_node.objectives:
                for plane in (obj.plane, obj.landing_plane, obj.scene_plane, obj.npc_plane):
                    if plane and plane not in first:
                        first[plane] = index
    return first


@lru_cache(maxsize=None)
def _air_wall_teleport_proofs():
    """
    Returns:
        dict[int, tuple[tuple[str, tuple], ...]]: Non-gate Teleport id -> ((gate.disappear, gate.opens_at), ...) for
            blocking air walls (not buff zones) that start up and cover that teleport. An activated teleport inside
            such a wall proves that the wall's disappear condition has already been met.
    """
    from tasks.map.keywords import Teleport, WorldGate
    proofs = {}
    for gate in WorldGate.instances.values():
        if gate.kind != 'air_wall' or not gate.closes_ground or gate.appear or not gate.disappear:
            continue
        for tp in Teleport.instances.values():
            if tp.plane_id == gate.plane_id and not tp.is_gate and tp.position and gate.covers(*tp.position):
                proofs.setdefault(tp.id, []).append((gate.disappear, gate.opens_at))
    return {tid: tuple(items) for tid, items in proofs.items()}


def _teleport_story_bounds(config):
    """
    Infer a monotone lower bound on main-story progress from permanently activated teleports in
    config/<config name>.teleports.json.

    An activated teleport on a later world plane (e.g. 弗利斯城邦 101000) proves every main quest strictly before the
    first quest on that plane is done; an activated teleport inside an air wall proves that wall is already down.

    Returns:
        tuple[int, set[str], dict[int, set[int]]]: (floor_index, proved_conditions, proved_steps)
    """
    from module.config.config_file import ConfigFile
    file = ConfigFile(config, 'teleports')
    if not file.exists():
        return 0, set(), {}
    activated_raw = file.load().get('activated', ())
    if not activated_raw:
        return 0, set(), {}

    from tasks.map.keywords import Teleport
    chain = main_chain()
    plane_first = _plane_first_index()
    wall_proofs = _air_wall_teleport_proofs()

    floor_index = 0
    proved_conditions = set()
    proved_steps = {}
    for raw_id in activated_raw:
        try:
            tid = int(raw_id)
        except (TypeError, ValueError):
            continue
        tp = Teleport.instances.get(tid)
        if tp is None or tp.is_gate:
            continue
        floor_index = max(floor_index, plane_first.get(tp.plane_id, 0))
        for disappear, opens_at in wall_proofs.get(tid, ()):
            proved_conditions.add(disappear)
            if opens_at and opens_at[0] in chain:
                qid, step_node = opens_at
                floor_index = max(floor_index, chain.index(qid))
                if step_node:
                    proved_steps.setdefault(qid, set()).add(step_node)
    return floor_index, proved_conditions, proved_steps


def _floor_done(floor_index, proved_conditions, proved_steps):
    """
    Monotone lower-bound condition evaluator: returns True when provably met, None otherwise (never False).
    """
    chain = main_chain()

    def done(condition):
        if condition in proved_conditions:
            return True
        parts = (condition or '').split('#')
        if len(parts) < 2 or not parts[1].isdigit() or int(parts[1]) not in chain:
            return None
        qid = int(parts[1])
        index = chain.index(qid)
        if parts[0] == '2007':
            return True if index < floor_index else None
        if parts[0] == '12045' and len(parts) >= 3 and parts[2].isdigit():
            if index < floor_index:
                return True
            if qid in proved_steps:
                order = node_order(Quest.instances[qid])
                target_node = int(parts[2])
                if target_node in order:
                    max_proved = max((order[n] for n in proved_steps[qid] if n in order), default=-1)
                    if order[target_node] <= max_proved:
                        return True
        return None

    return done


# config/<config name>.story.json: the main story's open step as StoryQuest read it last, for what asks how far the
# story is while the HUD is not on screen (the world gates of a walk's plan)
STORY_FILE = 'story'


def story_save(config, state):
    """
    Keep where the main story stands.

    Args:
        config (Config | str):
        state (QuestState):
    """
    from module.config.config_file import ConfigFile
    file = ConfigFile(config, STORY_FILE)
    data = file.load() if file.exists() else {}
    data.pop('completed', None)
    data.update({
        'quest': state.quest.id,
        'target': state.target.id if state.target is not None else 0,
    })
    file.save(data)


def story_save_completed(config):
    """
    Record that all released main story quests are completed (星之旅谣 shows 敬请期待).

    Args:
        config (Config | str):
    """
    from module.config.config_file import ConfigFile
    file = ConfigFile(config, STORY_FILE)
    data = file.load() if file.exists() else {}
    data.pop('quest', None)
    data.pop('target', None)
    data['completed'] = True
    file.save(data)


def story_completed(config):
    """
    Returns:
        bool: True if StoryQuest recorded that all released main quests are done
    """
    from module.config.config_file import ConfigFile
    file = ConfigFile(config, STORY_FILE)
    if not file.exists():
        return False
    return bool(file.load().get('completed'))


def parked_load(config):
    """
    Returns:
        ParkedStep | None: The step last tried without success, parked or with tries left; None if there is none
    """
    from module.config.config_file import ConfigFile
    from tasks.story.parking import ParkedStep
    file = ConfigFile(config, STORY_FILE)
    data = file.load().get('parked') if file.exists() else None
    if not isinstance(data, dict):
        return None
    try:
        return ParkedStep(**data)
    except TypeError as e:
        logger.warning(f'Parked step not readable, forgotten: {e}')
        return None


def parked_save(config, parked):
    """
    Args:
        config (Config | str):
        parked (ParkedStep | None): None to forget the one kept
    """
    from module.config.config_file import ConfigFile
    file = ConfigFile(config, STORY_FILE)
    data = file.load() if file.exists() else {}
    if parked is None:
        if data.pop('parked', None) is None:
            return
    else:
        data['parked'] = asdict(parked)
    file.save(data)


def story_load(config):
    """
    Returns:
        QuestState | None: Where the main story stood when StoryQuest read it last, None if it never did
    """
    from module.config.config_file import ConfigFile
    from tasks.story.keywords import QuestTarget
    from tasks.story.tracker import QuestState
    file = ConfigFile(config, STORY_FILE)
    if not file.exists():
        return None
    data = file.load()
    quest = Quest.instances.get(data.get('quest'))
    if quest is None:
        return None
    return QuestState(quest=quest, target=QuestTarget.instances.get(data.get('target')))


def story_condition(config):
    """
    The conditions of the game as the saved story and activated teleports answer them, built once: one call per plan,
    the callable for all the conditions of it (MapControl.nav_condition, WorldGate.is_up).

    Returns:
        callable: condition str -> True / False / None; always None if neither StoryQuest nor activated teleports prove
            any progress
    """
    if story_completed(config):
        return story_done_all()

    state = story_load(config)
    floor_index, proved_conditions, proved_steps = _teleport_story_bounds(config)
    has_floor = bool(floor_index or proved_conditions or proved_steps)
    floor = _floor_done(floor_index, proved_conditions, proved_steps) if has_floor else None

    explicit = None
    if state is not None:
        quest, _ = _state_quest_step(state)
        current = main_chain().index(quest.id) if quest is not None else None
        # Ignore a stale saved quest that lags behind the account's activated teleports so it cannot assert False for
        # later appear-conditions
        if current is None or current >= floor_index:
            explicit = story_done(state)

    if explicit is None and floor is None:
        return lambda condition: None
    if floor is None:
        return explicit
    if explicit is None:
        return floor

    def done(condition):
        if floor(condition) is True:
            return True
        return explicit(condition)

    return done
