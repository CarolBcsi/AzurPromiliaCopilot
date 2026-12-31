"""
The reaction to a special kibo nearby: the marker on two frames, what the walk and the fights do then, the player's
choice per kind, and that nothing but a plain 珍迹 kibo is ever hit.
"""
import threading
import time
from dataclasses import replace
from datetime import datetime, timedelta
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from module.base.server_day import next_reset
from module.config.config import Config
from module.exception import RequestHumanTakeover
from tasks.combat.enemy import EnemyBar
from tasks.combat.field import KIBO_AWAY_TRIES, FieldCombat, FieldWorldGuard
from tasks.kibo import special, special_catch, special_plate, special_record
from tasks.kibo.box_full import KiboBoxFull
from tasks.kibo.keywords import KiboSpecies
from tasks.kibo.keywords.rare_spot import RARE_SPOTS
from tasks.kibo.marker import MinimapSpecial, SpecialMarker
from tasks.kibo.special import (
    FLASH, OFF_COLOR, RARE, RARE_SPECIES, STAR_COLOR, SpecialSight, is_rare_name, special_kind, special_reaction,
    species_cut)
from tasks.kibo.special_catch import IDLE_ROUNDS, SpecialKiboCatch
from tasks.kibo.special_plate import PlateSearch, SpecialPlate
from tasks.map.control.joystick import Turned
from tasks.map.keywords import Teleport
from tasks.map.resource.resource import MapImage
from tasks.map.world.world import World
from tasks.world.keywords import WorldBoss

MARKER = SpecialMarker((640, 300), 20)
PICTURES = []
NODE = Teleport.find(100101)
# A world_enemy_group whose enemies can be special kibo
OPEN_GROUP, SAFE_GROUP = 23110, 105


class Device:
    image = np.zeros((720, 1280, 3), dtype=np.uint8)
    image_late = 0.

    def __getattr__(self, item):
        return lambda *args, **kwargs: None


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(special, '_LEFT', [])
    monkeypatch.setattr(special, '_RARE_LEFT', [])
    monkeypatch.setattr(special, '_FOLLOWER_DUE', [])
    monkeypatch.setattr(special, '_ONCE', [])
    monkeypatch.setattr(special, '_ONCE_EMPTY', [])
    # Not shortly before the daily reset
    monkeypatch.setattr(special_catch, 'server_now', lambda: datetime(2026, 12, 25, 12, 0))
    monkeypatch.setattr('tasks.combat.boss_catch.mask_and_save_boss_screenshot',
                        lambda image, prefix='': PICTURES.append(prefix))
    PICTURES.clear()


@pytest.fixture
def config():
    return Config('template')


def tracker(position=(100., 100.)):
    return SimpleNamespace(plane=100000, position=position, result=SimpleNamespace(camera=0.))


def tmp_places(monkeypatch):
    """
    Returns:
        SimpleNamespace: The file of SpecialPlaces, in memory
    """
    file = SimpleNamespace(data={})
    file.load, file.save, file.exists = lambda: dict(file.data), file.data.update, lambda: bool(file.data)
    monkeypatch.setattr(special_record.SpecialPlaces, 'for_config', classmethod(lambda cls, config: cls(file)))
    return file


@pytest.fixture
def world(config, monkeypatch):
    main = World(config, device=Device())
    main.__dict__['minimap'] = tracker()
    main.shown = [MARKER]
    monkeypatch.setattr(special, 'special_markers', lambda image: list(main.shown))
    return main


class TestKind:
    @pytest.mark.parametrize('name, kind', [
        ('异色小浮蝶', OFF_COLOR), ('星彩小浮蝶', STAR_COLOR), ('闪光小浮蝶', FLASH), ('異彩のハルウ', OFF_COLOR),
        ('星彩のハルウ', STAR_COLOR), ('猎燃狂鲨', FLASH), ('星云伊欧', FLASH), ('', ''),
    ])
    def test_with_marker(self, name, kind):
        # 珍迹 with the marker is a special one: never the kind that may be hit
        assert special_kind(name) == kind

    @pytest.mark.parametrize('name, kind', [
        ('星云伊欧', RARE), ('绒心布里尼', RARE), ('异色星云伊欧', OFF_COLOR), ('猎燃狂鲨', ''), ('', '')])
    def test_without_marker(self, name, kind):
        assert special_kind(name, marker=False) == kind

    @pytest.mark.parametrize('text, rare, exact', [
        ('星云伊欧', True, True), ('绒心布里尼', True, True), ('ネビュリオン', True, True), ('モフリーネ', True, True),
        ('Lv.45 星云 伊欧.', True, True), ('星彩星云伊欧', True, True), ('星云伊欢', True, False),
        ('绒必布里尼', True, False), ('ネビュリオソ', True, False), ('星云伊', False, False),
        ('星云乐乐', False, False), ('', False, False), (None, False, False)])
    def test_name_of_a_rare_one(self, text, rare, exact):
        """One character misread still protects it, but allows no hit"""
        assert (is_rare_name(text), is_rare_name(text, misread=0)) == (rare, exact)
        assert bool(special_kind(text or '', marker=False) == RARE) == (exact and '星彩' not in text)

    def test_no_other_species_is_rare(self):
        """Also with one more character misread than what is let pass"""
        for species in KiboSpecies.instances.values():
            for name in (species.cn, species.jp, f'星彩{species.cn}', f'異彩の{species.jp}'):
                assert is_rare_name(name, misread=2) == (species.id in RARE_SPECIES), name

    @pytest.mark.parametrize('name, cut', [
        ('闪光乐乐蛙乐乐', '闪光乐乐蛙'), ('星彩乐乐蛙', '星彩乐乐蛙'), ('不认识的', '不认识的'), ('', '')])
    def test_name_with_a_neighbour(self, name, cut):
        assert species_cut(name) == cut

    def test_reaction(self, config):
        assert [special_reaction(config, k) for k in (OFF_COLOR, FLASH, STAR_COLOR, RARE, '')] == [
            'catch', 'catch', 'catch', 'notify', 'catch']
        config.SpecialKibo.Flash = 'wait'
        # Its kind unread and the choices differ: only a message
        assert special_reaction(config, '') == 'notify'


class TestLook:
    def test_two_frames(self, world):
        assert world.special_look() is None
        sight = world.special_look()
        assert sight.position == pytest.approx((100., 120.))
        # One frame with it and then none: nothing
        world._special_time = 0
        assert world.special_look() is None
        world.shown = []
        assert world.special_look() is None

    def test_walk(self, world, monkeypatch):
        ran = []
        monkeypatch.setattr(SpecialKiboCatch, 'special_run', lambda self, sight: ran.append(sight) or 'left')
        # A goto() without the handlers of route_walk() is not stopped
        assert not world.is_special_marker() and not world.is_special_marker()
        world._special_armed = True
        assert world.nav_interrupted() == '' and world.nav_interrupted() == 'is_special_marker'
        assert world.handle_special_marker() is False and len(ran) == 1
        # Left there: the walk is not stopped by it again, a fight still sees it
        world._special_time = 0
        assert not world.is_special_marker() and not world.is_special_marker()
        world._special_time = 0
        world.special_look()
        assert world.special_look().left
        assert world.handle_special_marker() is False and len(ran) == 1

    def test_watch_off(self, world):
        world._special_armed = True
        with world.special_watch_off():
            assert not world.is_special_marker() and not world.is_special_marker()
            # No look is no proof either
            assert not world.special_clear_scan()


def test_what_the_big_map_showed(world, monkeypatch):
    # No sign on the screen, only a row of the big map
    world.shown = []
    assert not world.is_special_here()
    monkeypatch.setattr('tasks.stroll.census.special_kibo_near', lambda *args, **kwargs: (0, 0))
    assert world.is_special_here() and not world.is_special_here(census=False)


