import pytest
from alasio.testing.screenshot import image

from module.config.config import Config
from tasks.map.keywords import MapRegion, Teleport, WorldGate, closed_gates
from tasks.story.keywords import Quest, QuestStep, QuestTarget
from tasks.story.objective import step_objectives
from tasks.story.progress import main_chain, story_done
from tasks.story.story import StoryQuest
from tasks.story.tracker import QuestState
from tests.sim import SimDevice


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
        assert done('2007#106015') is True
        assert done('2007#106016') is False, 'the quest being done'
        assert done('12045#106016#15') is True, 'an earlier node of the quest'
        assert done('12045#106016#36') is False, 'a later node'
        assert done('12045#106019#4') is False, 'a later quest'
        # What it cannot tell is unknown, not "not met": a gate it decides stays up
        assert done('13044#1') is None
        assert done('2007#206047') is None, 'a side quest'
        assert done('12045#106016#999') is None, 'a node the graph does not have'

    def test_story_part(self):
        # Inside the story dungeon 10067 (于百约前祈愿 500017) the story stands at 曾忘却的真相 step 1821
        done = story_done(state(500017, 10004201))
        assert done('2007#106027') is True
        assert done('2007#106018') is False
        assert done('12045#106019#4') is False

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


class TestRecord:
    def test_save_load(self, tmp_path, monkeypatch):
        from module.config import config_file
        from tasks.story.progress import story_condition, story_load, story_save
        real = config_file.ConfigFile

        def config_file_tmp(config, name, version=1, folder=None):
            return real(config, name, version=version, folder=str(tmp_path))

        monkeypatch.setattr(config_file, 'ConfigFile', config_file_tmp)
        assert story_load('test') is None
        assert story_condition('test')('12045#106019#4') is None, 'never read: unknown'
        story_save('test', state(106016, 1620))
        loaded = story_load('test')
        assert loaded.quest == Quest.find(106016)
        assert loaded.target == QuestTarget.find(1620)
        done = story_condition('test')
        assert done('12045#106019#4') is False
        assert done('2007#106015') is True

    @image('base/world_day.webp')
    def test_nav_condition(self, main: StoryQuest, tmp_path, monkeypatch):
        # The walks' world gates answer from the saved story (MapControl.nav_condition), the new step once saved
        from module.config import config_file
        from tasks.story.progress import story_save
        real = config_file.ConfigFile

        def config_file_tmp(config, name, version=1, folder=None):
            return real(config, name, version=version, folder=str(tmp_path))

        monkeypatch.setattr(config_file, 'ConfigFile', config_file_tmp)
        storm = WorldGate.instances[200943]
        assert main.nav_condition('12045#106019#4') is None, 'never read: unknown'
        assert storm in main.nav_gates_closed(100000)
        story_save(main.config, state(106016, 1620))
        main.story_tracker = lambda: state(102015, 10201503)
        main.journal_main = lambda: None
        assert main.story_state().quest.id == 102015
        assert main.nav_condition('12045#106019#4') is True
        assert storm not in main.nav_gates_closed(100000)

    def test_completed_story_opens_released_gates_only(self, tmp_path, monkeypatch):
        from module.config import config_file
        from tasks.story.progress import story_completed, story_condition, story_load, story_save, story_save_completed
        real = config_file.ConfigFile

        def config_file_tmp(config, name, version=1, folder=None):
            return real(config, name, version=version, folder=str(tmp_path))

        monkeypatch.setattr(config_file, 'ConfigFile', config_file_tmp)
        story_save_completed('test')
        assert story_completed('test') == len(main_chain())
        assert story_load('test') is None

        done = story_condition('test')
        assert done('12045#106019#4') is True
        assert done('12045#106020#11') is True
        assert done('12045#102035#24') is True
        assert done('12045#110209#12') is None, 'unreleased quest stays unknown'

        # All quest-cleared New Sprout Valley gates open; permanent wall and post-102035 airship wall remain closed
        closed_100 = {g.id for g in closed_gates(100000, done)}
        assert 200943 not in closed_100
        assert 1800010 not in closed_100
        assert 1800017 not in closed_100
        assert 1001409 in closed_100
        closed_101 = {g.id for g in closed_gates(101000, done)}
        assert 1400034 in closed_101

        # A future story quest clears completed
        story_save('test', state(102035, 10203501))
        assert story_completed('test') == 0

    def test_completed_story_ends_where_the_version_ended(self, tmp_path, monkeypatch):
        # A later game version makes the chain longer: its new quests are not done because the old last one was
        from module.config import config_file
        from tasks.story import progress
        real = config_file.ConfigFile

        def config_file_tmp(config, name, version=1, folder=None):
            return real(config, name, version=version, folder=str(tmp_path))

        monkeypatch.setattr(config_file, 'ConfigFile', config_file_tmp)
        chain = main_chain()
        monkeypatch.setattr(progress, 'main_chain', lambda: chain[:-2])
        progress.story_save_completed('test')
        monkeypatch.setattr(progress, 'main_chain', lambda: chain)
        done = progress.story_condition('test')
        assert done(f'2007#{chain[-3]}') is True
        assert done(f'2007#{chain[-2]}') is None
        assert done(f'2007#{chain[-1]}') is None

    @image('base/world_day.webp')
    def test_story_state_saves_completed_only_on_coming_soon(self, main: StoryQuest, tmp_path, monkeypatch):
        from module.config import config_file
        from tasks.story.progress import story_completed
        real = config_file.ConfigFile

        def config_file_tmp(config, name, version=1, folder=None):
            return real(config, name, version=version, folder=str(tmp_path))

        monkeypatch.setattr(config_file, 'ConfigFile', config_file_tmp)
        main.story_tracker = lambda: None
        main.ui_goto_main = lambda: None
        storm = WorldGate.instances[200943]

        # Mid-story level lock ("暂无该类型的任务") must NOT mark the story completed
        def fake_empty():
            main.journal_main_completed = False
            return None

        main.journal_main = fake_empty
        assert main.story_state() is None
        assert story_completed(main.config) == 0
        assert storm in main.nav_gates_closed(100000)

        # End-of-story notice ("敬请期待") saves completed and refreshes nav_story
        def fake_completed():
            main.journal_main_completed = True
            return None

        main.journal_main = fake_completed
        assert main.story_state() is None
        assert story_completed(main.config) == len(main_chain())
        assert storm not in main.nav_gates_closed(100000)
        assert WorldGate.instances[1800017] not in main.nav_gates_closed(100000)

    def test_teleport_floor_opens_gates_without_story_file(self, tmp_path, monkeypatch):
        from module.config import config_file
        from tasks.story.progress import story_condition, story_save
        real = config_file.ConfigFile

        def config_file_tmp(config, name, version=1, folder=None):
            return real(config, name, version=version, folder=str(tmp_path))

        monkeypatch.setattr(config_file, 'ConfigFile', config_file_tmp)

        # Early New Sprout Valley node alone must NOT open Jiying Canyon gates
        config_file_tmp('test', 'teleports').save({'locked': {}, 'activated': [1000002]})
        done = story_condition('test')
        assert {g.id for g in closed_gates(100000, done)} >= {200943, 1800010, 1800017}

        # Activated node inside Jiying air wall opens storm wall (200943), keeps later poison zones (1800010/1800017) up
        config_file_tmp('test', 'teleports').save({'locked': {}, 'activated': [1000005]})
        done = story_condition('test')
        closed_100 = {g.id for g in closed_gates(100000, done)}
        assert 200943 not in closed_100
        assert {1800010, 1800017} <= closed_100

        # Any activated Fris (101000) teleport proves all of New Sprout Valley is done,
        # while keeping the Fris airship wall (1400034) up
        config_file_tmp('test', 'teleports').save({'locked': {}, 'activated': [1010003]})
        done = story_condition('test')
        closed_100 = {g.id for g in closed_gates(100000, done)}
        assert not ({200943, 1800010, 1800017} & closed_100)
        assert 1001409 in closed_100
        assert done('12045#102035#24') is None
        assert 1400034 in {g.id for g in closed_gates(101000, done)}

        # Stale story.json lagging behind Fris teleports must neither re-lock 100000 nor assert False on 102035
        story_save('test', state(106016, 1620))
        done = story_condition('test')
        assert not ({200943, 1800010, 1800017} & {g.id for g in closed_gates(100000, done)})
        assert done('12045#102035#24') is None
        assert 1400034 in {g.id for g in closed_gates(101000, done)}

    @image('base/world_day.webp')
    def test_world_teleports_save_refreshes_nav_story(self, main: StoryQuest, tmp_path, monkeypatch):
        from module.config import config_file
        from tasks.map.world.teleports import TeleportRecord
        real = config_file.ConfigFile

        def config_file_tmp(config, name, version=1, folder=None):
            return real(config, name, version=version, folder=str(tmp_path))

        monkeypatch.setattr(config_file, 'ConfigFile', config_file_tmp)
        storm = WorldGate.instances[200943]
        assert storm in main.nav_gates_closed(100000)

        record = TeleportRecord(config_file_tmp(main.config, 'teleports'))
        main.teleports_activated = {Teleport.find(1010003)}
        main.world_teleports_save(record)
        assert storm not in main.nav_gates_closed(100000)
        assert WorldGate.instances[1800017] not in main.nav_gates_closed(100000)

    @image('story/journal_side.webp')
    def test_journal_main_completed_flag(self, main: StoryQuest, monkeypatch):
        from tasks.story import journal as journal_mod
        main.ui_ensure = lambda page: None
        monkeypatch.setattr(journal_mod.QUEST_TAB, 'set', lambda state, main: True)
        main.journal_main_read = lambda: None
        main.device.screenshot = lambda: main.device.image

        monkeypatch.setattr(journal_mod.OCR_JOURNAL_EMPTY, 'ocr_single_line', lambda img: '暂无该类型的任务')
        assert main.journal_main(skip_first_screenshot=False) is None
        assert main.journal_main_completed is False

        monkeypatch.setattr(journal_mod.OCR_JOURNAL_EMPTY, 'ocr_single_line', lambda img: '敬请期待')
        assert main.journal_main(skip_first_screenshot=False) is None
        assert main.journal_main_completed is True


