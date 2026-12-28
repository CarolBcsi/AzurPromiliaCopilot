"""
A tall kibo right next to her: its plate is above the picture, and so is the word SPECIAL. As on 12-28 08:58, when the
hit landed on a 小黑小白 whose plate only the look right before the hit had shown.
"""
import pytest

from tasks.combat.field import FieldCombat
from tasks.particle import farm
from tests.particle.test_gate import CAMP
from tests.particle.test_lock import OVER, OWN, SPECIAL, UNREAD, Camp

# The plate of the one next to her, large and near the top, one farther off that comes near its place, and one beside
NEAR, FAR_NEAR_IT, BESIDE = (470, 100), (500, 160), (900, 300)
SIZE = {NEAR: 2.4}


@pytest.fixture
def camp(monkeypatch):
    camp = Camp(monkeypatch, cameras=[90.] * 80)
    camp.sizes = dict(SIZE)
    monkeypatch.setattr(farm, 'plate_scale', lambda image, plate: camp.sizes.get(plate.icon, 1.1))
    # What the picture right before the hit shows, once for each
    camp.last_ones = []

    def held(ui):
        camp.picture()
        if camp.last_ones:
            seen, why = camp.last_ones.pop(0)
            camp.seen = dict(seen)
            return why
        return ''

    monkeypatch.setattr(FieldCombat, 'field_start_held', held)
    return camp


def attacks(camp, *looks):
    """Strikes on each of these looks, 1.3 s apart, with the lock on from the start"""
    ui, done = camp.ui, []
    with ui.particle_gate(CAMP):
        ui._field_starting = camp.on = locked = True
        for look in looks:
            camp.seen, before = dict(look), camp.done.count('attack')
            camp.picture()
            camp.now += 1.
            near = ui.field_kibo_plates()
            if near:
                ui._field_kibo_at = camp.now
            camp.on = True
            ui.field_start(near, locked)
            done.append(camp.done.count('attack') - before)
    return done


def test_one_that_every_look_reads_is_struck(camp):
    assert attacks(camp, {OVER: OWN}, {OVER: OWN}) == [1, 1]


@pytest.mark.parametrize('why', ['new plate', 'word', ''])
def test_a_plate_that_only_the_last_picture_shows(camp, why):
    """It is above the picture on every look after it: the one farther off says nothing about it"""
    camp.last_ones = [({OVER: OWN, NEAR: UNREAD}, why)]
    done = attacks(camp, *[{OVER: OWN}] * 20)
    # KIBO_QUIET seconds
    assert done[:14] == [0] * 14 and sum(done[17:]) == 3


def test_a_plain_name_that_had_no_time_to_show_its_word(camp):
    """The word SPECIAL comes a moment after the plate, and a 闪光 kibo has the plain name"""
    camp.last_ones = [({OVER: OWN, NEAR: OWN}, 'new plate')]
    assert not sum(attacks(camp, *[{OVER: OWN}] * 14))


def test_a_plain_name_on_a_look_that_is_gone_on_the_next(camp):
    # Only the plate beside it holds the first look back
    looks = {OVER: OWN, NEAR: OWN, BESIDE: UNREAD}, *[{OVER: OWN, BESIDE: OWN}] * 12
    assert not sum(attacks(camp, *looks))
    camp.done.clear()
    assert sum(attacks(camp, looks[0], *[{OVER: OWN, NEAR: OWN, BESIDE: OWN}] * 12)) > 6


def test_a_plain_name_on_the_look_that_is_gone_right_before_the_hit(camp):
    """Nothing holds the look back, and the plate leaves through the top while she waits for the word"""
    camp.last_ones = [({OVER: OWN}, '')]
    assert not sum(attacks(camp, {OVER: OWN, NEAR: OWN}, *[{OVER: OWN}] * 14))
    assert camp.ui._particle_held == {'a plate is gone': 1}


@pytest.mark.parametrize('size, struck', [(1.1, False), (2.2, True)])
def test_the_plate_of_one_farther_off_is_not_the_one_that_is_gone(camp, size, struck):
    camp.sizes[FAR_NEAR_IT] = size
    camp.last_ones = [({OVER: OWN, FAR_NEAR_IT: OWN}, '')]
    assert bool(attacks(camp, {OVER: OWN, NEAR: OWN})[0]) == struck


def test_a_plate_that_stays_is_read_and_struck_soon(camp):
    camp.last_ones = [({OVER: OWN, NEAR: UNREAD}, 'new plate')]
    done = attacks(camp, *[{OVER: OWN, NEAR: OWN}] * 5)
    assert done[0] == 0 and sum(done) >= 2


@pytest.mark.parametrize('near, size, struck', [(2.4, 1.1, False), (2.4, 2.2, True), (0, 1.1, False), (2.4, 0, False)])
def test_the_plate_of_one_farther_off_does_not_answer_for_it(camp, near, size, struck):
    """Within UNSURE_PX of the place, look after look, but the plate is only half as large, or nobody knows"""
    camp.sizes = {NEAR: near, FAR_NEAR_IT: size}
    done = attacks(camp, {OVER: OWN, NEAR: UNREAD}, *[{OVER: OWN, FAR_NEAR_IT: OWN}] * 8)
    assert bool(sum(done)) == struck


def test_one_look_is_not_enough_for_a_plate_near_the_top(camp):
    camp.sizes[NEAR] = 1.1
    assert attacks(camp, {OVER: OWN, NEAR: UNREAD}, {OVER: OWN, NEAR: OWN}, {OVER: OWN, NEAR: OWN}) == [0, 0, 1]


def test_the_lock_went_over_to_another_one(camp, monkeypatch):
    """The look has the plate under the star, the picture right before the hit has the star elsewhere"""
    def held(ui):
        camp.picture()
        camp.star = 1000, 420
        return ''

    monkeypatch.setattr(FieldCombat, 'field_start_held', held)
    assert attacks(camp, {OVER: OWN}) == [0] and camp.ui._particle_held == {'its own not locked on': 1}


def test_a_special_name_on_the_last_picture_ends_the_camp(camp):
    camp.last_ones = [({OVER: OWN, NEAR: SPECIAL}, 'new plate')]
    with pytest.raises(farm.ParticleSpecialStop):
        attacks(camp, {OVER: OWN})
    assert 'attack' not in camp.done


@pytest.mark.parametrize('last', [False, True])
@pytest.mark.parametrize('why', ['text', 'icon', 'size'])
def test_an_unread_plate_where_the_camp_stands_is_gone(camp, monkeypatch, why, last):
    """Towards the camp such a plate holds nothing back while it is there, it may be one of its own"""
    monkeypatch.setattr(farm, 'in_corridor', lambda *args: True)
    looks = {OVER: OWN, NEAR: (0, '', why)}, *[{OVER: OWN}] * 14
    if last:
        # Gone on the picture right before the hit, that of a look that has nothing unread itself
        looks, camp.last_ones = ({OVER: OWN},) * 15, [({OVER: OWN, NEAR: (0, '', why)}, '')]
    assert not sum(attacks(camp, *looks))