class TestSeenOnce:
    """12-24 08:03: the marker twice for one look each, 115 m off, and she rode past"""
    FAR = SpecialMarker((640, 300), 115)

    @pytest.fixture
    def seen(self, world):
        world._special_armed = True
        world.shown = [self.FAR]
        assert not world.is_special_marker()
        world.shown = []
        return world

    def test_kept(self, seen):
        # The second look is still to come: nothing is started on one sign
        assert seen.is_special_here()
        assert seen.is_special_marker() and PICTURES == ['special_once']
        assert seen.special_once.position == pytest.approx((100., 215.))
        # No fight is started near it until then
        assert seen.is_special_here()

    @pytest.mark.parametrize('again, result', [(None, True), (SpecialSight(MARKER, 100000, (100., 180.), 0.), False)])
    def test_looked_at_again(self, seen, monkeypatch, again, result):
        checked, ran = [], []
        monkeypatch.setattr(SpecialKiboCatch, 'special_check', lambda self, sight: checked.append(sight) or again)
        monkeypatch.setattr(SpecialKiboCatch, 'special_run', lambda self, sight: ran.append(sight) or 'left')
        assert seen.is_special_marker()
        assert seen.handle_special_marker() is result
        assert len(checked) == 1 and ran == ([again] if again else [])
        assert not seen.is_special_marker() and not seen.is_special_here() or again
        # The same place once more: no second trip, no second picture
        seen._special_time = 0
        seen.shown = [self.FAR]
        assert not seen.is_special_marker()
        seen.shown = []
        assert not seen.is_special_marker() and PICTURES == ['special_once']

    @pytest.mark.parametrize('side', ['', 'left'])
    def test_a_distance_no_marker_tells(self, side):
        """12-25 20:50:35: 54 m read as 549, and the kibo was kept a second time, 530 m off"""
        sight = SpecialSight(SpecialMarker((640, 300), 549, side), 100000, (100., 100.), 0.)
        assert sight.metres == 0 and sight.position is None and sight.about is None
        # Its figure on the minimap tells where it is
        sight.on_minimap = 140., 130.
        assert sight.position == sight.about == (140., 130.)
        sight.on_rim = True
        assert sight.position == pytest.approx((140., 130.))

    def test_the_place_of_one_at_the_edge(self, world):
        world._special_armed = True
        for shown in ([SpecialMarker((1053, 360), 115, side='right')], []):
            world.shown = shown
            world.is_special_marker()
        x = special._ONCE[0][1]
        assert x > 180

    def test_the_search_for_a_rare_kibo_reacts_as_any_task(self, config, monkeypatch):
        """KiboRare is a SpecialKiboCatch, its own walks are watched like those of the others"""
        from tasks.kibo.rare import KiboRare
        main = KiboRare(config, device=Device())
        main.__dict__['minimap'], shown = tracker(), [self.FAR]
        monkeypatch.setattr(special, 'special_markers', lambda image: list(shown))
        monkeypatch.setattr(SpecialKiboCatch, 'special_check', lambda self, sight: None)
        monkeypatch.setattr(SpecialKiboCatch, 'special_run', lambda self, sight: 'caught')
        monkeypatch.setattr(SpecialKiboCatch, 'special_others', lambda self: [])
        main._special_armed = True
        assert not main.is_special_marker()
        shown.clear()
        assert main.is_special_marker() and main.handle_special_marker()
        shown.append(MARKER)
        main._special_time = 0
        assert main.special_look_now() and main.handle_special_marker()

    def test_an_old_sight_is_not_taken_for_it(self, world, monkeypatch):
        """One that was left is confirmed again and handled by nobody, then another one shows for one look"""
        checked = []
        monkeypatch.setattr(SpecialKiboCatch, 'special_check', lambda self, sight: checked.append(sight))
        special.special_left_add(100000, (100., 100.))
        world._special_armed = True
        assert not world.is_special_marker() and not world.is_special_marker() and world.special_sight.left
        world.minimap.position = (100., 600.)
        world._special_time = 0
        assert not world.is_special_marker()
        world.shown = []
        assert world.is_special_marker() and world.handle_special_marker()
        assert [sight.here for sight in checked] == [(100., 600.)]

    def test_misreads_come_to_an_end(self, world, monkeypatch):
        """Something that looks like the marker for one look, every 60 m"""
        checked = []
        monkeypatch.setattr(SpecialKiboCatch, 'special_check', lambda self, sight: checked.append(sight))
        world._special_armed = True
        for step in range(10):
            world.minimap.position = (100., 100. + 60 * step)
            world._special_time = 0
            world.shown = [MARKER]
            assert not world.is_special_marker()
            world.shown = []
            if world.is_special_marker():
                assert world.handle_special_marker()
        assert len(checked) == special.ONCE_CHECKS and len(PICTURES) == 10
        # A real one counts again
        world.shown = [MARKER]
        world._special_time = 0
        assert not world.is_special_marker() and world.is_special_marker() and not special._ONCE_EMPTY

    def test_one_that_was_left_is_known_by_its_place(self, world):
        """From the mount it shows from beyond LEFT_METRES"""
        special.special_left_add(100000, (100., 195.))
        assert world.special_sight_of(SpecialMarker((640, 300), 95)).left
        assert not world.special_sight_of(SpecialMarker((640, 300), 20)).left

    def test_one_that_was_left_shows_where_no_try_was(self, world, monkeypatch):
        """
        Live 12-25 11:54:30: left after a way to the wrong side, its marker showed again ahead of her at 78 m, with its
        figure on the minimap, and she went on to the next spot
        """
        ways = []

        def run(self, sight):
            ways.append(sight.position)
            self._special_stood = stood
            return 'left'
        monkeypatch.setattr(SpecialKiboCatch, 'special_run', run)
        monkeypatch.setattr(special, 'minimap_special', lambda image, near=False: MinimapSpecial((79.5, 102.), .82))
        world.__dict__['minimap'] = SimpleNamespace(
            plane=100000, position=(-102.7, 634.3), result=SimpleNamespace(camera=309.), map=MapImage(100000))
        world.shown = [SpecialMarker((392, 188), 78)]
        first = [(-112.9, 640.9), (-127.1, 611.), (-65.1, 623.)]
        special.special_left_add(100000, (-58.9, 622.3), stood=first)

        def seen_again():
            world._special_time = 0
            assert world.special_look() is None
            return not world.special_look().left and not world.handle_special_marker()
        # Farther than the minimap shows, so far as the marker tells
        stood = first
        assert seen_again() and ways[0] == pytest.approx((-179, 651), abs=2)
        assert 60 < special.special_left_again(100000, ways[0]) < 70
        # So many tries at most
        assert seen_again() and not seen_again() and len(ways) == special.LEFT_TRIES - 1
        # Nor after one that was there, nor one that ended for what the player set
        for stood in (first + [(-170., 640.)], ()):
            special._LEFT.clear()
            special.special_left_add(100000, (-140., 640.), stood=stood)
            assert not seen_again()

    def test_one_try_with_two_places(self, world, monkeypatch):
        """Where its marker was seen, and where it was found to be: both are left alone, and it is one try"""
        def run(self, sight):
            self._special_at, self._special_again = (190., 100.), again
            self._special_stood = (100., 100.),
            return 'left'
        monkeypatch.setattr(SpecialKiboCatch, 'special_run', run)
        world.minimap.position = 100., 100.
        for again in (False, True):
            special._LEFT.clear()
            world.special_sight = SpecialSight(marker=None, plane=100000, here=(100., 100.), camera=None,
                                               on_minimap=(100., 150.))
            assert not world.handle_special_marker()
            assert [row[1:3] for row in special._LEFT] == [(100., 150.), (190., 100.)]
            assert special.is_special_left(world.minimap.plane, (200., 100.))
            assert bool(special.special_left_again(world.minimap.plane, (190., 100.))) == again
        special.special_left_add(world.minimap.plane, (190., 100.), stood=[(100., 100.)])
        assert special.special_left_again(world.minimap.plane, (190., 100.))

    def test_left_on_its_own_map(self, world, monkeypatch):
        """The try ended in a revive on another map"""
        def run(self, sight):
            self._special_at = 190., 100.
            world.minimap.plane, world.minimap.position = 101000, (5., 5.)
            return 'left'
        monkeypatch.setattr(SpecialKiboCatch, 'special_run', run)
        world.special_sight = SpecialSight(marker=None, plane=100000, here=(100., 100.), camera=None, on_minimap=None)
        special._LEFT.clear()
        assert not world.handle_special_marker()
        assert [row[:3] for row in special._LEFT] == [(100000, 190., 100.)]

    def test_the_figure_of_the_look_before(self, world, monkeypatch):
        """Live 12-25 11:50:22: a ring ran over it on the second look, the marker at the edge told the side only"""
        icons = [MinimapSpecial((77.5, 120.), .89), None]
        monkeypatch.setattr(special, 'minimap_special', lambda image, near=False: icons.pop(0))
        world.__dict__['minimap'] = SimpleNamespace(
            plane=100000, position=(-106.1, 659.1), result=SimpleNamespace(camera=206.), map=MapImage(100000))
        world.shown = [SpecialMarker((1020, 460), 78, 'right')]
        assert world.special_look() is None
        assert world.special_look().position == pytest.approx((-184, 650), abs=2)

    def test_a_ring_between_two_looks(self, world, monkeypatch):
        """12-23 17:35: right over her, the ring on every other picture. After more than a ring it was one look only"""
        icon, now, once = MinimapSpecial((139.5, 109.5), .69), [1000.], []
        monkeypatch.setattr(special.time, 'time', lambda: now[0])
        monkeypatch.setattr(world, '_special_seen_once', lambda: once.append(now[0]))
        world.shown, world.minimap.map = [], None
        for gap, sights in ((.5, 1), (1.5, 0)):
            icons, world._special_time = [icon, None, icon], 0
            monkeypatch.setattr(special, 'minimap_special', lambda image, near=False: icons.pop(0))
            found = []
            for _ in range(3):
                found.append(world.special_look())
                now[0] += gap
            assert sum(sight is not None for sight in found) == sights and len(once) == 1 - sights
            world._special_hits, world._special_last, world._special_first = 0, None, None

    def test_confirmed_on_the_way(self, seen):
        assert seen.is_special_marker()
        seen.shown = [MARKER]
        assert not seen.special_look(interval=0.) and seen.special_look(interval=0.)
        assert seen.special_once is None

    @pytest.mark.parametrize('position, plane, age', [
        ((100., 300.), 100000, 0), ((100., 100.), 101000, 0), ((100., 100.), 100000, 400)])
    def test_taken_elsewhere(self, seen, position, plane, age):
        assert seen.is_special_marker()
        seen.minimap.position, seen.minimap.plane = position, plane
        seen._special_once_at -= age
        assert not seen.is_special_marker() and seen.special_once is None

    def test_not_in_a_timed_challenge_or_in_the_air(self, seen):
        assert seen.is_special_marker()
        with seen.special_watch_off():
            assert not seen.is_special_marker()
        seen.nav_flying = True
        assert not seen.is_special_marker()
        seen.nav_flying = False
        assert seen.is_special_marker()

    def test_a_plate_is_only_written_down(self, world, monkeypatch):
        plates = [SpecialPlate((640, 300), 36)]
        world.shown = []
        monkeypatch.setattr(world, '_special_plate_look', lambda: plates)
        assert world.special_look(fight=True) is None
        plates.clear()
        assert world.special_look(fight=True) is None
        assert PICTURES == ['special_once'] and world.special_once is None


