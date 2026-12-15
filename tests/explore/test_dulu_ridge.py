"""Reproduce the lost PL20115 cone. The western marker is never a drive target."""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import dulu, dulu_ridge as ridge, escort
from tasks.explore.minigames.data import minigame_spec
from tasks.map.route.walk import load_walk

HERE = (729.74, -75.16)
LAST = (731.44, -69.3)
EXPECTED = (728.45, -77.79)
CENTRES = ((231, 313), (695, 295), (972, 283))


@pytest.fixture
def field(monkeypatch):
    ui = Mock()
    spec = minigame_spec(20115)
    ui.props = [spec.object_world_pos(o)[:2] for o in spec.objects_by_spawner(6040750, 6021850)]
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    ui.minimap.plane = spec.plane
    ui.minimap.position = HERE
    ui.minimap.result = SimpleNamespace(plane=spec.plane, position=HERE, local=True, camera=None,
                                        inlier=.66, similarity=.93)
    ui.minimap.update.return_value = ui.minimap.result
    ui._has_nav_context.return_value = ui.nav_flight_clear_of_gates.return_value = True
    ui.is_in_main.return_value = ui.is_hp_bar.return_value = True
    ui.hp_ratio.return_value = 1.
    ui.joystick.is_down = False
    ui.map_camera = None
    ui.field_special_kibo.return_value = None
    ui.field_kibo_plates.return_value = []
    ui.nav_walk.side_effect = load_walk
    ui.nav_height_here.return_value = 237.8
    for fn in (ui.nav_gate_at, ui.appear, ui.is_mounted, ui.is_flying, ui.is_field_combat, ui.is_auto_fighting,
               ui.is_combo, ui.is_field_locked_on, ui.budget.reached):
        fn.return_value = False
    ui.views = [60, 120]
    ui.now = 0.
    ui.marks = [dulu.ChestIndicator(CENTRES[1], 9), dulu.ChestIndicator(CENTRES[2], 52)]
    ui.centres = list(CENTRES)

    def frames(**kw):
        assert not kw['skip_first']
        for value in ui.views:
            ui.now += .65
            ui.device.image[120:280, 280:350] = value
            yield None

    ui.loop.side_effect = frames
    monkeypatch.setattr(ridge, 'time', SimpleNamespace(monotonic=lambda: ui.now))
    monkeypatch.setattr(ridge, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(ridge, '_saddle_colour', lambda _: 'white')
    monkeypatch.setattr(ridge, '_close_plate', lambda _: False)
    monkeypatch.setattr(ridge, 'enemy_bars', lambda _: [])
    monkeypatch.setattr(ridge, 'arrow_side', lambda _, point: 'left' if point[0] < 300 else '')
    monkeypatch.setattr(dulu, 'marker_centres', lambda _: ui.centres)
    monkeypatch.setattr(dulu, '_markers', lambda *a, **k: ui.marks)
    monkeypatch.setattr(dulu, 'escort_hud', lambda _: True)
    monkeypatch.setattr(escort, '_herd_count', Mock(return_value=0))
    yield ui
    ui.device.click.assert_not_called()
    ui.camera_set.assert_not_called()
    ui._mg_move_to.assert_not_called()
    ui.field_fight.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('bad', [
    None, 'jp', 'other', 'wrong_pen', 'props', 'other_drive', 'scatter', 'cone', 'missing', 'single', 'frozen',
    'weak', 'global', 'gate', 'drop', 'hp', 'popup', 'mounted', 'auto', 'battle', 'locked', 'rare', 'wild', 'large',
    'off_site', 'bad_counter', 'delivered', 'wrong_far', 'arrow', 'unrelated', 'duplicate', 'shift', 'wall',
    'budget', 'slow', 'inconsistent', 'turn',
])
def test_111441_only_a_complete_fresh_ground_pair_can_restore_tracking(field, monkeypatch, bad):
    ui = field
    spawn, pen, last, expected = ridge.FIRST, ridge.PEN, LAST, EXPECTED
    if bad == 'jp':
        monkeypatch.setattr(ridge, 'game_lang', lambda: 'jp')
    if bad == 'other':
        spawn = ridge.EAST
    if bad == 'wrong_pen':
        pen = (720., -109., 237.)
    if bad == 'props':
        ui.props.pop()
    if bad == 'other_drive':
        last = (730., -74.)
    if bad == 'scatter':
        expected = (726., -82.)
    if bad == 'cone':
        ui.minimap.result.camera = 194.
    if bad == 'missing':
        ui.minimap.result.position = None
    if bad == 'single':
        ui.views = [45]
    if bad == 'frozen':
        ui.views = [65, 65, 65]
    if bad == 'weak':
        ui.minimap.result.inlier = .55
    if bad == 'global':
        ui.minimap.result.local = False
    if bad == 'gate':
        ui.nav_gate_at.return_value = True
    if bad == 'drop':
        ui.nav_height_here.return_value = 240.
    if bad == 'hp':
        ui.hp_ratio.return_value = .88
    if bad == 'popup':
        ui.appear.return_value = True
    if bad == 'mounted':
        ui.is_mounted.return_value = True
    if bad == 'auto':
        ui.is_auto_fighting.return_value = True
    if bad == 'battle':
        ui.is_field_combat.return_value = True
    if bad == 'locked':
        ui.is_field_locked_on.return_value = True
    if bad == 'rare':
        ui.field_special_kibo.side_effect = [None, ('rare',)]
    if bad == 'wild':
        ui.field_kibo_plates.side_effect = [[], ['wild']]
    if bad == 'large':
        monkeypatch.setattr(ridge, '_close_plate', lambda _: True)
    if bad == 'off_site':
        ui.minimap.result.position = (731., -76.)
    if bad == 'bad_counter':
        escort._herd_count.side_effect = [0, None]
    if bad == 'delivered':
        escort._herd_count.side_effect = [0, 1]
    if bad == 'wrong_far':
        ui.marks[1] = dulu.ChestIndicator(CENTRES[2], 44)
    if bad == 'arrow':
        monkeypatch.setattr(ridge, 'arrow_side', lambda *a: '')
    if bad == 'unrelated':
        ui.centres.pop(0)
    if bad == 'duplicate':
        ui.centres.append((580, 280))
    if bad == 'shift':
        ui.centres[1] = (726, 310)
    if bad == 'wall':
        ui.nav_flight_clear_of_gates.return_value = False
    if bad == 'budget':
        ui.budget.reached.return_value = True
    if bad == 'slow':
        escort._herd_count.side_effect = lambda *a: setattr(ui, 'now', ui.now + 1.1) or 0
    if bad == 'inconsistent':
        monkeypatch.setattr(dulu, '_markers', Mock(side_effect=[ui.marks, [
            dulu.ChestIndicator(CENTRES[1], 8), ui.marks[1]]]))
    if bad == 'turn':
        ui.minimap.update.return_value = SimpleNamespace(**{**vars(ui.minimap.result), 'camera': 215.})
    result = ridge.recover_first(ui, spawn, pen, ui.props, expected, last, ui.budget)
    if bad:
        assert result is None and ui.map_camera is None
    else:
        assert result == pytest.approx((727.26, -83.81), abs=.02)
        assert ui.map_camera == pytest.approx(188.68, abs=.05)
        assert escort._herd_count.call_count == 2


def test_the_new_pair_must_still_go_through_the_ordinary_drive_and_delivery(field, monkeypatch):
    ui = field
    ui.minimap.position = LAST
    ui.map_camera = 191.

    def reacquire(*a, **kw):
        return EXPECTED if ui.minimap.position == LAST else None

    def step(ui, here, dest):
        ui.minimap.position = HERE

    move = Mock(side_effect=step)
    delivered = Mock(side_effect=[False, True])
    monkeypatch.setattr(dulu, '_reacquire', reacquire)
    monkeypatch.setattr(dulu, '_step', move)
    assert dulu.drive_dulu(ui, ridge.FIRST, ridge.PEN, budget=ui.budget, delivered=delivered, props=ui.props)
    assert move.call_count == delivered.call_count == 2
    assert move.call_args.args[2] == pytest.approx((728.01, -80.91), abs=.02)
    assert escort._herd_count.call_count == 2


@pytest.mark.parametrize('bad', [
    None, 'left', 'no_arrow', 'one', 'frozen', 'wrong_far', 'wrong_near', 'interrupted', 'rose', 'turn',
    'no_camera', 'lost', 'global', 'weak', 'wall', 'counter', 'plate', 'special', 'locked', 'stale',
])
def test_144901_check_the_44m_eastern_disc_before_a_second_sidestep(field, monkeypatch, bad):
    ui = field
    expected, last = (728.11, -77.48), (729.64, -68.61)
    ui.minimap.position = ridge.EAST_VIEW
    ui.map_camera = 146.2
    ui.centres = [(557, 287), (875, 301), (1054, 342)]
    ui.marks = [dulu.ChestIndicator(ui.centres[0], 44), dulu.ChestIndicator(ui.centres[1], 9)]
    first, second = _east_fixes()
    ui.minimap.result = first
    ui.minimap.update.side_effect = [first, second]
    monkeypatch.setattr(ridge, 'arrow_side', lambda _, point: 'right' if point[0] > 1000 and bad != 'no_arrow' else '')
    if bad == 'left':
        ui.centres[2] = (231, 313)
    if bad == 'one':
        ui.views = [45]
    if bad == 'frozen':
        ui.views = [45, 45]
    if bad == 'wrong_far':
        ui.marks[0] = dulu.ChestIndicator(ui.centres[0], 52)
    if bad == 'wrong_near':
        ui.marks[1] = dulu.ChestIndicator(ui.centres[1], 7)
    if bad == 'interrupted':
        ui.appear.side_effect = [False, False, True]
    if bad == 'rose':
        second.camera = 159.
    if bad == 'turn':
        first.camera = 38.
    if bad == 'no_camera':
        second.camera = None
    if bad == 'lost':
        second.position = None
    if bad == 'global':
        first.local = False
    if bad == 'weak':
        second.inlier = .52
    if bad == 'wall':
        ui.nav_flight_clear_of_gates.return_value = False
    if bad == 'counter':
        escort._herd_count.side_effect = [0, 1]
    if bad == 'plate':
        ui.field_kibo_plates.side_effect = [[], ['wild']]
    if bad == 'special':
        ui.field_special_kibo.return_value = ('rare',)
    if bad == 'locked':
        ui.is_field_locked_on.return_value = True
    if bad == 'stale':
        escort._herd_count.side_effect = lambda *a: setattr(ui, 'now', ui.now + 1.5) or 0
    result = ridge.recover_first(ui, ridge.FIRST, ridge.PEN, ui.props, expected, last, ui.budget, east=True)
    if bad:
        assert result is None and ui.map_camera == 146.2
    else:
        assert result == pytest.approx((727.62, -83.20), abs=.02)
        assert ui.map_camera == pytest.approx(155.51, abs=.05)
        assert escort._herd_count.call_count == 2


def _east_fixes():
    return [SimpleNamespace(plane=101000, position=p, local=True, camera=c, inlier=.68, similarity=.93)
            for p, c in (((728.89, -74.32), 151.1), (ridge.EAST_VIEW, 149.2))]


@pytest.mark.parametrize('bad', [False, True])
def test_measured_east_error_never_circles_on_a_failed_review(field, monkeypatch, bad):
    ui = field
    last, expected, projected = (729.64, -68.61), (728.11, -77.48), (728.99, -83.30)
    assert dulu._lineup(last, expected, ridge.PEN) is None
    assert dulu._lineup(ridge.EAST_VIEW, projected, ridge.PEN) is not None
    ui.minimap.position = last
    ui.map_camera = 146.2
    monkeypatch.setattr(dulu, '_reacquire', Mock(side_effect=[expected, projected]))
    monkeypatch.setattr(dulu, '_step', Mock(side_effect=lambda *a: setattr(ui.minimap, 'position', ridge.EAST_VIEW)))
    verify = Mock(return_value=None if bad else (727.62, -83.20))
    monkeypatch.setattr(ridge, 'recover_first', verify)
    delivered = Mock(side_effect=[False, True])
    assert dulu.drive_dulu(ui, ridge.FIRST, ridge.PEN, props=ui.props, budget=ui.budget,
                           delivered=delivered) is not bad
    verify.assert_called_once_with(ui, ridge.FIRST, ridge.PEN, ui.props, expected, last, ui.budget, east=True)
    assert dulu._step.call_count == delivered.call_count == (1 if bad else 2)
    if not bad:
        assert dulu._step.call_args.args[2] == pytest.approx((728.39, -80.30), abs=.02)


@pytest.fixture(autouse=True)
def _lock_is_a_lock(monkeypatch):
    """These cases model a real lock. herd_locked's enemy check is covered in test_dulu_markers."""
    from tasks.explore.minigames import dulu as herd, dulu_west

    monkeypatch.setattr(herd, 'herd_locked', lambda ui: ui.is_field_locked_on())
    monkeypatch.setattr(dulu_west, 'herd_locked', lambda ui: ui.is_field_locked_on())
