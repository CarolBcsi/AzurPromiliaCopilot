from types import SimpleNamespace

import numpy as np
import pytest

from alasio.base.image.imfile import image_load
from alasio.testing.screenshot import image

from tasks.kiboduel.master import gate_quest_names
from tasks.kiboduel.record import DuelRecord
from tasks.story.keywords import Quest
from tasks.story.side_journal import OCR_JOURNAL_PANEL, SideJournal, is_quest, quests_listed, same_quest

NAMES = ('新芽山谷强者对决', '芽吹の谷の強者対決')
ROWS = ['米蒂的成人礼', '缘结一会·一', '缘结一会·二', '宝石之争', '新芽山谷强者对决·一', '传承意志']


def paste(main, name, x, y):
    icon = image_load(f'assets/story/quest/{name}.webp')
    main.device.image[y:y + icon.shape[0], x:x + icon.shape[1]] = icon


class TestLook:
    @image('story/journal_side.webp')
    def test_none(self, main: SideJournal):
        # A diamond in the row of the quest selected, 追踪目标, no pin over the tab
        assert main.journal_tracked_look() == ''

    @image('story/journal_side.webp')
    def test_tracked(self, main: SideJournal):
        main.device.image = main.device.image.copy()
        paste(main, 'QUEST_TAB_SIDE_TRACKED', 686, 595)
        # One is tracked, not seen which
        assert main.journal_tracked_look() is None
        paste(main, 'QUEST_TRACKED_ROW', 54, 97)
        assert main.journal_tracked_look() == '木灵朵与巨树之家'

    @image('story/journal_main.webp')
    def test_other_tab(self, main: SideJournal):
        assert main.journal_tracked_look() is None


class TestPanel:
    @image('story/journal_side.webp')
    def test_name(self, main: SideJournal):
        panel = OCR_JOURNAL_PANEL.ocr_single_line(main.device.image)
        assert quests_listed([panel], ('木灵朵与巨树之家',)) and not quests_listed([panel], ('宝石之争',))


@pytest.mark.parametrize('name, text, same', [
    ('米蒂的成人礼', '米蒂的成人礼', True), ('米蒂的成人礼', '宝石之争', False),
    # One character misread, short names as well
    ('宝石之争', '室石之争', True), ('宝石之争', '口宝石之争', True), ('米蒂的成人礼', '米蒂的戌人礼', True),
    # The parts of a series, a stray character before the name
    ('缘结一会·一', '缘结一会·二', False), ('缘结一会·一', '口缘结一会二', False),
    ('缘结一会·二', '口缘结一会二', True),
    # 一 read as a dash is dropped: any part
    ('缘结一会·一', '缘结一会—', None), ('缘结一会·二', '缘结一会—', None),
    ('新芽山谷强者对决·一', '新芽山各强者对决·一', True), ('新芽山谷强者对决·一', '新芽山谷强者对决·五', False),
    # Newer than the data
    ('全新的一个任务', '全新的一个任务', True), ('全新的一个任务', '全新的一个仟务', None),
    ('全新的一个任务', '宝石之争', False),
])
def test_same_quest(name, text, same):
    assert same_quest(name, text) is same


def test_same_quest_jp():
    series = {}
    for quest in Quest.instances.values():
        if quest.jp and quest.jp[-1] in '12' and quest.jp[-2] in '・･':
            series.setdefault(quest.jp[:-1], set()).add(quest.jp)
    pairs = [sorted(names) for names in series.values() if len(names) == 2]
    assert pairs
    for one, two in pairs:
        assert same_quest(one, one) and same_quest(two, two) and same_quest(one, two) is False


def test_panel_line():
    # The map follows the name, its first character is no numeral of the series
    assert same_quest('缘结一会·一', '缘结一会一弗利斯城邦', tail=True)
    assert same_quest('缘结一会·二', '缘结一会一弗利斯城邦', tail=True) is False
    assert same_quest('木灵朵与巨树之家', '木灵朵与巨树之家家园', tail=True)


def test_is_quest():
    # A series without its number, and one quest in each language
    assert is_quest(NAMES, '新芽山谷强者对决·三') and is_quest(NAMES, '新芽山谷强者对决·三弗利斯城邦', tail=True)
    names = Quest.find(next(q.id for q in Quest.instances.values() if q.cn == '缘结一会·二'))
    names = (names.cn, names.jp)
    assert is_quest(names, '缘结一会·二') and is_quest(names, '缘结一会·一') is False


