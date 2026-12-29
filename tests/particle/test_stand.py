"""She looks from one place until the plates are read, and waits where they are (a player's run, 12-29)"""
from types import SimpleNamespace

import numpy as np
import pytest

from tasks.kibo.plate import KiboPlate
from tasks.particle import farm, story
from tests.particle.test_gate import CAMP
from tests.particle.test_lock import BESIDE, OVER, OWN, SPECIAL, UNREAD, WORD, Camp, ParticleSpecialStop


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
    assert [name for name, _ in lines] == ['ParticleCampEnd'] * 2
