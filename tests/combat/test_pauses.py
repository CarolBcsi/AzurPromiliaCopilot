"""What a fight by hand says about the time in which nothing is hit."""
from types import SimpleNamespace

import numpy as np
import pytest

from module.config.config import Config
from tasks.combat import field, pauses
from tasks.combat.enemy import EnemyBar
from tasks.combat.field import FieldCombat
from tasks.combat.pauses import FightPauses
from tasks.kibo.plate import KiboPlate
from tests.sim import SimDevice

PLATE = KiboPlate(icon=(700, 200), similarity=.75, scale=1.5, level=True)


@pytest.fixture
def lines(monkeypatch):
    found = []
    monkeypatch.setattr(pauses.logger, 'attr', lambda name, text: found.append((name, text)))
    return found


def test_seconds_by_reason_and_by_what_began_it(monkeypatch, lines):
    now = [100.]
    monkeypatch.setattr(pauses.time, 'time', lambda: now[0])
    record = FightPauses()
    for why, seconds in [('', 1.), ('plate', .5), ('quiet', 4.), ('quiet', 1.), ('', 2.), ('quiet', 3.), ('', 1.)]:
        record.look()
        record.why = why
        now[0] += seconds
    record.search = 2.25
    record.log()
    assert lines == [('FightPauses', "{'quiet': 8.0, 'plate': 0.5}, begun by {'plate': 5.5, 'quiet': 3.0}, "
                                     "looks for a special kibo 2.2, of 12.5 s")]


def test_a_fight_without_a_pause_says_nothing(lines):
    record = FightPauses()
    record.look()
    record.log()
    assert not lines


class Clock:
    """Timer of FieldCombat._field_switch"""

    def __init__(self, clock):
        self.clock = clock
        self.reset()

    def reset(self):
        self.began = self.clock.perf_counter()

    def current_time(self):
        return self.clock.perf_counter() - self.began


class Device(SimDevice):
    def stuck_record_clear(self):
        pass

    def screenshot_interval_set(self, interval=None):
        pass


class Fighter(FieldCombat):
    """A fight that only the COMBO counter shows, with a plate on some of the looks"""

    def __init__(self, clock, plates, bars):
        super().__init__(Config('template'), device=Device(clock))
        self.device.image = np.zeros((720, 1280, 3), np.uint8)
        self.clock, self.plates, self.bars, self.at, self.hits = clock, plates, bars, -1, []

    def loop(self, *args, **kwargs):
        for self.at in range(20):
            self.clock.sleep(.5)
            yield

    def field_kibo_plates(self):
        return [PLATE] if self.at in self.plates else []

    def control_step(self, bars, **kwargs):
        self.hits.append(self.at)
        return 'attack'

    def appear(self, *args, **kwargs):
        return False

    def is_combo(self):
        return self.at < 19

    def is_hp_bar(self):
        return True

    def hp_ratio(self):
        return 1.

    def nothing(self, *args, **kwargs):
        return None

    field_special_kibo = field_timers_reset = control_release = control_reset = control_end = nothing
    is_auto_fighting = is_field_locked_on = field_switch = nothing


@pytest.mark.parametrize('plates, bars, quiet', [((), False, False), ((4,), False, True), ((4,), True, False)])
def test_one_look_at_a_plate_costs_the_time_of_the_quiet(monkeypatch, clock, lines, plates, bars, quiet):
    monkeypatch.setattr(field.time, 'time', clock.perf_counter)
    main = Fighter(clock, plates, bars)
    monkeypatch.setattr(field, 'enemy_bars', lambda image: [EnemyBar(600, 320, 40, 4)] if bars else [])
    main.field_fight()
    text = dict(lines).get('FightPauses', '')
    assert (4 in main.hits) is not bool(plates) and 3 in main.hits and 17 in main.hits
    # Five seconds, as long as no bar says what is fought
    assert ("'quiet'" in text) is quiet and (8 in main.hits) is not quiet
    if quiet:
        assert "begun by {'plate': 5." in text