class TestCheck:
    """SpecialKiboCatch.special_check"""

    def main(self, config, monkeypatch, looks, walks=()):
        main = Catcher(config)
        looks, walks = list(looks), list(walks)
        main.went = []
        monkeypatch.setattr(main, 'special_marker', lambda seconds=1.2: looks.pop(0) if looks else None)
        monkeypatch.setattr(main, 'special_here', lambda: None)
        monkeypatch.setattr(main, 'ensure_on_foot', lambda: True)
        monkeypatch.setattr(special_catch, 'minimap_special', lambda image, near=False: None)

        def world_goto(plane, position, **kwargs):
            assert main.SPECIAL_WATCH and not kwargs['allow_teleport']
            main.went.append(position)
            step = walks.pop(0) if walks else 0
            if step == 'seen':
                main.special_sight = SpecialSight(MARKER, 100000, (100., 150.), 0.)
                main.handle_special_marker()
            main.minimap.position = (100., main.minimap.position[1] + step)

        monkeypatch.setattr(main, 'world_goto', world_goto)
        return main

    SIGHT = SpecialSight(SpecialMarker((640, 300), 115), 100000, (100., 100.), 0.)

    def test_seen_from_here(self, config, monkeypatch):
        main = self.main(config, monkeypatch, [MARKER])
        assert main.special_check(self.SIGHT).position == pytest.approx((100., 120.)) and not main.went

    def test_edge_is_turned_to(self, config, monkeypatch):
        main = self.main(config, monkeypatch, [SpecialMarker((1040, 360), 90, side='right'), MARKER])
        assert main.special_check(self.SIGHT).marker is MARKER

    def test_far_one_is_gone_to(self, config, monkeypatch):
        main = self.main(config, monkeypatch, [None, None], walks=[70])
        assert main.special_check(self.SIGHT) is None
        assert main.went == [pytest.approx((100., 215.))] and not main.SPECIAL_WATCH

    def test_seen_on_the_ride(self, config, monkeypatch):
        main = self.main(config, monkeypatch, [None], walks=['seen'])
        assert main.special_check(self.SIGHT).position == pytest.approx((100., 170.)) and not main.SPECIAL_WATCH

    def test_no_way_ends(self, config, monkeypatch):
        main = self.main(config, monkeypatch, [])
        assert main.special_check(self.SIGHT) is None and len(main.went) == 1

    def test_slow_way(self, config, monkeypatch):
        main = self.main(config, monkeypatch, [], walks=[12, 12, 12, 12])
        assert main.special_check(self.SIGHT) is None and len(main.went) == special_catch.CHECK_WAYS

    def test_a_fight_ends_it(self, config, monkeypatch):
        main = self.main(config, monkeypatch, [], walks=[30, 30])
        # Asked before, in and after each look
        fights = [False] * 3 + [True]
        monkeypatch.setattr(main, 'is_special_hidden', lambda: fights.pop(0))
        assert main.special_check(self.SIGHT) is None and len(main.went) == 1

    @pytest.mark.parametrize('fight, gone', [(False, True), (True, False)])
    def test_a_fight_that_begins_with_the_look(self, config, monkeypatch, fight, gone):
        """12-26 07:10:23: at its place, attacked while she looked. That hides its marker, it is not gone"""
        main = self.main(config, monkeypatch, [])
        fights = [False, False, fight]
        monkeypatch.setattr(main, 'is_special_hidden', lambda: fights.pop(0))
        sight = SpecialSight(None, 100000, (100., 100.), None, on_minimap=(100., 130.))
        assert main.special_check(sight) is None and main._special_not_there is gone

    def test_only_a_message_stays_away(self, config, monkeypatch):
        config.SpecialKibo.OffColor = config.SpecialKibo.Flash = config.SpecialKibo.StarColor = 'notify'
        main = self.main(config, monkeypatch, [], walks=[30, 30])
        assert main.special_check(self.SIGHT) is None and not main.went

    @pytest.mark.parametrize('first', [
        SpecialMarker((640, 300), 115), SpecialMarker((1053, 360), 115, side='right')])
    def test_once_more_for_one_look_on_the_ride(self, config, monkeypatch, first):
        """The real watch on the walk: a second flicker did not let any later walk see the steady marker"""
        main = self.main(config, monkeypatch, [])
        flicker = SpecialMarker((640, 300), 100)
        frames = [[], [], [flicker], *[[]] * 6, [flicker], [flicker], [flicker]]
        monkeypatch.setattr(special, 'special_markers', lambda image: frames.pop(0) if frames else [])
        walks = []

        def world_goto(plane, position, **kwargs):
            walks.append(position)
            main.minimap.position = (100., main.minimap.position[1] + 15)
            main._special_armed = True
            for _ in range(8):
                main._special_time = 0
                if main.is_special_marker():
                    main.handle_special_marker()
            main._special_armed = False

        monkeypatch.setattr(main, 'world_goto', world_goto)
        special.special_left_add(100000, SpecialSight(first, 100000, (100., 100.), 0.).about, rows=special._ONCE)
        assert main.special_check(SpecialSight(first, 100000, (100., 100.), 0.)).marker is flicker
        assert len(walks) == 2

    def test_at_the_edge_the_side_is_the_way(self, config, monkeypatch):
        main = self.main(config, monkeypatch, [], walks=[0, 0, 0])
        main.special_check(SpecialSight(SpecialMarker((1053, 360), 115, side='right'), 100000, (100., 100.), 0.))
        assert main.went[0][0] > 180


class TestPlateInAFight:
    def test_word_above_the_bar(self, world, monkeypatch):
        world.shown = []
        monkeypatch.setattr(special, 'special_plates', lambda image: [])
        monkeypatch.setattr(special, 'special_fight_plates',
                            lambda image, bars, pale=True: [SpecialPlate((640, 300), 36)])
        monkeypatch.setattr('tasks.combat.enemy.enemy_bars', lambda image: ['bar'])
        # Not on a walk, the marker shows there
        assert world.special_look(interval=0.) is None and not world._special_hits
        world._special_time = 0
        assert world.special_look_now().position == pytest.approx((100., 110.))

    @pytest.fixture
    def beside(self, world, monkeypatch):
        """The bar of the special kibo is not recognized, that of another enemy is. `found` holds the search back"""
        world.shown, world.searched, world.found = [], [], threading.Event()

        def search(image):
            world.searched.append(threading.current_thread().name)
            world.found.wait(5)
            return [SpecialPlate((640, 300), 36)]

        monkeypatch.setattr(special_plate, 'special_plates', search)
        monkeypatch.setattr(special, 'special_plates', search)
        monkeypatch.setattr(special, 'special_fight_plates', lambda image, bars, pale=True: [])
        monkeypatch.setattr(special_plate, 'special_fight_plates', lambda image, bars: [])
        monkeypatch.setattr('tasks.combat.enemy.enemy_bars', lambda image: ['bar'])
        return world

    def test_the_fight_goes_on_while_the_screen_is_searched(self, beside):
        # Not waited for, and one at a time
        assert beside.special_look(interval=0., fight=True) is None and not beside._special_hits
        beside._special_plate_time -= special.SEARCH_INTERVAL
        assert beside._special_plate_look() == [] and beside.searched == ['PlateSearch']
        beside.found.set()
        beside._special_search.thread.join(5)
        # The hit of the thread is confirmed on the next picture, by a look of its own
        beside._special_time = 0
        assert beside.special_look_now().position == pytest.approx((100., 110.))
        assert beside.searched == ['PlateSearch', threading.current_thread().name]

    @pytest.mark.parametrize('shown, fight_over', [(-special.SEARCH_OLD - 1., 0.), (-1., -.5)])
    def test_a_picture_of_before_does_not_count(self, beside, shown, fight_over):
        now = time.time()
        beside._special_search, beside._special_plate_time = PlateSearch(), now
        beside._special_fight_at = now + fight_over
        beside._special_search.start(beside.device.image, now + shown)
        beside.found.set()
        beside._special_search.thread.join(5)
        assert beside._special_plate_look() == [] and beside._special_search.thread is None

    def test_the_bar_is_gone_when_the_word_is_found(self, beside, monkeypatch):
        """The picture kept is the one that shows it"""
        shown = beside.device.image
        assert beside._special_plate_look() == []
        beside.found.set()
        beside._special_search.thread.join(5)
        monkeypatch.setattr('tasks.combat.enemy.enemy_bars', lambda image: [])
        beside.device = SimpleNamespace(image=np.ones_like(shown), frame_time=None)
        assert beside.special_look(interval=0., fight=True) is None and beside._special_hits == 1
        assert np.array_equal(beside._special_first[1], shown) and beside.searched == ['PlateSearch']

    @pytest.mark.parametrize('begun', [True, False])
    def test_without_a_bar(self, beside, monkeypatch, begun):
        """12-30 20:39: more than half of the looks had no bar, each search took seconds and nobody fought"""
        monkeypatch.setattr('tasks.combat.enemy.enemy_bars', lambda image: [])
        beside._special_beside = begun
        if not begun:
            beside.found.set()
            assert beside._special_plate_look() and beside.searched == [threading.current_thread().name]
            return
        assert beside._special_plate_look() == []
        beside.found.set()
        # Waited for before the fight is over, and left for the next look
        assert beside.special_search_found() and beside.special_search_found()
        assert beside.special_look_now().position == pytest.approx((100., 110.))
        # The hit is confirmed at once, on a picture of its own
        assert beside.searched == ['PlateSearch', threading.current_thread().name]
        assert not beside.special_search_found()

    def test_what_is_read_while_she_fights(self, beside, monkeypatch):
        """Above the bars only where the glow shows, the pale places in the thread. All of them to confirm a hit"""
        asked = []
        monkeypatch.setattr(special, 'special_fight_plates', lambda image, bars, pale=True: asked.append(pale) or [])
        monkeypatch.setattr(special_plate, 'special_fight_plates', lambda image, bars: asked.append(bars) or ['pale'])
        beside._special_beside = True
        beside._special_plate_look()
        assert beside.special_search_found() and asked == [False, ['bar']] and not beside.searched
        beside._special_hits = 1
        beside.found.set()
        beside._special_plate_look()
        beside._special_hits, beside._special_beside = 0, False
        beside._special_plate_look()
        assert asked[2:] == [True, True]

    def test_a_search_that_fails(self, beside, monkeypatch):
        monkeypatch.setattr(special_plate, 'special_plates', lambda image: 1 / 0)
        beside._special_plate_look()
        beside._special_search.thread.join(5)
        assert beside._special_plate_look() == []


class Fighter(FieldWorldGuard, FieldCombat, World):
    def field_attack(self, taps=3):
        raise AssertionError('attacked')

    field_tap = field_attack

    def control_step(self, *args, **kwargs):
        raise AssertionError('attacked')

    def appear(self, *args, **kwargs):
        return False

    def is_in_main(self):
        return True

    def is_auto_fighting(self):
        return True

    def field_leave_combat(self, *args, **kwargs):
        return True


