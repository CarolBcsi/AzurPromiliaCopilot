"""A timeout during the animation must not take an input or award a treasure."""
from types import SimpleNamespace

import numpy as np
import pytest

from assets.base.popup.asset import GET_REWARD, POPUP_CONFIRM
from tasks.explore.minigames import stronghold as hold
from tasks.map.world.world import FAILED, SKIP
from tests.explore.test_stronghold import _scene


@pytest.mark.parametrize('bad', [
    None, 'combo', 'animation', 'no_objective', 'lost', 'north_wall', 'plate', 'special', 'gate',
    'flying', 'popup', 'old', 'replaced', 'other_plane', 'another_watcher', 'raised', 'no_combo',
])
def test_11015_fading_combo_cannot_continue_the_pursuit(monkeypatch, bad):
    from tasks.combat.field import FIELD_ENGAGE
    from tasks.explore.minigames import stronghold_edge as edge

    ui, spec, fix, _ = _scene(monkeypatch, 11015)
    fix.position = (-277.7, -87.4) if bad == 'north_wall' else (-269.9, -117.3)
    if bad == 'lost':
        fix.local = False
    if bad == 'other_plane':
        fix.plane = 101000
    other = object() if bad == 'another_watcher' else None
    ui._mg_camp_pursuit = other
    ui.is_in_main.return_value = bad != 'animation'
    ui.is_combo.return_value = bad != 'no_combo'
    ui.is_flying.return_value = bad == 'flying'
    ui.is_mounted.return_value = False
    ui.nav_gate_at.return_value = bad == 'gate'
    ui.appear.side_effect = lambda button: bad == 'popup' if button == POPUP_CONFIRM else bad != 'no_objective'
    ui.field_special_kibo.return_value = 'rare' if bad == 'special' else None
    monkeypatch.setattr(edge, '_close_plate', lambda _: bad == 'plate')
    times = iter((1., 1.65 if bad == 'old' else 1.1))
    monkeypatch.setattr(edge, 'time', SimpleNamespace(monotonic=lambda: next(times)))

    def fight(*, provoke, timeout, shiny_action):
        assert not provoke and shiny_action == 'abort'
        assert timeout == (FIELD_ENGAGE - 1. if bad == 'no_combo' else 24.)
        if bad == 'raised':
            raise RuntimeError
        if bad == 'replaced':
            ui.minimap.update.side_effect = lambda *a, **k: setattr(ui.device, 'image', ui.device.image.copy()) or fix
        held = ui._mg_camp_pursuit.hold(ui, [] if bad == 'combo' else [object()])
        assert held is (bad not in (None, 'no_combo'))
        return 'timeout'

    ui.field_fight.side_effect = fight
    if bad == 'raised':
        with pytest.raises(RuntimeError):
            edge.guard_bout(ui, spec, 24.)
    else:
        expected = 'avoid' if bad in ('special', 'plate') else (
            'timeout' if bad in (None, 'combo', 'animation', 'no_objective', 'old', 'replaced', 'no_combo') else FAILED)
        assert edge.guard_bout(ui, spec, 24.) == expected
    assert ui._mg_camp_pursuit is other
    assert ui.control_release.called == (bad not in (None, 'no_combo', 'another_watcher', 'raised'))
    ui.device.click.assert_not_called()
    ui._mg_move_to.assert_not_called()


