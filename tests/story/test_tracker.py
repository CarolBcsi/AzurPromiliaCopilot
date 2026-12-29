import numpy as np
import pytest
from alasio.base.image.imfile import image_load
from alasio.ext import env
from alasio.testing.screenshot import image

from assets.story.quest.asset import HANDIN_SUBMIT, QUEST_CHECK, QUEST_GOTO_TARGET, QUEST_TAB_MAIN, QUEST_TAB_SIDE, \
    QUEST_TRACK_TARGET
from assets.story.time.asset import TIME_CANCEL, TIME_CONFIRM
from module.base.lang import set_game_lang
from module.config.config import Config
from module.ocr.ocr import BoxedResult
from tasks.base.page import page_main, page_quest, page_time
from tasks.map.keywords import MapPlane
from tasks.story.game_time import GameTime, hours_ahead, parse_time, window_hour
from tasks.story.journal import QUEST_TAB, QuestJournal
from tasks.story.keywords import Quest, QuestTarget
from tasks.story.story import StoryQuest, row_matches
from tasks.story.tracker import (
    GOTO_MAP, OCR_TRACKER, TimeWindow, line_kind, match_quest, match_target, parse_window, quest_state, tracker_entries)

from tests.sim import SimDevice


def main_entry(main):
    entries = tracker_entries(main.device.image, OCR_TRACKER.detect_and_ocr(main.device.image))
    return entries, [e for e in entries if e.is_main_colour]


class TestTracker:
    @image('base/world_day.webp')
    def test_day(self, main: StoryQuest):
        # 美食更胜言语 / 寻找可疑的营地 (在10点到14点继 + 续) wrapped, then the 旅途 quest 收取家园产出
        entries, mains = main_entry(main)
        assert len(entries) == 2
        assert [e.name for e in mains] == ['美食更胜言语']
        assert not entries[1].is_main_colour, '旅途 is cream, not gold'
        state = quest_state(mains[0])
        assert state.quest == Quest.find(106016)
        assert state.target == QuestTarget.find(1601)
        assert state.text == '寻找可疑的营地'
        assert (state.window.start, state.window.end, state.window.days) == (10, 14, 0)
        assert quest_state(entries[1]) is None, '收取家园产出 is no quest of the task table'

    @image('base/world_night.webp')
    def test_night(self, main: StoryQuest):
        # The same step at night, a 旅途 quest 战胜铁鬃霸主 below it
        entries, mains = main_entry(main)
        assert len(mains) == 1
        state = quest_state(mains[0])
        assert state.target == QuestTarget.find(1601)
        assert str(state.window) == '10-14h'

    @image('story/tracker_home.webp')
    def test_other_map(self, main: StoryQuest):
        # In the homestead: the target is on 新芽山谷 (yellow line 前往新芽山谷, no quest), the wrap 续) is hidden by
        # the scene; below it the side quest 家园扩建·一 in blue
        entries, mains = main_entry(main)
        assert len(entries) == 2
        assert entries[0].goto == '新芽山谷'
        state = quest_state(mains[0])
        assert state.target == QuestTarget.find(1601)
        assert state.text == '寻找可疑的营地', 'the cut suffix (在10点到14点继 is the window'
        assert state.goto == '新芽山谷'
        side = quest_state(entries[1], main=False)
        assert side.quest == Quest.find(400001)
        assert side.target.cn == '与栗栗花交谈'

    @image('base/world_day.webp')
    def test_story_tracker(self, main: StoryQuest):
        main.device.screenshot = lambda: main.device.image
        state = main.story_tracker()
        assert state.target == QuestTarget.find(1601)