class TestFight:
    def test_nothing_is_hit_until_the_second_look_is_over(self, config, monkeypatch):
        """The second look misses the sign: no fight is started for a while all the same"""
        main, done = Fighter(config, device=Device()), []
        main.__dict__['minimap'] = tracker()
        shown = [[MARKER], []]
        monkeypatch.setattr(special, 'special_markers', lambda image: done.append('look') or shown.pop(0))
        monkeypatch.setattr(special, 'minimap_special', lambda image, near=False: None)
        monkeypatch.setattr(main, '_special_plate_look', lambda: [])
        monkeypatch.setattr(main, 'control_release', lambda: done.append('release'))
        monkeypatch.setattr('tasks.combat.field.special_kibo_near', lambda *args, **kwargs: None)
        before = time.time()
        assert main.field_special_kibo() is None
        assert done == ['look', 'release', 'look'] and main._field_kibo_at >= before
        assert main._field_special_at == main._field_kibo_at

    @pytest.mark.parametrize('gone, result', [(False, 'avoid'), (True, 'win')])
    def test_no_attack(self, config, monkeypatch, gone, result):
        main = Fighter(config, device=Device())
        main.__dict__['minimap'] = tracker()
        sights = [('marker', 0., 0., 0.)]
        monkeypatch.setattr(main, 'field_special_kibo', lambda: sights.pop() if sights else None)
        monkeypatch.setattr(main, 'field_special_marker', lambda: gone)
        if gone:
            # The fight goes on after it
            monkeypatch.setattr('tasks.combat.field.boss_bar', lambda image: pytest.fail('went on'))
            with pytest.raises(pytest.fail.Exception):
                main.field_fight(provoke=True)
        else:
            assert main.field_fight(provoke=True) == result

    def test_nothing_is_hit_beside_a_rare_one(self, config, monkeypatch):
        """
        星云伊欧 at 11 m, its 「?」 marker instead of its plate, 火岩灵 beside it: no look but this one sees it, and the
        fight goes away from it like from a plate
        """
        monkeypatch.setattr('tasks.stroll.census.special_kibo_near', lambda *args, **kwargs: None)
        monkeypatch.setattr('tasks.combat.field.special_kibo_near', lambda *args, **kwargs: None)
        x, _, z = RARE_SPOTS[100000][3][1]
        main, away = Fighter(config, device=Device()), []
        main.__dict__['minimap'] = tracker((x, z - 11.))
        main.device.image = cv2.cvtColor(cv2.imread('collection/kibo/rare_marker.webp'), cv2.COLOR_BGR2RGB)
        assert not special.special_markers(main.device.image) and not special_plate.special_plates(main.device.image)
        monkeypatch.setattr(main, 'field_kibo_away', lambda plates=(): away.append(plates))
        assert main.field_fight(provoke=True) == 'avoid' and len(away) == KIBO_AWAY_TRIES
        assert main.field_special_kibo()[:3] == ('rare_kibo', x, z)
        # The fight hides the marker, its place counts on, for 40 m
        main.device.image = Device.image
        assert main.is_special_here() and not main.is_special_here(census=False)
        main.minimap.position = (x, z - 41.)
        assert not main.is_special_here() and main.field_special_kibo() is None
        # Another map, and another run
        main.minimap.plane, main.minimap.position = 101000, (x, z)
        assert main.field_special_kibo() is None
        assert Fighter(config, device=Device())._rare_seen is None

    def test_rare_look_only_near_its_places(self, config, monkeypatch):
        x, _, z = RARE_SPOTS[100000][3][1]
        looks = []
        monkeypatch.setattr(special, 'rare_markers', lambda image: looks.append(0) or [])
        main = Fighter(config, device=Device())
        for position, seen in (((x, z + 111.), 0), ((x, z + 109.), 1), (None, 1)):
            main.__dict__['minimap'] = tracker(position)
            main.rare_look()
            assert len(looks) == seen
        # Its marker tells which place, at the edge of the screen too
        places = [(x, z) for x, _, z in RARE_SPOTS[101000][3]]
        first, second = (550.9, 1310.7), (556.0, 1182.2)
        assert {first, second} <= set(places)
        main.minimap.plane, main.minimap.position = 101000, (553., 1240.)
        # Its distance not read: the nearest place, until it is. After that it changes nothing
        for metres, place in ((0, second), (70, first), (0, first)):
            monkeypatch.setattr(special, 'rare_markers', lambda image, m=metres: [SpecialMarker((640, 300), m)])
            main.rare_look()
            assert main._rare_seen == (101000, *place)

    def test_a_rare_one_read_on_a_plate(self, config, monkeypatch):
        """Its place counts as after its marker, until it is caught; a misread name far from all places does not"""
        over = SimpleNamespace(is_over=lambda plane: False)
        monkeypatch.setattr('tasks.kibo.rare_record.RareRecord.for_config', classmethod(lambda cls, config: over))
        monkeypatch.setattr('tasks.combat.field.special_kibo_near', lambda *args, **kwargs: None)
        x, _, z = RARE_SPOTS[100000][3][1]
        main, results = Fighter(config, device=Device()), ['left', 'caught']
        monkeypatch.setattr(main, '_special_react', lambda react: results.pop(0))
        main.__dict__['minimap'] = tracker((x, z + 200.))
        assert not main.handle_rare_plate('星云伊歌') and main._rare_seen is None
        main.minimap.position = (x, z + 9.)
        for caught in (True, False):
            special._RARE_LEFT.clear()
            assert main.handle_rare_plate('星云伊欧') is caught
            assert (main.field_special_kibo() is None) is caught
            results.append('left')
        # Not gone to a second time, but a 异色 one beside it is no one that was left
        assert not main.handle_rare_plate('星云伊欧') and results == ['left']
        assert not main.special_sight_of(MARKER).left

    @pytest.mark.parametrize('clear', [True, False])
    def test_strict_after_a_scan(self, config, monkeypatch, clear):
        config.SpecialKibo.Unproven = 'strict'
        main = Fighter(config, device=Device())
        monkeypatch.setattr(main, 'special_clear_scan', lambda: clear)
        assert main.field_must_leave() is not clear
        # A boss goes by the game data only
        assert main.field_must_leave(boss=SimpleNamespace(enemy_group=OPEN_GROUP))


PLAIN_FIGURE = MinimapSpecial((131.5, 92.), .65, plain=True)


class TestScan:
    @pytest.fixture
    def main(self, world, monkeypatch, clock):
        world.mounts = []
        monkeypatch.setattr(world, 'is_in_main', lambda: True)
        monkeypatch.setattr(world, 'is_field_combat', lambda: False)
        monkeypatch.setattr(world, 'is_mounted', lambda: False)
        monkeypatch.setattr(world, 'mount_set', lambda ride: world.mounts.append(ride) or True)
        monkeypatch.setattr(world, 'ensure_on_foot', lambda: True)
        # A frame a second
        def loop(**kwargs):
            for _ in range(int(kwargs.get('timeout', 8))):
                clock.tick(1)
                yield

        monkeypatch.setattr(world, 'loop', loop)
        monkeypatch.setattr(world, 'is_special_hidden', lambda: False)
        world.shown = []
        return world

    @pytest.mark.parametrize('second', [5, 6, 7])
    def test_one_sign_at_the_end(self, main, clock, monkeypatch, second):
        """The scan ends after 6 s: a sign on its last picture waits for the second look, nobody says clear"""
        start = clock.perf_counter()
        monkeypatch.setattr(special, 'special_markers',
                            lambda image: [MARKER] if round(clock.perf_counter() - start) == second else [])
        assert not main.special_clear_scan() and not main.is_special_clear()

    def test_a_doubtful_figure_is_not_clear(self, main, monkeypatch):
        monkeypatch.setattr(special, 'minimap_special', lambda image, near=False: MinimapSpecial(
            (139.5, 109.5), .65) if near else None)
        monkeypatch.setattr('tasks.story.marker.star_world', lambda tracker, icon: (101., 99.))
        since = time.time()
        assert not main.special_clear_scan() and main.special_look() is None
        # A sign for who asks after the scan (ParticleFarm.particle_scan)
        assert main._special_sign_at >= since
        # One doubtful picture is looked at again, it is no special kibo the player is told of or APC stops for
        ran = []
        catcher = SimpleNamespace(special_check=lambda sight: ran.append('check'),
                                  special_all=lambda sight: ran.append('all') or 'left')
        monkeypatch.setattr(main, '_special_react', lambda run: run(catcher))
        assert main.is_special_once_near() and not main.is_special_clear()
        assert main.handle_special_marker() and ran == ['check'] and not main.is_special_once_near()

    @pytest.mark.parametrize('looks, violet, clear', [
        # The tip of a statue, 12-29 20:34: on two of three pictures, the violet of the figure on none
        ([PLAIN_FIGURE, None, PLAIN_FIGURE], (), True), ([PLAIN_FIGURE] * 9, (), True),
        # The ring over a real one on the first looks: its violet comes, before or after, or a look with the ring does
        ([PLAIN_FIGURE] * 9, (4,), False), ([None, None, PLAIN_FIGURE], (0,), False), ([PLAIN_FIGURE] * 9, (5,), False),
        ([PLAIN_FIGURE, replace(PLAIN_FIGURE, plain=False)], (), False)])
    def test_a_weak_figure_without_its_violet(self, main, monkeypatch, looks, violet, clear):
        shots, kept, at = list(looks), [], []
        self.moving_pictures(main, monkeypatch)

        def figure(image, near=False):
            at.append(near)
            return (shots.pop(0) if shots else None) if near else None

        monkeypatch.setattr(special, 'minimap_special', figure)
        monkeypatch.setattr(special, 'is_minimap_violet', lambda image: sum(at) - 1 in violet)
        monkeypatch.setattr(special, 'save_frame', lambda image, folder, name, **kwargs: kept.append(name))
        monkeypatch.setattr('tasks.story.marker.star_world', lambda tracker, icon: (101., 99.))
        since = time.time()
        assert main.special_clear_scan() is clear
        # A clear one that needed the colour to tell says so (ParticleFarm.particle_scan)
        assert main._special_clear_plain is clear
        assert (main._special_sign_at >= since) is not clear and (main.special_once is None) is clear
        # One picture of it, not one for every look
        assert kept == ['0.65_plain_132_92']

    @staticmethod
    def moving_pictures(main, monkeypatch):
        """Another picture on every look"""
        loop = main.loop

        def moving(**kwargs):
            for number, _ in enumerate(loop(**kwargs)):
                main.device.image = np.full((720, 1280, 3), number, np.uint8)
                yield

        monkeypatch.setattr(main, 'loop', moving)

    @pytest.mark.parametrize('why', ['fight', 'three looks', 'same picture', 'marker once', ''])
    def test_a_plain_figure_of_a_short_scan_is_a_sign(self, main, monkeypatch, why):
        """The farm goes on after a scan that is not clear, unless there was a sign (ParticleFarm.particle_scan)"""
        looks = []
        if why != 'same picture':
            self.moving_pictures(main, monkeypatch)
        if why == 'three looks':
            monkeypatch.setattr(main, 'is_in_main', lambda: len(looks) < 3)
        monkeypatch.setattr(main, 'is_special_hidden', lambda: why == 'fight' and len(looks) > 0)
        monkeypatch.setattr(special, 'minimap_special', lambda image, near=False: near and looks.append(1) or
                            (PLAIN_FIGURE if near and len(looks) == 1 else None))
        monkeypatch.setattr(special, 'is_minimap_violet', lambda image: False)
        monkeypatch.setattr(special, 'save_frame', lambda *args, **kwargs: '')
        monkeypatch.setattr('tasks.story.marker.star_world', lambda tracker, icon: (101., 99.))
        if why == 'marker once':
            monkeypatch.setattr(main, 'special_look', lambda **kwargs: setattr(main, '_special_hits', 1))
        since = time.time()
        assert main.special_clear_scan() is (not why)
        assert (main._special_sign_at >= since) is bool(why) and (main.special_once is not None) is bool(why)
        assert not why or not main.is_special_clear()

    @pytest.mark.parametrize('bars, pointers, banner, sign', [
        ([EnemyBar(600, 200, 60, 5)], [], False, 'an HP bar'),
        # An elite whose bar was under the minimap, and one that had no bar on any look (12-30 16:43, 16:15)
        ([], [(230, 490)], False, 'an enemy out of the picture'), ([], [], True, 'the banner of a fight')])
    @pytest.mark.parametrize('on_foot', [False, True])
    def test_a_fight_makes_it_no_proof(self, main, monkeypatch, bars, pointers, banner, sign, on_foot):
        """
        On the last look from the mount, or on the first one on foot
        """
        looks, foot = [], []
        self.moving_pictures(main, monkeypatch)
        monkeypatch.setattr(main, 'ensure_on_foot', lambda: foot.append(True))

        def shown(found):
            return lambda image, **kwargs: found if (foot if on_foot else len(looks) >= 5) else type(found)()

        monkeypatch.setattr(special, 'minimap_special', lambda image, near=False: looks.append(image))
        monkeypatch.setattr('tasks.combat.enemy.enemy_bars', shown(bars))
        monkeypatch.setattr('tasks.combat.enemy.enemy_pointers', shown(pointers))
        monkeypatch.setattr('tasks.combat.enemy.is_battle_banner', shown(banner))
        since = time.time()
        assert main.special_clear_scan() is False and not main.is_special_clear() and foot
        assert main._special_scan_cut[0] == sign and main._special_hidden_at >= since
        # It is over
        for name in ('enemy_bars', 'enemy_pointers', 'is_battle_banner'):
            monkeypatch.setattr(f'tasks.combat.enemy.{name}', lambda image, **kwargs: [])
        assert main.special_clear_scan() is True and main._special_scan_cut is None

    @pytest.mark.parametrize('pictures, clear', [(1, False), (4, False), (5, True)])
    def test_a_stream_that_stands_still_shows_nothing(self, main, monkeypatch, pictures, clear):
        """The looks go on, on the same picture: up to 0.4.76 that was a clear scan"""
        loop = main.loop

        def frozen(**kwargs):
            for number, _ in enumerate(loop(**kwargs)):
                main.device.image = np.full((720, 1280, 3), min(number, pictures - 1), np.uint8)
                yield

        monkeypatch.setattr(main, 'loop', frozen)
        assert main.special_clear_scan() is clear and main.is_special_clear() is clear

    def test_clear(self, main, monkeypatch):
        self.moving_pictures(main, monkeypatch)
        assert main.special_clear_scan() and main.special_clear_scan()
        assert main.mounts == [True] and not main._special_clear_plain
        # Too far from where it was scanned, or too long ago
        main.minimap.position = (100., 140.)
        assert not main.is_special_clear()
        main.minimap.position = (100., 100.)
        main._special_clear = (time.time() - 100, 100000, (100., 100.))
        assert not main.is_special_clear()

    def test_marker(self, main):
        main.shown = [MARKER]
        assert not main.special_clear_scan()

    def test_fight_hides_it(self, main, monkeypatch):
        monkeypatch.setattr(main, 'is_special_hidden', lambda: True)
        assert not main.special_clear_scan()

    def test_no_mount_or_fight(self, main, monkeypatch):
        monkeypatch.setattr(main, 'mount_set', lambda ride: False)
        assert not main.special_clear_scan()
        monkeypatch.setattr(main, 'is_field_combat', lambda: True)
        assert not main.special_clear_scan()


