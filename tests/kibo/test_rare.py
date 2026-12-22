"""
The search for the 珍迹 kibo of a map: refresh, order of the points, what is asked of the game and what is kept
"""
import math
from datetime import datetime
from types import SimpleNamespace

import pytest

from alasio.base.timer import Timer

from module.base.server_day import SERVER_TZ
from module.config.config import Config
from tasks.kibo import rare
from tasks.kibo.keywords.rare_spot import RARE_SPOTS
from tasks.kibo.rare import KiboRare, RareRecord, rare_order, rare_refresh
from tasks.kibo.special import RARE_SPECIES
from tasks.map.keywords import MapMarkerType, Teleport

VALLEY, CITY = 100000, 101000


def at(*args):
    return datetime(*args, tzinfo=SERVER_TZ).timestamp()


class TestPlan:
    def test_data(self):
        assert {row[0] for row in RARE_SPOTS.values()} == RARE_SPECIES
        assert [len(RARE_SPOTS[p][3]) for p in (VALLEY, CITY)] == [10, 7]
        assert MapMarkerType.find(rare.RARE_MARK).cn == '珍迹奇波'

    @pytest.mark.parametrize('now, refresh', [
        ((2026, 12, 22, 20, 0), (2026, 12, 21, 4)), ((2026, 12, 21, 3, 59), (2026, 12, 17, 4)),
        ((2026, 12, 21, 4, 0), (2026, 12, 21, 4)), ((2026, 12, 27, 23, 0), (2026, 12, 24, 4)),
    ])
    def test_refresh(self, now, refresh):
        assert rare_refresh((1, 4), at(*now)) == at(*refresh)

    def test_order(self):
        """The points in range of a landing come first"""
        landings = [t for t in Teleport.instances.values() if t.kind != 'gate' and t.landing
                    and t.arrival_plane_id == VALLEY]
        order = rare_order(RARE_SPOTS[VALLEY][3], landings)
        assert len(order) == 10
        assert [m for _, m in order] == sorted(m for _, m in order)
        assert {i + 1 for i, _ in order[:4]} == {2, 6, 9, 10}
        assert rare_order(RARE_SPOTS[VALLEY][3], []) == []

    def test_record(self):
        record = RareRecord(None, readonly=True)
        row = record.row(VALLEY, now=at(2026, 12, 22, 20))
        row.update(state='none', visited=[1, 2])
        assert record.row(VALLEY, now=at(2026, 12, 23, 20)) is row
        assert record.row(VALLEY, now=at(2026, 12, 24, 5))['visited'] == []


class Search(KiboRare):
    def __init__(self, search='search', card=True, kibo=None, week_done=False, unreached=()):
        self.config = Config('template')
        self.config.override(KiboRare_Search=search)
        self.device = SimpleNamespace(image=None)
        self.card, self.kibo, self.week_done, self.unreached = card, kibo, week_done, unreached
        self.went, self.reports, self.ran = [], [], []
        self.here = None

    def rare_card(self, plane):
        return self.card

    def rare_week_done(self):
        return self.week_done

    def rare_landings(self, plane):
        return [SimpleNamespace(landing=(RARE_SPOTS[plane][3][3][0], RARE_SPOTS[plane][3][3][2], 0.))]

    def world_goto(self, plane, position, threshold=None, height=None, allow_teleport=True):
        points = [(x, z) for x, _, z in RARE_SPOTS[plane][3]]
        index = min(range(len(points)), key=lambda i: math.dist(points[i], position))
        self.went.append(index)
        self.here = position
        return index not in self.unreached

    def rare_mark(self, plane, position):
        if self.kibo is not None and math.dist(self.kibo, self.here) <= RARE_SPOTS[plane][2]:
            return self.kibo
        return None

    def rare_run(self, position):
        self.ran.append(position)
        return 'caught'

    def special_report(self, status, kind, action):
        self.reports.append(status)


def limit(seconds=1000):
    return Timer(seconds).start()


class TestSearch:
    def test_found(self):
        x, _, z = RARE_SPOTS[VALLEY][3][6]
        task = Search(kibo=(x + 5, z))
        assert task.rare_visit(VALLEY, limit()) is False
        assert task.went[0] == 3 and task.went[-2:] == [6, 6]
        assert task.ran == [(x + 5, z)]
        assert task.reports == ['seen']
        assert task.rare_record.row(VALLEY)['state'] == 'done'
        # Until the next refresh nobody goes there again
        task.went.clear()
        assert task.rare_visit(VALLEY, limit()) is False
        assert task.went == []

    def test_none(self):
        task = Search()
        assert task.rare_visit(CITY, limit()) is False
        assert sorted(task.went) == list(range(7))
        assert task.reports == ['seen', 'left'] and not task.ran

    @pytest.mark.parametrize('kwargs', [{'search': 'notify'}, {'week_done': True}])
    def test_only_told(self, kwargs):
        """One message a refresh, nobody walks"""
        task = Search(**kwargs)
        for _ in range(2):
            assert task.rare_visit(VALLEY, limit()) is False
        assert task.reports == ['seen'] and not task.went

    @pytest.mark.parametrize('card', [False, None])
    def test_no_notice(self, card):
        task = Search(card=card)
        assert task.rare_visit(VALLEY, limit()) is False
        assert not task.reports and not task.went
        assert task.rare_record.row(VALLEY)['state'] == ''

    def test_time_up(self):
        """What is left is looked at in the next run"""
        task = Search()
        assert task.rare_visit(VALLEY, limit(0)) is True
        assert task.reports == ['seen'] and not task.went
        task.rare_record.row(VALLEY)['visited'] += [0, 1, 2]
        task.rare_visit(VALLEY, limit())
        assert sorted(task.went) == [3, 4, 5, 6, 7, 8, 9]

    def test_unreached(self):
        """A point that can not be reached does not keep the task running for ever"""
        task = Search(unreached=(2,))
        assert task.rare_visit(VALLEY, limit()) is True
        assert task.rare_visit(VALLEY, limit()) is False
        assert task.went.count(2) == 2 and len(task.went) == 11
        assert task.rare_record.row(VALLEY)['state'] == 'none'
