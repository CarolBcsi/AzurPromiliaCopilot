"""
The search for the 珍迹 kibo of a map: refresh, order of the points, what is asked of the game and what is kept
"""
import math
import time
from datetime import datetime, timedelta
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from alasio.base.timer import Timer, getnow

from assets.map.bigmap.asset import BIGMAP_RARE_CARD
from module import notify
from module.base.button import Button
from module.base.lang import game_lang, set_game_lang
from module.base.server_day import SERVER_TZ
from module.config.config import Config
from module.exception import GameStuckError, RequestHumanTakeover
from tasks.combat.enemy import EnemyBar, enemy_bars
from tasks.kibo import rare, rare_record, shiny, special, special_catch
from tasks.kibo.keywords import KiboSpecies
from tasks.kibo.keywords.rare_spot import RARE_SPOTS
from tasks.kibo.marker import RARE_ICON, SpecialMarker, marker_over_crosshair, rare_markers, special_markers
from tasks.kibo.plate import KiboPlate
from tasks.kibo.rare import MARK_SIMILARITY, KiboRare, map_mark, rare_order
from tasks.kibo.rare_record import CATCH_TRIES, RareRecord, rare_open, rare_refresh
from tasks.kibo.special import RARE_SPECIES
from tasks.kibo.special_catch import RareSign, SpecialKiboCatch, bar_share, rare_body, rare_height, rare_plates
from tasks.map.bigmap.bigmap import MAP_TAP_AREA
from tasks.map.keywords import MapMarkerType, Teleport
from tasks.map.world.world import World
from tasks.stroll import census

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
        self.on_hud, self.result, self.error = False, 'caught', None
        # The big map says nothing, kibo or not
        self.never_told = False
        self.__dict__['minimap'] = SimpleNamespace(plane=VALLEY, position=None)

    def rare_card(self, plane):
        return self.card

    def rare_week_done(self, plane):
        return self.week_done

    def rare_landings(self, plane):
        return [SimpleNamespace(landing=(RARE_SPOTS[plane][3][3][0], RARE_SPOTS[plane][3][3][2], 0.))]

    def world_goto(self, plane, position, threshold=None, height=None, allow_teleport=True):
        points = [(x, z) for x, _, z in RARE_SPOTS[plane][3]]
        index = min(range(len(points)), key=lambda i: math.dist(points[i], position))
        self.went.append(index)
        self.here, self.threshold = position, threshold
        self.minimap.position = (position[0] + (150. if index in self.unreached else 11.), position[1])
        return index not in (*self.unreached, *self.gave_up)

    # The big map does not open, and the name of what was caught last
    map_shut, caught_kibo = False, None
    # Points at which the walk gives up close by
    gave_up = ()

    def rare_hud(self, plane, position):
        return self.look(plane) if self.on_hud else None

    def rare_mark(self, plane, position):
        if self.map_shut:
            return None
        return False if self.on_hud else self.look(plane) or False

    def look(self, plane):
        if self.kibo is not None and math.dist(self.kibo, self.here) <= RARE_SPOTS[plane][2]:
            return self.kibo
        return None

    def rare_run(self, position, counted=False):
        assert counted
        self.ran.append(position)
        if self.error is not None:
            raise self.error
        if not self.never_told:
            self.card = self.result != 'caught'
        return self.result

    def special_report(self, status, kind, action, plane=None, end=False):
        assert plane is not None
        self.reports.append(status)


def limit(seconds=1000):
    return Timer(seconds).start()


