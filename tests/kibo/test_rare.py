"""
The search for the 珍迹 kibo of a map: refresh, order of the points, what is asked of the game and what is kept
"""
import math
import time
from datetime import datetime
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from alasio.base.timer import Timer

from assets.map.bigmap.asset import BIGMAP_RARE_CARD
from module.base.button import Button
from module.base.server_day import SERVER_TZ
from module.config.config import Config
from tasks.combat.enemy import EnemyBar, enemy_bars
from tasks.kibo import shiny, special_catch
from tasks.kibo.keywords.rare_spot import RARE_SPOTS
from tasks.kibo.marker import RARE_ICON, marker_over_crosshair, rare_markers, special_markers
from tasks.kibo.rare import CATCH_TRIES, MARK_SIMILARITY, KiboRare, RareRecord, map_mark, rare_order, rare_refresh
from tasks.kibo.special import RARE_SPECIES
from tasks.kibo.special_catch import RareSign, SpecialKiboCatch, bar_share, rare_height, rare_plates
from tasks.map.bigmap.bigmap import MAP_TAP_AREA
from tasks.map.keywords import MapMarkerType, Teleport

VALLEY, CITY = 100000, 101000


def at(*args):
    return datetime(*args, tzinfo=SERVER_TZ).timestamp()


class TestPlan:
    def test_data(self):
        assert {row[0] for row in RARE_SPOTS.values()} == RARE_SPECIES
        assert [len(RARE_SPOTS[p][3]) for p in (VALLEY, CITY)] == [10, 7]
        assert [m.cn for m in MapMarkerType.instances.values() if RARE_ICON in m.icon_files] == ['珍迹奇波']
        assert rare_height(VALLEY, (-70, 380)) == RARE_SPOTS[VALLEY][3][9][1] and rare_height(VALLEY, (0, 0)) is None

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
        # Seen on the HUD, a neighbour's icon covers it on the map
        self.on_hud, self.result = False, 'caught'
        self.__dict__['minimap'] = SimpleNamespace(plane=VALLEY, position=None)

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
        self.minimap.position = (position[0] + (150. if index in self.unreached else 11.), position[1])
        return index not in (*self.unreached, *self.gave_up)

    # Points at which the walk gives up close by
    gave_up = ()

    def rare_hud(self, plane, position):
        return self.look(plane) if self.on_hud else None

    def rare_mark(self, plane, position):
        return None if self.on_hud else self.look(plane)

    def look(self, plane):
        if self.kibo is not None and math.dist(self.kibo, self.here) <= RARE_SPOTS[plane][2]:
            return self.kibo
        return None

    def rare_run(self, position):
        self.ran.append(position)
        self.card = self.result != 'caught'
        return self.result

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

    @pytest.mark.parametrize('on_hud', [False, True])
    def test_walk_gives_up_close_by(self, on_hud):
        """Live 12-22: 11 m from the kibo the walk said it had not arrived, and the arrow covered the mark"""
        x, _, z = RARE_SPOTS[VALLEY][3][9]
        task = Search(kibo=(x, z))
        task.gave_up, task.on_hud = range(10), on_hud
        task.rare_visit(VALLEY, limit())
        assert task.ran == [(x, z)] and not task.rare_record.row(VALLEY)['failed']

    def test_still_there(self):
        """Not caught: straight to it in the next runs, a few times"""
        x, _, z = RARE_SPOTS[VALLEY][3][6]
        task = Search(kibo=(x, z))
        task.result = 'left'
        task.config.override(SpecialKibo_Rare='weaken')
        task.rare_visit(VALLEY, limit())
        for tries in range(2, CATCH_TRIES + 3):
            task.went.clear()
            task.rare_visit(VALLEY, limit())
            assert task.went == ([6] if tries <= CATCH_TRIES else [])
        assert len(task.ran) == CATCH_TRIES

    def test_gone_whatever_the_throws_said(self):
        x, _, z = RARE_SPOTS[VALLEY][3][6]
        task = Search(kibo=(x, z))
        run = task.rare_run
        task.rare_run = lambda position: run(position) and setattr(task, 'card', False)
        task.result = 'gone'
        task.rare_visit(VALLEY, limit())
        assert task.rare_record.row(VALLEY)['state'] == 'done'

    def test_caught_by_the_player(self):
        """The notice that was here is gone before the search ended"""
        task = Search()
        task.rare_visit(VALLEY, limit(0))
        task.card = False
        assert task.rare_visit(VALLEY, limit()) is False
        assert task.rare_record.row(VALLEY)['state'] == 'done' and not task.went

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


