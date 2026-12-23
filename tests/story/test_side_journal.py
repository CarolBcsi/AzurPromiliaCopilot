from types import SimpleNamespace

import numpy as np
import pytest

from alasio.base.image.imfile import image_load
from alasio.testing.screenshot import image

from tasks.story.side_journal import OCR_JOURNAL_PANEL, SideJournal, TrackedNote, closest, quests_listed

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


def test_closest():
    rows = [(name, index) for index, name in enumerate(ROWS)]
    assert closest('缘结一会·二', rows) == 2 and closest('缘结一会·一', rows) == 1
    assert closest('新芽山各强者对决·一', rows) == 4
    assert closest('缘结一会·三', rows) is None
    assert closest('木灵朵与巨树之家', rows) is None and closest('宝石之争', []) is None


class FakeFile:
    def __init__(self):
        self.data = None

    def exists(self):
        return self.data is not None

    def load(self):
        return self.data

    def save(self, data):
        self.data = data


class Log(SideJournal):
    """
    The quest log on tab 长路余音: opens on the tracked quest at the top. A tap on a row selects it, 追踪目标 tracks
    it and leaves for the big map; taps number `lost` do nothing
    """

    def __init__(self, monkeypatch, tracked='', rows=ROWS, lost=()):
        self.rows, self.now_tracked, self.lost = list(rows), tracked, lost
        self.opened, self.selected, self.taps, self.now = False, '', 0, 0.
        self.file = FakeFile()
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

    def track_note(self):
        return TrackedNote(self.file)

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
        return self.now_tracked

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
        assert main.track((ROWS[0],)) is True and main.now_tracked == ROWS[0]

    def test_not_in_the_log(self, monkeypatch):
        main = Log(monkeypatch, tracked=ROWS[0], rows=ROWS[:4])
        assert main.track(NAMES) is None and main.taps == 0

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


class TestNote:
    PLAYER, DUEL, SIDE = ROWS[0], (ROWS[4],), (ROWS[3],)

    def begin(self, main, names):
        return main.track_begin(main.journal_tracked(), names)

    def test_one_run(self, monkeypatch):
        main = Log(monkeypatch, tracked=self.PLAYER)
        assert self.begin(main, self.DUEL) and main.now_tracked == self.DUEL[0]
        main.track_end()
        assert main.now_tracked == self.PLAYER and main.track_note().name is None

    def test_nothing_noted(self, monkeypatch):
        # Not even a look at the quest log
        main = Log(monkeypatch, tracked=self.PLAYER)
        main.track_end(later=True)
        assert not main.opened and main.file.data is None

    def test_two_tasks(self, monkeypatch):
        # One died with its quest tracked, the next one does not take that for the player's
        main = Log(monkeypatch, tracked=self.PLAYER)
        self.begin(main, self.DUEL)
        self.begin(main, self.SIDE)
        note = main.track_note()
        assert note.name == self.PLAYER and note.ours == [*self.DUEL, *self.SIDE]
        main.track_end(later=True)
        assert main.now_tracked == self.PLAYER

    def test_chosen_since(self, monkeypatch):
        main = Log(monkeypatch, tracked=self.PLAYER)
        self.begin(main, self.DUEL)
        main.now_tracked, main.opened = ROWS[5], False
        main.track_end(later=True)
        assert main.now_tracked == ROWS[5] and main.track_note().name is None

    def test_tracked_by_the_game_in_the_run(self, monkeypatch):
        main = Log(monkeypatch, tracked=self.PLAYER)
        self.begin(main, self.DUEL)
        main.now_tracked, main.opened = ROWS[5], False
        main.track_end()
        assert main.now_tracked == self.PLAYER

    def test_none_tracked(self, monkeypatch):
        main = Log(monkeypatch, tracked='')
        self.begin(main, self.DUEL)
        assert main.track_note().name == ''
        main.track_end()
        assert main.now_tracked == '' and main.track_note().name is None

    def test_not_put_back(self, monkeypatch):
        main = Log(monkeypatch, tracked=self.PLAYER)
        self.begin(main, self.DUEL)
        main.lost = range(1, 99)
        main.track_end()
        assert main.track_note().name == self.PLAYER
        main.lost = ()
        main.track_end(later=True)
        assert main.now_tracked == self.PLAYER and main.track_note().name is None