class TestBlind:
    """12-24 to 12-27: four times no notice on 弗利斯城邦, and 绒心布里尼 stood on point 2"""

    @pytest.fixture(autouse=True)
    def codex(self, monkeypatch):
        self.missing = {RARE_SPOTS[CITY][0]}
        monkeypatch.setattr(rare, 'first_catches', lambda config, species: self.missing & set(species))

    def task(self, kibo=None, **kwargs):
        task = Search(card=False, kibo=kibo, **kwargs)
        task.never_told, task.minimap.plane = True, CITY
        task.config.override(SpecialKibo_Rare='weaken')
        return task

    def test_found(self):
        x, _, z = RARE_SPOTS[CITY][3][1]
        task = self.task(kibo=(x, z))
        assert task.rare_visit(CITY, limit()) is False
        row = task.rare_record.row(CITY)
        assert task.ran == [(x, z)] and row['state'] == 'done' and not row['empty']

    def test_none(self):
        """Every place once, from near by, until the next refresh. Nobody is told of a kibo that nobody saw"""
        task = self.task()
        for _ in range(2):
            assert task.rare_visit(CITY, limit()) is False
        assert sorted(task.went) == list(range(7)) and task.threshold == rare.BLIND_METRES and not task.reports
        assert task.rare_record.row(CITY)['state'] == 'none'

    def test_time_up(self):
        task = self.task()
        assert task.rare_visit(CITY, limit(0)) is True
        task.rare_record.row(CITY)['visited'] += [0, 1, 2]
        task.rare_visit(CITY, limit())
        assert sorted(task.went) == [3, 4, 5, 6]

    @pytest.mark.parametrize('search, missing', [('search', False), ('notify', True)])
    def test_taken_as_none(self, search, missing):
        """Who has it, or does not search, loses no time"""
        if not missing:
            self.missing.clear()
        task = self.task(search=search)
        assert task.rare_visit(CITY, limit()) is False
        row = task.rare_record.row(CITY)
        assert not task.went and not task.reports and row['empty'] and row['state'] == ''

    def test_not_caught(self):
        """No notice after the try is no proof that it is gone. The next runs go straight to it"""
        x, _, z = RARE_SPOTS[CITY][3][1]
        task = self.task(kibo=(x, z))
        task.result = 'left'
        task.rare_visit(CITY, limit())
        row = task.rare_record.row(CITY)
        assert row['state'] == 'found'
        task.went.clear()
        # Something beside it was caught
        task.result, task.caught_kibo = 'caught', KiboSpecies.instances[RARE_SPOTS[VALLEY][0]]
        task.rare_visit(CITY, limit())
        assert task.went == [1] and row['state'] == 'found' and len(task.ran) == 2

    def test_a_notice_that_goes(self):
        """There was one since the refresh: then its end is the end of the kibo, also on this map"""
        task = self.task()
        task.card = True
        task.rare_visit(CITY, limit(0))
        task.card = False
        assert task.rare_visit(CITY, limit()) is False
        assert task.rare_record.row(CITY)['state'] == 'done' and not task.went

    def test_a_late_notice(self):
        """After every place was looked at in vain: one message, and all of them again as with any notice"""
        task = self.task()
        task.rare_visit(CITY, limit())
        task.went.clear()
        task.card = True
        assert task.rare_visit(CITY, limit()) is False
        assert task.reports == ['seen', 'left'] and task.threshold == rare.LOOK_METRES
        assert sorted(task.went) == list(range(7)) and task.rare_record.row(CITY)['state'] == 'none'
        # That one is the end
        task.went.clear()
        assert task.rare_visit(CITY, limit()) is False
        assert not task.went and task.reports == ['seen', 'left']

    def test_a_late_notice_half_way(self):
        task = self.task()
        task.rare_visit(CITY, limit(0))
        row = task.rare_record.row(CITY)
        row['visited'] += [0, 1, 2]
        row['failed'] += [3]
        task.card = True
        task.rare_visit(CITY, limit())
        assert sorted(task.went) == list(range(7)) and task.reports == ['seen', 'left']

    def test_a_late_notice_of_a_found_one(self):
        """Its place stays, and the end of the notice is its end from then on, also if the search is off meanwhile"""
        x, _, z = RARE_SPOTS[CITY][3][1]
        task = self.task(kibo=(x, z))
        task.result = 'left'
        task.rare_visit(CITY, limit())
        task.card = True
        task.config.override(KiboRare_Search='notify')
        task.rare_visit(CITY, limit())
        row = task.rare_record.row(CITY)
        assert row['state'] == 'found' and row['notice'] and tuple(row['position']) == (x, z)
        task.card = False
        task.rare_visit(CITY, limit())
        assert row['state'] == 'done'

    def test_not_looked_at(self):
        """A place whose big map did not open is looked at again"""
        task = self.task()
        task.map_shut = True
        assert task.rare_visit(CITY, limit()) is True
        row = task.rare_record.row(CITY)
        assert not row['visited'] and sorted(row['failed']) == list(range(7)) and row['state'] == ''

    @pytest.mark.parametrize('metres, looked', [(35., True), (60., False)])
    def test_near_enough(self, metres, looked):
        task = self.task()

        def world_goto(plane, position, **kwargs):
            task.here = position
            task.minimap.position = (position[0] + metres, position[1])
            return False

        task.world_goto = world_goto
        task.rare_visit(CITY, limit())
        assert bool(task.rare_record.row(CITY)['visited']) is looked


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

    def test_errors_are_tries(self):
        x, _, z = RARE_SPOTS[VALLEY][3][6]
        task = Search(kibo=(x, z))
        task.config.override(SpecialKibo_Rare='weaken')
        task.error = GameStuckError('stuck')
        for _ in range(CATCH_TRIES):
            with pytest.raises(GameStuckError):
                task.rare_visit(VALLEY, limit())
        assert task.rare_visit(VALLEY, limit()) is False and len(task.ran) == CATCH_TRIES

    @pytest.mark.parametrize('full, lost, result', [(True, False, 'box_full'), (False, True, 'lost')])
    def test_no_card_may_fly(self, monkeypatch, full, lost, result):
        """A full house, or too many cards lost today: that was no try, on any day of the week"""
        x, _, z = RARE_SPOTS[VALLEY][3][6]
        task = Search(kibo=(x, z))
        task.config.override(SpecialKibo_Rare='weaken')
        monkeypatch.setattr(special_catch, 'kibo_box_is_full', lambda config, old=False: full)
        monkeypatch.setattr(special_catch, 'LostCards', SimpleNamespace(
            for_config=lambda config: SimpleNamespace(is_over=lambda special: lost)))
        ends = []
        task.special_result = lambda result, kind: ends.append(result) or result
        task.rare_run = SpecialKiboCatch.rare_run.__get__(task)
        for _ in range(CATCH_TRIES + 1):
            task.rare_visit(VALLEY, limit())
        assert ends == [result] * (CATCH_TRIES + 1)
        row = task.rare_record.row(VALLEY)
        assert row['tries'] == 0 and row['state'] == 'found' and not task.rare_record.is_over(VALLEY)

    def test_no_way_for_nothing(self, monkeypatch):
        """Too many cards lost today: nobody walks, and tomorrow the search goes on"""
        x, _, z = RARE_SPOTS[VALLEY][3][6]
        task = Search(kibo=(x, z))
        task.config.override(SpecialKibo_Rare='weaken')
        over = [True]
        monkeypatch.setattr(rare, 'LostCards', SimpleNamespace(
            for_config=lambda config: SimpleNamespace(is_over=lambda special: special and over[0])))
        assert task.rare_visit(VALLEY, limit()) is False
        assert task.reports == ['seen'] and not task.went and not task.ran
        assert task.rare_record.row(VALLEY)['state'] == 'seen'
        over[0] = False
        task.rare_visit(VALLEY, limit())
        assert task.ran and task.rare_record.row(VALLEY)['state'] == 'done'

    def test_wait_stops_once(self):
        """The player starts APC again: it is not stopped by the same kibo until the next refresh"""
        x, _, z = RARE_SPOTS[VALLEY][3][6]
        task = Search(kibo=(x, z))
        task.config.override(SpecialKibo_Rare='wait')
        task.error = RequestHumanTakeover('here')
        with pytest.raises(RequestHumanTakeover):
            task.rare_visit(VALLEY, limit())
        assert task.rare_visit(VALLEY, limit()) is False and len(task.ran) == 1

    def test_error_on_the_way(self):
        """A point whose way ends in an error is given up like one that was not reached"""
        task = Search()
        goto = task.world_goto

        def stuck(plane, position, **kwargs):
            goto(plane, position, **kwargs)
            if task.went[-1] == 3:
                raise GameStuckError('stuck')
            return True

        task.world_goto = stuck
        for _ in range(2):
            with pytest.raises(GameStuckError):
                task.rare_visit(VALLEY, limit())
        assert task.rare_visit(VALLEY, limit()) is False
        assert task.went.count(3) == 2 and task.rare_record.row(VALLEY)['state'] == 'none'

    def test_walk_given_up(self):
        """
        Once more after the other points, then not on the same day. The two walks of a day are one try of the refresh
        """
        task = Search()
        goto = task.world_goto

        def far(plane, position, **kwargs):
            goto(plane, position, **kwargs)
            task.walk_given_up = 'no nearer than 300 m in 15 s' if task.went[-1] == 3 else ''
            if task.walk_given_up:
                task.__dict__['minimap'].position = (5000., 5000.)
            return not task.walk_given_up

        task.world_goto = far
        assert task.rare_visit(VALLEY, limit()) is False
        assert task.rare_visit(VALLEY, limit()) is False
        assert task.went.count(3) == 2 and task.went[-1] == 3
        row = task.rare_record.row(VALLEY)
        assert row['state'] == 'seen' and row['failed'] == [3]
        task.rare_record.row(VALLEY)['given_up']['day'] = '2026-01-01'
        assert task.rare_visit(VALLEY, limit()) is False
        assert task.went.count(3) == 4 and row['failed'] == [3, 3] and row['state'] == 'none'

    def test_other_tasks_keep_out(self, monkeypatch):
        """The mark on the census stays for days, also after the catch"""
        record = RareRecord(None, readonly=True)
        monkeypatch.setattr(RareRecord, 'for_config', classmethod(lambda cls, config: record))
        monkeypatch.setattr(census.Census, 'near', lambda *args, **kwargs: ('rare_kibo', 10., 20.))
        world = World(Config('template'), device=SimpleNamespace(image=None))
        world.config.override(SpecialKibo_Rare='weaken')
        world.__dict__['minimap'] = SimpleNamespace(plane=VALLEY, position=(0., 0.))
        world._special_armed = True
        assert world.is_rare_kibo()
        for change in ({'state': 'done'}, {'state': 'found', 'tries': CATCH_TRIES}):
            record.row(VALLEY).update(change)
            world._rare_time = 0.
            assert not world.is_rare_kibo()

    def test_a_marker_on_the_way(self, monkeypatch):
        """The big map was not opened near it. For a player who wants only a message it is one, for each kibo"""
        record, x, z = RareRecord(None, readonly=True), 4.4, -278.1
        monkeypatch.setattr(RareRecord, 'for_config', classmethod(lambda cls, config: record))
        monkeypatch.setattr(census.Census, 'near', lambda *args, **kwargs: None)
        monkeypatch.setattr(special, '_RARE_LEFT', [])
        world = World(Config('template'), device=SimpleNamespace(image=None))
        world.__dict__['minimap'] = SimpleNamespace(plane=VALLEY, position=(x + 70., z))
        world._special_armed = True

        def told(reaction):
            world.config.override(SpecialKibo_Rare=reaction)
            world._rare_time, world._rare_position = 0., None
            return world.is_rare_kibo() and world._rare_position == (x, z)

        assert not told('notify') and not told('weaken')
        world.rare_seen_add()
        assert told('notify') and told('weaken')
        world.minimap.position = (x + 90., z)
        assert not told('notify') and not told('weaken')
        world.minimap.position = (x + 70., z)
        record.row(VALLEY)['told'] = True
        assert not told('notify') and told('weaken')
        special.special_left_add(VALLEY, (x, z), rows=special._RARE_LEFT)
        assert not told('weaken')

    def test_gone_whatever_the_throws_said(self):
        x, _, z = RARE_SPOTS[VALLEY][3][6]
        task = Search(kibo=(x, z))
        run = task.rare_run
        task.rare_run = lambda position, **kwargs: run(position, **kwargs) and setattr(task, 'card', False)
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
        row = task.rare_record.row(VALLEY)
        assert row['state'] == '' and bool(row.get('empty')) == (card is False)
        # Its notice came late
        task.card = True
        task.rare_visit(VALLEY, limit(0))
        assert row['state'] == 'seen' and not row['empty']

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


