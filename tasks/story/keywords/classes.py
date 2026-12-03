import json
import os
from dataclasses import dataclass
from functools import lru_cache
from typing import ClassVar, Optional, Tuple

from alasio.ext import env

from module.ocr.keyword import Keyword

# Quest graphs of the client, generated next to the keywords (one quest per line)
QUEST_NODES_FILE = 'assets/story/quest/quest_nodes.json'


@dataclass(repr=False, eq=False)
class QuestType(Keyword):
    """
    任务类型 (task_type), e.g. 星之旅谣 (1, MAIN), 长路余音 (2, BRANCH), 旅途 (3, GUIDE), 偕绊任务 (10, COMPANION).
    """
    instances: ClassVar = {}

    # 'MAIN', 'BRANCH', 'GUIDE', 'ACTIVITY', 'MEETING', 'COMPANION'
    english: str
    order: int
    # Colour of the type on the task pages, e.g. '#EFC600'
    color: str
    # Icons in this repo (assets/map/icons/<hash>.webp), '' if none: the type icon (UI/Icon/TaskType), the task list
    # icon, the big-map node and its background, the optional / pending big-map nodes, the main-city optional node,
    # the world HUD interaction icon (UI/Icon/Interact)
    icon_file: str = ''
    task_icon_file: str = ''
    map_icon_file: str = ''
    map_icon_bg_file: str = ''
    optional_map_icon_file: str = ''
    optional_map_icon_bg_file: str = ''
    optional_main_city_icon_file: str = ''
    pending_map_icon_file: str = ''
    pending_map_icon_bg_file: str = ''
    interactive_icon_file: str = ''


@dataclass(repr=False, eq=False)
class Quest(Keyword):
    """
    A quest (game table task), cn is its name: the main story 星之旅谣 (type 1), side quests 长路余音 (type 2) ...
    Main story quests form a chain: each needs the one before it (prev) and some a 星识等级 (level).
    """
    instances: ClassVar = {}

    # QuestType id: 1 星之旅谣, 2 长路余音, 3 旅途, 4 活动任务, 10 偕绊任务, 11 a part of a quest the log does not list
    type: int
    # Tab of the quest log (tabType)
    tab: int
    # Quests to finish first, the CompleteTask (2007#) parts of the accept condition; two for 202001
    prev: Tuple[int, ...]
    # 星识等级 it needs (Level 2004#), 0 for none
    level: int
    # The accept condition as in the table, type#arg parts joined by '|', all required, e.g. '2007#106014|2004#15'
    condition: str
    # What starts it (task_trigger), '' if none, e.g. '12045#106010#185' (a step of 初见新芽山谷)
    trigger: str
    auto_accept: bool
    # 星识经验 of its reward (currency 10) and the whole reward ((table, id, amount), ...)
    exp: int
    rewards: Tuple[tuple, ...]
    # Its steps (QuestStep ids) in play order: the order of the quest graph's nodes (parallel ones together)
    steps: Tuple[int, ...]
    # A part played inside a story dungeon (type 11, e.g. 于百约前祈愿): the dungeon (dungeon_task), the quest whose
    # graph clears that dungeon (DungeonClear) and the QuestStep of that objective; 0 for other quests
    dungeon: int = 0
    parent: int = 0
    parent_step: int = 0

    @property
    def is_main(self) -> bool:
        return self.type == 1

    @property
    def parent_keyword(self) -> Optional['Quest']:
        """The quest a story-dungeon part belongs to, None for other quests"""
        return Quest.instances.get(self.parent)

    @property
    def quest_type(self) -> Optional[QuestType]:
        return QuestType.instances.get(self.type)

    @property
    def step_keywords(self):
        """
        Returns:
            list[QuestStep]: In play order
        """
        return [QuestStep.instances[s] for s in self.steps if s in QuestStep.instances]

    @property
    def target_keywords(self):
        """
        Returns:
            list[QuestTarget]: The HUD lines of its steps, in play order
        """
        return [QuestTarget.instances[t] for s in self.step_keywords for t in s.targets if t in QuestTarget.instances]

    @property
    def graph(self) -> Optional['QuestGraph']:
        """The quest's graph: nodes with objectives and actions, from assets/story/quest/quest_nodes.json"""
        return load_quest_graphs().get(self.id)


