"""Nothing is hit near an elite before its name is known (tasks/combat/elite_hold.py)"""
import math
import time
from types import SimpleNamespace

import pytest

from tasks.combat import elite_hold, field as combat_field
from tasks.combat.elite_hold import BAR_SECONDS, OUT_SPARE, OUT_TRIES, ProvenEnemy, elite_field
from tasks.combat.field import FIGHT_LOCKON, FieldCombat, FieldWorldGuard
from tasks.explore.minigames.data import minigame_spec
from tasks.world.keywords import WorldBoss
from tests.combat import test_field
from tests.combat.test_field import field, frame

ELITE = next(boss for boss in WorldBoss.instances.values() if boss.cn == '猎燃狂鲨')
# A camp and a rescue with an elite among those who attack
CAMP, RESCUE = minigame_spec(20286), minigame_spec(20399)
plate = test_field.TestKiboFight.plate


class Guarded(FieldWorldGuard, FieldCombat):
    pass


@pytest.fixture
def world(clock, monkeypatch):
    # Half a second for a look: each one reads a whole picture
    monkeypatch.setattr(time, 'time', lambda: 1_800_000_000. + clock.now * .5)
    monkeypatch.setattr(combat_field, 'mask_and_save_boss_screenshot', lambda *a, **k: '')
    monkeypatch.setattr(FieldCombat, '_notify_shiny_boss', lambda *a, **k: None)

    def make(screen, at=ELITE.position, plane=ELITE.plane_id, name='猎燃狂鲨', out=True):
        monkeypatch.setattr(combat_field, 'boss_name_ocr', lambda image: name(image) if callable(name) else name)
        main = field(clock, screen)
        main.__class__ = Guarded
        main.minimap = SimpleNamespace(plane=plane, position=at)
        main.is_auto_fighting = lambda: False
        main.is_combo = lambda: False
        # Some of the pictures are of a dungeon
        main.is_in_main = lambda: True
        main.follower_elite_out = lambda: None
        main.is_special_here = lambda: False
        main.outs = []

        def leave(boss):
            main.outs.append((boss, time.time(), len(main.inputs)))
            if boss is not None and out:
                main.minimap.position = boss.position[0] + boss.battle_radius + OUT_SPARE, boss.position[1]
            return out

        main.field_elite_out = leave
        main.field_go_away = lambda *a, **k: main.inputs.append(('teleport',)) or True
        return main
    return make


def hits(main, first=0, last=None):
    """Whatever is pressed but the lock-on and the stick"""
    return [row for row in main.inputs[first:last]
            if row[0] not in ('hold', 'teleport', 'release-attack') and row != ('tap', str(FIGHT_LOCKON))]


def test_the_bar_of_another_enemy(world):
    # The gap: the red bar over the head of another enemy was a fight, and the first strike came at once
    begun = time.time()
    main = world(frame('combat/manual_wave'))
    assert main.field_fight(timeout=20, boss=ELITE, provoke=True) == 'timeout'
    (boss, at, first), = main.outs
    assert boss is ELITE and BAR_SECONDS <= at - begun < BAR_SECONDS + 3 and not hits(main, last=first)
    # What comes after her is fought out there
    assert hits(main, first)


def test_away_from_every_elite_nothing_changes(world, monkeypatch):
    main = world(frame('combat/manual_wave'), at=(ELITE.position[0] + 60, ELITE.position[1]))
    main.field_fight(timeout=10, provoke=True)
    before = main.inputs
    monkeypatch.setattr(elite_hold.EliteHold, 'look', lambda self, now, hp: '')
    main = world(frame('combat/manual_wave'), at=(ELITE.position[0] + 60, ELITE.position[1]))
    main.field_fight(timeout=10, provoke=True)
    assert main.inputs == before and hits(main)


def test_an_ordinary_elite_is_fought(world, monkeypatch):
    def fight():
        main = world(frame('combat/field_elite'))
        main.is_combo = lambda: True
        assert main.field_fight(timeout=15, boss=ELITE, provoke=True) == 'timeout'
        assert main._field_boss_names == ['猎燃狂鲨'] and not main.outs
        return main
    before = fight()
    monkeypatch.setattr(elite_hold.EliteHold, 'look', lambda self, now, hp: '')
    # Its bar is there from the start: press for press as without the wait
    assert fight().inputs == before.inputs and hits(before)


