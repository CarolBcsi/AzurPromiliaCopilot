"""She looks from one place until the plates are read, and waits where they are (a player's run, 12-29)"""
from types import SimpleNamespace

import numpy as np
import pytest

from tasks.kibo.plate import KiboPlate
from tasks.particle import farm, story
from tests.particle.test_gate import CAMP
from tests.particle.test_lock import BESIDE, COLOUR, OVER, OWN, SPECIAL, UNREAD, WORD, Camp, ParticleSpecialStop


def _camp(monkeypatch):
    camp = Camp(monkeypatch, cameras=[90.] * 200)
    monkeypatch.setattr(farm, 'plate_scale', lambda image, plate: 1.5)
    return camp


def test_a_word_from_the_first_look_on_is_waited_for(monkeypatch):
    camp = _camp(monkeypatch)
    done = camp.looks(*[{OVER: OWN, BESIDE: WORD}] * 12)
    assert 'attack' not in done and not camp.ui._particle_gate


# A plate of the same name next to that over the star, as far off as a kibo that comes to its place
NEXT, NEAR = (735, 292), (675, 291)


@pytest.mark.parametrize('looks', [
    # Side by side, then the plain one is gone: a light place, a leaf, and a look that shows no word
    [{OVER: OWN, NEXT: WORD}] * 9 + [{NEXT: WORD}, {NEXT: UNREAD}, {NEXT: OWN}, {NEXT: OWN}, {NEXT: UNREAD}],
    [{OVER: OWN, NEAR: WORD}] * 9 + [{NEAR: WORD}, {NEAR: UNREAD}, {NEAR: OWN}, {NEAR: OWN}, {NEAR: UNREAD}],
    # It was behind the plain one, and shows when that is gone, a little aside
    [{OVER: OWN}] * 3 + [{NEAR: WORD}] * 5 + [{NEAR: OWN}, {NEAR: OWN}, {NEAR: UNREAD}],
    [{OVER: OWN}] * 3 + [{NEXT: WORD}, {NEXT: UNREAD}, {NEXT: OWN}, {NEXT: UNREAD}]])
def test_one_with_the_word_beside_a_plain_one_of_its_name(monkeypatch, looks):
    camp = _camp(monkeypatch)
    # Not yet at the strike when it shows
    camp.ui._field_kibo_at = camp.now - farm.KIBO_QUIET + 2.
    assert 'attack' not in camp.looks(*looks)


@pytest.mark.parametrize('place', [NEXT, NEAR])
def test_two_plain_ones_of_one_name_are_fought(monkeypatch, place):
    camp = _camp(monkeypatch)
    camp.ui._field_kibo_at = camp.now - farm.KIBO_QUIET + 2.
    assert 'attack' in camp.looks(*[{OVER: OWN, place: OWN}] * 9)


@pytest.mark.parametrize('place', [NEXT, NEAR])
def test_the_word_read_beside_a_plain_one_ends_the_camp(monkeypatch, place):
    camp = _camp(monkeypatch)
    with pytest.raises(ParticleSpecialStop):
        camp.looks(*[{OVER: OWN, place: WORD}] * 4, {place: SPECIAL})
    assert 'attack' not in camp.done


@pytest.mark.parametrize('seconds, shown, covered, stays', [
    (1., True, False, True), (3.9, True, False, True), (4.1, True, False, False),
    # Not in the picture, or behind a button: no look from here reads it
    (1., False, False, False), (1., True, True, False)])
def test_how_long_she_looks_from_one_place(monkeypatch, seconds, shown, covered, stays):
    ui = farm.ParticleFarm.__new__(farm.ParticleFarm)
    now = [100.]
    monkeypatch.setattr(farm, 'time', SimpleNamespace(time=lambda: now[0]))
    monkeypatch.setattr(farm, 'plate_scale', lambda image, plate: 1.5)
    monkeypatch.setattr(farm, 'is_plate_covered', lambda icon, size, shape: covered)
    ui.device = SimpleNamespace(image=np.zeros((720, 1280, 3), np.uint8))
    ui._particle_unsure = farm.UnsurePlate(*OVER, 1, 100., size=1.5),
    ui._particle_shown = [KiboPlate(OVER, 1.)] if shown else []
    # Two looks in any case, as before
    assert ui.is_particle_stay() and ui.is_particle_stay()
    now[0] += seconds
    assert ui.is_particle_stay() is stays


