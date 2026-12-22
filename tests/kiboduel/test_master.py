from types import SimpleNamespace

import pytest

from tasks.kiboduel.keywords import DuelArea
from tasks.kiboduel.kiboduel import KiboDuel
from tasks.kiboduel.master import master_of, master_row
from tasks.kiboduel.record import DuelRecord

TERARA = master_of(DuelArea.find(103))
BOX = (850, 340, 1000, 365)
DONE_3 = [(name, True) for name in ('金尼', '巴鲁恩', '莉古', '坚尾', '赫露娅')]


class FakeFile:
    def __init__(self):
        self.data = {}

    def load(self):
        return self.data

    def save(self, data):
        self.data = data


def test_masters():
    # The quests of nine levels are a talk, a duel and a talk; the one of 弗利斯 Ⅸ is a course with four duels indoors
    masters = {a.id: master_of(a) for a in DuelArea.instances.values() if a.quest}
    assert [m.stage for m in masters.values() if m] == [3001, 3002, 3003, 3004, 3005, 3006, 3007, 3008, 3009]
    assert masters.pop(209) is None and all(masters.values())
    assert TERARA.quest == 400102 and TERARA.plane == 100000 and TERARA.position == (-212.89, -585.82)


class TestRow:
    def test_step(self):
        assert master_row([('了解奇波对决', BOX)], TERARA) == ('talk', BOX)
        assert master_row([('与忒拉拉进行奇波对决', BOX)], TERARA) == ('duel', BOX)
        assert master_row([('强者对决', BOX)], TERARA) == ('talk', BOX)

    def test_jp(self):
        assert master_row([('キボファイトについて知る', BOX)], TERARA) == ('talk', BOX)
        assert master_row([('テララとキボファイトを行う', BOX)], TERARA) == ('duel', BOX)

    def test_only_rows_of_the_quest(self):
        # What else a character of the story may offer: a gift, another quest, a duel of the region
        others = [('交谈', BOX), ('赠礼', BOX), ('奇波对决·燎焰', BOX), ('与璐璐卡进行奇波对决', BOX)]
        assert master_row(others, TERARA) is None
        assert master_row([*others, ('强者对决', (1, 2, 3, 4))], TERARA) == ('talk', (1, 2, 3, 4))


class Visit(KiboDuel):
    """A visit to the master without a device: the rows he shows one after the other, the results of the duels"""

    def __init__(self, rows, results=(), reached=True, pages=()):
        self.rows, self.results, self.is_reached = list(rows), list(results), reached
        self.pages = dict(pages)
        self.calls = []

    def world_goto(self, plane, position, threshold=1, height=None):
        return self.is_reached

    def master_row_wait(self, master):
        return self.rows[0] if self.rows else ''

    def master_tap(self, master, kind):
        self.calls.append(kind)
        page = self.pages.get(kind, 'prep' if kind == 'duel' else 'talk')
        if page:
            self.rows.pop(0)
        return page

    def duel_start(self):
        return True

    def duel_fight(self, stage, record):
        self.calls.append(stage)
        return self.results.pop(0), 1

    def duel_exit(self):
        self.calls.append('exit')

    def ui_goto_main(self):
        self.calls.append('main')


class TestVisit:
    def test_whole_quest(self):
        main = Visit(['talk', 'duel', 'talk'], ['victory'])
        assert main.duel_master(TERARA, DuelRecord(FakeFile())) == (True, 1)
        assert main.calls == ['talk', 'duel', 3001, 'exit', 'talk', 'main']

    def test_goes_on_where_it_stands(self):
        # The duel was won in a run that ended before the last talk
        main = Visit(['talk'])
        assert main.duel_master(TERARA, DuelRecord(FakeFile())) == (True, 0)

    def test_the_talk_opens_the_duel(self):
        main = Visit(['talk', 'talk'], ['victory'], pages={'talk': 'prep'})
        main.results.append('victory')
        assert main.duel_master(TERARA, DuelRecord(FakeFile()))[0]

    def test_lost(self):
        main = Visit(['duel', 'talk'], ['defeat'])
        assert main.duel_master(TERARA, DuelRecord(FakeFile())) == (False, 1)
        assert main.calls[-1] == 'main' and 'talk' not in main.calls

    def test_stuck_talk(self):
        main = Visit(['talk'], pages={'talk': ''})
        assert main.duel_master(TERARA, DuelRecord(FakeFile())) == (False, 0)
        assert main.calls == ['talk', 'main']

    @pytest.mark.parametrize('main', [Visit([]), Visit(['talk'], reached=False)])
    def test_not_there(self, main):
        record = DuelRecord(FakeFile())
        assert main.duel_master(TERARA, record) == (False, 0)
        assert record.away(3001) and not record.parked(3001)


class TestNext:
    def test_after_the_last_duelist(self):
        record = DuelRecord(FakeFile())
        main = Visit([])
        assert main.duel_master_next([(3, DONE_3)], record) == TERARA
        assert main.duel_master_next([(3, [*DONE_3[:-1], ('赫露娅', False)])], record) is None
        assert main.duel_master_next([(3, DONE_3)], record, skip={3001}) is None

    def test_waits_like_a_duelist(self):
        record = DuelRecord(FakeFile())
        main = Visit([])
        record.power = 200
        record.lost(3001, 200)
        record.lost(3001, 200)
        assert main.duel_master_next([(3, DONE_3)], record) is None
        record.power = 210
        assert main.duel_master_next([(3, DONE_3)], record) == TERARA

    def test_visited_once_a_run(self, monkeypatch):
        # The level does not open: the run ends with the quest named, it does not visit him again
        main = Visit([])
        record = DuelRecord(FakeFile())
        visits = []
        monkeypatch.setattr(DuelRecord, 'for_config', classmethod(lambda cls, config: record))
        main.config = SimpleNamespace()
        main.duel_map_open = main.duel_map_panel_close = lambda: True
        main.duel_map_leave = lambda: None
        main.duel_pick = lambda record, skip: (None, None, [(3, DONE_3)])
        main.duel_master = lambda master, record: visits.append(master.stage) or (False, 1)
        assert main.duel_challenges() == 1
        assert visits == [3001] and record.quests == ['新芽山谷强者对决·一']