class TestResolve:
    @image('base/world_day.webp')
    def test_scene_goto_done(self, main: StoryQuest):
        # 跟随小麦穗游览弗利斯城 is 10201514 (go to 弗利斯城邦: the quest moves her out of the manor), 10201515 (the
        # follow) and 10201516: on 弗利斯城邦 already, the go-to is done (live 12-04: taken for the go-to, the follow
        # was walked at as a fixed marker)
        from tasks.map.keywords import MapPlane
        from tasks.story.story import scene_goto
        from tasks.story.tracker import same_text
        quest = Quest.find(102015)
        target = QuestTarget.find(10201514)
        assert scene_goto(quest, target) == 101000
        assert scene_goto(quest, QuestTarget.find(10201515)) == 0
        read = QuestState(quest=quest, target=target, text='跟随小麦穗游览弗利斯城',
                          candidates=same_text(quest, target))
        main.story_progress = QuestState(quest=quest, target=QuestTarget.find(10201513))
        main.world_position = lambda: (MapPlane.find(101000), (180., 625.))
        assert main.story_resolve(read).target.id == 10201515
        # Still inside the manor: the go-to is the open step
        main.world_position = lambda: None
        assert main.story_resolve(read).target.id == 10201514

    @image('base/world_day.webp')
    def test_after_progress(self, main: StoryQuest, tmp_path, monkeypatch):
        # 前往庄园 is the line of 10201026 and 10201027; StoryQuest did 10201027 last: not back to 10201026
        from tasks.story.tracker import same_text
        quest = Quest.find(102010)
        target = QuestTarget.find(10201026)
        candidates = same_text(quest, target)
        assert [t.id for t in candidates] == [10201026, 10201027]
        read = QuestState(quest=quest, target=target, text='前往庄园', candidates=candidates)
        main.story_progress = QuestState(quest=quest, target=QuestTarget.find(10201027))
        assert main.story_resolve(read).target.id == 10201027
        # Before them: the first of the two
        main.story_progress = QuestState(quest=quest, target=QuestTarget.find(10201024))
        assert main.story_resolve(read).target.id == 10201026


