"""The word SPECIAL comes up to about 1.5 s after its plate: nothing is struck, cast or let out before that time"""
from types import SimpleNamespace

import numpy as np
import pytest

from module.config.config import Config
from tasks.combat import field
from tasks.combat.field import FieldCombat
from tasks.explore.collectibles import WorldCollectibles
from tasks.kibo import special
from tasks.kibo.plate import KiboPlate
from tasks.kibo.plate_ages import PlateAges
from tasks.kibo.shiny import WORD_SECONDS
from tasks.kibo.special import SpecialWatch
from tests.combat.test_pauses import Fighter


def plates(*icons):
    return [KiboPlate(icon=icon, similarity=.8) for icon in icons]


A, B, NEAR_A = (500, 300), (900, 300), (540, 310)


@pytest.mark.parametrize('looks, old', [
    ([(0., [A]), (1.9, [A])], []), ([(0., [A]), (2., [A])], [A]),
    # It walks, 90 px a look
    ([(at, [(300 + int(180 * at), 300)]) for at in (0., .5, 1., 1.5, 2.)], [(660, 300)]),
    # Farther than that: another one
    ([(0., [A]), (1., [A]), (2., [(601, 300)])], []),
    # One more, 41 px beside the one that was there, in either order
    ([(0., [A]), (1., [A]), (2., [A, NEAR_A])], [A]), ([(0., [A]), (1., [A]), (2., [NEAR_A, A])], [A]),
    ([(0., [A]), (1., [A, NEAR_A]), (2., [A, NEAR_A]), (3., [A, NEAR_A])], [A, NEAR_A]),
    # A leaf before it for a moment, and it is back at its place: not there, too late, elsewhere
    ([(0., [A]), (.7, [A]), (1.4, []), (2., [A])], [A]),
    ([(0., [A]), (.4, []), (1., []), (1.6, []), (2., [A])], []),
    ([(0., [A]), (.7, [A]), (1.4, []), (2., [(570, 300)])], []),
    # While the other one stays
    ([(0., [A, B]), (.7, [A, B]), (1.4, [B]), (2., [A, B])], [A, B]),
    # Nobody looked for a while
    ([(0., [A]), (3.5, [A])], []),
])
def test_ages(looks, old):
    ages = PlateAges()
    for at, icons in looks:
        ages.look(object(), 100. + at, plates(*icons))
    last = looks[-1][1]
    assert [icon for icon in last if ages.age(*plates(icon)) >= WORD_SECONDS] == old
    assert ages.is_young() is (len(old) < len(last))


def test_a_picture_counts_once():
    ages, image = PlateAges(), object()
    ages.look(image, 100., plates(A))
    ages.look(image, 105., plates(A, B))
    assert ages.rest() == WORD_SECONDS and ages.shown == 100. and ages.newest() == 100.
    # What the first question about a picture did not ask for keeps its place as well
    ages.look(object(), 102., plates(A))
    ages.look(ages.image, 102., plates(A, B))
    assert not ages.is_young() and ages.age(*plates(B)) == 2.
    # The view turned: whatever is there now is new
    ages.moved()
    ages.look(object(), 102.5, plates(A, B))
    assert ages.rest() == WORD_SECONDS
    # No plate, no wait
    ages.look(object(), 103., [])
    assert not ages.rest() and not ages.newest() and not ages.age(*plates(A))


class Fight(Fighter):
    """`shown`: the plates by the look, `steps` what the controller was asked for"""

    def __init__(self, clock, shown, locked=True, auto=False, hp=1.):
        super().__init__(clock, (), True)
        self.shown, self.locked, self.auto, self.steps, self.hp = shown, locked, auto, {}, hp

    def loop(self, *args, **kwargs):
        for _ in super().loop():
            self.device.image = self.device.image.copy()
            self.device.frame_time = self.clock.perf_counter()
            yield

    def field_kibo_plates(self):
        self.field_ages().look(self.device.image, self.device.frame_time, plates(*self.shown(self.at)))
        return []

    def control_step(self, bars, basic=False, **kwargs):
        self.steps[self.at] = 'single' if basic else 'all'
        return 'attack'

    def control_guard_step(self, lock=False):
        self.steps[self.at] = 'lock' if lock else 'guard'
        return 'wait'

    def is_field_locked_on(self):
        return self.locked