class TestFollower:
    @pytest.fixture
    def main(self, world, monkeypatch, clock):
        from tasks.map.bigmap.bigmap import BigMap
        from tasks.map.control.state import NavState
        monkeypatch.setattr(time, 'time', lambda: 1_800_000_000. + clock.now)
        world.shown, world.sets, world.looks, world.hidden = [], [], [], []
        world.device.frame_time = None
        world.is_in_main = lambda: True
        world.is_special_hidden = lambda: world.looks.append(1) or bool(world.hidden and world.hidden.pop(0))
        world.loop = lambda **kwargs: (clock.tick(0.5) for _ in range(int(kwargs['timeout'] * 2)))
        monkeypatch.setattr(special, 'minimap_special', lambda image, near=False: None)
        monkeypatch.setattr(special, 'special_plates', lambda image: [])
        monkeypatch.setattr(NavState, 'follower_set', lambda self, out: self.sets.append(out) or True)
        monkeypatch.setattr(BigMap, 'teleport', lambda self, teleport: True)
        world.follower_state = lambda: 'away'

        def map_init(plane, position):
            world.__dict__['minimap'] = SimpleNamespace(plane=int(getattr(plane, 'id', plane)), position=position)

        world.map_init = map_init
        return world

    def test_calm(self, main):
        assert main.follower_set(True) and main.sets == [True]
        assert 2 <= len(main.looks) <= 3

    def test_put_away_at_any_time(self, main):
        main.shown, main.hidden = [MARKER], [True] * 9
        assert main.follower_set(False) and main.sets == [False] and not main.looks

    @pytest.mark.parametrize('sign', ['fight', 'later', 'marker', 'icon', 'plate', 'left', 'census'])
    def test_stays_away(self, main, monkeypatch, sign):
        if sign in ('fight', 'later'):
            main.hidden = [sign == 'fight', True]
        elif sign == 'marker':
            main.shown = [MARKER]
        elif sign == 'icon':
            monkeypatch.setattr(special, 'minimap_special', lambda image, near=False: MARKER)
        elif sign == 'plate':
            monkeypatch.setattr(special, 'special_plates', lambda image: [MARKER])
        elif sign == 'left':
            special.special_left_add(100000, (120., 100.))
        else:
            monkeypatch.setattr('tasks.stroll.census.special_kibo_near', lambda *args, **kwargs: ('rare_kibo', 1, 1, 1))
        assert not main.follower_set(True) and main.sets == []

    def test_after_the_next_teleport(self, main):
        main.shown = [MARKER]
        assert not main.follower_set(True)
        assert main.teleport(NODE) and main.sets == []
        main.shown = []
        assert main.teleport(NODE) and main.sets == [True]
        assert main.teleport(NODE) and main.sets == [True]

    def test_the_place_of_the_landing_counts(self, main, monkeypatch):
        # Left where the teleport starts, not where it lands
        special.special_left_add(100000, (110., 100.))
        assert not main.follower_set(True)
        assert main.teleport(NODE) and main.sets == [True]
        # The other way round
        main.follower_later()
        special.special_left_add(NODE.arrival_plane.id, NODE.landing)
        assert main.teleport(NODE) and main.sets == [True]

    def test_out_already_beside_it(self, main):
        main.shown = [MARKER]
        main.follower_state = lambda: 'out'
        assert not main.follower_set(True) and main.sets == [False]
        assert special._FOLLOWER_DUE

    @pytest.mark.parametrize('due', [True, False])
    def test_a_hunt_takes_over_what_is_due(self, config, due):
        from tasks.kibo.kibo import KiboCatch
        hunt = KiboCatch(config, device=Device())
        hunt.follower_state = lambda: 'away'
        if due:
            hunt.follower_later()
        hunt.kibo_follower_away()
        assert hunt.kibo_follower_was_out is due and not special._FOLLOWER_DUE

    def test_the_marker_a_fight_hides(self, main):
        # It shows again some seconds after the fight
        main._special_fight_at = time.time()
        main.is_special_here = lambda: time.time() - main._special_fight_at > 4
        assert not main.follower_set(True) and main.sets == []

    @pytest.mark.parametrize('over, sets', [(True, [True]), (False, [])])
    def test_end_of_a_catch(self, config, over, sets):
        # Live 12-23: called out beside a 星彩松野鹿 that was not caught, it hit something
        catcher = SpecialKiboCatch(config, device=Device())
        catcher.kibo_card_stock = lambda: SimpleNamespace(save=lambda: None)
        catcher.is_in_main = lambda: True
        done = []
        catcher.follower_set = done.append
        catcher.kibo_follower_was_out, catcher._special_over = True, over
        catcher.special_end()
        assert done == sets and bool(special._FOLLOWER_DUE) != over


class Catcher(SpecialKiboCatch):
    """Everything of the device replaced, the hits and throws written down"""

    # Read off the showcase of a catch
    showcase = ''

    def __init__(self, config, name='', results=(), marker=MARKER):
        super().__init__(config, device=Device())
        self.__dict__['minimap'] = tracker()
        self.__dict__['joystick'] = SimpleNamespace(camera_turn_rest=lambda d: Turned(d, True))
        self.log, self.reports = [], []
        self.name, self.results, self.marker = name, list(results), marker
        self.bars, self.around = [100], []
        self.near, self.far, self.alone, self.locked = [], [], True, []
        # Looks at which a fight hides the marker
        self.hidden = 0
        # What stands beside a rate of 0 %
        self.why = ''

    def is_special_hidden(self):
        self.hidden -= 1
        return self.hidden >= 0

    def special_gone(self):
        return self.marker is None and not self.is_special_hidden()

    def follower_state(self):
        return 'away'

    def special_frame(self, what):
        return ''

    def special_report(self, status, kind, action, plane=None, end=False, position=None):
        self.reports.append((status, kind))

    def special_approach(self, position=None, around=False):
        self.around.append(around)
        return self.marker

    def special_sign(self, seconds=1.2):
        return self.marker

    def signs(self):
        return [self.marker] if self.marker is not None else []

    def special_step_back(self):
        self.log.append('back')

    def special_withdraw(self):
        self.log.append('away')
        return True

    def special_marker(self, seconds=1.2):
        return self.marker

    def special_name_here(self, sign=None):
        return self.name

    def special_end(self):
        pass

    def special_others(self):
        # Nothing else shows from the mount
        return []

    def field_tap(self, button):
        pass

    def field_attack(self, taps=3):
        self.log.append(f'hit{taps}')
        if len(self.bars) > 1:
            self.bars.pop(0)

    def rare_settled(self, seconds):
        return (self.bars[0] or 0) / 100

    def special_too_far(self):
        return self.far.pop(0) if self.far else False

    def special_near(self):
        return self.near.pop(0) if self.near else False

    def rare_alone(self):
        return self.alone.pop(0) if isinstance(self.alone, list) else self.alone

    def rare_locked(self):
        self.log.append('look')
        return self.locked.pop(0) if self.locked else True

    def hp_ratio(self):
        return 1.

    def is_hp_bar(self):
        return True

    def boss_lock_camera(self):
        pass

    def mount_set(self, ride):
        return True

    def goto(self, *waypoints):
        return ['arrive']

    def world_goto(self, plane, position, **kwargs):
        return True

    def rare_beatable(self):
        return True

    def rare_week_done(self, plane):
        return False

    def loop(self, **kwargs):
        return range(1)

    def special_throw(self, throws=30, min_rate=0.):
        result = self.results.pop(0)
        self.throws_log = [] if result in ('low_rate', 'zero_rate', 'none', 'no_card', 'refused') else [
            {'result': result}]
        self.log.append(f'throw{min_rate:.0f}')
        if result == 'zero_rate':
            self._special_zero_why = self.aim_zero_why = self.why
        if result == 'caught':
            self.marker = None
            self.caught_name = self.showcase
        return result