@pytest.mark.parametrize('plates, word, ends', [((), 0, 4), ((4,), 0, 5), ((), 9, 9)])
def test_single_hits_after_a_scan_that_was_cut(monkeypatch, clock, lines, plates, word, ends):
    """12-31 07:39: the first two inputs after a cut scan were the ultimate and a skill. A look every 0.5 s"""
    monkeypatch.setattr(field.time, 'time', clock.perf_counter)
    monkeypatch.setattr(field, 'enemy_bars', lambda image: [EnemyBar(600, 320, 40, 4)])
    seen = {}
    for cut in (True, False):
        main = Fighter(clock, plates, True)
        main._field_scan_cut, pressed = cut, seen.setdefault(cut, {})
        main.field_special_pending = lambda: main.at < word
        main.control_step = lambda bars, **kwargs: pressed.update({main.at: kwargs.get('basic', False)}) or 'attack'
        main.field_fight()
    assert not any(seen[False].values())
    # Single hits for WORD_SECONDS, and on until a look without a plate that is not read or a word found beside it
    assert seen[True] and all(basic is (at < ends) for at, basic in seen[True].items())
    # She fights from the first look on that she would have
    assert set(seen[True]) == set(seen[False])


@pytest.mark.parametrize('young, sides, result, changed', [
    (False, [None, .8], 'win', True), (False, [.05, .05], 'retreat', False), (True, [None, .8], 'retreat', False)])
def test_a_low_member_after_a_scan_that_was_cut(monkeypatch, clock, lines, young, sides, result, changed):
    """A retreat ends the run of the farm: a healthy member comes in, though not beside a plate that is too young"""
    monkeypatch.setattr(field.time, 'time', clock.perf_counter)
    monkeypatch.setattr(field, 'enemy_bars', lambda image: [EnemyBar(600, 320, 40, 4)])
    main, taps, retreats, basics = Fighter(clock, (), True), [], [], []
    main._field_scan_cut, main.field_special_pending = True, lambda: True
    main.is_field_locked_on, main.team_side_hp = lambda: True, lambda: sides
    main.hp_ratio = lambda: .9 if taps else .05
    main.field_retreat = lambda: retreats.append(main.at)
    main.field_tap = lambda button: taps.append((main.at, str(button)))
    ages = SimpleNamespace(image=main.device.image, is_young=lambda: young)
    main.field_ages = lambda: ages
    # As in the game: the fight by hand starts the clock of the changes anew
    main.field_timers_reset = lambda: setattr(main, '_field_switch', Clock(clock))
    main.control_reset = lambda *args, **kwargs: main.field_timers_reset()
    main.field_switch = lambda hp, urgent=False: field.FieldCombat.field_switch(main, hp, urgent=urgent)
    main.control_step = lambda bars, **kwargs: basics.append(kwargs.get('basic')) or 'attack'
    assert main.field_fight() == result or result == 'win' and not retreats
    assert [name for _, name in taps] == ['TEAM_SIDE_BOTTOM'] * changed and bool(retreats) is not changed
    assert all(basics)
    # The first moment a member may be changed, on a look every 0.5 s
    assert not changed or taps[0][0] == 3


def test_a_search_beside_the_fight(monkeypatch, clock, lines):
    """Waited for before the first enemy fights, beside it afterwards, and no fight is over before the last one is"""
    monkeypatch.setattr(field.time, 'time', clock.perf_counter)
    monkeypatch.setattr(field, 'enemy_bars', lambda image: [])
    main, asked, pending = Fighter(clock, (), False), [], [True, True]

    def loop(*args, **kwargs):
        for main.at in range(80):
            clock.sleep(.5)
            yield

    main.loop, main.is_combo, main.FIELD_LOOK_ROUND = loop, lambda: main.at < 5, True
    main.field_look_behind = lambda: asked.append(('turn', len(pending)))
    main.field_special_kibo = lambda: asked.append((main.at, main._special_beside))
    main.field_special_pending = lambda: bool(pending) and (pending.pop() or True)
    assert main.field_fight() == 'win' and not main._special_beside
    assert ('turn', 2) not in asked and ('turn', 0) in asked
    # The combo is there on the first look, that is before the fight has begun
    assert [beside for _, beside in asked[:3]] == [False, True, True]
    # What a turn shows is not known yet: each look is waited for
    assert asked[-1][1] is False and main._field_turned