class TestRunEnd:
    @image('base/world_day.webp')
    def test_left_indoors(self, main: StoryQuest, monkeypatch):
        # A run blocked inside 弗利斯领主家 says where it left her: the next World task takes her out
        # (coordinator 12-04)
        import time
        from tasks.map.keywords import MapPlane
        from tasks.story import story
        main.story_state = lambda: state(102015, 10201513)

        def step(st):
            main.story_indoors = MapPlane.find(263000)
            main.story_blocker = 'scene'

        main.story_step = step
        main.story_capture = lambda name: None
        main.world_locate = lambda timeout=None: None
        main.story_yields = lambda: False
        monkeypatch.setattr(story, 'parked_load', lambda config: None)
        monkeypatch.setattr(story, 'parked_save', lambda config, parked: None)
        run = main.story_run(time.time() + 60)
        assert run.end == 'parked'
        assert run.indoors == '弗利斯领主家'
        assert 'indoors=弗利斯领主家' in str(run)

    @image('base/world_day.webp')
    def test_inside_from_outside(self, main: StoryQuest):
        # 回到大厅与伙伴们讨论一下 with 前往弗利斯领主家 under it: the target is inside, she is outside
        # (production 12-04)
        st = state(102015, 10201513)
        st.goto = '弗利斯领主家'
        walked, entered = [], []
        main.story_walk_marker = lambda *args, **kwargs: walked.append(1)
        # The quest panel's teleport did not take her in
        main.story_enter = lambda s: entered.append(s) or False
        main.story_step(st)
        assert entered and main.story_blocker == 'outside'
        assert not walked
        # It did: the marker inside (the HUD of the test stays as it is)
        main.device.screenshot = lambda: main.device.image
        main.story_blocker = ''
        main.story_enter = lambda s: True
        main.story_act = lambda *args, **kwargs: False
        main.story_step(st)
        assert walked and not main.story_blocker


