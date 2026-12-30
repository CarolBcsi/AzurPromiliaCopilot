"""
The row 调查 of a sealed chest (type 17), played after 20098 on 12-28: it stood there on arrival, the step that should
turn her to the lock took her away from it, and on the way to the chest it was there again while only rows of chests
were looked for.
"""
import math
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from tasks.explore.minigames import chest_lock
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.runner import WorldMinigames
from tasks.map.world.world import DONE, FAILED
from tests.explore.test_chest_lock import Game


class Chamber(WorldMinigames):
    """Where the row shows is said by `rows`: the places of her at which it is there"""

    def __init__(self, rows, spec):
        self.rows, self.place = rows, 'arrival'
        self.steps, self.pressed_at = [], None
        self.device = SimpleNamespace(image=None, stuck_record_add=None, stuck_record_clear=lambda: None)
        anchor = spec.object_world_pos(spec.objects_by_spawner(6021400)[0])
        self.minimap = SimpleNamespace(position=(anchor[0] + .9, anchor[1] + .6))
        self.joystick = nullcontext()
        self.joystick.hold = lambda *_a, **_kw: self.go('turned')

    def go(self, place):
        self.place = place
        self.steps.append(place)

    def _mg_dismount(self):
        pass

    def _mg_settle(self, _s=1.0):
        pass

    def is_in_main(self):
        return True

    def field_special_kibo(self):
        return None

    def interact_row(self, _keyword):
        return None

    def _mg_move_to(self, _plane, _pos, threshold=1., **_kw):
        # The way round the lock (Ground below) leads to no place of `rows`
        if .5 < threshold < 1:
            self.go('closer')
        return True

    def _mg_face_nearby(self, _pos):
        pass

    def _has_nav_context(self):
        return False

    def nav_gate_at(self, *_a):
        return None

    def _mg_climb_upper_platform_if_needed(self, *_a, **_kw):
        return False

    def _mg_trigger_prompt(self, _spec, keywords=(), wait_s=2.5):
        if self.place in self.rows and '调查' in keywords:
            self.pressed_at = self.place
            return '调查'
        return None

    def _mg_claim_all_rewards(self, _spec, require_chest=False):
        if self.pressed_at is not None:
            return DONE
        self.go('chest')
        return FAILED


@pytest.fixture
def lock(monkeypatch):
    """The real picking of the lock, on the simulated page of 20098. How: False for a lock that never answers"""
    def with_page(answers=True):
        game, opens, pick = Game(20098, monkeypatch, stuck=not answers), chest_lock.lock_opens, chest_lock.pick_lock
        monkeypatch.setattr(chest_lock, 'lock_opens', lambda ui, *a: (
            opens(game, *a) if ui is game else bool(ui.pressed_at) and (game.open() or opens(game))))
        monkeypatch.setattr(chest_lock, 'pick_lock', lambda ui, spec: pick(game, spec))
        return game
    return with_page


@pytest.mark.parametrize('rows, steps', [
    (('arrival', 'chest'), []),  # 20098: there on arrival, gone after the step
    (('turned',), ['turned']),
    (('closer', 'chest'), ['turned', 'closer']),  # 20098, second time
    (('chest',), ['turned', 'closer', 'turned', 'chest']),
])
def test_the_row_is_pressed_where_it_first_stands_and_the_lock_is_picked(lock, rows, steps):
    spec, game = minigame_spec(20098), lock()
    solver = Chamber(rows, spec)
    assert solver.solve_t17_sacred_chest(spec) == DONE
    assert game.unlocked and not game.shown
    assert solver.steps == steps
    assert solver.pressed_at == rows[0]


def test_a_lock_that_stays_shut_has_no_chest(lock):
    spec, game = minigame_spec(20098), lock(answers=False)
    solver = Chamber(('arrival',), spec)
    claims = []
    solver._mg_claim_all_rewards = lambda *_a, **_kw: claims.append(1) or DONE
    assert solver.solve_t17_sacred_chest(spec) == FAILED
    assert not claims and not game.unlocked and not game.shown


def test_no_row_anywhere_is_a_lost_visit():
    spec = minigame_spec(20098)
    solver = Chamber((), spec)
    assert solver.solve_t17_sacred_chest(spec) == FAILED
    assert solver.pressed_at is None


