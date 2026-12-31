"""The word SPECIAL comes up to about 1.5 s after its plate: nothing is struck, cast or let out before that time"""
from types import SimpleNamespace

import numpy as np
import pytest

from module.config.config import Config
from tasks.combat import field
from tasks.combat.field import FieldCombat
from tasks.explore import collectibles
from tasks.explore.collectibles import WorldCollectibles
from tasks.kibo import special
from tasks.kibo.plate import KiboPlate
from tasks.kibo.plate_ages import PlateAges
from tasks.kibo.shiny import WORD_SECONDS
from tasks.kibo.special import SpecialWatch
from tasks.map.world.world import DONE, SKIP
from tests.combat.test_pauses import Fighter


def plates(*icons, scale=1., name=None):
    return [KiboPlate(icon=icon, similarity=.8, scale=scale, level=True, name=name) for icon in icons]


A, B, NEAR_A = (500, 300), (900, 300), (540, 310)


@pytest.mark.parametrize('looks, old', [
    ([(0., [A]), (1.9, [A])], []), ([(0., [A]), (2., [A])], [A]),
    # It walks, 90 px a look
    ([(at, [(300 + int(180 * at), 300)]) for at in (0., .5, 1., 1.5, 2.)], [(660, 300)]),
    # Farther than that: another one
    ([(0., [A]), (1., [A]), (2., [(641, 300)])], []),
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
    # The view turned: whatever is there now is new, on this look already
    ages.moved()
    assert ages.is_young() and ages.age(*plates(A)) == 0. and ages.image is not None
    # The looks after it count from the first of them, not from a picture that may be from before the turn
    ages.look(object(), 102.5, plates(A, B))
    assert ages.rest() == WORD_SECONDS
    # No plate, no wait
    ages.look(object(), 103., [])
    assert not ages.rest() and not ages.newest() and not ages.age(*plates(A))


def test_only_a_plate_of_its_size_and_name_is_the_same_one():
    def age(before, after, late=None):
        ages = PlateAges()
        ages.look(object(), 100., before)
        ages.look(object(), 101., after)
        if late:
            # Read after the look
            after[0].name = late
        return ages.age(after[0])
    assert age(plates(A), plates(A, scale=1.4)) == 1. and age(plates(A), plates(A, scale=1.5)) == 0.
    assert age(plates(A, scale=1.5), plates(A)) == 0.
    assert age(plates(A, name='小岩蹄'), plates(A, name='小岩啼')) == 1.
    assert age(plates(A, name='小岩蹄'), plates(A)) == 1. and age(plates(A, name='小岩蹄'), plates(A, name='')) == 1.
    assert age(plates(A, name='小岩蹄'), plates(A, name='柔风鹰')) == 0.
    assert age(plates(A, name='小岩蹄'), plates(A), late='柔风鹰') == 0.
    # A name is not forgotten on a look that does not read it
    ages, last = PlateAges(), plates(A, name='柔风鹰')
    for at, shown in enumerate((plates(A, name='小岩蹄'), plates(A), last)):
        ages.look(object(), 100. + at, shown)
    assert ages.is_young() and ages.age(*last) == 0.


@pytest.mark.parametrize('apart, off, same', [
    # As far as before between quick looks, farther between slow ones, and never farther than 200 px
    (.5, 100, True), (.5, 105, False), (1., 135, True), (1., 145, False), (1.5, 185, True), (2.5, 200, True),
    (2.5, 205, False)])
def test_farther_between_slow_looks(apart, off, same):
    ages = PlateAges()
    ages.look(object(), 100., plates(A))
    ages.look(object(), 100. + apart, plates((500 + off, 300)))
    assert ages.age(*plates((500 + off, 300))) == (apart if same else 0.)


def test_farther_only_for_the_one_that_is_left():
    ages, far, other = PlateAges(), (650, 300), (420, 420)
    ages.look(object(), 100., plates(A, B))
    # B stays, A may be either of the two others
    ages.look(object(), 101.5, plates(B, far, other))
    assert [ages.age(*plates(icon)) for icon in (B, far, other)] == [1.5, 0., 0.]
    # A near one takes its partner first: the one that comes up is new, though the old one is within reach of it
    ages = PlateAges()
    ages.look(object(), 100., plates(A))
    ages.look(object(), 101.5, plates(far, NEAR_A))
    assert ages.age(*plates(NEAR_A)) == 1.5 and ages.age(*plates(far)) == 0.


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


def test_no_skill_on_the_look_that_resets_the_ages(fight, monkeypatch):
    # A turn of the view is told on the look itself, after its plates (particle_lock_look, field_tap)
    see = Fight.field_kibo_plates

    def turned(self):
        see(self)
        if self.at == 10:
            self.field_ages().moved()
        return []

    monkeypatch.setattr(Fight, 'field_kibo_plates', turned)
    steps = fight(lambda at: [A])
    assert [steps[at] for at in range(9, 16)] == ['all'] + ['single'] * 5 + ['all']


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
    # One with something above it goes on its way, one that stays, and a special one
    (lambda at: [B] if at < 5. else [], False, False, 5.), (lambda at: [B], False, True, 12.),
    (lambda at: [A], True, True, 2.), (lambda at: [(100, 500)], False, True, 2.)])