class TestJournal:
    @image('story/journal_main.webp')
    def test_main(self, main: QuestJournal):
        assert main.appear(QUEST_CHECK)
        assert main.ui_get_current_page() == page_quest
        assert QUEST_TAB.get(main) == 'main'
        assert main.appear(QUEST_GOTO_TARGET)
        state = main.journal_main_read()
        assert state.quest == Quest.find(106016)
        assert state.target == QuestTarget.find(1601)
        assert (state.window.start, state.window.end) == (10, 14)

    @image('story/journal_side.webp')
    def test_side(self, main: QuestJournal):
        assert main.appear(QUEST_CHECK)
        assert QUEST_TAB.get(main) == 'side'
        assert main.appear(QUEST_TRACK_TARGET)
        assert not main.appear(QUEST_GOTO_TARGET)
        assert main.journal_main_read() is None, 'no main quest on this tab'

    @image('story/journal_main.webp')
    def test_goto_target_in_every_language(self, main: QuestJournal):
        # The JP story is at its end, nobody has a picture of its button: the label goes, the arrow stays
        image = main.device.image.copy()
        image[494:530, 930:1100] = image[512, 920]
        main.device.set_image(image)
        assert main.appear(QUEST_GOTO_TARGET)

    @pytest.mark.parametrize('frame, clicks', [('journal_main', ['QUEST_GOTO_TARGET']), ('journal_side', [])])
    def test_goto_target_on_its_tab_only(self, clock, monkeypatch, frame, clicks):
        # The arrow has no words, the same button on another tab stays alone
        def load(name):
            return image_load(f'{env.PROJECT_ROOT}/collection/story/{name}.webp')

        main = StoryQuest(Config('template'), device=SimDevice(clock))
        picture = load(frame)
        picture[490:540, 826:1192] = load('journal_main')[490:540, 826:1192]
        main.device.set_image(picture)
        assert main.appear(QUEST_GOTO_TARGET)
        for name in ('journal_main', 'ui_goto_main'):
            monkeypatch.setattr(main, name, lambda: None)
        main.story_target(None)
        assert [str(c) for c in main.device.clicks][:1] == clicks

    @image('base/world_day.webp')
    def test_not_journal(self, main: QuestJournal):
        assert not main.appear(QUEST_CHECK)
        assert not main.appear(QUEST_TAB_MAIN)
        assert not main.appear(QUEST_TAB_SIDE)


class TestGameTime:
    @image('story/time_dialog.webp')
    def test_dialog(self, main: GameTime):
        # 当前 6:28, the bubble at 7:00 over the knob in the middle
        assert main.appear(TIME_CONFIRM)
        assert main.appear(TIME_CANCEL)
        assert main.ui_get_current_page() == page_time
        assert main.game_time_now() == pytest.approx(6 + 28 / 60)
        hour, x = main.game_time_chosen()
        assert hour == 7
        assert 630 <= x <= 650

    @image('story/time_dialog.webp')
    def test_dialog_over_a_bright_scene(self, main: GameTime):
        # The words at the top are half transparent, the page was unknown over grass and trees (JP 12-29)
        main.device.image = main.device.image.copy()
        main.device.image[160:184, 580:700] = 150
        assert main.ui_get_current_page() == page_time

    @image('base/menu.webp')
    def test_menu(self, main: GameTime):
        assert not main.appear(TIME_CANCEL)

    @image('base/world_night.webp')
    def test_world(self, main: GameTime):
        assert not main.appear(TIME_CANCEL)
        assert main.ui_get_current_page() == page_main


class TestParse:
    def test_window(self):
        assert parse_window('寻找可疑的营地(在10点到14点继续)') == ('寻找可疑的营地', TimeWindow(10, 14))
        assert parse_window('寻找可疑的营地 (在10点到14点继') == ('寻找可疑的营地', TimeWindow(10, 14))
        assert parse_window('前往村长家(1天后的6点到10点可继续进行)') == ('前往村长家', TimeWindow(6, 10, 1))
        assert parse_window('击败凶兽（0/3）') == ('击败凶兽（0/3）', None)

    def test_window_contains(self):
        assert TimeWindow(10, 14).contains(10.0)
        assert TimeWindow(10, 14).contains(13.9)
        assert not TimeWindow(10, 14).contains(14.0)
        assert not TimeWindow(10, 14).contains(6.5)
        assert TimeWindow(20, 4).contains(23.5)
        assert TimeWindow(20, 4).contains(1.0)
        assert not TimeWindow(20, 4).contains(12.0)
        assert not TimeWindow(6, 10, 1).contains(7.0), 'a window of another day is never now'

    def test_time(self):
        assert parse_time('当前6:28') == pytest.approx(6 + 28 / 60)
        assert parse_time('13:0') is None
        assert parse_time('11:00') == 11
        assert hours_ahead(10, 6.5) == pytest.approx(3.5)
        assert hours_ahead(7, 22) == pytest.approx(9)
        assert window_hour(TimeWindow(10, 14), 6.47) == 10
        assert window_hour(TimeWindow(10, 14), 11.2) is None
        assert window_hour(TimeWindow(20, 4), 12) == 20

    def test_story_parts(self):
        from tasks.story.tracker import match_target
        # Inside the story dungeon of 稚嫩的羽翼 the HUD tracks its part 跟踪米蒂 (type 11)
        assert match_quest('跟踪米蒂', main=True) == Quest.find(500024)
        # A part that shares its name with the main quest: the main quest, the line finds the part
        quest = match_quest('鬼魂沉没于此', main=True)
        assert quest == Quest.find(102019)
        target = match_target(quest, '调查可疑的石壁')
        assert target is not None and target.quest == 102016

    def test_quest(self):
        assert match_quest('美食更胜言语新芽山谷', main=True) == Quest.find(106016)
        assert match_quest('收取家园产出', main=True) is None
        assert Quest.find(106016).is_main and Quest.find(106016).exp == 1200
        assert Quest.find(107016).prev == (106016,) and Quest.find(107016).level == 20

    def test_row(self):
        assert row_matches('交谈', '交谈')
        assert row_matches('前往可疑处', '前往可疑处')
        assert row_matches('前往可疑处。', '前往可疑处')
        assert not row_matches('', '交谈')
        assert not row_matches('特殊兑换', '交谈')