@pytest.fixture
def fight(monkeypatch, clock):
    from tasks.combat.enemy import EnemyBar
    monkeypatch.setattr(field.time, 'time', clock.perf_counter)
    monkeypatch.setattr(field, 'enemy_bars', lambda image: [EnemyBar(600, 320, 40, 4)])

    def run(shown, **kwargs):
        main = Fight(clock, shown, **kwargs)
        main.field_fight()
        return main.steps
    return run


def test_a_fight_with_young_plates(fight):
    # Its own enemies keep their plates: no hit for WORD_SECONDS, .5 s a look, and everything after that
    steps = fight(lambda at: [A])
    assert [steps.get(at) for at in range(1, 4)] == ['guard'] * 3 and set(list(steps.values())[5:]) == {'all'}
    # Without a plate nothing is held
    assert set(fight(lambda at: []).values()) == {'all'}
    # One that comes up later, beside another one: single hits until it had its time
    steps = fight(lambda at: [A] if at < 10 else [A, NEAR_A])
    assert steps[9] == 'all' and [steps[at] for at in range(10, 15)] == ['single'] * 4 + ['all']
    # A plate that is lost for a look now and then holds nothing
    steps = fight(lambda at: [A] if at < 5 or at % 3 else [])
    assert {steps[at] for at in range(6, 19)} == {'all'}


def test_no_hit_beside_a_young_plate_with_nothing_locked_on(fight):
    steps = fight(lambda at: [] if at < 10 else [A], locked=False)
    assert steps[9] == 'all' and steps[10] == 'lock' and 'single' not in steps.values()


class Caster(WorldCollectibles):
    """A puzzle with `shown` (seconds since the start) around it"""

    def __init__(self, clock, shown, special=False):
        super().__init__(Config('template'), device=SimpleNamespace(image=np.zeros((720, 1280, 3), np.uint8)))
        self.clock, self.shown, self.special = clock, shown, special
        self.start = self.device.frame_time = 1000. + clock.perf_counter()

    def loop(self, timeout, skip_first=True):
        while self.device.frame_time - self.start < timeout:
            yield
            self.clock.tick(.25)
            self.device.image = self.device.image.copy()
            self.device.frame_time = 1000. + self.clock.perf_counter()

    def field_plates_shown(self, starting=True):
        now = plates(*self.shown(self.device.frame_time - self.start))
        self.field_ages().look(self.device.image, self.device.frame_time, now)
        return now

    def field_special_now(self):
        return self.special

    def field_strict(self, boss=None):
        return False


@pytest.mark.parametrize('shown, special, refused, waited', [
    (lambda at: [], False, False, 0.), (lambda at: [A], False, False, 2.),
    # A second one comes up beside the first: it is waited for as well
    (lambda at: [A] if at < 1.5 else [A, NEAR_A], False, False, 3.5),
    # One without a readable name goes on its way, one that stays, and a special one
    (lambda at: [B] if at < 5. else [], False, False, 5.), (lambda at: [B], False, True, 12.),
    (lambda at: [A], True, True, 2.), (lambda at: [(100, 500)], False, True, 2.)])
def test_a_puzzle_waits_with_its_cast(monkeypatch, clock, shown, special, refused, waited):
    reads = {A: '', NEAR_A: '', B: 'text', (100, 500): 'special'}
    monkeypatch.setattr(field, 'plate_ordinary', lambda image, plate: ('', reads[plate.icon]))
    main = Caster(clock, shown, special)
    assert main._puzzle_cast_refused('test') is refused
    assert main.device.frame_time - main.start == pytest.approx(waited, abs=.3)
    # Nothing is remembered: with nobody near it is cast
    main.shown, main.special = lambda at: [], False
    main.device.image = main.device.image.copy()
    main.start = main.device.frame_time
    assert main._puzzle_cast_refused('test') is False