def load(name):
    return cv2.cvtColor(cv2.imread(f'collection/kibo/{name}.webp'), cv2.COLOR_BGR2RGB)


class TestFrames:
    """12-22: 星云伊欧 on point 10 of 新芽山谷, from the map to the catch"""

    @pytest.mark.parametrize('name, there', [('rare_map_covered', True), ('rare_map_none', False)])
    def test_map(self, name, there):
        image = load(name)
        assert bool(Button(BIGMAP_RARE_CARD).match(image)) is there
        score, (x, y) = map_mark(image, MAP_TAP_AREA)
        assert (score >= MARK_SIMILARITY) is there
        if there:
            assert math.dist((x, y), (635, 383)) < 8

    @pytest.mark.parametrize('name, markers, plates', [
        ('rare_marker', 1, 0), ('rare_plate', 0, 1), ('rare_lock_plate', 0, 1), ('rare_gone', 0, 0)])
    def test_signs(self, name, markers, plates):
        image = load(name)
        assert len(rare_markers(image)) == markers and not special_markers(image)
        found = rare_plates(image)
        assert len(found) == plates
        # The rate covers the end of the name under a lock: enough to aim at, not to hit
        assert all(sign.is_plain is ('lock' not in name) for sign in found)

    def test_lock(self):
        image = load('rare_lock_marker')
        x, _ = marker_over_crosshair(image, rare=True).point
        assert abs(x - 640) < 45
        # Neither is the other kind's
        assert marker_over_crosshair(image) is None
        assert marker_over_crosshair(load('special_lock_marker'), rare=True) is None

    def test_level(self, main):
        main.device.image = load('rare_plate')
        assert main.rare_level() == 45

    def test_neighbour(self, main):
        """The 火岩灵 has a plate without the icon of a kibo: nothing is hit with it in sight"""
        main.device.image = load('rare_marker')
        assert main.signs() and not main.rare_alone()

    @pytest.mark.parametrize('name, index, share', [
        ('combat/enemy_mobs', 0, .6), ('combat/enemy_mobs', 1, .6), ('combat/enemy_mobs', 2, .52),
        ('kibo/special_plate_fight', 0, 1.)])
    def test_bar_share(self, name, index, share):
        image = cv2.cvtColor(cv2.imread(f'collection/{name}.webp'), cv2.COLOR_BGR2RGB)
        assert bar_share(image, enemy_bars(image)[index]) == pytest.approx(share, abs=.07)


class Looker(SpecialKiboCatch):
    """On still frames, or on what the detectors are said to see"""

    def __init__(self, config):
        super().__init__(config, device=SimpleNamespace(image=np.zeros((720, 1280, 3), np.uint8)))
        self._rare = True
        self.near = False

    def loop(self, **kwargs):
        return iter(range(2))

    def is_in_main(self):
        return True

    def special_near(self):
        return self.near


@pytest.fixture
def main():
    return Looker(Config('template'))