class TestHandIn:
    @image('story/handin_missing.webp')
    def test_missing(self, main: StoryQuest):
        # 家园扩建·一: 提交「家园扩建许可」 0/1, the item is not there: the panel is closed, the step blocked
        assert main.appear(HANDIN_SUBMIT)
        assert main.handin_counts() == [(0, 1)]
        assert main.handle_hand_in(), 'first read'
        assert not main.device.clicks
        assert main.handle_hand_in()
        assert main.story_blocker == 'items'
        assert [str(c) for c in main.device.clicks] == ['HANDIN_CLOSE']

    @image('story/handin_ready.webp')
    def test_ready(self, main: StoryQuest):
        # The same panel with the 家园扩建许可 in the bag, 1/1: handed in once the count reads the same twice
        assert main.handin_counts() == [(1, 1)]
        assert main.handle_hand_in()
        assert not main.device.clicks
        assert main.handle_hand_in()
        assert [str(c) for c in main.device.clicks] == ['HANDIN_SUBMIT']
        assert not main.story_blocker

    @image('base/popup_confirm.webp')
    def test_other_popup(self, main: StoryQuest):
        # 是否确认关闭拍照界面？ is no quest dialog
        assert not main.handle_quest_popup()
        assert not main.device.clicks

    @image('base/world_day.webp')
    def test_no_panel(self, main: StoryQuest):
        assert not main.handle_hand_in()
        assert not main.handle_quest_popup()


class TestGate:
    @image('story/dialogue.webp')
    def test_line_area(self, main: StoryQuest):
        # The bottom line of an NPC chat is where the companion's walking lines show: read, no gate in it
        from tasks.story.story import OCR_STORY_LINE
        assert '家园能变成今天这个样子' in OCR_STORY_LINE.ocr_single_line(main.device.image)
        assert not main.is_story_gated()

    @pytest.mark.parametrize('line', [
        '呜哇…那边看起来很不妙，我们还是…不要过去吧…',
        # The JP client's rows of the two lines
        'うわぁ……なんかキケンな感じだぞ！', '行くのはやめておくのだ……',
        '行かないったら、いーかーなーいー！', '年長者の言うことを聞くのだ、星臨者！',
    ])
    @image('base/world_day.webp')
    def test_warning(self, main: StoryQuest, monkeypatch, line):
        # 露米 near 迹影崖谷 before the story opens it (story_convenient 111001, 111002)
        from tasks.story import story
        monkeypatch.setattr(story.OCR_STORY_LINE, 'ocr_single_line', lambda image: line)
        assert main.is_story_gated()
        assert not main.is_story_gated(), 'read every GATE_INTERVAL seconds'
        handlers = {check.__name__: handler for check, handler in main.world_hud_interrupts()}
        with pytest.raises(story.StoryGated):
            handlers['is_story_gated']()