class TestShinyCount:
    def test_day_and_total(self, monkeypatch, config):
        """The count of the day starts again at the reset, the one of all time never"""
        from alasio.config.alasio.store_model import DashboardBase
        from tasks.kibo.shiny import count_shiny, shiny_new_day
        seen, caught = config.KiboShinySeen.Value, config.KiboShinyCaught.Value
        config.KiboShinySeenToday.set(0)
        config.KiboShinyCaughtToday.set(0)
        # The expiry check of a record needs the server time of a real config
        reset = config.KiboShinySeenToday.Time - timedelta(hours=1)
        monkeypatch.setattr(DashboardBase, 'is_expired', lambda self: self.Time < reset)
        count_shiny(config)
        count_shiny(config, caught=True)
        shiny_new_day(config)
        assert (config.KiboShinySeenToday.Value, config.KiboShinyCaughtToday.Value) == (1, 1)
        assert (config.KiboShinySeen.Value, config.KiboShinyCaught.Value) == (seen + 1, caught + 1)
        yesterday = config.KiboShinySeenToday.Time - timedelta(days=1)
        config.KiboShinySeenToday.Time = config.KiboShinyCaughtToday.Time = yesterday
        count_shiny(config)
        assert config.KiboShinySeenToday.Value == 1 and config.KiboShinySeen.Value == seen + 2
        shiny_new_day(config)
        assert (config.KiboShinySeenToday.Value, config.KiboShinyCaughtToday.Value) == (1, 0)
        assert config.KiboShinyCaught.Value == caught + 1


class TestShinyNew:
    NOW = 1798755178

    def record(self, *rows):
        from tasks.kibo.shiny import ShinyRecord

        class File:
            def exists(self):
                return False
        record = ShinyRecord(File())
        for minutes, status, plane, position in rows:
            record.add(status, '特殊奇波', plane=plane, position=position, now=self.NOW + minutes * 60)
        return record

    def test_one_met_five_times(self):
        """The 火烈鹰 of 2027-01-01, 06:12 to 07:03: counted once, and it is over with the catch"""
        rows = [(0, 'seen', 100000, (383.2, -127.8)), (5, 'left', 100000, None), (8, 'left', 100000, None),
                (12, 'seen', 100000, (397.3, -137.4)), (16, 'left', 100000, None), (27, 'left', 100000, None),
                (49, 'seen', 100000, (387.5, -127.5))]
        new = [self.record(*rows[:i]).is_new(plane, position, now=self.NOW + minutes * 60)
               for i, (minutes, _, plane, position) in enumerate(rows)]
        assert new == [True] + [False] * 6
        caught = self.record(*rows, (50, 'caught', 100000, (394.4, -125.7)))
        assert caught.is_new(100000, (390, -127), now=self.NOW + 3600)

    @pytest.mark.parametrize('plane, position, minutes, new', [
        (100000, (383, -120), 60, False),
        (100000, (700, -120), 60, True),
        (101000, (383, -120), 60, True),
        (100000, (383, -120), 24 * 60, True)])
    def test_another_one(self, plane, position, minutes, new):
        record = self.record((0, 'left', 100000, (383.2, -127.8)))
        assert record.is_new(plane, position, now=self.NOW + minutes * 60) is new