class TestEnter:
    @image('story/quest_panel.webp')
    def test_panel(self, main: StoryQuest):
        # A tap on the quest in the HUD tracker: the big map on its target, the quest's panel with 前往 (live 12-04)
        from assets.story.quest.asset import QUEST_PANEL_GOTO
        assert main.appear(QUEST_PANEL_GOTO)

    @image('story/quest_teleport_dialog.webp')
    def test_teleport_dialog(self, main: StoryQuest):
        # 当前并未身处「弗利斯领主家」，是否传送至附近? : the game's free teleport, confirmed
        assert main.handle_quest_popup()
        assert [str(c) for c in main.device.clicks] == ['POPUP_CONFIRM']

    @pytest.mark.parametrize('loading, arrives', [(46, True), (0, False)])
    def test_long_loading(self, clock, monkeypatch, loading, arrives):
        # The loading takes longer than the time for all the rest (JP live 12-27, 46 s). Without a loading screen the
        # time runs
        main = StoryQuest(Config('template'), device=SimDevice(clock))
        asked = [True]
        start = clock.now
        monkeypatch.setattr(main, 'handle_quest_popup', lambda: bool(asked) and asked.pop())
        monkeypatch.setattr(main, 'is_loading', lambda: not asked and clock.now - start < loading)
        monkeypatch.setattr(main, 'is_in_main', lambda: not asked and clock.now - start >= 46)
        monkeypatch.setattr(main, 'ui_additional', lambda: False)
        monkeypatch.setattr(main, 'appear_then_click', lambda *args, **kwargs: False)
        monkeypatch.setattr(main, 'ui_goto_main', lambda: None)
        assert main.story_enter(state(322008, 32200802)) is arrives
