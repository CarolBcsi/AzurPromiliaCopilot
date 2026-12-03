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