class TestReaction:
    def test_catch(self, config):
        main = Catcher(config, '猎燃狂鲨', ['missed', 'caught'])
        today, week = config.KiboCaughtToday.Value, config.KiboCaughtWeek.Value
        assert main.special_run(None) == 'caught'
        # The game counts it for the day and the week like any other
        assert (config.KiboCaughtToday.Value, config.KiboCaughtWeek.Value) == (today + 1, week + 1)
        assert main.reports == [('seen', FLASH), ('caught', FLASH)]
        assert not any(entry.startswith('hit') for entry in main.log)

    def test_hidden_by_a_fight_is_not_gone(self, config):
        main = Catcher(config, '异色小浮蝶', ['missed', 'missed', 'caught'])
        throw = main.special_throw

        def fights(**kwargs):
            result = throw(**kwargs)
            main.marker = None
            main.hidden = 2 if result == 'missed' else 0
            return result

        def calm():
            main.log.append('away')
            main.marker, main.hidden = MARKER, 0
            return True

        main.special_throw, main.special_withdraw = fights, calm
        assert main.special_run(None) == 'caught'
        # In calm only: out of the fight before each card
        assert main.log == ['throw0', 'away', 'throw0', 'away', 'throw0']

    @pytest.mark.parametrize('first', ['', '显影松野厕'])
    @pytest.mark.parametrize('second, result', [('异色乐乐蛙', 'caught'), ('', 'left')])
    def test_kind_not_read_with_mixed_settings(self, config, monkeypatch, first, second, result):
        monkeypatch.setattr(type(config.SpecialKibo), 'Flash', 'notify', raising=False)
        main = Catcher(config, name=first, results=['caught'])
        approach = main.special_approach

        def other_side(position=None, around=False):
            main.name = second if around else main.name
            return approach(position, around)

        actions = []
        main.special_approach = other_side
        main.special_report = lambda status, kind, action, **kwargs: actions.append(action[0])
        assert main.special_run() == result and main.around[:2] == [False, True]
        # Not as if the player had chosen it for this kind
        assert ('看不清' in actions[0]) == (not second)

    def test_too_far_off_is_walked_to(self, config):
        # Live 12-24: 25 s in star-link mode with its marker at 34 m
        main = Catcher(config, name='异色乐乐蛙', results=['caught'])
        main.far = [True, True]
        assert main.special_run() == 'caught'
        # The way there, then once for each look from too far off, and no throw before the last one
        assert main.around[:3] == [False] * 3 and main.log.count('throw0') == 1

    def test_never_close_enough(self, config):
        main = Catcher(config, name='异色乐乐蛙')
        main.far = [True] * 50
        assert main.special_run() == 'left'
        assert 'throw0' not in main.log

    @pytest.mark.parametrize('result', ['no_card', 'box_full'])
    def test_left(self, config, result):
        main = Catcher(config, '异色小浮蝶', [result])
        assert main.special_run(None) == 'left'
        assert main.reports[-1] == ('left', OFF_COLOR)

    @pytest.mark.parametrize('name, kind', [('异色小浮蝶', OFF_COLOR), ('猎燃狂鲨', FLASH), ('星彩小浮蝶', STAR_COLOR)])
    def test_card_unreadable(self, config, name, kind):
        # A card not read is looked at again, it is not hit in between
        main = Catcher(config, name, ['card_unreadable', 'card_unreadable', 'caught'])
        assert main.special_run(None) == 'caught' and main.reports[-1] == ('caught', kind)
        assert main.log == ['throw0'] * 3
        # Three times in a row: left, as with no card
        main = Catcher(config, name, ['card_unreadable'] * 2 + ['missed'] + ['card_unreadable'] * 3 + ['caught'])
        assert main.special_run(None) == 'left' and main.results == ['caught']
        assert main.log == ['throw0'] * 6

    def test_most_cards(self, config):
        config.SpecialKibo.CatchCards = 4
        main = Catcher(config, '星彩小浮蝶', ['missed'] * 9)
        assert main.special_run(None) == 'left' and len(main.results) == 5
        assert main.reports[-1] == ('left', STAR_COLOR)

    def test_zero_limits_keep_catching_until_caught(self, config, clock):
        config.SpecialKibo.CatchCards = 0
        config.SpecialKibo.CatchMinutes = 0
        main = Catcher(config, '星彩小浮蝶', ['missed'] * 25 + ['caught'])
        throw = main.special_throw

        def slow(**kwargs):
            clock.tick(120)
            return throw(**kwargs)

        main.special_throw = slow
        assert main.special_run(None) == 'caught'
        assert main.log.count('throw0') == 26
        assert main.reports[-1] == ('caught', STAR_COLOR)

    @pytest.mark.parametrize('result', ['none', 'refused'])
    def test_no_limit_ends_without_a_card_used_up(self, config, result):
        config.SpecialKibo.CatchCards = config.SpecialKibo.CatchMinutes = 0
        main = Catcher(config, '星彩小浮蝶', [result] * 5 + ['missed'] + [result] * 40)
        assert main.special_run(None) == 'left' and main.log.count('throw0') == 6 + IDLE_ROUNDS
        assert main.reports[-1] == ('left', STAR_COLOR) and main._special_again

    @pytest.mark.parametrize('ended', [False, True])
    def test_round_it_only_if_nothing_was_locked(self, config, ended):
        # Not after aims that the game ended
        main = Catcher(config, '星彩小浮蝶', ['none'] * 3 + ['caught'])
        main.aim_ended = ended
        assert main.special_run(None) == 'caught' and any(main.around) is not ended

    def test_no_second_aim_in_the_mode(self, config, monkeypatch):
        main = Catcher(config, '星彩小浮蝶')
        monkeypatch.setattr(special_catch.EliteWeaken, 'aim_again_ready', lambda self: True)
        for main._special_only in (True, False):
            assert main.aim_again_ready() is not main._special_only

    def test_no_limit_and_no_way_to_it(self, config):
        # Its marker shows, that is no "gone"
        config.SpecialKibo.CatchMinutes = 0
        main = Catcher(config, '星彩小浮蝶')
        looks = []
        main.special_approach = lambda *args, **kwargs: None
        main.special_gone = lambda: looks.append(1) and None or False
        assert main.special_run(None) == 'left' and len(looks) == IDLE_ROUNDS
        assert main.reports == [('left', '')] and main._special_again

    @pytest.mark.parametrize('way', [True, False])
    @pytest.mark.parametrize('why', ['stop', 'reset'])
    def test_no_limit_ends_for_a_stop_and_the_reset(self, config, monkeypatch, why, way):
        config.SpecialKibo.CatchMinutes = 0
        main = Catcher(config, '星彩小浮蝶', ['missed'] * 9)
        if not way:
            main.special_approach = lambda *args, **kwargs: None
            main.special_gone = lambda: False
        if why == 'stop':
            monkeypatch.setattr(special_catch, 'turn_stopped', lambda config: True)
        else:
            monkeypatch.setattr(special_catch, 'server_now', lambda: datetime(2026, 12, 25, 3, 50))
        assert main.special_run(None) == 'left' and main.log == [] and main._special_again
        assert main.reports[-1][0] == 'left'
        # With a time limit only that ends it
        config.SpecialKibo.CatchMinutes = 15
        main = Catcher(config, '星彩小浮蝶', ['missed', 'caught'])
        assert main.special_run(None) == 'caught'

    def test_what_counts_as_a_card(self, config):
        # One that missed comes back; knocked out after a card flew is no closed way
        config.SpecialKibo.CatchCards = 3
        main = Catcher(config, '星彩小浮蝶', ['missed'] * 8 + ['caught'])
        throw = main.special_throw

        def refunded(**kwargs):
            result = throw(**kwargs)
            # The fifth one hit, more than four in a row would be the end
            main.throws_log = [{'result': 'hit_failed' if len(main.results) == 4 else 'miss_refunded'}]
            main.knocked_out += 1
            return result

        main.special_throw = refunded
        assert main.special_run(None) == 'caught'

    def test_too_low_and_nothing_heals(self, config):
        main = Catcher(config, '星彩小浮蝶', ['missed'] * 9)
        main.hp_ratio = lambda: .2
        assert main.special_run(None) == 'left' and main.log == ['away']

    def test_no_throw_while_it_fights(self, config):
        main = Catcher(config, '星彩小浮蝶', ['missed'] * 9)
        main.is_special_hidden = lambda: True
        main.special_withdraw = lambda: main.log.append('away')
        assert main.special_run(None) == 'left' and set(main.log) == {'away'}

    @pytest.mark.parametrize('name', ['显影松野厕', '松野', '星彩', '松野鹿松野'])
    def test_no_kind_from_a_misread_name(self, name):
        # Live 12-23: a 星彩松野鹿 was called 闪光
        assert special_kind(name) in ('', STAR_COLOR if '星彩' in name else '')
        assert special_kind('松野鹿') == FLASH

    def test_card_unreadable_in_a_fight(self, config):
        # HP low between two looks at the card: away first, never a hit back
        main = Catcher(config, '异色小浮蝶', ['card_unreadable', 'card_unreadable', 'caught'])
        ratios = [1., .1, 1., 1.]
        main.hp_ratio = lambda: ratios.pop(0) if ratios else 1.
        assert main.special_run(None) == 'caught'
        assert main.log == ['throw0', 'away', 'throw0', 'throw0']

    @pytest.mark.parametrize('side', [4, 5])
    def test_another_one_always_before_it(self, config, monkeypatch, side):
        # No room for both in the house: it is left after a few looks, its place is kept and the player told why
        main = Catcher(config, '闪光小浮蝶', ['none'] * 9 + ['caught'])
        throw = main.special_throw

        def covered(**kwargs):
            main._special_covered = main._special_other = True
            main._special_side = side
            return throw(**kwargs)

        main.special_throw = covered
        file = tmp_places(monkeypatch)
        told = []
        main.special_report = lambda status, kind, action, **kwargs: told.append((status, *action))
        if side < len(special_catch.AROUND_TURNS):
            assert main.special_run(None) == 'caught' and all(main.around[1:10])
            return
        assert main.special_run(None) == 'left' and main._special_end == 'crowded' and main._special_again
        assert main.log.count('throw0') == special_catch.OTHER_LOOKS
        assert told[-1][0] == 'left' and '腾出位置' in told[-1][1] and 'make room' in told[-1][2]
        assert [row['tries'] for row in special_record.SpecialPlaces(file).places] == [1]

    @pytest.mark.parametrize('results, high, end, tries', [
        # No card catches it: one more look, then it is left until the reset
        (['zero_rate'] * 9, True, 'zero', special_record.PLACE_TRIES),
        (['zero_rate'] * 9, False, 'zero', special_record.PLACE_TRIES),
        # Locked from no side. Another day, another place of hers
        (['none'] * 9, False, 'far', 1)])
    def test_an_elite(self, config, monkeypatch, results, high, end, tries):
        main = Catcher(config, '星彩蓝羽西格尼', results)
        elite, throw, told, seen = WorldBoss.find('蓝羽西格尼'), main.special_throw, [], []
        main.minimap.plane = elite.plane_id

        def outside(**kwargs):
            main._special_elite, main._special_at = elite, elite.position
            main._special_side, main.why = len(special_catch.AROUND_TURNS), 'hp' if high else ''
            seen.append(kwargs['min_rate'])
            return throw(**kwargs)

        main.special_throw = outside
        file = tmp_places(monkeypatch)
        main.special_report = lambda status, kind, action, **kwargs: told.append((status, *action))
        main.rare_weaken = lambda: pytest.fail('hit')
        sight = special.SpecialSight(None, elite.plane_id, (0., 300.), None, on_minimap=elite.position)
        assert main.special_run(sight) == 'left' and main._special_end == end
        # On the clock of the computer
        reset = datetime.fromtimestamp(next_reset()).strftime('%H:%M')
        assert told[-1][0] == 'left' and '野外头目' in told[-1][1] and reset in told[-1][1]
        assert '没有攻击' in told[-1][1] and 'elite' in told[-1][2]
        assert ('血量过高' in told[-1][1] and '30% 以下' in told[-1][1] and 'below 30% HP' in told[-1][2]) is high
        row, = special_record.SpecialPlaces(file).places
        assert row['tries'] == tries and (row['x'], row['z']) == pytest.approx(elite.position, abs=.1)
        # Met again an hour later: no message and no card for what was tried enough
        count, main.special_name = len(told), ''
        main.results = ['zero_rate'] * 9
        assert main.special_run(sight) == 'left'
        assert (len(told) == count) is (end == 'zero')

    def test_which_bar_the_catch_hp_is_of(self, config):
        # 18 % of the whole HP, the last of its bars holds seven tenths
        main, told = Catcher(config, '星彩阿玛尔蒂亚'), []
        main.special_report = lambda status, kind, action, **kwargs: told.append(action)
        main._special_elite, main._special_zero_why = WorldBoss.find('幻域兽·阿玛尔蒂亚'), 'hp'
        main.special_result('zero', STAR_COLOR)
        assert '最后一管血的 26% 以下' in told[0][0] and 'below 26% of its last HP bar' in told[0][1]
        assert '最後の HP ゲージを 26% 未満に' in told[0][2]

    def test_never_hit_whatever_happens(self, config, clock):
        main = Catcher(config, '星彩小浮蝶', ['none', 'none', 'refused', 'missed'] * 50)
        throw = main.special_throw

        def slow(**kwargs):
            clock.tick(15)
            return throw(**kwargs)

        main.special_throw = slow
        assert main.special_run(None) == 'left'
        # Its marker is there: tried until the time is over, from another side when nothing is locked twice
        assert main.log.count('throw0') >= config.SpecialKibo.CatchMinutes * 60 // 20
        assert not any(entry.startswith('hit') for entry in main.log)
        assert main.around[1:5] == [False, True, False, False]
        # Nor is anything hit back on its walks
        assert main.field_must_leave() and not main._special_only

    def test_refused_again_and_again(self, config, clock):
        """Every star-link refused: from another place until its time is over, a restart of the game would lose it"""
        from assets.kibo.catch.asset import STARLINK_ENTER
        from tests.sim import GuardDevice
        main = Catcher(config, '星彩小浮蝶', ['refused'] * 200)
        main.device = GuardDevice(clock)
        throw = main.special_throw

        def refused(**kwargs):
            clock.tick(5)
            main.device.click(STARLINK_ENTER)
            return throw(**kwargs)

        main.special_throw = refused
        assert main.special_run(None) == 'left'
        assert len(main.device.clicks) > 12 and main.log.count('back') == len(main.device.clicks)

    def test_kind_from_the_showcase(self, config):
        # It fought, no name on its plate (live 12-22)
        main = Catcher(config, '', ['missed', 'caught'])
        main.showcase = '星彩棕木鹿'
        assert main.special_run(None) == 'caught'
        assert main.reports == [('seen', ''), ('caught', STAR_COLOR)] and main.special_name == '星彩棕木鹿'

    def test_another_one_caught(self, config):
        main = Catcher(config, '异色小浮蝶', ['caught', 'caught'])
        throw = main.special_throw

        def still_here(**kwargs):
            result = throw(**kwargs)
            main.marker = MARKER if main.results else None
            return result

        main.special_throw = still_here
        assert main.special_run(None) == 'caught' and main.results == []

    def test_notify_and_wait(self, config):
        config.SpecialKibo.OffColor = 'notify'
        config.SpecialKibo.StarColor = 'wait'
        main = Catcher(config, '异色小浮蝶')
        assert main.special_run(None) == 'left' and main.log == []
        main = Catcher(config, '星彩小浮蝶')
        with pytest.raises(RequestHumanTakeover):
            main.special_run(None)
        assert main.log == []


