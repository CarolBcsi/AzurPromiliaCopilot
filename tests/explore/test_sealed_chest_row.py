"""
The row 调查 of a sealed chest (type 17), played after 20098 on 12-28: it stood there on arrival, the step that should
turn her to the lock took her away from it, and on the way to the chest it was there again while only rows of chests
were looked for.
"""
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
        if threshold < 1:
            self.go('closer')
        return True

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