class TestGuard:
    """What is aimed at and hit is the 珍迹 kibo, never the 火岩灵 next to it"""

    @pytest.fixture(autouse=True)
    def seen(self, monkeypatch):
        """Plates (name, icon) and bars on screen, the level above the bars"""
        seen = SimpleNamespace(plates=[], bars=[], level='Lv.45', markers=[], labels=[])
        plate = lambda name, icon: SimpleNamespace(name=name, icon=icon, body=(icon[0], icon[1] + 60))  # noqa: E731
        monkeypatch.setattr(special_catch, 'kibo_plates', lambda image: [plate(*row) for row in seen.plates])
        monkeypatch.setattr(special_catch, 'has_label', lambda image, plate: True)
        monkeypatch.setattr(special_catch, 'plate_name', lambda image, plate: plate.name)
        monkeypatch.setattr(special_catch, 'enemy_bars', lambda image: [EnemyBar(*bar) for bar in seen.bars])
        monkeypatch.setattr(special_catch, 'read_labels', lambda image: [
            SimpleNamespace(name=name, x=x, y=y) for name, (x, y) in seen.plates + seen.labels])
        monkeypatch.setattr(special_catch, 'rare_markers', lambda image: seen.markers)
        monkeypatch.setattr(special_catch, 'marker_over_crosshair', lambda image, rare: None)
        monkeypatch.setattr(special_catch.Ocr, 'ocr_single_line', lambda self, image: seen.level)
        return seen

    def test_aim(self, main, seen):
        seen.plates = [('火岩灵', (640, 300)), ('', (600, 300))]
        assert main.special_target() is None and not main.signs()
        seen.plates.append(('星云伊欧', (900, 300)))
        assert main.special_target() == ((900, 360), 'plate')

    def test_bar(self, main, seen):
        main._rare_level = 45
        seen.bars = [(600, 200, 80, 4)]
        assert main.special_target() is None, 'it was never hit'
        main._rare_share = .9
        assert main.special_target() == ((640, 247), 'bar') and main.signs()
        for level, bars in (('Lv.43', seen.bars), ('', seen.bars), ('Lv.45', seen.bars * 2)):
            seen.level, seen.bars = level, bars
            assert main.special_target() is None and not main.signs()

    @pytest.mark.parametrize('plates, bars, alone', [
        ([('星云伊欧', (640, 300))], [], True),
        # Off to the side, a neighbour, one without a readable name, a fight, a tag
        ([('星云伊欧', (1000, 300))], [], False),
        ([('星云伊欧', (640, 300)), ('火岩灵', (900, 300))], [], False),
        ([('星云伊欧', (640, 300)), ('', (900, 300))], [], False),
        ([('星云伊欧', (640, 300))], [(600, 200, 80, 4)], False),
        ([('异色星云伊欧', (640, 300))], [], False),
        ([], [], False)])
    def test_first_hit(self, main, seen, plates, bars, alone):
        seen.plates, seen.bars = plates, bars
        assert main.rare_alone() is alone
        main.near = True
        assert not main.rare_alone()

    def test_next_hit(self, main, seen):
        main._rare_level, main._rare_share = 45, .9
        seen.bars, seen.labels = [(600, 200, 80, 4)], [('', (605, 183))]
        assert main.rare_alone()
        seen.labels.append(('火岩灵', (900, 183)))
        assert not main.rare_alone()
        seen.labels.pop()
        seen.level = 'Lv.43'
        assert not main.rare_alone()

    def test_level(self, main, seen):
        seen.plates = [('星云伊欧', (640, 300))]
        assert main.rare_level() == 45
        seen.plates = [('闪光星云伊欧', (640, 300))]
        assert main.rare_level() == 0, 'a tag: cards only'
        assert main.rare_beatable() is None

    def test_sign(self):
        assert not RareSign((0, 0), (0, 0), '星彩星云伊欧').is_plain and not RareSign((0, 0), (0, 0)).is_plain


class TestWeek:
    """rare_week_done() as it is: it crashed on the live search of 12-22"""

    def test_two_a_week(self, main, monkeypatch):
        record = shiny.ShinyRecord(None, readonly=True)
        monkeypatch.setattr(shiny.ShinyRecord, 'for_config', classmethod(lambda cls, config: record))
        main.special_name = '星云伊欧'
        assert main.rare_week_done() is False
        record.add('caught', '珍迹奇波 星云伊欧')
        record.add('caught', '珍迹奇波 绒心布里尼')
        record.add('left', '珍迹奇波 星云伊欧')
        record.add('caught', '珍迹奇波 星云伊欧', now=time.time() - 8 * 86400)
        assert main.rare_week_done() is False
        record.add('caught', '珍迹奇波 星云伊欧')
        assert main.rare_week_done() is True