def test_she_waits_where_every_plate_is_read(monkeypatch):
    camp = _camp(monkeypatch)
    ui, plain = camp.ui, {OVER: OWN}
    monkeypatch.setattr(farm.ParticleFarm, 'field_attack', lambda ui, taps=3: camp.done.append('attack'))
    # A plate that was not read is out of the picture, its place lost: it holds for KIBO_QUIET
    ui._field_kibo_at = camp.now + 5.
    done = camp.visit(*[plain] * 40)
    assert 'turn' not in done and 'walk' not in done
    assert done[0] == 'lock' and 'attack' in done
    first = [step for step in camp.done if step in ('|', 'attack')].index('attack')
    assert first * 1.3 >= farm.KIBO_QUIET + 5. - 2 * 1.3


def _scanned(camp, ago=0., place=(10., 20.), plane=100000):
    camp.ui._particle_scan = camp.now - ago, plane, place
    # No sign yet: the clock of the test begins near 0
    camp.ui._special_sign_at = -1000.
    return camp


def _seconds_to_attack(monkeypatch, before=(), after=({OVER: OWN},), scan=True, special=None, missed=None):
    """
    Args:
        before (tuple[dict]): Looks, then one that shows nothing, and those of `after` again and again

    Returns:
        float | None: Seconds from the last of `before` to the first hit, None without one
    """
    camp = _camp(monkeypatch)
    # Nothing but the waiting ends here
    monkeypatch.setattr(farm.ParticleFarm, 'particle_time_over', lambda ui: False)
    times = []
    monkeypatch.setattr(farm.ParticleFarm, 'field_attack', lambda ui, taps=3: times.append(camp.now))
    if scan:
        _scanned(camp)
    camp.ui._field_kibo_at = camp.now
    if special:
        camp.ui._field_special_at = camp.now
    if missed:
        camp.ui._field_missed_at = camp.now
    began = camp.now + 1.3 * len(before)
    camp.visit(*before, *after * 30)
    return times[0] - began if times else None


def test_the_wait_is_shorter_where_the_scan_showed_nothing_special(monkeypatch):
    """12-30: 10 to 25 s with its own kibo read on every look, held back by one that was gone after the first"""
    seconds = _seconds_to_attack(monkeypatch)
    assert farm.QUIET_SCANNED <= seconds <= farm.QUIET_SCANNED + 4
    assert _seconds_to_attack(monkeypatch, scan=False) >= farm.KIBO_QUIET
    # After a sign of a special kibo, or a plate that was overlooked by its size, it is as long as ever
    assert _seconds_to_attack(monkeypatch, special=True) >= farm.KIBO_QUIET
    assert _seconds_to_attack(monkeypatch, missed=True) >= farm.KIBO_QUIET
    # So it is after a name in another colour, and after something above a name that may be the word SPECIAL
    assert _seconds_to_attack(monkeypatch, before=({OVER: OWN, BESIDE: COLOUR},)) >= farm.KIBO_QUIET
    assert _seconds_to_attack(monkeypatch, before=({OVER: OWN, BESIDE: WORD},)) >= farm.KIBO_QUIET
    # That one unread otherwise on the next look is the same plate
    assert _seconds_to_attack(monkeypatch, before=(
        {OVER: OWN, BESIDE: WORD}, {OVER: OWN, BESIDE: UNREAD})) >= farm.KIBO_QUIET


@pytest.mark.parametrize('ago, line', [(6., True), (19., True), (21., False)])
@pytest.mark.parametrize('read', [False, True])
def test_a_strike_soon_after_an_unread_plate_is_told(monkeypatch, ago, line, read):
    camp = _camp(monkeypatch)
    ui = camp.ui
    camp.seen = {OVER: OWN, BESIDE: UNREAD}
    with ui.particle_gate(CAMP):
        ui._field_starting = True
        camp.picture()
        ui.field_kibo_plates()
        ui._field_kibo_at = camp.now - 5. * read
        camp.now += ago
        ui.particle_soon_log()
    told = camp.lines.get('ParticleSoonStrike', '')
    assert bool(told) is line
    if line:
        assert f'{ago:.1f}s after' in told and '火 (text)' in told and ('read since' in told) is read


@pytest.mark.parametrize('looks', [
    ({OVER: OWN, BESIDE: UNREAD},), ({OVER: OWN, BESIDE: WORD},), ({OVER: OWN, NEXT: WORD},), ({OVER: WORD},),
    ({OVER: UNREAD},), ({BESIDE: OWN, OVER: UNREAD},),
    # Something above it on every second look, and one that comes back before the wait is over
    ({OVER: OWN, BESIDE: OWN}, {OVER: OWN, BESIDE: WORD}), ({OVER: OWN}, {OVER: OWN}, {OVER: OWN, BESIDE: WORD})])
def test_the_scan_never_lets_her_hit_beside_a_plate_that_is_not_read(monkeypatch, looks):
    assert _seconds_to_attack(monkeypatch, after=looks) is None


