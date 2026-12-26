from dataclasses import dataclass

from tasks.story.objective import APPROACH_RANGE, FIGHT_RADIUS, TALK_RADIUS, form_name, objective_goal


@dataclass(frozen=True)
class Objective:
    """The fields of QuestObjective (tasks/story/keywords) that the goal reads"""
    kind: str = ''
    form: int = 0
    step: int = 0
    plane: int = 0
    position: tuple = ()
    landing_plane: int = 0
    landing: tuple = ()
    npc: int = 0
    unit: int = 0
    npc_plane: int = 0
    npc_position: tuple = ()
    range: int = 0
    enemies: tuple = ()


class TestGoal:
    def test_find_the_camp(self):
        # 美食更胜言语 1601 寻找可疑的营地: NPC unit 600622, done within 30 m
        o = Objective('TaskAliveNpcInteractive', 15950, 1601, plane=100000, landing_plane=100000,
                      landing=(-384.18, 164.72, -60.42), npc=106016002, unit=600622, npc_plane=100000,
                      npc_position=(-405.09, 148.1, 141.81), range=30)
        goal = objective_goal(o)
        assert goal.kind == 'npc'
        assert goal.plane == 100000
        assert goal.position == (-405.09, 141.81)
        assert goal.radius == 15
        assert 30 >= APPROACH_RANGE

    def test_talk(self):
        # 1602 观察扎营者: talk within 5 m
        o = Objective('TaskAliveNpcInteractive', 15950, 1602, npc_plane=100000,
                      npc_position=(-425.42, 147.78, 110.76), range=5, landing_plane=100000,
                      landing=(-384.18, 164.72, -60.42))
        goal = objective_goal(o)
        assert (goal.kind, goal.radius) == ('npc', TALK_RADIUS)

    def test_fight(self):
        # 1603 击败凶兽（0/3）: the group's spawner position
        o = Objective('TaskEnemiesGroupCreateBattle', 16000, 1603, plane=100000, landing_plane=100000,
                      landing=(-384.18, 164.72, -60.42), enemies=((99010, 100000, (-430.81, 149.43, 81.98)),))
        goal = objective_goal(o)
        assert goal.kind == 'enemies'
        assert goal.position == (-430.81, 81.98)
        assert goal.radius == FIGHT_RADIUS
        assert form_name(o.form) == 'fight'

    def test_landing_only(self):
        # 1609 返回璐璐卡家: enter the house, only the game's landing in 夏露露村 is known
        o = Objective('TaskAliveNpcInteractive', 16400, 1609, plane=200000, landing_plane=200000,
                      landing=(5.6, 15.35, 63.52))
        goal = objective_goal(o)
        assert (goal.kind, goal.plane, goal.position) == ('landing', 200000, (5.6, 63.52))
        assert form_name(o.form) == 'goto'

    def test_tracked_target(self):
        o = Objective('TaskCheckGameStatus', 16200, plane=100000, position=(1.0, 2.0, 3.0), landing_plane=100000,
                      landing=(9.0, 9.0, 9.0))
        assert objective_goal(o).kind == 'target'
        assert objective_goal(o).position == (1.0, 3.0)
        assert form_name(o.form) == 'minigame'

    def test_nowhere(self):
        assert objective_goal(Objective('ClientTriggerTime', 15600)) is None
        assert form_name(12345) == 'unknown'


class TestGraph:
    """The client's quest graph (tasks/story/keywords, assets/story/quest/quest_nodes.json)"""

    def test_find_the_camp(self):
        from tasks.story.keywords import Quest, QuestStep
        from tasks.story.objective import step_objectives
        quest, step = Quest.find(106016), QuestStep.find(1601)
        objectives = step_objectives(quest, step)
        assert objectives[0].step == 1601
        goal = objective_goal(objectives[0])
        # The tracked target is the NPC's placed position, done within 30 m
        assert (goal.kind, goal.plane) == ('target', 100000)
        assert goal.position == (-405.09, 141.81)
        assert goal.radius == 15
        assert objectives[0].time == (10, 14)

    def test_fight_and_village(self):
        from tasks.story.keywords import Quest, QuestStep
        from tasks.story.objective import step_objectives
        quest = Quest.find(106016)
        fight = objective_goal(step_objectives(quest, QuestStep.find(1603))[0])
        assert fight.kind == 'enemies'
        assert fight.position == (-430.81, 81.98)
        # 返回璐璐卡家, in 夏露露村: the door of the house, the step is done in the scene of the house (251)
        objective = step_objectives(quest, QuestStep.find(1609))[0]
        house = objective_goal(objective)
        assert (house.kind, house.plane, house.position) == ('target', 200000, (97.68, -69.61))
        assert (objective.scene, objective.scene_plane) == (251, 251000)
        # 寻找缇缇与诺诺: the quest NPC placed in the village
        npc = objective_goal(step_objectives(quest, QuestStep.find(1613))[0])
        assert (npc.plane, npc.position, npc.radius) == (200000, (-2.12, -6.55), 2.5)