def test_a_row_away_from_the_lock_is_not_the_one_of_the_lock():
    spec = minigame_spec(20098)
    solver = Chamber(('arrival', 'turned', 'closer', 'chest'), spec)
    x, z = solver.minimap.position
    solver.minimap.position = (x + 4, z)
    assert solver.solve_t17_sacred_chest(spec) == FAILED
    assert solver.pressed_at is None
    solver.minimap.position = None
    assert solver.solve_t17_sacred_chest(spec) == FAILED
    assert solver.pressed_at is None


class Ground(Chamber):
    """20098 by where she stands: `offered` tells by the distance to the lock and the side of it if the row 调查 is
    there, else it is a plant's row or none"""

    def __init__(self, spec, offset, offered, *, special=False):
        super().__init__((), spec)
        self.anchor = spec.object_world_pos(spec.objects_by_spawner(6021400)[0])
        self.minimap.position = self.anchor[0] + offset[0], self.anchor[1] + offset[1]
        self.offered, self.special, self.walks, self.looks = offered, special, [], 0
        # The turn on the spot, as on 12-30: she stays where she is
        self.joystick.hold = lambda *_a, **_kw: None

    def where(self):
        dx, dz = (self.minimap.position[i] - self.anchor[i] for i in (0, 1))
        return math.hypot(dx, dz), math.degrees(math.atan2(dx, dz)) % 360

    def field_special_kibo(self):
        return 'special' if self.special else None

    def _mg_move_to(self, _plane, pos, threshold=1., **_kw):
        if math.dist(self.minimap.position, pos[:2]) > threshold:
            self.walks.append((self.minimap.position, pos[:2]))
            self.minimap.position = pos[:2]
        return True

    def _mg_trigger_prompt(self, _spec, keywords=(), wait_s=2.5):
        self.looks += 1
        if '调查' in keywords and self.offered(*self.where()):
            self.pressed_at = self.where()
            return '调查'
        return None


# .21 m south of the middle, the landing of 12-30 11:17:36
LANDED = -.03, -.21


@pytest.mark.parametrize('offered, steps', [
    (lambda gap, side: gap > .5, 1),  # the plant is the nearer one only on the lock itself
    (lambda gap, side: gap > .5 and 340 < side + 360 * (side < 180) < 380, 4),  # from the north alone
])
def test_beside_the_lock_she_steps_back_and_walks_round_it(lock, offered, steps):
    spec, game = minigame_spec(20098), lock()
    solver = Ground(spec, LANDED, offered)
    assert solver.solve_t17_sacred_chest(spec) == DONE
    assert game.unlocked
    assert .5 < solver.pressed_at[0] < 1.15
    assert len(solver.walks) == steps


def test_the_way_round_keeps_off_the_chest_and_ends():
    spec = minigame_spec(20098)
    solver = Ground(spec, LANDED, lambda *_: False)
    assert solver._t17_press_row(spec, solver.anchor) is None
    assert len(solver.walks) == 6
    for start, end in solver.walks[1:]:
        middle = [(a + b) / 2 for a, b in zip(start, end)]
        assert math.dist(middle, solver.anchor[:2]) > .8


def test_a_special_kibo_ends_the_way_round():
    spec = minigame_spec(20098)
    solver = Ground(spec, LANDED, lambda gap, _side: gap > .5, special=True)
    assert solver._t17_press_row(spec, solver.anchor) is None
    assert not solver.walks and solver.pressed_at is None


def test_no_step_to_ground_she_can_not_stand_on(monkeypatch):
    """62061 stands on a pillar, 1 m from it the ground is far below on most sides"""
    from tasks.explore.minigames.prompt import Surroundings

    spec = minigame_spec(20098)
    solver = Ground(spec, LANDED, lambda *_: False)
    monkeypatch.setattr(Surroundings, 'free', lambda _self, point: point[0] > solver.anchor[0] + .5)
    assert solver._t17_press_row(spec, solver.anchor) is None
    assert solver.walks and all(end[0] > solver.anchor[0] + .5 for _, end in solver.walks)