@pytest.mark.parametrize('kw, change, counts', [
    ({}, {}, True), ({'ago': 89.}, {}, True), ({'ago': 91.}, {}, False),
    # Elsewhere, or not known where
    ({'place': (10., 49.)}, {}, True), ({'place': (10., 51.)}, {}, False), ({'place': None}, {}, False),
    ({'plane': 101000}, {}, False),
    # A sign or a fight since, not a fight before it
    ({}, {'_special_sign_at': 100.5}, False), ({}, {'_special_fight_at': 100.5}, False),
    ({}, {'_special_sign_at': 9., '_special_fight_at': 99.}, True),
    # Live 12-30 12:11: a figure on the minimap for 4 s, and a scan right after it that showed nothing
    ({}, {'_special_sign_at': 99.}, False), ({}, {'_special_sign_at': 11.}, False),
    ({}, {'is_rare_place': lambda: True}, False), ({}, {'_particle_scan': None}, False)])
def test_when_the_scan_counts(monkeypatch, kw, change, counts):
    camp = _scanned(_camp(monkeypatch), **kw)
    camp.ui.__dict__.update(change)
    assert not camp.ui.is_particle_scanned()
    with camp.ui.particle_gate(CAMP) as gate:
        assert camp.ui.is_particle_scanned() is counts
        gate.particle_doubt('a name in another colour')
        assert not camp.ui.is_particle_scanned()


def test_she_goes_on_where_one_is_not_read(monkeypatch):
    camp = _camp(monkeypatch)
    camp.ui._field_kibo_at = camp.now
    done = camp.visit(*[{OVER: OWN, BESIDE: UNREAD}] * 12)
    assert 'attack' not in done and ('walk' in done or 'turn' in done)


@pytest.mark.parametrize('result, why, more, end', [
    ('win', {}, {}, 'win'), ('none', {}, {'fell': True}, 'one'), ('special', {'a plate not read': 3}, {}, 'special'),
    ('left', {'a plate not read': 3}, {}, 'left'), ('retreat', {}, {}, 'lost'), ('timeout', {}, {}, 'lost'),
    ('none', {'its own': 2}, {'attacks': 1}, 'missed'), ('none', {'not its own': 2}, {'elsewhere': True}, 'other'),
    ('none', {'a plate not read': 2, 'no plate': 9}, {}, 'unread'),
    ('none', {'quiet after a plate not read': 2}, {'own': True}, 'late'), ('none', {'its own': 1}, {}, 'late'),
    ('none', {'its own': 3, 'a plate not read': 2}, {'own': True, 'waited': True}, 'calm'),
    ('left', {}, {'waited': True}, 'left'), ('left', {}, {'untold': True}, 'behind'),
    ('special', {}, {'untold': True}, 'special'), ('win', {}, {'untold': True}, 'win'),
    ('win', {}, {'waited': True}, 'win'),
    ('none', {'not its own': 2}, {'elsewhere': True, 'waited': True}, 'other'),
    ('none', {'no plate': 2, 'locked on, no plate': 4}, {}, 'hidden'), ('none', {'no plate': 6}, {}, 'empty'),
    ('none', None, {}, 'empty')])
def test_what_a_camp_came_to(result, why, more, end):
    assert story.camp_end(result, why, **more) == end
    line = story.camp_line('菇噜噜', end, 31.6)
    assert story.ENDS[end][0] in line and '32 秒' in line


def test_the_line_at_the_end_of_a_run():
    assert story.run_line({}) == ''
    line = story.run_line({'empty': 3, 'win': 7, 'unread': 2})
    assert line.startswith('去了 12 个营地：7 个打赢，2 个名牌没认准')
    assert '12 camps: 7 won, ' in line and '3 nobody' in line


def test_the_camp_and_the_run_are_told(monkeypatch):
    ui, lines = farm.ParticleFarm.__new__(farm.ParticleFarm), []
    monkeypatch.setattr(farm.logger, 'attr', lambda name, text: lines.append((name, text)))
    ui._particle_why, ui._particle_others = {'a plate not read': 4}, ()
    ui.particle_told(CAMP, 'none', 30.)
    ui.particle_told(CAMP, 'win', 20.)
    assert ui.particle_ends == {'unread': 1, 'win': 1}
    assert [name for name, _ in lines] == ['ParticleCampEnd', 'ParticleVisitLine'] * 2