class TestTrackerLive:
    @image('story/tracker_spikes.webp')
    def test_spikes_behind(self, main: StoryQuest):
        # 见习骑士的邂逅 / 带驮驮龙回去 with a kibo's glowing blue spikes behind the line (live 12-04): a target by its
        # bullet, not a name by its colour; the side quest's 前往新芽山谷 (read 。前往新芽山谷) is its map line
        entries, _ = main_entry(main)
        # The spikes make the name's gold read paler: the story tracker takes any entry naming a main quest
        state = quest_state(entries[0])
        assert state.target == QuestTarget.find(10201024)
        assert entries[1].goto == '新芽山谷'
        assert len(entries) == 2
        main.device.screenshot = lambda: main.device.image
        assert main.story_tracker().target == QuestTarget.find(10201024)

    @image('story/tracker_fris.webp')
    def test_fris(self, main: StoryQuest):
        # In 弗利斯城邦 at night: 前往乌尔找到的地方, the side quest 米蒂的成人礼 with its map line
        entries, mains = main_entry(main)
        assert quest_state(mains[0]).target == QuestTarget.find(10201023)
        assert entries[1].lines == ['法兰塔的请求']
        assert entries[1].goto == '新芽山谷'

    @image('story/tracker_bright.webp')
    def test_bright_pavement(self, main: StoryQuest):
        # Over the white pavement of 弗利斯城 the name 欢迎来到弗利斯 has white left of it like a bullet (live 12-04:
        # read as one line 前往领主宅邸米蒂的成人礼法兰塔的请求前往新芽山谷): the data tells names from targets
        entries, mains = main_entry(main)
        assert [e.name for e in entries] == ['欢迎来到弗利斯', '米蒂的成人礼']
        assert quest_state(mains[0]).target == QuestTarget.find(10201506)
        assert entries[1].lines == ['法兰塔的请求']
        assert entries[1].goto == '新芽山谷'


def test_count_progress():
    # A target of several parts: its count going up is progress, a read without the count is the same step
    from tasks.story.tracker import QuestState, text_count
    quest, target = Quest.find(102015), QuestTarget.find(102015113)
    assert text_count('在客厅中四处走走 0/4') == (0, 4)
    assert text_count('在家园中枢一键收取10次产出(1/10)') == (1, 10)
    assert text_count('寻找莉莉') is None
    zero = QuestState(quest=quest, target=target, text='在客厅中四处走走 0/4')
    one = QuestState(quest=quest, target=target, text='在客厅中四处走走 1/4')
    assert not zero.same(one)
    assert zero.same(QuestState(quest=quest, target=target, text='在客厅中四处走走 0/4'))
    assert zero.same(QuestState(quest=quest, target=target, text='在客厅中四处走走'))


def test_line_cut_short():
    # The HUD marker over the end of the line is blanked before the OCR (live 12-04): the read starts the target's text
    from tasks.story.tracker import match_target, same_text
    quest = Quest.find(102015)
    assert match_target(quest, '跟随小麦穗游览克') == QuestTarget.find(10201514)
    assert match_target(quest, '跟随小麦穗游览') == QuestTarget.find(10201514)
    assert match_target(quest, '游览卡尔侬疗养') == QuestTarget.find(10201517)
    assert match_target(quest, '跟随') is None, 'too short to tell'
    # 10201516 has the line too, its node is not in the play (no node leads to it, it leads nowhere)
    assert [t.id for t in same_text(quest, QuestTarget.find(10201514))] == [10201514, 10201515]


def test_window_jp():
    assert parse_window('村長の家へ移動(1日後の6時～10時に続行可能です。)') == ('村長の家へ移動', TimeWindow(6, 10, 1))
    assert parse_window('怪しいキャンプを探す(10時~14時に続行') == ('怪しいキャンプを探す', TimeWindow(10, 14))
    assert parse_window('凶獣を倒す（0/3）') == ('凶獣を倒す（0/3）', None)


def test_goto_map_jp():
    assert GOTO_MAP.match('前往新芽山谷').group(1) == '新芽山谷'
    # collection/map/jp_mount_roulette.webp
    assert GOTO_MAP.match('都市国家フリスへ移動').group(2) == '都市国家フリス'
    assert MapPlane.find_ocr('都市国家フリス') is not None


class TestJapanese:
    """The lines of the tracker by the texts of the JP client"""

    @pytest.fixture(autouse=True)
    def jp(self):
        set_game_lang('jp')
        yield
        set_game_lang('cn')

    def test_line_kind(self):
        assert line_kind('一期の縁結び・2') == 'name'
        assert line_kind('小玉について進む') == 'target'
        assert line_kind('一期の縁結び') == '' and line_kind('缘结一会·二') == ''

    def test_target_cut_off(self):
        quest = Quest.find(322008)
        assert match_target(quest, 'こそこそしている者を問い').id == 32200803

    def test_icon_is_no_name(self):
        # The icon left of a line read as 文: the target below it stays with its quest (live 12-26)
        picture = np.zeros((720, 1280, 3), dtype=np.uint8)
        picture[290:410, 80:320] = (90, 200, 255)
        lines = [('一期の縁結び・2', 300), ('文', 330), ('小玉について進む', 360)]
        results = [BoxedResult((90, y, 260, y + 20), text, 1.) for text, y in lines]
        entry, = tracker_entries(picture, results)
        assert (entry.name, entry.lines) == ('一期の縁結び・2', ['小玉について進む'])