@dataclass(repr=False, eq=False)
class QuestStep(Keyword):
    """
    A step of a quest (task_step), cn is its description in the quest log, e.g. 与星脉节点共鸣，大地脉络映照于心。
    """
    instances: ClassVar = {}

    quest: int
    # Node of the step in the quest graph (task_step.nodeId); step conditions name it, CompleteTaskStep
    # 12045#quest#node
    node: int
    # What the step asks, QuestTarget ids
    targets: Tuple[int, ...]
    # Items given when the step is done: the drop id and the drop resolved, ((table, id, min, max), ...)
    reward_drop: int
    reward: Tuple[tuple, ...]
    # Spawners that do not show while the step is open
    mutex_spawners: Tuple[int, ...]

    @property
    def quest_keyword(self) -> Optional[Quest]:
        return Quest.instances.get(self.quest)

    @property
    def target_keywords(self):
        return [QuestTarget.instances[t] for t in self.targets if t in QuestTarget.instances]


@dataclass(repr=False, eq=False)
class QuestTarget(Keyword):
    """
    What a step asks (task_target), cn is the line of the HUD tracker and the quest log, e.g. 调查周围环境
    """
    instances: ClassVar = {}

    step: int
    quest: int
    # Text of the HUD interaction row of the target (btnDesc), e.g. 交谈, 调查; '' or '-' for none
    button: str
    # Text of the hand-in page (deliverText), '' if it is no hand-in
    deliver: str
    # The tracker counts it, e.g. (1/3) (param)
    counted: bool

    @property
    def step_keyword(self) -> Optional[QuestStep]:
        return QuestStep.instances.get(self.step)

    @property
    def quest_keyword(self) -> Optional[Quest]:
        return Quest.instances.get(self.quest)


@dataclass(frozen=True)
class QuestObjective:
    """
    One condition of a graph node, what the player has to do. Positions are world metres (x, y, z).
    """
    # Handler of the condition (common_condition name), e.g. 'TaskAliveNpcInteractive' (talk / interact with a task
    # NPC), 'TaskEnemiesGroupCreateBattle' (defeat an enemy group), 'TaskSubmitItem' (hand in items),
    # 'ClientTriggerTime' (wait for a game time), 'TaskGuidedAchievementFinish' (a task_condition, e.g. a kibo duel),
    # 'DungeonClear', 'TaskCheckGameStatus', 'ClientNpcAction' ...
    kind: str
    # Form of the objective (the payload class of the graph), what the HUD lines of its steps say they are:
    # 15950 talk / investigate, 16100 follow, 16400 go to / enter a place, 16370 chase, 16300 gather / clear,
    # 16000 fight, 15400 hand in, 15600 wait for a game time, 15920 a task_condition, 14400 a dungeon, 14800 an
    # object check, 16200 a mini-game or chest, 16610 / 16650 / 16660 kibo-ability interactions
    form: int = 0
    # QuestStep shown while it is open, 0 if none
    step: int = 0
    # Tracked target of the HUD: MapPlane id, position (the track's own, else the placed position of the tracked
    # object: a quest NPC or an object of the scene), the teleport landing the game suggests (world_borthpos)
    plane: int = 0
    position: tuple = ()
    landing_plane: int = 0
    landing: tuple = ()
    # Scene a go-to objective (form 16400) arrives in (world_city id: 101 弗利斯城邦, 263 the inside of 领主宅邸, 6217
    # a mine cave) and its MapPlane id when it is a world map, 0 if none
    scene: int = 0
    scene_plane: int = 0
    # Task NPC (createNpcId), its unit and position (the objective's NPC data, else the quest's NPC list),
    # interaction range in metres
    npc: int = 0
    unit: int = 0
    npc_plane: int = 0
    npc_position: tuple = ()
    range: int = 0
    # Story played by the interaction, 0 if none
    story: int = 0
    # Enemies of a fight: ((spawner, MapPlane id, (x, y, z)), ...)
    enemies: tuple = ()
    # Items to hand in: ((item, count), ...)
    items: tuple = ()
    # Game-time window (start hour, end hour of the game clock), () if none: of a ClientTriggerTime, and the hours a
    # task NPC can be talked to (the HUD adds 在10点到14点继续); whether it waits for the next day (等到第二天)
    time: tuple = ()
    next_day: bool = False
    # task_condition of a TaskGuidedAchievementFinish, e.g. '50002|3001' (KiboDuelPass), '' if none
    condition: str = ''
    # Level / Quest / dungeon of Level, CompleteTask, TaskDungeonStartTrigger conditions, 0 if none
    level: int = 0
    quest: int = 0
    dungeon: int = 0
    # The path the objective's NPC walks (follow / chase): the world_path_node id its behaviour tree names (world_ai
    # pathId#) and its points ((x, y, z), ...) in walking order; 0 / () if none
    path: int = 0
    path_points: tuple = ()