def test_a_plate_that_was_read_leaves_the_others_their_own_time(monkeypatch):
    """
    Live 12-29, 小黑小白: one was lost from sight at 20:32:30, one 13 s later was read at once and held for its own
    20 s all the same
    """
    camp = _camp(monkeypatch)
    ui, lost = camp.ui, farm.UnsurePlate(None, None, 1, camp.now - 12., size=1.5)
    with ui.particle_gate(CAMP):
        ui._field_starting, camp.seen = True, {OVER: UNREAD}
        ui._particle_unsure, ui._field_kibo_at = (lost,), lost.at
        for reading in (UNREAD, OWN, OWN, OWN):
            camp.seen = {OVER: reading}
            camp.picture()
            camp.now += .5
            if ui.field_kibo_plates():
                ui._field_kibo_at = camp.now
        assert ui._particle_unsure == (lost,)
        assert ui._field_kibo_at == lost.at


def _looks(camp, *looks):
    """Looks before the fight .8 s apart, and _field_kibo_at after each"""
    ui, times = camp.ui, []
    for look in looks:
        camp.seen = dict(look)
        camp.picture()
        camp.now += .5
        if ui.field_kibo_plates():
            camp.now += .1
            ui._field_kibo_at = camp.now
        times.append(ui._field_kibo_at)
    return times


@pytest.mark.parametrize('overlooked', [False, True])
def test_a_hold_that_belongs_to_no_plate_has_its_own_time(monkeypatch, overlooked):
    """What only the look for overlooked plates finds is on no look: the ones that are read then tell nothing of it"""
    camp = _camp(monkeypatch)
    ui, began = camp.ui, camp.now - 60.
    monkeypatch.setattr(farm.ParticleFarm, 'particle_last_look', lambda ui: '')
    monkeypatch.setattr(farm.ParticleFarm, 'field_plates_shown', lambda ui: [])

    def missed(ui, known):
        ui._field_kibo_at = ui._field_missed_at = camp.now
        return 'overlooked'

    ui._field_kibo_at = began
    with ui.particle_gate(CAMP):
        ui._field_starting = True
        _looks(camp, {OVER: UNREAD}, {OVER: UNREAD})
        held = camp.now
        if overlooked:
            monkeypatch.setattr(farm.ParticleFarm, 'field_missed_look', missed)
            assert ui.field_start_held() == 'overlooked'
        after = _looks(camp, *[{OVER: OWN}] * 4)[-1]
    assert after == (held if overlooked else began)


def test_the_wait_is_not_shorter_for_a_plate_that_is_still_not_read(monkeypatch):
    """_field_kibo_at is set a moment after the look: reading an older one leaves it as it is"""
    camp = _camp(monkeypatch)
    ui = camp.ui
    with ui.particle_gate(CAMP):
        ui._field_starting = True
        ui._particle_unsure = farm.UnsurePlate(*OVER, 1, camp.now - 5., camp.now - 5., 1.5),
        times = _looks(camp, {OVER: OWN, (1000, 300): UNREAD}, *[{OVER: OWN}] * 5)
    assert times == [times[0]] * 6


@pytest.mark.parametrize('waited', [18., 10.])
def test_a_plate_that_is_turned_to_holds_from_the_turn_on(monkeypatch, waited):
    """Also one that waits already, and where the camp stands: another that is read after the turn does not end it"""
    camp = _camp(monkeypatch)
    ui, covered = camp.ui, (1100, 400)
    monkeypatch.setattr(farm.ParticleFarm, 'particle_let_go', lambda ui: None)
    monkeypatch.setattr(farm.ParticleFarm, 'particle_turn_seen', lambda ui, degree: ui.particle_moved())
    monkeypatch.setattr(farm.ParticleFarm, 'particle_tracks_lost', lambda ui: None)
    with ui.particle_gate(CAMP):
        ui._field_starting = True
        other = farm.UnsurePlate(*OVER, 1, camp.now - 5., camp.now - 5., 1.5)
        ui._particle_unsure = farm.UnsurePlate(*covered, 1, camp.now - waited, camp.now - waited, 1.5), other
        ui._field_kibo_at, ui._particle_covered = other.at, (*covered, 1.5, 1)
        ui.particle_uncover()
        turned, (other.x, other.y) = ui._field_kibo_at, OVER
        times = _looks(camp, *[{OVER: OWN}] * 5)
    assert turned > other.at and other not in ui._particle_unsure and times == [turned] * 5


def test_a_plate_that_is_gone_holds_from_then_on(monkeypatch):
    camp = _camp(monkeypatch)
    ui, high = camp.ui, (653, 90)
    with ui.particle_gate(CAMP):
        ui._field_starting = True
        _looks(camp, {OVER: OWN, high: OWN})
        gone = _looks(camp, {OVER: OWN})[-1]
        assert gone == camp.now and _looks(camp, *[{OVER: OWN}] * 5) == [gone] * 5