@pytest.mark.parametrize('bad', [
    None, 'not_clear', 'never_seen', 'missing', 'popup', 'late_popup', 'reward', 'dead', 'plate', 'special',
    'near', 'expired', 'late', 'gate', 'lost', 'global', 'weak', 'far', 'other', 'flying', 'mounted', 'already',
])
def test_11015_wait_for_tracker_then_start_new_pair(monkeypatch, bad):
    from tasks.explore.minigames import camps

    ui, spec, fix, _ = _scene(monkeypatch, 11015)
    fix.position = (-283.10, -119.98)
    ui.now = 12.
    ui.i = -1
    ui.is_world_dead.return_value = bad == 'dead'
    ui.is_mounted.return_value = bad == 'mounted'
    ui.is_flying.return_value = bad == 'flying'
    ui.nav_gate_at.return_value = bad == 'gate'
    ui.is_in_main.side_effect = lambda: ui.i >= 2 and bad != 'never_seen'
    ui.appear.side_effect = lambda button: ((button == GET_REWARD and bad == 'reward')
                                            or (button == POPUP_CONFIRM and
                                                (bad == 'popup' or (bad == 'late_popup' and ui.i == 1))))
    ui.field_special_kibo.return_value = 'rare' if bad == 'special' else None
    ui.field_kibo_plates.return_value = [1] if bad == 'plate' else []
    monkeypatch.setattr(camps, '_close_plate', lambda _: bad == 'near')
    monkeypatch.setattr(hold, 'time', SimpleNamespace(monotonic=lambda: ui.now))

    def frames(skip_first, timeout):
        assert not skip_first and timeout <= 7.
        for ui.i in range(4):
            ui.now += 3. if bad == 'late' else .75
            ui.device.image = np.full((720, 1280, 3), 10 * ui.i, np.uint8)
            yield

    def objectives(*args):
        if ui.i < 3 or bad == 'missing':
            return None
        return {'not_clear': (0, 0), 'already': (1, 1)}.get(bad, (1, 0))

    monkeypatch.setattr(hold, '_objectives', objectives)
    if bad == 'lost':
        fix.position = None
    if bad == 'global':
        fix.local = False
    if bad == 'far':
        fix.position = (0., 0.)
    if bad == 'other':
        fix.plane = 101000
    if bad == 'weak':
        fix.inlier = .3
    ui.loop.side_effect = frames
    expected = SKIP if bad in ('plate', 'special', 'near') else FAILED if bad else 'observe'
    assert hold._after_animation(ui, spec, 11. if bad == 'expired' else 19.) == expected
    if bad is None:
        assert ui.i == 3
    ui.device.click.assert_not_called()
    ui.device.key_back.assert_not_called()
    ui._mg_move_to.assert_not_called()
    ui.field_fight.assert_not_called()


@pytest.mark.parametrize('bad', [None, 'lost', 'early', 'alert', 'different', 'incomplete', 'missing_reward'])
def test_11015_return_from_timeout_must_recheck_progress_and_still_collect(monkeypatch, bad):
    from unittest.mock import Mock

    from tasks.explore.minigames import stronghold_edge
    from tasks.map.world.world import DONE

    ui, spec, fix, _ = _scene(monkeypatch, 11015)
    fix.position = (-283.1, -119.98)
    ui.appear.side_effect = lambda *a, **k: False
    ui.is_field_combat.return_value = True
    ui.nav_gate_at.return_value = ui.is_world_dead.return_value = False
    ui.is_flying.return_value = ui.is_mounted.return_value = False
    ui.is_in_main.side_effect = lambda: ui.page != 'hidden'
    ui.page = 'initial'
    seen = []

    def frames(**kw):
        if kw.get('timeout') == 220.:
            pages = ['initial', 'initial', 'second'] + ([] if bad == 'incomplete' else ['last'])
        else:
            pages = ['hidden', 'hidden', 'first']
        for ui.page in pages:
            if ui.page == 'last' and bad == 'alert':
                ui.field_kibo_plates.return_value = [1]
            yield

    def objective(*args):
        seen.append(ui.page)
        if ui.page == 'initial' or (ui.page == 'first' and bad == 'early'):
            return 0, 0
        if (ui.page == 'first' and bad == 'lost') or (ui.page == 'last' and bad == 'different'):
            return None
        return 1, 0

    def timeout(*args, **kw):
        ui.page = 'hidden'
        ui.is_field_combat.return_value = False
        return 'timeout'

    ui.loop.side_effect = frames
    claim = Mock(return_value=FAILED if bad == 'missing_reward' else DONE)
    monkeypatch.setattr(hold, '_claim', claim)
    monkeypatch.setattr(hold, '_objectives', objective)
    monkeypatch.setattr(stronghold_edge, 'guard_bout', timeout)
    assert hold.clear_stronghold(ui, spec) == (SKIP if bad == 'alert' else FAILED if bad else DONE)
    if bad in (None, 'missing_reward'):
        assert seen[-3:] == ['first', 'second', 'last']
        claim.assert_called_once()
    else:
        claim.assert_not_called()
    ui.device.click.assert_not_called()
    ui._mg_move_to.assert_not_called()