def test_a_puzzle_waits_with_its_cast(monkeypatch, clock, shown, special, refused, waited):
    words = {B: 'word', (100, 500): 'special'}
    monkeypatch.setattr(field, 'plate_word', lambda image, plate: words.get(plate.icon, ''))
    monkeypatch.setattr(field, 'plate_ordinary', lambda image, plate: ('', ''))
    main = Caster(clock, shown, special)
    assert main._puzzle_cast_refused('test') is refused
    assert main.device.frame_time - main.start == pytest.approx(waited, abs=.3)
    # Nothing is remembered: with nobody near it is cast
    main.shown, main.special = lambda at: [], False
    main.device.image = main.device.image.copy()
    main.start = main.device.frame_time
    assert main._puzzle_cast_refused('test') is False


@pytest.mark.parametrize('word, reading, name, scale, doubt', [
    ('', ('小岩蹄', ''), '小岩蹄', 2., ''), ('word', ('小岩蹄', ''), '小岩蹄', 1., 'word'),
    ('special', ('', 'edge'), '', 1., 'special'), ('', ('星云伊欧', 'special'), '星云伊欧', 1., 'special'),
    # Its name alone says it, on either way of reading
    ('', ('', 'icon'), '异色小岩蹄', .75, 'special'), ('', ('星彩小岩蹄', 'text'), '', .75, 'special'),
    ('', ('', 'icon'), '星云伊欧', .75, 'special'),
    ('', ('小岩蹄', 'place'), '小岩蹄', .75, 'place'), ('', ('', 'colour'), '', .75, 'colour'),
    # PL10113 12-15 06:37: a Lv.12 加多利 far up the meadow, whatever is read of it
    *(('', (text, why), text, .75, '') for text, why in (
        ('加多利', ''), ('加多', 'text'), ('', 'icon'), ('', 'no name'))),
    # Right here: an enemy without a kibo name is none, a kibo that is not surely read is waited for
    ('', ('', 'no name'), '', 2., ''), ('', ('岩石守卫', 'text'), '岩石守卫', 2., ''),
    ('', ('小岩', 'text'), '小岩蹄', 2., 'text'), ('', ('菇', 'text'), '菇', 2., 'text')])
def test_what_a_cast_waits_for(monkeypatch, word, reading, name, scale, doubt):
    main = FieldCombat.__new__(FieldCombat)
    main.device = SimpleNamespace(image=np.zeros((720, 1280, 3), np.uint8))
    monkeypatch.setattr(field, 'plate_word', lambda image, plate: word)
    monkeypatch.setattr(field, 'plate_ordinary', lambda image, plate: reading)
    assert main.field_cast_doubt(*plates(A, scale=scale, name=name)) == doubt


def test_a_puzzle_that_is_refused_each_time_costs_less(monkeypatch, clock):
    monkeypatch.setattr(collectibles, 'PUZZLE_HELD', {})
    monkeypatch.setattr(field, 'plate_word', lambda image, plate: 'word')
    main, stop, seconds = Caster(clock, lambda at: [A]), SimpleNamespace(position=(10.2, 20.)), []

    def visit(stop):
        main.start = main.device.frame_time
        refused = main._puzzle_cast_refused('test')
        seconds.append(main.device.frame_time - main.start)
        return SKIP if refused else DONE

    main._collect_puzzle = visit
    assert [main.collect_puzzle(stop) for _ in range(5)] == [SKIP] * 5
    assert seconds == pytest.approx([12.] * 3 + [3.] * 2, abs=.3)
    # Cast once, it has its time again. Another puzzle had it all along
    main.shown = lambda at: []
    assert main.collect_puzzle(stop) == DONE and not collectibles.PUZZLE_HELD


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