class TestOpen:
    """If a place of the house is kept for it"""

    @pytest.fixture
    def config(self, monkeypatch):
        """KiboRare is due, nobody looked at the maps since the refresh, nothing caught, no card lost"""
        self.record, self.shiny = RareRecord(None, readonly=True), SimpleNamespace(rows=[])
        monkeypatch.setattr(RareRecord, 'for_config', classmethod(lambda cls, config: self.record))
        monkeypatch.setattr(shiny.ShinyRecord, 'for_config', classmethod(lambda cls, config: self.shiny))
        self.over = False
        monkeypatch.setattr(rare_record, 'LostCards', SimpleNamespace(
            for_config=lambda config: SimpleNamespace(is_over=lambda special: special and self.over)))
        config = Config('template')
        config.override(SpecialKibo_Rare='weaken')
        self.settings = {'Enable': True, 'Search': 'search', 'NextRun': getnow() - timedelta(hours=1)}
        monkeypatch.setattr(config, 'cross_get', lambda task, group, arg, default=None: self.settings[arg])
        return config

    def test_until_the_run_of_today_is_over(self, config):
        assert rare_open(config) == [VALLEY, CITY]
        reset = config.servertime.get_next_update('04:00')
        # Full house: again in two hours. Done: tomorrow
        self.settings['NextRun'] = reset - timedelta(seconds=1)
        assert rare_open(config) == [VALLEY, CITY]
        self.settings['NextRun'] = reset
        assert rare_open(config) == []

    @pytest.mark.parametrize('change', [
        {'Enable': False}, {'Search': 'notify'}, {'Rare': 'notify'}, {'Rare': 'wait'}, {'over': True}])
    def test_only_who_wants_it_caught(self, config, change):
        self.over = change.get('over', False)
        config.override(SpecialKibo_Rare=change.get('Rare', 'weaken'))
        self.settings.update(change)
        assert rare_open(config) == []

    @pytest.mark.parametrize('row, there', [
        ({'state': 'seen'}, True), ({'state': 'found', 'tries': 1}, True), ({'state': 'found', 'tries': 3}, False),
        ({'state': 'none'}, False), ({'state': 'done'}, False), ({'empty': True}, False)])
    def test_maps(self, config, row, there):
        self.record.row(VALLEY).update(row)
        assert rare_open(config) == [VALLEY] * there + [CITY]

    def test_two_a_week(self, config):
        name = '珍迹奇波 ' + KiboSpecies.instances[RARE_SPOTS[VALLEY][0]].cn
        self.shiny.rows = [{'status': 'caught', 'name': name, 'time': time.time()}]
        assert rare_open(config) == [VALLEY, CITY]
        self.shiny.rows *= 2
        assert rare_open(config) == [CITY]

    def test_the_template_keeps_none(self):
        assert rare_open(Config('template')) == []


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
        assert all(sign.is_plain for sign in found)

    def test_lock(self):
        image = load('rare_lock_marker')
        x, _ = marker_over_crosshair(image, rare=True).point
        assert abs(x - 640) < 45
        # Neither is the other kind's
        assert marker_over_crosshair(image) is None
        assert marker_over_crosshair(load('special_lock_marker'), rare=True) is None

    @pytest.mark.parametrize('icon, scale, body', [
        # 星云伊欧 on 12-15, 绒心布里尼 on 12-27: the middle of the body as it is on the pictures
        ((329, 265), 1., (314, 326)), ((660, 292), 1., (629, 360)), ((670, 269), .98, (633, 353)),
        ((540, 188), .98, (534, 260)), ((665, 214), .98, (632, 296)), ((486, 217), 1.12, (474, 326)),
        ((692, 247), 1.29, (660, 360)), ((917, 357), 1.48, (890, 520))])
    def test_body(self, icon, scale, body):
        x, y = rare_body(KiboPlate(icon, .9, scale=scale))
        assert abs(x - body[0]) <= 20 and abs(y - body[1]) <= 21

    def test_level(self, main):
        main.device.image = load('rare_plate')
        assert main.rare_level() == 45

    @pytest.mark.parametrize('tagged', [False, True])
    @pytest.mark.parametrize('zoom', [1.2, 1.5, 2.])
    def test_any_size(self, main, zoom, tagged):
        """
        Close by its plate is bigger: the frame blown up round it, the label of another marker on its left taken out,
        two more letters in front of the name for a tag
        """
        image = load('rare_plate')
        image[240:290, 219:277] = image[295, 277]
        if tagged:
            image[269:286, 274:291] = image[269:286, 291:308]
        w, h = int(1280 / zoom), int(720 / zoom)
        x, y = max(329 - w // 2, 0), max(265 - h // 2, 0)
        main.device.image = cv2.resize(image[y:y + h, x:x + w], (1280, 720), interpolation=cv2.INTER_CUBIC)
        sign, = rare_plates(main.device.image)
        assert sign.scale > 1.1 and sign.is_plain is not tagged
        assert main.rare_level() == (0 if tagged else 45)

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

    def loop(self, timeout=1, **kwargs):
        for _ in range(int(timeout * 10)):
            self.tick()
            self.device.image = self.device.image.copy()
            yield

    def is_in_main(self):
        return True

    def special_near(self):
        return self.near


@pytest.fixture
def main(clock):
    main = Looker(Config('template'))

    def tick():
        clock.tick(.1)
        main.device.frame_time = 1000. + clock.perf_counter()

    main.tick = tick
    return main


class TestGuard:
    """What is aimed at and hit is the 珍迹 kibo, never the 火岩灵 next to it"""

    @pytest.fixture(autouse=True)
    def seen(self, monkeypatch):
        """Plates (name, icon) and bars on screen, the level above the bars"""
        seen = SimpleNamespace(plates=[], bars=[], level='Lv.45', markers=[], labels=[], why='', star=None)
        plate = lambda name, icon: KiboPlate(icon, 1., 1., name=name)  # noqa: E731
        for name in ('guard_plates', 'starlink_plates'):
            monkeypatch.setattr(special_catch, name, lambda image, **kwargs: [plate(*row) for row in seen.plates])
        monkeypatch.setattr(special_catch, 'has_label', lambda image, plate: True)
        monkeypatch.setattr(special_catch, 'plate_name', lambda image, plate: plate.name)
        monkeypatch.setattr(special_catch, 'plate_scale', lambda image, plate: plate.scale)
        monkeypatch.setattr(special_catch, 'plate_rare', lambda image, plate: (
            plate.name, seen.why if plate.name == '星云伊欧' else 'text'))
        monkeypatch.setattr(special_catch, 'enemy_bars', lambda image: [EnemyBar(*bar) for bar in seen.bars])
        monkeypatch.setattr(special_catch, 'read_labels', lambda image: [
            SimpleNamespace(name=name, x=x, y=y, h=16) for name, (x, y) in seen.labels + [
                (name, (x - 33, y - 8)) for name, (x, y) in seen.plates]])
        monkeypatch.setattr(special_catch, 'rare_markers', lambda image: seen.markers)
        monkeypatch.setattr(special_catch, 'marker_over_crosshair', lambda image, rare: None)
        monkeypatch.setattr(special_catch.Ocr, 'ocr_single_line', lambda self, image: seen.level)
        monkeypatch.setattr(special_catch, 'lock_star', lambda image: seen.star)
        monkeypatch.setattr('tasks.kibo.plate.plate_scale', lambda image, plate: plate.scale)
        monkeypatch.setattr(special_catch, 'bar_share', lambda image, bar: bar.w / 100)
        return seen

    @pytest.fixture
    def lock(self, main):
        main.let_go = []
        main.kibo_lock_off = lambda: main.let_go.append('off')
        main.special_frame = lambda what: main.let_go.append(what)
        return main

    def test_aim(self, main, seen):
        seen.plates = [('火岩灵', (640, 300)), ('', (600, 300))]
        assert main.special_target() is None and not main.signs()
        seen.plates.append(('星云伊欧', (900, 300)))
        assert main.special_target() == ((886, 387), 'plate')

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
        *(([(tag + '星云伊欧', (640, 300))], [], False) for tag in ('异色', '色', '异巴', '光', '彩')),
        ([], [], False)])
    def test_first_hit(self, main, seen, plates, bars, alone):
        seen.plates, seen.bars = plates, bars
        assert main.rare_alone() is alone
        main.near = True
        assert not main.rare_alone()

    @pytest.mark.parametrize('plates, waited', [
        # It walks 150 px between two looks (JP 12-29 13:09), and is behind a bush for a moment
        (lambda at: [('星云伊欧', (500 + int(at / .5) % 3 * 150, 300))], 2.),
        (lambda at: [('星云伊欧', (640, 300))] if at < .5 or at > 1.9 else [], 2.),
        # First seen a while after she looks
        (lambda at: [('星云伊欧', (640, 300))] if at > 1.4 else [], 3.5),
        # Two of that name: only one can be it, and which one came just now is not known
        (lambda at: [('星云伊欧', (640, 300)), ('星云伊欧', (700, 300))][:1 if at < 1. else 2], None)])
    def test_not_before_its_word_had_the_time_to_come(self, main, seen, plates, waited):
        tick, start = main.tick, []

        def later():
            tick()
            start.append(main.device.frame_time)
            seen.plates = plates(start[-1] - start[0])

        main.tick, main.rare_labels = later, lambda *args, **kwargs: True
        assert main.rare_alone() is (waited is not None)
        assert waited is None or start[-1] - start[0] == pytest.approx(waited, abs=.11)

    @pytest.mark.parametrize('why', ['place', 'word', 'text', 'icon', 'special'])
    def test_not_sure(self, main, seen, why):
        """The letters on the screen are more than its name, or something may be above it"""
        seen.plates, seen.why = [('星云伊欧', (640, 300))], why
        assert not main.rare_alone() and main.rare_level() == 0

    @pytest.mark.parametrize('why, ends', [('word', False), ('text', False), ('place', False), ('special', True)])
    def test_a_look_that_tells_nothing_does_not_count(self, main, seen, why, ends):
        """JP 12-29: 1 of 24 looks for a hit got past them, each doubt ended it"""
        tick, start = main.tick, []
        seen.plates = [('星云伊欧', (640, 300))]

        def later():
            tick()
            start.append(main.device.frame_time)
            seen.why = why if .5 < start[-1] - start[0] < 2.5 else ''

        main.tick = later
        assert main.rare_alone() is not ends
        assert start[-1] - start[0] == pytest.approx(.6 if ends else 2.5, abs=.11)
        start.clear()
        # No level comes of such a look either
        main.tick = lambda: (later(), setattr(seen, 'why', why if start[-1] - start[0] < 1. else ''))
        assert main.rare_level() == (0 if ends else 45)

    @pytest.mark.parametrize('labels, alone', [
        # Its own name may be unread there, it is told by its place. One read in two blocks of the screen is one
        ([(608, 293)], True), ([(608, 293), (606, 292)], True),
        # The same name at another place is another one, and so are two in its place. None: it is not read
        ([(608, 293), (700, 293)], False), ([(608, 293), (608, 330)], False), ([(608, 288), (608, 296)], False),
        ([(700, 293)], False), ([], False)])
    def test_the_level_of_something_else(self, main, seen, monkeypatch, labels, alone):
        monkeypatch.setattr(special_catch, 'read_labels', lambda image: [
            SimpleNamespace(name='', x=x, y=y, h=16) for x, y in labels])
        seen.plates = [('星云伊欧', (640, 300))]
        assert main.rare_alone() is alone

    @pytest.mark.parametrize('star, plates, bars, why, locked', [
        ((620, 370), [('星云伊欧', (640, 300))], [], '', True),
        # Nothing tells what is locked on, or it is something else: beside it, above it, or below two plates
        (None, [('星云伊欧', (640, 300))], [], '', False),
        ((760, 370), [('星云伊欧', (640, 300))], [], '', False),
        ((620, 280), [('星云伊欧', (640, 300))], [], '', False),
        ((620, 370), [('星云伊欧', (640, 300)), ('火岩灵', (660, 290))], [], '', False),
        ((620, 370), [('星云伊欧', (640, 300)), ('火岩灵', (900, 290))], [], '', True),
        ((620, 370), [('火岩灵', (640, 300))], [], '', False),
        # Its plate went, another one fights, it has a tag or may have one
        ((620, 370), [], [], '', False),
        ((620, 370), [('星云伊欧', (640, 300))], [(600, 200, 80, 4)], '', False),
        ((620, 370), [('星云伊欧', (640, 300))], [], 'special', False),
        ((620, 370), [('星云伊欧', (640, 300))], [], 'word', False)])
    def test_the_look_before_the_first_hit(self, lock, seen, star, plates, bars, why, locked):
        seen.star, seen.plates, seen.bars, seen.why = star, plates, bars, why
        assert lock.rare_locked() is locked
        assert lock.let_go == ([] if locked else ['rare_lock', 'off']) and lock._rare_never is (why == 'special')
        lock.near = True
        assert not lock.rare_locked()

    @pytest.mark.parametrize('star, plate, locked', [
        # JP 12-31 07:17:55, the first star on a 珍迹 one: 1 px too near to its plate for what was measured on others.
        # 09:19 on another one behind it, 43 and 38 px below, and it was hit
        ((541, 229), (557, 174, 1.12), True), ((541, 222), (557, 174, 1.12), False),
        ((541, 217), (557, 174, 1.12), False)])
    def test_the_star_on_a_calm_one(self, lock, seen, monkeypatch, star, plate, locked):
        x, y, scale = plate
        monkeypatch.setattr(special_catch, 'guard_plates', lambda image: [
            KiboPlate((x, y), 1., scale, name='星云伊欧')])
        seen.star = star
        assert lock.rare_locked() is locked

    def test_the_star_under_its_marker(self, lock, seen):
        """Its marker does not tell what is locked on, beside it or behind it"""
        seen.star, seen.markers = (499, 227), [SpecialMarker((496, 167), 10, similarity=1.)]
        assert not lock.rare_locked()

    def test_the_star_stays_where_it_walks_on(self, lock, seen):
        """JP 12-31 09:19: it walked past what was locked on"""
        seen.star, tick, looks = (620, 370), lock.tick, []

        def later():
            tick()
            looks.append(1)
            seen.plates = [('星云伊欧', (460 + 60 * len(looks), 300))]

        lock.tick = later
        assert not lock.rare_locked()

    @pytest.mark.parametrize('star, bars, level, locked', [
        ((652, 290), [(600, 200, 80, 4)], 'Lv.45', True),
        # At half its HP the bar ends over the middle of the kibo
        ((652, 290), [(600, 200, 50, 4)], 'Lv.45', True), ((620, 290), [(600, 200, 50, 4)], 'Lv.45', False),
        (None, [(600, 200, 80, 4)], 'Lv.45', False), ((800, 290), [(600, 200, 80, 4)], 'Lv.45', False),
        ((652, 180), [(600, 200, 80, 4)], 'Lv.45', False), ((652, 290), [(600, 200, 80, 4)], 'Lv.57', False),
        ((652, 290), [(600, 200, 80, 4), (900, 200, 80, 4)], 'Lv.45', False), ((652, 290), [], 'Lv.45', False)])
    def test_the_look_before_the_next_hit(self, lock, seen, star, bars, level, locked):
        lock._rare_level, lock._rare_share = 45, .8
        seen.star, seen.bars, seen.level = star, bars, level
        assert lock.rare_locked() is locked
        lock.near = True
        assert not lock.rare_locked()

    def test_the_star_comes_after_the_tap(self, lock, seen):
        """And what counts is there on the picture with it, not on one before"""
        seen.plates, tick, looks = [('星云伊欧', (640, 300))], lock.tick, []

        def later():
            tick()
            looks.append(1)
            seen.star = (620, 370) if len(looks) > 6 else None
            seen.why = 'special' if tagged and len(looks) > 6 else ''

        lock.tick = later
        for tagged in (False, True):
            looks.clear()
            assert lock.rare_locked() is not tagged and len(looks) == (7 if tagged else 11)

    def test_late_pictures_before_a_hit(self, lock, seen):
        seen.star, seen.plates = (620, 370), [('星云伊欧', (640, 300))]
        lock.is_picture_late = lambda: True
        assert not lock.rare_locked()

    @pytest.mark.parametrize('reads, level', [
        # JP 12-29: 56 and 65 for 55 on 3 of 41 plates
        (['Lv.65', 'Lv.55', 'Lv.55'], 55), (['Lv.65', 'Lv.55', 'Lv.56', '', 'Lv.65', 'Lv.65'], 65), (['Lv.65'], 0),
        (['Lv.55', '', 'Lv.65', '', '', 'Lv.56'], 0)])
    def test_two_looks_at_its_level(self, main, seen, reads, level):
        seen.plates, tick, left = [('星云伊欧', (640, 300))], main.tick, list(reads)

        def later():
            tick()
            seen.level = left.pop(0) if left else ''

        main.tick = later
        assert main.rare_level() == level
        # Its bar is told by any of them
        seen.plates, seen.bars, main._rare_awake = [], [(600, 200, 80, 4)], True
        for seen.level in {*reads} - {''} - set(left):
            assert main.special_target() == ((640, 247), 'bar')

    @pytest.mark.parametrize('level, own', [
        # 55 on its plate, and once 56: read there. キノカ of Lv.57 lives beside it (JP 12-31)
        (55, True), (56, True), (57, False), (54, False), (53, False), (58, False), (65, False)])
    def test_the_bar_of_a_neighbour_after_a_hit(self, main, seen, level, own):
        """One digit off with the star of lock-on under it: no hit and no card goes by that bar"""
        main._rare_level, main._rare_reads, main._rare_awake, main._rare_hits = 55, {55: 3, 56: 1}, True, 1
        seen.bars, seen.star, seen.level = [(600, 200, 80, 4)], (652, 290), f'Lv.{level}'
        assert bool(main.signs()) is own and (main.rare_bar() is not None) is own
        assert main.special_target() == (((640, 247), 'bar') if own else None)
        assert main._rare_reads == {55: 3, 56: 1}

    def test_no_hit_after_the_bar_of_a_neighbour(self, main, seen):
        """The hit was at Lv.57 beside its Lv.55: what lost HP there is not measured, only cards from then on"""
        main._rare_level, main._rare_reads, main._special_at, hits = 55, {55: 3}, (0., 0.), []
        main.rare_alone, main.is_field_locked_on, main.is_picture_late = lambda: True, lambda: True, lambda: False
        main.rare_locked, main.kibo_lock_off = lambda: True, lambda: True

        def hit(taps):
            hits.append(taps)
            seen.bars, seen.star, seen.level = [(600, 200, 80, 4)], (652, 290), 'Lv.57'

        main.field_attack = hit
        main.rare_weaken()
        assert hits == [1] and main._rare_hits_over and not main._rare_share and 57 not in main._rare_reads

    def test_plain_on_two_frames(self, main, seen):
        """Its marker alone tells nothing about a tag"""
        seen.markers = [SimpleNamespace(point=(640, 300), side='')]
        assert not main.rare_alone()

    @pytest.mark.parametrize('level, team, beatable', [
        (45, 80, True), (45, 81, None), (45, 0, None), (0, 80, None), (55, 50, True), (55, 49, False)])
    def test_levels(self, main, monkeypatch, level, team, beatable):
        main.rare_level = lambda: level
        monkeypatch.setattr(main.config.GrowTeamLevel, 'update', lambda: None)
        main.config.GrowTeamLevel.Value = team
        assert main.rare_beatable() is beatable

    def test_next_hit(self, main, seen):
        main._rare_level, main._rare_share = 45, .9
        seen.bars, seen.labels = [(600, 200, 80, 4)], [('', (605, 183))]
        assert main.rare_alone()
        for labels in ([*seen.labels, ('火岩灵', (900, 183))], [('火岩灵', (900, 183))], []):
            seen.labels = labels
            assert not main.rare_alone()
        seen.labels = [('', (605, 183))]
        seen.level = 'Lv.43'
        assert not main.rare_alone()

    @pytest.mark.parametrize('texts, found', [
        # 12-28: the level of an elite stands farther right, 林蓬蓬 of Lv.57 fought with it
        (('6 Lv.55 ELITE',), 0), (('Lv.55',), 0), (('6 Lv.55 ELITE', 'Lv.57'), 0), (('Lv.57', 'Lv.55 ELITE'), 1),
        (('Lv.55', 'Lv.57'), None), (('Lv.55 ELITE', 'Lv.55 ELITE'), None), (('Lv.57 ELITE',), None)])
    def test_bar_after_a_card(self, main, seen, monkeypatch, texts, found):
        main._rare_level = 55
        seen.bars = [(100 + 300 * n, 200, 80, 4) for n in range(len(texts))]
        monkeypatch.setattr(special_catch, 'Ocr', lambda area, name: SimpleNamespace(
            ocr_single_line=lambda image: texts[(area[0] + 2 - 100) // 300][:None if area[2] - area[0] > 80 else 5]))
        assert not main.signs(), 'no card reached it, it has its plate'
        main._rare_awake = True
        assert [sign.body[0] for sign in main.signs()] == ([] if found is None else [140 + 300 * found])
        # Its share is read too high on the bar of an elite, that could kill it. And nothing is hit next to another one
        seen.labels = [('', (105, 183))]
        main._rare_share = .9
        assert main.rare_alone() is (texts == ('Lv.55',)) and (main.rare_bar() is not None) is (texts == ('Lv.55',))

    def test_bar_after_a_hit_that_was_not_measured(self, main, seen, monkeypatch):
        """An effect hides its HP, its name is gone: cards fly at its bar all the same"""
        main._rare_level, seen.level = 55, 'Lv.55'
        alone = iter([True, False])
        main.rare_alone, main.is_field_locked_on = lambda: next(alone), lambda: True
        main.is_picture_late = lambda: False
        main.field_attack, main.rare_settled = lambda taps: None, lambda seconds: 0.
        main.rare_locked, main.kibo_lock_off = lambda: True, lambda: True
        main.rare_weaken()
        seen.bars = [(600, 200, 80, 4)]
        assert not main._rare_share and main._rare_hits == 1 and main.special_target() == ((640, 247), 'bar')

    def test_its_plate_goes_before_its_marker(self, main, seen, monkeypatch):
        monkeypatch.setattr(special_catch, 'marker_over_crosshair', lambda image, rare: SimpleNamespace(
            point=(640, 250), distance=9))
        assert main.special_target()[1] == 'marker'
        seen.plates = [('星云伊欧', (700, 300))]
        assert main.special_target() == ((686, 387), 'plate')

    def test_level(self, main, seen):
        seen.plates = [('星云伊欧', (640, 300))]
        assert main.rare_level() == 45
        seen.plates = [('闪光星云伊欧', (640, 300))]
        assert main.rare_level() == 0, 'a tag: cards only'
        assert main.rare_beatable() is None and main._rare_level == 45, 'its bar is told by it'

    @pytest.mark.parametrize('name, why', [('礼ュリ', 'text'), ('モフリーネ', 'place')])
    def test_level_of_a_name_not_read_right(self, main, seen, monkeypatch, name, why):
        """JP 12-29: no level, so its bar would not have been known after a card hit it"""
        sign = RareSign((640, 300), (620, 370), name, why=why)
        monkeypatch.setattr(special_catch, 'rare_plates', lambda image, hit=True, starlink=False: [sign])
        main._rare_level, seen.level = 0, 'Lv.55'
        assert main.rare_level() == 0 and main.rare_beatable() is None and main._rare_level == 55
        monkeypatch.setattr(special_catch, 'rare_plates', lambda image, hit=True, starlink=False: [])
        seen.bars, main._rare_awake = [(600, 200, 80, 4)], True
        assert main.special_target() == ((640, 247), 'bar')
        # Looked at again in the same catch it is kept, but not for the next kibo
        assert main._rare_unread and main.rare_beatable() is None and main._rare_level == 55
        main._rare_unread = False
        assert main.rare_beatable() is None and main._rare_level == 0

    def test_sign(self):
        assert RareSign((0, 0), (0, 0), '星云伊欧', why='').is_plain
        assert not RareSign((0, 0), (0, 0), '星云伊欧', why='word').is_plain
        assert not RareSign((0, 0), (0, 0), '星云伊欧').is_plain, 'not looked at'


class TestNameSign:
    """JP 12-29: ネビュリオン 8 to 10 m off was read as 「礼ュリ」, no card in 7 aims"""

    @pytest.fixture
    def plate(self, monkeypatch):
        text = SimpleNamespace(lang='jp', name='礼ュリ', kibo='ネビュリオン')
        monkeypatch.setattr(special_catch, 'guard_plates', lambda image: [KiboPlate((600, 300), 1., 1.)])
        monkeypatch.setattr(special_catch, 'has_label', lambda image, plate: True)
        monkeypatch.setattr(special_catch, 'plate_name', lambda image, plate: text.name)
        monkeypatch.setattr(special_catch, 'plate_kibo', lambda image, plate: text.kibo)
        monkeypatch.setattr(special_catch, 'game_lang', lambda: text.lang)
        return text

    @staticmethod
    def signs(hit):
        return len(rare_plates(np.zeros((720, 1280, 3), np.uint8), hit=hit))

    def test_read_again(self, plate):
        assert self.signs(hit=False) == 1

    @pytest.mark.parametrize('name, known', [('jp_rare_name_known', True), ('jp_rare_name_unread', False)])
    def test_on_its_plate(self, name, known):
        """JP 12-29 16:33, the plate alone on black. The first text is one wrong letter on both, that tells nothing"""
        plate = load(name)
        image = np.zeros((720, 1280, 3), np.uint8)
        image[300:300 + plate.shape[0], 600:600 + plate.shape[1]] = plate
        before = game_lang()
        set_game_lang('jp')
        try:
            found, = special_catch.guard_plates(image)
            assert special_catch.is_rare_plate(image, found) is known
            assert [sign.is_plain for sign in rare_plates(image)] == [True] * known
            assert len(rare_plates(image, hit=False)) == known
        finally:
            set_game_lang(before)

    def test_nothing_is_hit_by_it(self, plate):
        assert self.signs(hit=True) == 1
        assert not any(sign.is_plain for sign in rare_plates(np.zeros((720, 1280, 3), np.uint8)))

    @pytest.mark.parametrize('kibo', ['', 'キノカ', 'シュネルフ'])
    def test_another_one(self, plate, kibo):
        plate.kibo = kibo
        assert not self.signs(hit=False)

    def test_one_letter_wrong(self, plate):
        # The owner's account 12-28, and nothing is read again there
        plate.lang, plate.name = 'cn', '城心布里尼'
        assert self.signs(hit=False) == 1
        plate.name = '礼ュリ'
        assert not self.signs(hit=False)


class TestStepOff:
    """12-28: 22 of 25 aims at 绒心布里尼 found nothing, it stood beside her"""

    @pytest.fixture
    def seen(self, main, monkeypatch):
        """She stands at (100, 100) and looks to the north"""
        seen = SimpleNamespace(sign=None, bars=[], markers=[], others=[], floor=lambda heading: 50., view=0.,
                               runs=[], turns=[], known=True)
        monkeypatch.setattr(special_catch, 'rare_plates', lambda image, hit=True, starlink=False: [
            seen.sign] if seen.sign else [])
        monkeypatch.setattr(special_catch, 'rare_markers', lambda image: seen.markers)
        monkeypatch.setattr(special_catch, 'enemy_bars', lambda image: seen.bars)
        monkeypatch.setattr('tasks.combat.enemy.enemy_bars', lambda image: seen.bars)
        monkeypatch.setattr(special_catch, 'load_navmesh', lambda plane: SimpleNamespace(vertex_y=1, tags=1))
        monkeypatch.setattr(special_catch, 'floor_ahead', lambda mesh, at, heading, metres, height=None: min(
            seen.floor(heading), metres))

        def others(image):
            # World bearings of other kibo, in the picture up to 45 degrees off the view
            off = [math.radians((bearing - seen.view + 180) % 360 - 180) for bearing in seen.others]
            return [SimpleNamespace(icon=(640 + special_catch.VIEW_FOCAL * math.tan(a), 300), name='木兜兜')
                    for a in off if abs(a) < math.radians(45)]

        monkeypatch.setattr(special_catch, 'guard_plates', others)
        monkeypatch.setattr(special_catch, 'has_label', lambda image, plate: True)
        monkeypatch.setattr(special_catch, 'plate_name', lambda image, plate: plate.name)
        main.__dict__['minimap'] = SimpleNamespace(plane=CITY, position=(100., 100.))
        main.__dict__['joystick'] = SimpleNamespace(
            camera=None, hold=lambda heading, seconds, run: seen.runs.append(
                (heading, seconds * special_catch.SEARCH_RUN)))
        main.device.screenshot = lambda: None
        main.is_field_combat = lambda: False
        main.special_step = main.special_here = main.special_turn = lambda *args: None
        main.special_camera = lambda camera: camera
        main.nav_height_here = lambda position: 10.
        main.field_search_fix = lambda seconds: SimpleNamespace(
            position=(100., 100.), camera=0.) if seen.known else None

        def look(turn):
            seen.turns.append(turn)
            seen.view += turn
            return True

        main.special_look_aside = look
        return seen

    @pytest.mark.parametrize('sign, metres, floor, way', [
        # JP 12-31 07:14:51: its plate for one look, then its marker for ten seconds
        (None, 12, 50., 6.), (None, 10, 50., 4.), (None, 0, 50., None), (None, 12, 3., 3.), (None, 12, 0., None),
        (1., None, 50., 4.), (1.48, None, 50., None), (None, None, 50., None)])
    def test_nearer_before_a_hit(self, main, seen, monkeypatch, sign, metres, floor, way):
        seen.sign = self.sign(640, sign) if sign else None
        seen.markers = [SpecialMarker((640, 200), metres, similarity=1.)] if metres is not None else []
        seen.floor = lambda heading: floor + special_catch.SEARCH_STOP
        main.rare_nearer()
        assert seen.runs == ([] if way is None else [(0., pytest.approx(way))])

    @staticmethod
    def sign(x, scale):
        return RareSign((x, 290), (x, 400), '绒心布里尼', scale=scale)

    @pytest.mark.parametrize('x, scale', [
        # As measured before the empty aims
        (532, 2.8), (448, 1.97), (810, 1.71), (640, 1.48), (655, 2.8), (864, 2.27), (502, 3.22), (412, 2.8),
        (808, 2.12), (443, 2.27), (953, 1.96), (754, 3.22)])
    def test_away_from_it(self, main, seen, x, scale):
        seen.sign = self.sign(x, scale)
        assert main.rare_step_off(False)
        (heading, metres), = seen.runs
        end = 100 + metres * math.sin(math.radians(heading)), 100 + metres * math.cos(math.radians(heading))
        assert 8 <= math.dist(end, main._special_at) <= 10 and metres <= 12
        assert abs((heading - seen.view + 180) % 360 - 180) <= special_catch.RARE_STEP_VIEW, 'she sees where she goes'

    @pytest.mark.parametrize('scale, empty, steps', [
        (.98, False, False), (1.12, False, False), (1.29, False, True), (.98, True, False), (1.12, True, True)])
    def test_near_enough(self, main, seen, scale, empty, steps):
        seen.sign = self.sign(640, scale)
        assert main.rare_step_off(empty) is steps is bool(seen.runs)

    def test_without_its_plate(self, main, seen):
        assert not main.rare_step_off(False)
        seen.markers = [SimpleNamespace(point=(640, 300), side='', distance=12)]
        assert not main.rare_step_off(True), 'its marker shows from 10 m on'
        seen.markers = []
        assert main.rare_step_off(True)
        assert len(seen.runs) == 1 and abs(seen.runs[0][0] - 180) < 1, 'straight back'

    def test_not_in_a_fight(self, main, seen):
        seen.sign, seen.bars = self.sign(532, 2.8), [EnemyBar(600, 200, 80, 4)]
        assert not main.rare_step_off(True) and not seen.runs and not seen.turns

    def test_a_fight_that_begins_meanwhile(self, main, seen):
        """No bar yet, the game tells of it. Or it begins while she looks where to go"""
        seen.sign, main.is_field_combat = self.sign(640, 1.29), lambda: True
        assert not main.rare_step_off(True) and not seen.runs and not seen.turns
        main.is_field_combat = lambda: bool(seen.turns)
        assert not main.rare_step_off(True) and not seen.runs and seen.turns

    def test_it_follows_her_each_time(self, main, seen, monkeypatch):
        """The steps end, and she is still near its place"""
        at, aims, places = [100., 100.], [], []
        main.field_search_fix = lambda seconds: SimpleNamespace(position=tuple(at), camera=seen.view)

        def hold(heading, seconds, run):
            for n, part in enumerate((math.sin, math.cos)):
                at[n] += seconds * special_catch.SEARCH_RUN * part(math.radians(heading))
            seen.view, seen.sign = heading, self.sign(640, 2.8)
            places.append(tuple(at))

        main.joystick.hold, seen.sign = hold, self.sign(640, 2.8)
        main.special_throw = lambda throws, min_rate: aims.append(len(places)) or 'none'
        main.special_approach = lambda around=False: 'sign' if len(aims) < 20 else None
        main.special_gone, main.throws_log = lambda: len(aims) >= 20, []
        main.special_name_thrown = main.rare_calmed = lambda *args: None
        main.is_hp_bar, main.hp_ratio = lambda: False, lambda: 1.
        assert main._special_catch() == 'gone' and len(aims) == 20
        assert len(places) == special_catch.RARE_STEPS and aims[:7] == [1, 2, 3, 4, 5, 6, 6]
        assert max(math.dist(place, (100., 100.)) for place in places) <= special_catch.RARE_ROAM

    def test_two_layers(self, main, seen, monkeypatch):
        """Hers is not known: that of the place it belongs to"""
        seen.sign, at = self.sign(532, 2.8), []
        monkeypatch.setattr(special_catch, 'floor_ahead', lambda mesh, here, heading, metres, height=None: at.append(
            height) or (metres if height == 239. else 0.))
        monkeypatch.setattr(special_catch, 'rare_height', lambda plane, position: 239.)
        assert not main.rare_step_off(False) and set(at) == {10.}
        main.nav_height_here = lambda position: None
        assert main.rare_step_off(False)

    def test_not_without_her_place(self, main, seen):
        seen.sign, seen.known = self.sign(532, 2.8), False
        assert not main.rare_step_off(True) and not seen.runs and not seen.turns

    def test_no_edge_and_no_other_kibo(self, main, seen):
        seen.sign = self.sign(640, 2.8)
        # It is right behind her: ahead is the way off. There the ground ends
        seen.floor = lambda heading: 3. if min(heading, 360 - heading) < 20 else 50.
        assert main.rare_step_off(False)
        first = seen.runs.pop()[0]
        assert 20 <= min(first, 360 - first) <= 40
        # And a 林蓬蓬 stands on that one
        seen.others, seen.view = [first], 0.
        assert main.rare_step_off(False)
        assert abs((seen.runs.pop()[0] - first + 180) % 360 - 180) > special_catch.RARE_STEP_ASIDE
        # Nowhere: she stays and faces it again
        faced = []
        main.special_turn = lambda: faced.append(main._special_at)
        seen.others, seen.view = list(range(0, 360, 20)), 0.
        assert not main.rare_step_off(False) and not seen.runs and faced
        seen.floor = lambda heading: 3.
        assert not main.rare_step_off(False) and not seen.runs

    @pytest.fixture
    def tries(self, main, monkeypatch):
        """_special_catch() with aims that find nothing"""
        done = []
        monkeypatch.setattr(special_catch, 'enemy_bars', lambda image: [])
        main.special_throw = lambda throws, min_rate: done.append('aim') or main.result
        main.rare_step_off = lambda empty: done.append(('step', empty)) or main.steps
        main.special_approach = lambda around=False: 'sign' if len(done) < 40 else None
        main.special_gone = lambda: len(done) >= 40
        main.special_name_thrown = main.special_step = main.rare_calmed = lambda *args: None
        main.is_special_hidden = main.is_hp_bar = lambda: False
        main.hp_ratio, main.throws_log, main.result, main.steps = lambda: 1., [], 'none', True
        return done

    def test_one_step_for_each_aim(self, main, tries):
        assert main._special_catch() == 'gone'
        steps = [n for n, row in enumerate(tries) if row != 'aim']
        assert tries[0] == ('step', False) and tries[1] == 'aim' and tries[2] == ('step', True)
        assert steps == list(range(0, 2 * special_catch.RARE_STEPS, 2)), 'so many in one catch'
        assert tries.count('aim') >= 20 and not main._rare_cards

    def test_far_enough(self, main, tries):
        main.steps = False
        assert main._special_catch() == 'gone'
        assert tries[:4] == [('step', False), 'aim', ('step', True), 'aim'], 'the aim comes at once'

    @pytest.mark.parametrize('metres, nearer', [(14., 2), (10., 0), (math.inf, 0)])
    def test_too_far_off_for_its_plate(self, main, tries, metres, nearer):
        # On to it, neither round it nor away from it, but not for ever if she gets no nearer
        ways, approach = [], main.special_approach
        main.special_approach = lambda around=False: ways.append(around) or approach()
        main.steps, main._rare_metres, main._special_covered = False, metres, True
        assert main._special_catch() == 'gone'
        first = [row for row in tries if row != 'aim'].index(('step', True))
        assert ways.index(True) == nearer and all(ways[nearer:]) and first == nearer + 1

    def test_an_ended_aim_tells_nothing(self, main, tries):
        # The game ended it, the finger was still down: no reason to step away
        main.aim_ended = True
        assert main._special_catch() == 'gone' and ('step', True) not in tries

    @pytest.mark.parametrize('result, awake', [('hit_failed', True), ('miss_refunded', False)])
    def test_a_card_wakes_it(self, main, tries, result, awake):
        main.result, main.throws_log = 'missed', [{'result': result}]
        main._special_catch()
        assert main._rare_awake is awake is bool(main._rare_cards)


class TestEmptyTries:
    """12-28: a whole try of ten aims in which no card flew at it was one of three"""

    def test_bounded(self, main):
        record = main.__dict__['rare_record'] = SimpleNamespace(rows={}, save=lambda: None)
        record.row = lambda plane: record.rows.setdefault(plane, {'tries': 0})
        left = []
        for _ in range(rare_record.EMPTY_TRIES + CATCH_TRIES):
            main.rare_count(CITY)
            main.rare_count_empty(CITY)
            left.append(record.rows[CITY]['tries'])
        assert left == [0] * rare_record.EMPTY_TRIES + [1, 2, 3]
        main.rare_count_empty(300000)


class TestWeek:
    """rare_week_done() as it is: it crashed on the live search of 12-22"""

    def test_two_a_week(self, main, monkeypatch):
        record = shiny.ShinyRecord(None, readonly=True)
        monkeypatch.setattr(shiny.ShinyRecord, 'for_config', classmethod(lambda cls, config: record))
        # Looked at on the big map: the character is elsewhere, or not located yet
        main.__dict__['minimap'] = SimpleNamespace(plane=None, position=None)
        main.special_name = 'what the showcase was read as'
        assert main.rare_week_done(VALLEY) is False
        record.add('caught', '珍迹奇波 星云伊欧')
        record.add('caught', '珍迹奇波 绒心布里尼')
        record.add('left', '珍迹奇波 星云伊欧')
        record.add('caught', '珍迹奇波 星云伊欧', now=time.time() - 8 * 86400)
        assert main.rare_week_done(VALLEY) is False
        # Read wrong, or in Japanese: its species counts
        record.add('caught', '珍迹奇波 星云伊', species=500220)
        assert main.rare_week_done(VALLEY) is True and main.rare_week_done(CITY) is False

    def test_seen_counted_once(self, monkeypatch):
        """The search goes on in a later run and ends without it: still one kibo on the dashboard"""
        record = shiny.ShinyRecord(None, readonly=True)
        monkeypatch.setattr(shiny.ShinyRecord, 'for_config', classmethod(lambda cls, config: record))
        monkeypatch.setattr(notify, 'notify_shiny', lambda config, **kwargs: True)
        added, rows = [], None
        for seconds in (0, 1000):
            task = Search()
            task.special_report = SpecialKiboCatch.special_report.__get__(task)
            monkeypatch.setattr(task.config.KiboShinySeen, 'add', lambda: added.append(1))
            rows = task.rare_record.planes = rows if rows is not None else task.rare_record.planes
            task.rare_visit(VALLEY, limit(seconds))
        assert [row['status'] for row in record.rows] == ['seen', 'left'] and len(added) == 1

    @pytest.mark.parametrize('here', [None, VALLEY, CITY])
    def test_from_any_map(self, monkeypatch, here):
        """Both 星云伊欧 of the week are caught: 绒心布里尼 is looked for, wherever the character stands"""
        # The expiry check of a record needs the server time of a real config
        monkeypatch.setattr('alasio.config.alasio.store_model.DashboardBase.is_expired', lambda self: False)
        record = shiny.ShinyRecord(None, readonly=True)
        monkeypatch.setattr(shiny.ShinyRecord, 'for_config', classmethod(lambda cls, config: record))
        sent = []
        monkeypatch.setattr(notify, 'notify_shiny', lambda config, **kwargs: sent.append(kwargs))
        for _ in range(2):
            record.add('caught', '珍迹奇波 星云伊欧', plane=VALLEY, species=500220)
        task = Search()
        for name in ('rare_week_done', 'special_report'):
            setattr(task, name, getattr(SpecialKiboCatch, name).__get__(task))
        task.minimap.plane, task.minimap.position = here, (1., 2.)
        assert task.rare_visit(VALLEY, limit()) is False and not task.went
        task.rare_visit(CITY, limit())
        assert len(task.went) == len(RARE_SPOTS[CITY][3])
        # The message names the map of the kibo, not a place of the character
        assert [(row['plane'], row['position']) for row in sent] == [
            ('新芽山谷', None), ('弗利斯城邦', None), ('弗利斯城邦', None)]
        assert [row['plane'] for row in record.rows[2:]] == [VALLEY, CITY, CITY]


class Hitter(Looker):
    """A bar that loses its parts one frame after the other"""

    def __init__(self, config, hit, lag=5):
        super().__init__(config)
        self.hit, self.lag, self.hp, self.coming, self.taps = hit, lag, 1., [], 0
        self.lowest, self.locks_off = 1., 0

    def loop(self, **kwargs):
        for _ in super().loop(**kwargs):
            if self.coming:
                self.hp -= self.coming.pop(0)
            yield

    def field_attack(self, taps=1):
        self.taps += 1
        self.coming = [0.] * self.lag + list(self.hit)

    def rare_alone(self):
        return True

    def rare_locked(self):
        return True

    def is_field_locked_on(self):
        return True

    def kibo_lock_off(self):
        self.locks_off += 1
        return True

    def rare_bar(self):
        return None if self.hp <= 0 else self.hp if self.taps else None


class TestWeaken:
    @pytest.mark.parametrize('hit, lag, taps, left', [
        # Parts are waited for, as late as they were on 12-22
        ((.06, .06, .06), 5, 4, .28), ((.15, .15, .15), 5, 1, .55), ((.04,), 12, 17, .32), ((.18,), 5, 4, .28)])
    def test_measured_to_the_end(self, clock, monkeypatch, hit, lag, taps, left):
        monkeypatch.setattr(special_catch, 'bar_share', lambda image, bar: bar)
        main = Hitter(Config('template'), hit, lag)
        main.tick = lambda: clock.tick(.1)
        for _ in range(20):
            if main._rare_hits_over:
                break
            main.rare_weaken()
        assert main._rare_hits_over and (main.taps, main.hp) == (taps, pytest.approx(left))

    def test_a_late_part_belongs_to_its_hit(self, clock, monkeypatch):
        """12 % at once and 12 % after the look: a hit of 24 %, no second one"""
        monkeypatch.setattr(special_catch, 'bar_share', lambda image, bar: bar)
        main = Hitter(Config('template'), (.12, *[0.] * 25, .12))
        main.tick = lambda: clock.tick(.1)
        # The look at the rate between two hits takes its time
        alone = main.rare_alone
        main.rare_alone = lambda: [None for _ in main.loop(timeout=3)] and alone()
        for _ in range(5):
            if not main._rare_hits_over:
                main.rare_weaken()
        assert main.taps == 1 and main.hp == pytest.approx(.76)

    def test_a_hit_that_does_not_show(self, clock, monkeypatch):
        """JP 12-31 09:19: two went to another kibo, and the lock stayed on that for six minutes. Now one at most"""
        monkeypatch.setattr(special_catch, 'bar_share', lambda image, bar: bar)
        main = Hitter(Config('template'), ())
        main.tick, main.rare_bar, main._special_at = lambda: clock.tick(.1), lambda: None, (0., 0.)
        main.goto = lambda *args: None
        main.rare_weaken()
        assert main.taps == 1 and main._rare_hits_over
        # Before the hit and after it. It still has its name, no card needs another sign
        assert main.locks_off == 2 and not main._rare_awake

    def test_no_hit_by_a_late_picture(self, clock, monkeypatch):
        monkeypatch.setattr(special_catch, 'bar_share', lambda image, bar: bar)
        main = Hitter(Config('template'), (.06, .06, .06))
        main.tick = lambda: clock.tick(.1)
        main.is_picture_late = lambda: True
        main.rare_weaken()
        # Nor is it over, the next look may be in time
        assert not main.taps and not main._rare_hits_over
        main.is_picture_late = lambda: False
        main.rare_weaken()
        assert main.taps

    def test_no_hit_by_what_is_locked_on(self, clock, monkeypatch):
        monkeypatch.setattr(special_catch, 'bar_share', lambda image, bar: bar)
        main = Hitter(Config('template'), (.06,))
        main.tick, main.rare_locked = lambda: clock.tick(.1), lambda: False
        main._rare_from = time.time()
        # JP 12-31: one star that was not surely on it, and only cards with two minutes left. From other sides now
        for _ in range(special_catch.RARE_CHECKS - 1):
            main._rare_again = False
            main.rare_weaken()
            assert not main.taps and not main._rare_hits_over and main._rare_again
        main.rare_weaken()
        assert not main.taps and main._rare_hits_over
        # The time that is left is for the cards
        main._rare_checks, main._rare_hits_over = 0, False
        main._rare_from -= special_catch.RARE_SECONDS - special_catch.RARE_CARDS_SECONDS
        main.rare_weaken()
        assert main._rare_hits_over
        main._rare_from = time.time()
        # The pictures came late meanwhile: that says nothing about it
        main._rare_checks, main._rare_hits_over, looks = 0, False, []
        main.rare_locked = lambda: bool(looks.append(1))
        main.is_picture_late = lambda: bool(looks)
        main.rare_weaken()
        assert looks and not main.taps and not main._rare_checks

    @pytest.mark.parametrize('before, after, over', [
        (.8, .7, False), (.8, .82, False), (.8, .95, True), (1., 0., True)])
    def test_more_hp_than_before(self, before, after, over):
        """It healed, or the bar was that of another one"""
        main = Hitter(Config('template'), (.06,))
        main._rare_before = main._rare_share = before
        assert main.rare_too_low(after) is over

    def test_late_after_a_hit(self, clock, monkeypatch):
        """The bar of before the hit is not its measure: no second hit goes by it"""
        monkeypatch.setattr(special_catch, 'bar_share', lambda image, bar: bar)
        main = Hitter(Config('template'), (.2, .2))
        main.tick = lambda: clock.tick(.1)
        main.is_picture_late = lambda: main.taps == 1
        main.rare_bar = lambda: 1. if main.is_picture_late() else main.hp
        main.goto = lambda *args: None
        main.rare_weaken()
        assert main.taps == 1
