"""The quests of tab 活动任务: the tab, the marker, the part inside the story dungeon, their place in SideQuest"""
from types import SimpleNamespace

import cv2
import pytest
from alasio.ext import env
from alasio.testing.screenshot import image

from module.base.button import ClickButton
from module.config.config import Config
from tasks.story import side_story, story
from tasks.story.event_story import EventQuest, event_quest_state, match_event_quest
from tasks.story.journal import QUEST_TAB, QUEST_TAB_SIDE_LEFT, QuestJournal
from tasks.story.keywords import Quest, QuestType
from tasks.story.marker import quest_marker
from tasks.story.objective import enters_dungeon
from tasks.story.side_story import SideQuest, SideQuestRun, SideQuestSkipStore
from tasks.story.story import StoryQuest
from tasks.story.tracker import QuestState, TrackerEntry

# 开幕，狩猎盛典！ in the world, and its part of the same name in dungeon 10082
OPENING, INSIDE = Quest.find(900001), Quest.find(900002)


def entry(quest, text):
    return TrackerEntry(name=quest.cn, colour=0, lines=[text])


class TestTab:
    @image('story/journal_event.webp')
    def test_event(self, main: SideQuest):
        assert QUEST_TAB.get(main) == 'event'
        assert main.journal_side_empty()

    @image('story/journal_side.webp')
    def test_side(self, main: QuestJournal):
        assert QUEST_TAB.get(main) == 'side'

    @image('story/journal_main.webp')
    def test_main(self, main: QuestJournal):
        assert QUEST_TAB.get(main) == 'main'

    @image('story/journal_event.webp')
    def test_click_side(self, main: QuestJournal):
        # Its icon stands where the pill of the selected tab is not
        clicks = []
        main.device.click = clicks.append
        QUEST_TAB.click('side', main)
        assert clicks == [QUEST_TAB_SIDE_LEFT] and QUEST_TAB_SIDE_LEFT.area[2] < 734

    @image('story/journal_main.webp')
    def test_click_side_from_main(self, main: QuestJournal):
        clicks = []
        main.device.click = clicks.append
        QUEST_TAB.click('side', main)
        assert clicks and clicks != [QUEST_TAB_SIDE_LEFT]


class TestMarker:
    @image('base/world_day.webp')
    def test_event_marker(self, main: StoryQuest):
        # The game's icon drawn on the view, no frame of it on the HUD is at hand
        assert quest_marker(main.device.image, 4) is None
        icon = cv2.imread(f'{env.PROJECT_ROOT}/{QuestType.find(4).map_icon_file}', cv2.IMREAD_UNCHANGED)
        icon = cv2.resize(icon, None, fx=0.6, fy=0.6, interpolation=cv2.INTER_AREA)
        height, width = icon.shape[:2]
        x, y = 700, 300
        view = main.device.image = main.device.image.copy()
        part = view[y:y + height, x:x + width]
        alpha = icon[:, :, 3:] / 255
        view[y:y + height, x:x + width] = icon[:, :, 2::-1] * alpha + part * (1 - alpha)
        marker = quest_marker(view, 4)
        assert marker.point == pytest.approx((x + width / 2, y + height / 2), abs=4)
        assert quest_marker(view, 1) is None and quest_marker(view, 2) is None


class TestState:
    def test_match(self):
        assert match_event_quest(OPENING.cn) == OPENING
        assert match_event_quest(OPENING.cn, inside=True) == INSIDE
        assert match_event_quest('美食更胜言语') is None

    def test_same_line_in_and_out(self):
        # 前往冒险公会 is the line of both
        for quest, inside in ((OPENING, False), (INSIDE, True)):
            state = event_quest_state(entry(quest, '前往冒险公会'), inside=inside)
            assert state.quest == quest and state.target.quest == quest.id

    def test_second_step(self):
        state = event_quest_state(entry(INSIDE, '查看源千代的情况'), inside=True)
        assert state.quest == INSIDE and state.target.id == 90000202

    def test_no_event_quest(self):
        assert event_quest_state(entry(Quest.find(203004), '前往冒险公会')) is None


class TestEntrance:
    def row(self, monkeypatch, quest, text):
        main = EventQuest(Config('template'), device=SimpleNamespace(image=None))
        monkeypatch.setattr(story, 'OCR_STORY_ROWS', SimpleNamespace(
            detect_and_ocr=lambda image: [SimpleNamespace(ocr_text=text, box=(800, 300, 900, 330))]))
        target = quest.target_keywords[0]
        return main.story_row(QuestState(quest=quest, target=target, text=target.cn))

    def test_dungeon_of_the_step(self):
        assert enters_dungeon(OPENING, OPENING.target_keywords[0].step_keyword)
        assert not enters_dungeon(INSIDE, INSIDE.target_keywords[0].step_keyword)

    @pytest.mark.parametrize('text, found', [('进入冒险公会', True), ('传送', True), ('购买', False)])
    def test_row(self, monkeypatch, text, found):
        row = self.row(monkeypatch, OPENING, text)
        assert isinstance(row, ClickButton) is found


@pytest.fixture
def project(tmp_path, monkeypatch):
    from module.config.config_file import ConfigFile
    monkeypatch.setattr(side_story, 'ConfigFile', lambda config, name: ConfigFile(config, name, folder=str(tmp_path)))


@pytest.mark.usefixtures('project')
class TestDungeon:
    def play(self, blocker=''):
        """The quest from the world into its dungeon, both steps in there, or a step that can not be done"""
        main = EventQuest(Config('template'), device=SimpleNamespace(click_record_clear=lambda: None))
        steps = [QuestState(quest=t.quest_keyword, target=t, text=t.cn)
                 for t in OPENING.target_keywords + INSIDE.target_keywords]
        main.at, main.left = 0, 0
        main.journal_side_track = lambda quest: True
        main.is_story_dungeon = lambda: main.at > 0 and not main.left
        main.story_state = lambda: steps[main.at] if main.at < len(steps) else None
        main.story_capture = lambda name: None

        def step(state):
            if main.at == 1 and blocker:
                main.story_blocker = blocker
            else:
                main.at += 1

        def leave():
            main.left += 1
        main.story_step, main.story_leave = step, leave
        store, run = SideQuestSkipStore(main.config), SideQuestRun()
        # The time is up at once: not in the middle of the dungeon
        outcome = main.side_run_quest(OPENING, None, store, run)
        return main, store, outcome, run

    def test_to_the_end(self):
        main, store, outcome, run = self.play()
        assert outcome == 'retry' and run.steps == 2 and main.left == 1
        assert not store.is_skipped(OPENING.id)

    def test_lost_fight(self):
        # One lost fight and it is left for the day, out of the dungeon
        main, store, outcome, run = self.play('fight')
        assert outcome == 'skipped' and main.left == 1
        assert store.skipped[str(OPENING.id)]['reason'] == 'fight'


class TestRun:
    def test_after(self):
        first = SideQuestRun(steps=2, quests=['a'], skipped={'b': 'fight'}, end='retry')
        run = SideQuestRun(steps=1, quests=['c'], end='done').after(first)
        assert (run.steps, run.quests, run.skipped, run.end) == (3, ['a', 'c'], {'b': 'fight'}, 'retry')
        assert SideQuestRun(end='time').after(first).end == 'time'
        assert SideQuestRun(end='done').after(None).end == 'done'