def test_its_bar_comes_late(world):
    begun, elite, wave = time.time(), frame('combat/field_elite'), frame('combat/manual_wave')
    names = []
    main = world(lambda: wave if time.time() - begun < 4 else elite,
                 name=lambda image: names.append(len(hits(main))) or '猎燃狂鲨')
    main.field_fight(timeout=15, boss=ELITE, provoke=True)
    assert not main.outs and names[:2] == [0, 0] and hits(main)


@pytest.mark.parametrize('name, result', (('星彩猎燃狂鲨', 'shiny'), ('', 'unproven')))
def test_special_or_not_read(world, name, result):
    begun, elite, wave = time.time(), frame('combat/field_elite'), frame('combat/manual_wave')
    main = world(lambda: wave if time.time() - begun < 4 else elite, name=name)
    assert main.field_fight(timeout=40, boss=ELITE, provoke=True) == result and not hits(main)


@pytest.mark.parametrize('off, held', ((0, True), (60, False)))
def test_native_auto_battle(world, off, held):
    # It hits with no finger, a push of the stick takes over from it
    main = world(frame('combat/manual_wave'), at=(ELITE.position[0] + off, ELITE.position[1]))
    main.is_auto_fighting = lambda: True
    main.field_fight(timeout=5)
    assert [row[0] for row in main.inputs] == ['hold'] * len(main.inputs) and bool(main.inputs) == held


def test_she_does_not_take_hits(world):
    # Hit with no bar of an elite there: those are others, and she goes at once
    begun = time.time()
    main = world(frame('combat/manual_wave'))
    main.is_hp_bar, main.hp_ratio = lambda: True, lambda: 1. if time.time() - begun < 2 else .9
    main.field_fight(timeout=10)
    assert main.outs[0][1] - begun < 3 and not hits(main, last=main.outs[0][2]) and hits(main)


def test_no_way_out(world):
    main = world(frame('combat/manual_wave'), out=False)
    assert main.field_fight(timeout=40) == 'unproven'
    assert len(main.outs) == 1 and not hits(main) and main.inputs[-1] == ('teleport',)


def test_back_in_after_an_enemy(world):
    main = world(frame('combat/manual_wave'))
    special = main.field_special_kibo

    def pulled():
        # The fight out there carries her back
        if main.outs and time.time() - main.outs[-1][1] > 1:
            main.minimap.position = ELITE.position
        return special()

    main.field_special_kibo = pulled
    assert main.field_fight(timeout=40) == 'unproven' and len(main.outs) == OUT_TRIES


def test_nothing_comes_after_her(world):
    # No win: the elite is still there, and nothing was beaten
    main = world(frame('combat/manual_wave'))
    main.device.frame = lambda: frame('combat/field_after' if main.outs else 'combat/manual_wave')
    assert main.field_fight(timeout=40) == 'none' and main._field_elite_left and not hits(main)


def test_a_quest_goes_on(world):
    main = world(frame('combat/manual_wave'))
    main.field_name_needed = lambda: False
    assert main.field_fight(timeout=20) == 'timeout' and not main.outs and hits(main)


def test_a_place_that_is_not_known(world):
    main = world(frame('combat/manual_wave'), at=None)
    assert main.field_elite_near() is not None and main.field_elite_near(ELITE) is ELITE
    main.minimap.plane = 0
    assert main.field_elite_near() is None