class Log(SideJournal):
    """
    The quest log on tab 长路余音: opens on the tracked quest at the top. A tap on a row selects it, 追踪目标 tracks
    it and leaves for the big map; taps number `lost` do nothing
    """

    def __init__(self, monkeypatch, tracked='', rows=ROWS, lost=(), read=None):
        # `read`: name -> what the OCR makes of it on the tracked row
        self.read = read or {}
        self.rows, self.now_tracked, self.lost = list(rows), tracked, lost
        self.opened, self.selected, self.taps, self.now = False, '', 0, 0.
        self.device = SimpleNamespace(image=np.zeros((720, 1280, 3), np.uint8), stuck_record_clear=lambda: None,
                                      click_record_clear=lambda: None)
        monkeypatch.setattr('alasio.base.timer.time.perf_counter', lambda: 1000 + self.now)
        monkeypatch.setattr('tasks.story.side_journal.OCR_JOURNAL_PANEL', SimpleNamespace(
            ocr_single_line=lambda image: f'{self.selected}新芽山谷'))

    def loop(self, timeout=None, **kwargs):
        end = self.now + timeout
        while self.now < end:
            yield
            self.now += 0.5

    def ui_goto_main(self):
        self.opened = False

    def journal_side(self):
        if not self.opened:
            self.opened = True
            self.rows.sort(key=lambda name: name != self.now_tracked)
            self.selected = self.rows[0]

    def ui_page_appear(self, page):
        return self.opened

    def journal_tracked_look(self):
        return self.read.get(self.now_tracked, self.now_tracked)

    def journal_read(self, find=()):
        self.journal_side()
        self.journal_rows = [(name, (0, y, 1, 1)) for y, name in enumerate(self.rows)]
        return self.rows

    def tap(self):
        self.taps += 1
        return self.taps not in self.lost

    def click_interval(self, button, interval=1):
        if button.name == 'TRACK_CANCEL':
            if self.tap():
                self.now_tracked = ''
        elif self.tap():
            self.selected = self.rows[button.button[1]]
        return True

    def appear(self, button, **kwargs):
        tracked = self.selected == self.now_tracked
        return {'QUEST_TRACK_TARGET': not tracked, 'QUEST_TRACKED_ROW': tracked}[button.name]

    def appear_then_click(self, button, interval=None):
        if not self.appear(button):
            return False
        if self.tap():
            self.now_tracked = self.selected
            self.opened = False
        return True


class TestTrack:
    @pytest.mark.parametrize('lost', [(), (1,), (2,), (1, 3)])
    def test_track(self, monkeypatch, lost):
        main = Log(monkeypatch, tracked=ROWS[0], lost=lost)
        assert main.track(NAMES) is True and main.now_tracked == '新芽山谷强者对决·一'
        assert main.track(ROWS[0]) is True and main.now_tracked == ROWS[0]

    def test_not_in_the_log(self, monkeypatch):
        main = Log(monkeypatch, tracked=ROWS[0], rows=ROWS[:4])
        assert main.track(NAMES) is None and main.taps == 0
        # A line that may be it: neither tapped nor taken for its absence
        main = Log(monkeypatch, tracked=ROWS[0], rows=[ROWS[0], '缘结一会—'])
        assert main.track('缘结一会·二') is False and main.taps == 0

    def test_never_another_quest(self, monkeypatch):
        # The row does not take the taps: the button of the quest selected before is left alone
        main = Log(monkeypatch, tracked='', lost=range(1, 99))
        assert main.track(NAMES) is False and main.now_tracked == ''

    def test_restore(self, monkeypatch):
        main = Log(monkeypatch, tracked='新芽山谷强者对决·一')
        assert main.track_restore('缘结一会·二') and main.now_tracked == '缘结一会·二'
        # Its twin is no proof
        main = Log(monkeypatch, tracked='缘结一会·一')
        assert main.track_restore('缘结一会·二') and main.now_tracked == '缘结一会·二'
        # None was tracked
        main = Log(monkeypatch, tracked='新芽山谷强者对决·一', lost=(1,))
        assert main.track_restore('') and main.now_tracked == ''
        # The game tracks none after a quest is done
        main = Log(monkeypatch, tracked='')
        assert main.track_restore('') and main.taps == 0

    DASH = {'新芽山谷强者对决·一': '新芽山谷强者对决—', '缘结一会·二': '缘结一会—'}

    def test_dash_on_our_quest(self, monkeypatch):
        # The number of the duel quest is not read: tracked and put back all the same
        record = DuelRecord(SimpleNamespace(load=dict, save=lambda data: None))
        main = Log(monkeypatch, tracked=ROWS[0], read=self.DASH)
        assert main.track_begin(record, main.journal_tracked(), NAMES) and main.now_tracked == '新芽山谷强者对决·一'
        main.track_end(record)
        assert main.now_tracked == ROWS[0] and record.tracked is None
        # In a later run
        main = Log(monkeypatch, tracked='新芽山谷强者对决·一', read=self.DASH)
        record.tracked_set(ROWS[0])
        main.track_end(record, visited=gate_quest_names())
        assert main.now_tracked == ROWS[0] and record.tracked is None
        # None was tracked
        main = Log(monkeypatch, tracked='新芽山谷强者对决·一', read=self.DASH)
        record.tracked_set('')
        main.track_end(record, visited=gate_quest_names())
        assert main.now_tracked == '' and record.tracked is None

    def test_dash_on_the_players_quest(self, monkeypatch):
        # Which part it is can not be noted: nothing is changed
        record = DuelRecord(SimpleNamespace(load=dict, save=lambda data: None))
        main = Log(monkeypatch, tracked='缘结一会·二', read=self.DASH)
        assert not main.track_begin(record, main.journal_tracked(), NAMES)
        assert main.taps == 0 and record.tracked is None