class TestRare:
    @pytest.fixture(autouse=True)
    def weaken(self, config):
        config.SpecialKibo.Rare = 'weaken'

    def run(self, config, results, bars=(100,), **attrs):
        main = Catcher(config, '星云伊欧', results)
        main.bars = list(bars)
        for key, value in attrs.items():
            setattr(main, key, value)
        return main, main.rare_run((0., 0.))

    @staticmethod
    def told(main):
        return [entry for entry in main.log if entry != 'look']

    @staticmethod
    def hits(main):
        return sum(entry.startswith('hit') for entry in main.log)

    def test_high_rate_no_hit(self, config):
        week = config.KiboCaughtWeek.Value
        main, result = self.run(config, ['caught'])
        assert result == 'caught' and main.log == ['throw60']
        assert config.KiboCaughtWeek.Value == week + 1
        assert main.reports == [('seen', RARE), ('caught', RARE)] and not main._rare

    def test_failed_throws_are_no_reason_to_hit(self, config):
        """The rate decides, and a failed card raises it"""
        main, result = self.run(config, ['missed', 'missed', 'missed', 'caught'])
        assert result == 'caught' and not self.hits(main)

    def test_low_rate_weakens(self, config):
        main, result = self.run(config, ['low_rate', 'low_rate', 'caught'], bars=(100, 95, 90, 85, 80))
        assert result == 'caught'
        assert self.told(main) == ['throw60', 'hit1', 'hit1', 'throw60', 'hit1', 'hit1', 'throw60']

    def test_a_rate_of_nothing(self, config):
        # Too much HP: hit like at a low rate, no card before
        main, result = self.run(config, ['zero_rate', 'caught'], bars=(100, 95, 90), why='hp')
        assert result == 'caught' and self.told(main) == ['throw60', 'hit1', 'hit1', 'throw60']
        # No hit changes its level, nor one more hit when the hitting is over
        for kwargs in ({'why': 'level'}, {'why': 'hp', 'rare_beatable': lambda: None}):
            main, result = self.run(config, ['zero_rate'] * 9, **kwargs)
            assert result == 'left' and main._special_end == 'zero' and not self.hits(main)
        # What was hit is not told to be untouched
        told = []
        main.special_report = lambda status, kind, action, **kwargs: told.append(action)
        for main._rare in (True, False):
            main.special_result('zero', RARE)
        assert ['没有攻击' in zh or 'not attacked' in en or '攻撃も' in ja for zh, en, ja in told] == [False, True]
        assert all('没有扔卡' in zh and 'カードを投げ' in ja for zh, _, ja in told)

    @pytest.mark.parametrize('bars, hits', [((100, 75, 70), 1), ((100, 95, 70, 65), 2)])
    def test_a_strong_hit_ends_the_hitting(self, config, bars, hits):
        main, result = self.run(config, ['low_rate', 'missed', 'missed', 'caught'], bars=bars)
        assert self.told(main) == ['throw60', *['hit1'] * hits, 'throw0', 'throw0', 'throw0'] and result == 'caught'

    @pytest.mark.parametrize('bars, hits', [
        ((100, 90, 80, 70, 60, 50, 40, 34, 20), 7),
        # A hit twice as strong as the last ones would be too much
        ((100, 81, 62, 42.5, 22), 3)])
    def test_low_bar_ends_the_hitting(self, config, bars, hits):
        main, _ = self.run(config, ['low_rate'] * ((hits + 1) // 2) + ['caught'], bars=bars)
        assert self.hits(main) == hits and main.log[-1] == 'throw0'

    def test_bar_gone_ends_the_hitting(self, config):
        main, _ = self.run(config, ['low_rate', 'caught'], bars=(100, 90, None))
        assert self.told(main) == ['throw60', 'hit1', 'hit1', 'throw0']

    def test_not_alone_not_hit(self, config):
        """Checked again from other sides, then cards only"""
        main, _ = self.run(config, ['low_rate'] * 4 + ['caught'], alone=False)
        assert main.log == ['throw60'] * 4 + ['throw0'] and main.around[1:] == [True] * 3 + [False]

    def test_a_look_right_before_each_hit(self, config):
        main, _ = self.run(config, ['low_rate', 'low_rate', 'caught'], bars=(100, 95, 90, 85, 80))
        assert main.log == ['throw60', *['look', 'hit1'] * 2] * 2 + ['throw60']

    @pytest.mark.parametrize('alone, locked, log, around', [
        # What was locked on is not surely it, or nothing told that it is alone: once more from elsewhere
        ([True] * 9, [False], ['look', 'throw60', 'look', 'hit1', 'look', 'hit1', 'throw60'], [True, False]),
        ([False] + [True] * 9, [], ['throw60', 'look', 'hit1', 'look', 'hit1', 'throw60'], [True, False]),
        ([False] * 2 + [True] * 9, [False] * 2, ['throw60', 'throw60', 'look', 'throw60', 'look', 'throw0'],
         [True] * 3 + [False]),
        # Once it was hit there is no second try
        ([True] * 9, [True, False], ['look', 'hit1', 'look', 'throw0'], [False]),
        ([True, False], [], ['look', 'hit1', 'throw0'], [False])])
    def test_a_check_that_fails(self, config, alone, locked, log, around):
        main, result = self.run(config, ['low_rate'] * (len(around) if log[-1] == 'throw0' else 2) + ['caught'],
                                bars=(100, 95, 90), alone=alone, locked=locked)
        assert result == 'caught' and main.log == ['throw60', *log] and main.around[1:] == around

    @pytest.mark.parametrize('levels, log', [
        # Read at the first check, or at that from another side
        ([0, 45], ['look', 'hit1', 'look', 'hit1', 'throw60']), ([0, 0, 45], ['throw60', 'look', 'hit1', 'look', 'hit1',
                                                                              'throw60']),
        # Not at all, or the team is too far above it
        ([0] * 5, ['throw60', 'throw60', 'throw60', 'throw0']), ([0, 20], ['throw0'])])
    def test_a_level_not_read_at_once(self, config, monkeypatch, levels, log):
        monkeypatch.setattr(config.GrowTeamLevel, 'update', lambda: None)
        config.GrowTeamLevel.Value, left = 70, list(levels)
        looks = max(log.count('throw60') + (log[-1] == 'throw0'), 1)
        main = Catcher(config, '星云伊欧', ['low_rate'] * looks + ['caught'])
        main.bars, main.rare_level = [100, 95, 90], lambda: left.pop(0)
        main.rare_beatable = lambda: SpecialKiboCatch.rare_beatable(main)
        assert main.rare_run((0., 0.)) == 'caught' and main.log == ['throw60', *log] and not left

    def test_no_second_try_after_a_tag(self, config):
        main = Catcher(config, '星云伊欧', ['low_rate', 'caught'])

        def alone():
            main._rare_never = True
            return False

        main.rare_alone = alone
        assert main.rare_run((0., 0.)) == 'caught' and main.log == ['throw60', 'throw0']

    def test_level_unknown_cards_only(self, config):
        main, _ = self.run(config, ['caught'], rare_beatable=lambda: None)
        assert main.log == ['throw0']

    def test_too_strong(self, config):
        main, result = self.run(config, [], rare_beatable=lambda: False)
        assert result == 'left' and main.log == []

    @pytest.mark.parametrize('told', [0., None])
    def test_not_hit_without_room_for_sure(self, config, kibo_box_file, told):
        """Also with a sign so old that a throw is to prove it: here a hit would come before the throw"""
        KiboBoxFull(kibo_box_file).add(now=told)
        main, result = self.run(config, ['low_rate', 'caught'])
        assert result == 'left' and main.log == []

    def test_a_special_one_comes_first(self, config):
        """It shows next to the 珍迹 one after a failed card: caught as a special one, nothing is hit"""
        main, result = self.run(config, ['low_rate', 'caught'], near=[False, True], alone=False, name='异色小浮蝶')
        assert result == 'caught' and not self.hits(main)
        assert main.reports[-1] == ('caught', OFF_COLOR) and not main._rare

    def test_a_try_is_counted_first(self, config):
        main, _ = self.run(config, [], rare_week_done=lambda plane: True)
        assert main.rare_record.row(100000)['tries'] == 1
        config.SpecialKibo.Rare = 'wait'
        main = Catcher(config, '星云伊欧')
        with pytest.raises(RequestHumanTakeover):
            main.rare_run((0., 0.))
        assert main.rare_record.row(100000)['state'] == 'done'

    def test_week_done(self, config):
        main, result = self.run(config, [], rare_week_done=lambda plane: True)
        assert result == 'left' and main.log == []

    def test_default_only_notifies(self, config):
        config.SpecialKibo.Rare = 'notify'
        main, result = self.run(config, [])
        assert result == 'left' and main.log == [] and main.reports == [('seen', RARE)]
        # The same one at the next spot: told once, until the next one comes
        record = main.rare_record
        main, result = self.run(config, [], rare_record=record)
        assert result == 'left' and not main.reports
        record.row(100000)['refresh'] -= 1
        main, _ = self.run(config, [], rare_record=record)
        assert main.reports == [('seen', RARE)]


class TestAfterFight:
    """The boss farm of 12-20 went on for over an hour under a special kibo"""

    @pytest.fixture
    def main(self, world, monkeypatch, clock):
        monkeypatch.setattr(world, 'is_in_main', lambda: True)
        world.frames = 0
        # The fight hides the marker for so many frames, it shows after so many
        world.fight, world.shows = 3, None

        def loop(**kwargs):
            for _ in range(int(kwargs['timeout'])):
                clock.tick(1)
                world.frames += 1
                world.shown = [MARKER] if world.shows is not None and world.frames >= world.shows else []
                yield

        monkeypatch.setattr(world, 'loop', loop)
        monkeypatch.setattr(world, 'is_special_hidden', lambda: world.frames <= world.fight)
        return world

    def test_shows_after_the_fight(self, main):
        main.shows = 3 + 5
        assert main.special_after_fight() is not None

    def test_nothing_there(self, main):
        assert main.special_after_fight() is None
        # Not given up before it had the time to come back
        assert main.frames >= 3 + special.FIGHT_HIDES

    def test_fight_goes_on(self, main):
        main.fight = 100
        assert main.special_after_fight() is None


def test_where():
    assert special.special_where(44, 44.) == ('东北方向 44 米', '44 m to the north-east', '北東の方向44m')
    assert special.special_where(36, 359., high=True) == (
        '北方向 36 米，在高处', '36 m to the north, high up', '北の方向36m、高い所')
    assert special.special_where(0, 180.) == ('南方向', 'to the south', '南の方向')


def test_position():
    sight = SpecialSight(SpecialMarker((640, 300), 30), 100000, (0., 0.), 90.)
    assert sight.position == pytest.approx((30., 0.), abs=1e-6)
    sight.marker = SpecialMarker((227, 360), 30, 'left')
    assert sight.position is None
    # High above: the distance is no way on the map
    sight.marker = SpecialMarker((640, 128), 40, 'up')
    assert sight.position is None


def test_card_order():
    from tasks.kibo.card import FAMILIES
    assert all(set(order) <= set(FAMILIES) for order in special_catch.CARD_ORDER.values())
    assert special_catch.CARD_ORDER['best'] == tuple(reversed(FAMILIES))
