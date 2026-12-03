from tasks.map.keywords import MapRegion, Teleport, WorldGate, closed_gates
from tasks.story.keywords import Quest, QuestStep, QuestTarget
from tasks.story.objective import step_objectives
from tasks.story.progress import main_chain, story_done
from tasks.story.tracker import QuestState


def state(quest, step):
    step = QuestStep.find(step)
    return QuestState(quest=Quest.find(quest), target=QuestTarget.find(step.targets[0]), text='')


class TestProgress:
    def test_chain(self):
        chain = main_chain()
        assert len(chain) == 26
        assert chain[0] == 106001 and chain[-1] == 102035
        assert chain.index(106016) < chain.index(107016) < chain.index(108016) < chain.index(106017)

    def test_done(self):
        done = story_done(state(106016, 1620))
        assert done('2007#106015')
        assert not done('2007#106016'), 'the quest being done'
        assert done('12045#106016#15'), 'an earlier node of the quest'
        assert not done('12045#106016#36'), 'a later node'
        assert not done('12045#106019#4')
        assert not done('13044#1'), 'other conditions are not told'

    def test_gate(self):
        # The storm wall before 迹影崖谷 (露米: 那边看起来很不妙) stands until 歧路分途 node 4
        gate = WorldGate.find(200943)
        assert gate.regions == (100005,)
        early = story_done(state(106016, 1601))
        assert gate in closed_gates(100000, early)
        late = story_done(state(106020, 2001))
        assert gate not in closed_gates(100000, late)
        # 迹影崖谷·星脉节点 is behind it, 倚风林地·星脉节点 is not
        assert MapRegion.at(100000, *Teleport.find(1000005).position).id == 100005
        assert gate.covers(*Teleport.find(1000005).position)
        assert not gate.covers(*Teleport.find(1000002).position)


class TestFollowPath:
    def test_miti(self):
        # 跟随米蒂: 米蒂's tree walks path 100100 from the tracked point
        quest = Quest.find(106016)
        objective = step_objectives(quest, QuestStep.find(1621))[0]
        assert objective.path == 100100
        assert len(objective.path_points) >= 2
        assert objective.path_points[0][0] == 601.85