class TestPlate:
    """`Lv.63ELITE` over a head, far from the place of every elite"""

    def fight(self, world, spec, name, proven=None, seconds=20):
        # Others first, the elite comes close in the middle of the fight (12-27 05:58)
        begun, elite, wave = time.time(), plate(), frame('combat/manual_wave')
        main = world(lambda: elite if 4 <= time.time() - begun < 14 else wave if time.time() - begun < seconds
                     else frame('combat/field_after'), at=spec.pos[:2], plane=spec.plane, name=name)
        main.is_combo = lambda: 4 <= time.time() - begun < 14
        return main, main.field_fight(timeout=40, proven=proven)

    def test_the_places(self):
        for spec in (CAMP, RESCUE, *map(minigame_spec, (20398, 20400, 20401))):
            assert elite_field(spec.plane, spec.pos[:2]) is None

    def test_a_guard_whose_name_was_read(self, world):
        proven = ProvenEnemy(('蓝',), (62, 63), CAMP.pos[:2], 18.)
        main, result = self.fight(world, CAMP, 'Lv.63ELITE', proven)
        assert result == 'win' and not main.outs and hits(main)

    @pytest.mark.parametrize('proven', (
        None, ProvenEnemy(('蓝',), (62,), CAMP.pos[:2], 18.),
        ProvenEnemy(('蓝',), (63,), (CAMP.pos[0] + 30, CAMP.pos[1]), 18.)))
    @pytest.mark.parametrize('spec', (CAMP, RESCUE), ids=('camp', 'rescue'))
    def test_one_that_attacks_first(self, world, spec, proven):
        # Not read, another level, another place: she waits for a name, goes away from it once, and fights what follows
        if spec is RESCUE and proven is not None:
            pytest.skip('a rescue hands over none')
        main, result = self.fight(world, spec, 'Lv.63ELITE', proven)
        (boss, _, first), = main.outs
        assert result == 'win' and boss is None and hits(main, first)

    @pytest.mark.parametrize('text', ('异色蓝羽西格尼Lv.63ELITE', '星彩蓝羽西格尼'))
    def test_a_special_word(self, world, text):
        # Whatever the caller read before
        proven = ProvenEnemy(('蓝',), (63,), CAMP.pos[:2], 18.)
        begun = time.time()
        main = world(plate(), at=CAMP.pos[:2], plane=CAMP.plane, name=text)
        main.is_combo = lambda: True
        assert main.field_fight(timeout=40, proven=proven) == 'shiny' and not hits(main) and time.time() - begun < 5


class TestWayOut:
    @pytest.fixture
    def main(self, monkeypatch):
        main = Guarded.__new__(Guarded)
        main.minimap = SimpleNamespace(plane=ELITE.plane_id, position=None)
        main.legs, main.retreats = [], []

        def hold(heading, seconds, run=False):
            assert run
            main.legs.append((heading, seconds))
            step = combat_field.SEARCH_RUN * seconds
            x, z = main.at
            main.at = x + step * math.sin(math.radians(heading)), z + step * math.cos(math.radians(heading))

        main.joystick = SimpleNamespace(camera=0., hold=hold)
        main.at = ELITE.position[0] + 5, ELITE.position[1]
        main.field_search_fix = lambda seconds=0: SimpleNamespace(position=main.at, camera=0.)
        main.nav_height_here = lambda position: 0.
        main.field_retreat = lambda: main.retreats.append(1)
        monkeypatch.setattr(combat_field, 'load_navmesh', lambda plane: SimpleNamespace(vertex_y=1, tags=1))
        return main

    def test_straight_away(self, main, monkeypatch):
        monkeypatch.setattr(combat_field, 'floor_ahead', lambda mesh, at, heading, metres, height=None: metres)
        assert main.field_elite_out(ELITE) and not main.retreats
        assert math.dist(main.at, ELITE.position) >= ELITE.battle_radius + OUT_SPARE
        assert all(heading == pytest.approx(90.) for heading, _ in main.legs) and len(main.legs) == 2

    def test_beside_a_cliff(self, main, monkeypatch):
        monkeypatch.setattr(combat_field, 'floor_ahead', lambda mesh, at, heading, metres, height=None:
                            metres if heading > 100. else 3.)
        assert main.field_elite_out(ELITE)
        assert math.dist(main.at, ELITE.position) >= ELITE.battle_radius + OUT_SPARE

    def test_no_floor(self, main, monkeypatch):
        monkeypatch.setattr(combat_field, 'floor_ahead', lambda mesh, at, heading, metres, height=None: 1.)
        assert not main.field_elite_out(ELITE)
        assert not main.legs and not main.retreats

    def test_not_found_on_the_map(self, main):
        main.field_search_fix = lambda seconds=0: None
        assert not main.field_elite_out(ELITE)
        assert not main.legs and not main.retreats

    def test_from_a_plate(self, main):
        assert main.field_elite_out(None) and main.retreats == [1]


def test_a_story_dungeon_is_no_place_of_an_elite(world):
    # Its picture has the door instead of the menu, and the place of the world outside is kept meanwhile
    main = world(frame('combat/manual_wave'))
    assert main.field_elite_near() is ELITE
    main.is_in_main = lambda: False
    assert main.field_elite_near() is None