class TestCraft:
    def test_dish(self):
        from tasks.story.craft import cooking_of, have_item
        # 美食更胜言语 1612 制作普通惊奇爆谷 and 1617 制作星临者素肉丸 x5, task_conditions of the graph
        assert have_item('12041|9000301|1') == (9000301, 1)
        assert have_item('12041|9004201|5') == (9004201, 5)
        assert have_item('50002|3001') is None, 'a kibo duel is no dish'
        assert have_item('') is None
        assert cooking_of(9000301).cn == '惊奇爆谷'
        assert cooking_of(9004201).cn == '星临者素肉丸'
        assert cooking_of(123) is None


class TestStepTargets:
    def test_dishes(self):
        # 美食更胜言语 1612 shows three dishes, the graph's objective names the target 16120 (普通惊奇爆谷)
        from tasks.story.keywords import Quest, QuestStep, QuestTarget
        from tasks.story.objective import step_objectives
        quest, step = Quest.find(106016), QuestStep.find(1612)
        objectives = step_objectives(quest, step, QuestTarget.find(16120))
        assert objectives and objectives[0].step == 16120
        assert objectives[0].condition == '12041|9000301|1'
        assert step_objectives(quest, step) == objectives


class TestFollow:
    def test_follow_miti(self):
        # 美食更胜言语 1621 跟随米蒂: 米蒂 walks path 100100 from (601.9, -245.7) to (564.6, -288.8); the next step
        # 与法兰塔交谈 is at (575.9, -297.0), where the walk behind her ends
        from tasks.story.keywords import Quest, QuestStep
        from tasks.story.objective import next_goal
        goal = next_goal(Quest.find(106016), QuestStep.find(1621))
        assert goal.position == (575.94, -297.02)
        assert goal.plane == 100000


def test_follow_along_path():
    # Following an NPC up the stairs of 弗利斯城 (live 12-04): where it is on its path is where the marker's distance
    # puts it, from where it was on, and the walk goes to a few metres behind it
    from tasks.story.story import follow_point, path_densify
    path = path_densify([(0., 0.), (3., 0.)])
    assert path == [(0., 0.), (1., 0.), (2., 0.), (3., 0.)]
    line = path_densify([(0., 0.), (30., 0.)])
    assert len(line) == 31
    assert follow_point(line, (0., 0.), 5.) == 3, 'the first point within the slack'
    assert follow_point(line, (0., 0.), 5., start=10) == 10, 'never back: the best fit from where it was'
    # A path that comes back past the player: the first fit along it
    loop = path_densify([(10., 0.), (20., 0.), (20., 10.), (0., 10.)])
    assert loop[follow_point(loop, (0., 0.), 10.)] == (10., 0.)
    assert follow_point(loop, (0., 0.), 10., start=5) > 30


def test_story_dungeon_entrance():
    # 进入灯炭矿场 (鬼魂沉没于此 10201907, dungeon 10059): the 传送 door into the mine (scene 266), 90 m under the
    # cliff over it (the goal keeps its height for nav's layer-aware walks)
    import pytest

    from tasks.story.keywords import Quest, QuestTarget
    from tasks.story.objective import step_door, step_objectives
    quest, target = Quest.find(102019), QuestTarget.find(10201907)
    objective = step_objectives(quest, target.step_keyword, target)[0]
    assert form_name(objective.form) == 'dungeon'
    door = step_door(objective)
    assert door is not None and door.action == '传送' and door.arrival_scene == 266
    goal = objective_goal(objective)
    assert goal.height == pytest.approx(208.66)
    # Inside: the forms of the dungeon's parts are named, done by their rows like talks
    assert [form_name(f) for f in (16660, 16650, 16610, 14100)] == ['interact', 'switch', 'kibo_skill', 'event']
    # A talk elsewhere has no door
    talk = step_objectives(quest, QuestTarget.find(10201906).step_keyword, QuestTarget.find(10201906))[0]
    assert step_door(talk) is None


def test_follow_npc_that_waits(monkeypatch):
    # It walks on once she is within its few metres. A few metres behind it she stood 5 m off for two minutes (JP live
    # 12-26): seen at the same place again, the walk goes to it
    from types import SimpleNamespace

    from module.config.config import Config
    from tasks.story import story
    from tasks.story.keywords import QuestTarget
    from tasks.story.tracker import QuestState
    target = QuestTarget.find(32200802)
    state = QuestState(quest=target.quest_keyword, target=target, text=target.cn)
    main = story.StoryQuest(Config('template'), device=SimpleNamespace(screenshot=lambda: None, image=None))
    walked, looks = [], [15, 15, 18]
    main.story_tracker = lambda: state if looks else None
    main.is_in_main = lambda: True
    main.story_minimap_target = lambda plane, marker: None
    main.world_locate = lambda timeout=None: (SimpleNamespace(id=100000), (0., 0.))
    main.world_goto = lambda plane, position, threshold: walked.append(position[0])
    monkeypatch.setattr(story, 'load_walk', lambda plane: plane)
    monkeypatch.setattr(story, 'quest_marker',
                        lambda image, kind: SimpleNamespace(distance=looks.pop(0), held=False, bearing=0.))
    # A second for each look
    now = iter(range(1000, 2000))
    monkeypatch.setattr(story.time, 'time', lambda: next(now))
    main.story_follow(state, SimpleNamespace(path_points=[(0., 0., 0.), (40., 0., 0.)], plane=100000))
    along = 15 - int(story.FOLLOW_SLACK)
    assert walked == [along - story.FOLLOW_BEHIND, along, along + 3 - story.FOLLOW_BEHIND]