@dataclass(frozen=True)
class QuestAction:
    """An action of a graph node, before its objectives open or after they are done"""
    # Handler (common_condition name), '' when the graph leaves it out (story actions)
    kind: str
    # Story played (story id), page opened, teleport point used (world_borthpos), 0 / '' if none
    story: int = 0
    page: str = ''
    transfer: int = 0


@dataclass(frozen=True)
class QuestNode:
    """A node of a quest graph"""
    id: int
    # 'start', 'step', 'open' (accept condition), 'end', or the node type number for others
    type: str
    prev: Tuple[int, ...]
    next: Tuple[int, ...]
    objectives: Tuple[QuestObjective, ...]
    before: Tuple[QuestAction, ...]
    after: Tuple[QuestAction, ...]


@dataclass(frozen=True)
class QuestGraph:
    """The client's graph of a quest (Config/Task/ast_task_client_<quest>.bin)"""
    quest: int
    root: int
    end: int
    # Nodes in play order: from the root, parallel nodes together, then the nodes the root does not reach
    nodes: Tuple[QuestNode, ...]

    def node(self, ident) -> Optional[QuestNode]:
        for node in self.nodes:
            if node.id == ident:
                return node
        return None

    def node_of_step(self, step) -> Optional[QuestNode]:
        """The node whose objectives show this QuestStep id"""
        for node in self.nodes:
            if any(o.step == step for o in node.objectives):
                return node
        return None


def _tuple(value):
    return tuple(_tuple(v) for v in value) if isinstance(value, list) else value


def _graph(row):
    nodes = []
    for n in row['nodes']:
        objectives = tuple(QuestObjective(**{k: _tuple(v) for k, v in o.items()}) for o in n.get('objectives', ()))
        before = tuple(QuestAction(**a) for a in n.get('before', ()))
        after = tuple(QuestAction(**a) for a in n.get('after', ()))
        nodes.append(QuestNode(id=n['id'], type=n['type'], prev=tuple(n['prev']), next=tuple(n['next']),
                               objectives=objectives, before=before, after=after))
    return QuestGraph(quest=row['quest'], root=row['root'], end=row['end'], nodes=tuple(nodes))


@lru_cache(maxsize=None)
def load_quest_graphs():
    """
    Returns:
        dict[int, QuestGraph]: Quest id to its graph, cached
    """
    path = os.path.join(str(env.PROJECT_ROOT), QUEST_NODES_FILE)
    with open(path, encoding='utf-8') as f:
        data = json.load(f)
    return {row['quest']: _graph(row) for row in data['quests']}