@pytest.mark.parametrize('since, may', [(None, 2.), (0., 2.), (1.5, 3.5)])
def test_the_own_kibo_comes_out_when_every_plate_is_old(monkeypatch, clock, since, may):
    main = SpecialWatch()
    main.device = SimpleNamespace(image=np.zeros((720, 1280, 3), np.uint8))
    main.device.frame_time = 1000.
    main._special_fight_at = 0.

    def loop(timeout, skip_first=True):
        while main.device.frame_time < 1000. + timeout:
            yield
            clock.tick(.25)
            main.device.image = main.device.image.copy()
            main.device.frame_time += .25

    main.loop, main.is_in_main = loop, lambda: True
    main.is_special_unproven = main.is_special_here = lambda: False
    monkeypatch.setattr(special, 'FOLLOWER_QUIET', 0.)
    monkeypatch.setattr(special, 'guard_plates', lambda image: plates(
        *([A] if since is not None else []), *([B] if since and main.device.frame_time >= 1000. + since else [])))
    assert main.follower_may_come()
    assert main.device.frame_time - 1000. == pytest.approx(0. if since is None else may, abs=.26)


def test_one_that_never_has_its_time_keeps_it_in(monkeypatch, clock):
    main = SpecialWatch()
    main.device = SimpleNamespace(image=np.zeros((720, 1280, 3), np.uint8))
    seen = [0]

    def loop(timeout, skip_first=True):
        for seen[0] in range(40):
            main.device.image = main.device.image.copy()
            main.device.frame_time = 1000. + seen[0] * .5
            clock.tick(.5)
            yield

    main.loop, main.is_in_main, main._special_fight_at = loop, lambda: True, 0.
    main.is_special_unproven = main.is_special_here = lambda: False
    monkeypatch.setattr(special, 'guard_plates', lambda image: plates((200 + seen[0] * 270 % 1000, 300)))
    assert not main.follower_may_come()


@pytest.mark.parametrize('held, casts', [('', 1), ('a plate too young', 0)])
def test_the_kibo_at_the_pointing_grass_waits_too(held, casts):
    from tasks.explore.minigames.runner import WorldMinigames
    from tasks.map.world.world import SKIP
    # No grass of today's game data asks for the kibo
    grass = SimpleNamespace(tag='qikbo', idx=1)
    spec = SimpleNamespace(id=1, pos=(0., 0., 0.), plane=100000, object_world_pos=lambda row: (0., 0., 0.),
                           objects_by_spawner=lambda *spawners: [grass] if 6021150 in spawners else [])
    main, clicks = WorldMinigames.__new__(WorldMinigames), []
    main.device = SimpleNamespace(image=None, click=clicks.append)
    main._mg_dismount = main._t21_face_beam = main._mg_diag = main._mg_settle = lambda *args, **kwargs: None
    main._mg_trigger_prompt = main._aim_at_puzzle_target = lambda *args, **kwargs: None
    main.follower_set = main._mg_move_to = main.is_in_main = lambda *args, **kwargs: True
    main._mg_is_challenge_hud, main.field_cast_held = lambda: False, lambda: held
    # Only this visit ends without it
    assert (main.solve_t11_pointing_grass(spec) == SKIP) is bool(held) and len(clicks) == casts


def test_field_combat_counts_anew_after_the_lock_on(monkeypatch):
    main = FieldCombat.__new__(FieldCombat)
    main.device = SimpleNamespace(image=np.zeros((720, 1280, 3), np.uint8))
    main.field_ages().look(main.device.image, 100., plates(A))
    main.field_ages().look(main.device.image.copy(), 102., plates(A))
    assert not main.field_ages().is_young()
    main.loop, main.field_tap = lambda *args, **kwargs: (), lambda button: None
    main.field_lock_on()
    main.field_ages().look(main.device.image.copy(), 102.5, plates(A))
    assert main.field_ages().rest() == WORD_SECONDS
