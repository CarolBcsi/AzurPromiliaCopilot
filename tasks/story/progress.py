"""
How far the main story is, as the conditions of the game ask it: a quest done (CompleteTask 2007#quest), a step of a
quest done (CompleteTaskStep 12045#quest#node). The main quests are one chain (Quest.prev); where the tracker stands is
the open step, so every quest before it in the chain is done, and in its own quest every node before the open one in
the graph's play order.

    done = story_done(state)               # condition str -> bool
    closed_gates(100000, done)             # the walls still up for this account (tasks/map/keywords WorldGate)
"""
from functools import lru_cache

from tasks.story.keywords import Quest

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


def story_done(state):
    """
    Args:
        state (QuestState): Where the main story stands, a main quest (type 1) and its open step

    Returns:
        callable: condition str -> bool, for CompleteTask and CompleteTaskStep of the main story; False for anything
            else (a condition it cannot tell is taken as not met)
    """
    chain = main_chain()
    quest = state.quest
    if quest.id not in chain:
        return lambda condition: False
    current = chain.index(quest.id)
    order = node_order(quest)
    node = None
    if quest.graph is not None and state.step is not None:
        found = quest.graph.node_of_step(state.step.id)
        node = found.id if found is not None else None

    def done(condition):
        parts = (condition or '').split('#')
        if len(parts) < 2 or not parts[1].isdigit():
            return False
        ident = int(parts[1])
        if parts[0] == '2007':
            return ident in chain and chain.index(ident) < current
        if parts[0] == '12045' and len(parts) >= 3 and parts[2].isdigit():
            if ident in chain and chain.index(ident) < current:
                return True
            if ident == quest.id and node is not None and int(parts[2]) in order:
                return order[int(parts[2])] < order[node]
        return False

    return done
