"""PL20286 group 6418 must not turn into a fight in the neighbouring boss territory."""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from alasio.base.image.imfile import image_load
from tasks.combat.boss_catch import BOSS_HP_BAR, boss_active_layer_ratio, boss_hp_ratio
from tasks.explore.minigames import camps
from tasks.explore.minigames.data import minigame_spec
from tasks.map.world.world import FAILED, SKIP


def _fix(position):
    return SimpleNamespace(position=position, plane=101000, local=True, similarity=.95, inlier=.75)


@pytest.fixture
def encounter(monkeypatch):
    monkeypatch.setattr(camps, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(camps, '_observe', lambda *a: ('combat', None))
    spec = minigame_spec(20286)
    minimap = SimpleNamespace(observer=Mock(), update=Mock(return_value=_fix((739.1, 1.2))))
    ui = SimpleNamespace(
        minimap=minimap,
        device=SimpleNamespace(image=np.zeros((720, 1280, 3), np.uint8), screenshot_interval_set=Mock()),
        is_in_main=lambda: True, is_mounted=lambda: False, is_flying=lambda: False, appear=lambda *a: False,
        field_special_kibo=lambda: None, field_kibo_plates=lambda: [], field_fight=Mock(),
        _mg_dismount=Mock(), _mg_move_to=Mock(), interact_until_gone=Mock(), chest_count=0,
    )
    return ui, spec


def _boss_frame(layered=False):
    image = image_load('collection/combat/field_elite.webp').copy()
    if layered:
        x1, y1, x2, y2 = BOSS_HP_BAR
        image[y1:y2 + 1, x1:x1 + 140] = (232, 92, 48)
        image[y1:y2 + 1, x1 + 140:x2 + 1] = (52, 84, 126)
        assert boss_hp_ratio(image) is None and boss_active_layer_ratio(image) is not None
    return image


@pytest.mark.parametrize('bad', [
    'drift', 'territory', 'boss', 'layered', 'plane', 'global', 'weak', 'missing',
])
def test_20286_first_boundary_stops_fight_without_retry_or_claim(encounter, bad):
    ui, spec = encounter
    old = ui.minimap.observer

    def fight(**kw):
        assert kw == {'provoke': False, 'timeout': 100, 'shiny_action': 'abort'}
        # 19:32:33 still near the guards. The first territory banner appeared
        # at (727.5, 13.7). The boss then came back to (732.3, -3.5).
        ui.minimap.observer(ui.device.image, _fix((741.2, 10.5)))
        fix = _fix((732.3, -3.5))
        if bad == 'drift':
            fix.position = (741.4, 15.1)
        elif bad == 'territory':
            fix.position = (727.5, 13.7)
        elif bad in ('boss', 'layered'):
            ui.device.image = _boss_frame(bad == 'layered')
        elif bad == 'plane':
            fix.plane = 100000
        elif bad == 'global':
            fix.local = False
        elif bad == 'weak':
            fix.inlier = .3
        elif bad == 'missing':
            fix.position = None
        ui.minimap.observer(ui.device.image, fix)
        pytest.fail('must not issue a command after leaving the guard group')

    ui.field_fight.side_effect = fight
    assert camps.clear_camp(ui, spec) == FAILED
    ui.field_fight.assert_called_once()
    assert ui.minimap.observer is old and old.call_count == 2
    ui.device.screenshot_interval_set.assert_called_once_with()
    ui._mg_move_to.assert_not_called()
    ui.interact_until_gone.assert_not_called()
    assert not ui.chest_count


@pytest.mark.parametrize('case, result', [
    ('boss', FAILED), ('away', FAILED), ('popup', FAILED), ('mounted', FAILED),
    ('special', SKIP), ('wild', SKIP), ('large_plate', SKIP),
])
def test_20286_rechecks_guard_position_and_protection_before_fight(encounter, monkeypatch, case, result):
    ui, spec = encounter
    if case == 'boss':
        ui.device.image = _boss_frame()
    elif case == 'away':
        ui.minimap.update.return_value = _fix((720., 7.6))
    elif case == 'popup':
        ui.appear = lambda *a: True
    elif case == 'mounted':
        ui.is_mounted = lambda: True
    elif case == 'special':
        ui.field_special_kibo = lambda: 'shiny'
    elif case == 'wild':
        ui.field_kibo_plates = lambda: [object()]
    elif case == 'large_plate':
        monkeypatch.setattr(camps, '_close_plate', lambda _: True)
    assert camps.clear_camp(ui, spec) == result
    ui.field_fight.assert_not_called()
    ui.interact_until_gone.assert_not_called()


@pytest.mark.parametrize('case', ['win', 'shiny', 'avoid', 'interrupted', 'jp', 'other'])
def test_20286_scope_and_observer_cleanup(encounter, monkeypatch, case):
    ui, spec = encounter
    old = ui.minimap.observer
    if case == 'jp':
        monkeypatch.setattr(camps, 'game_lang', lambda: 'jp')
    elif case == 'other':
        spec = minigame_spec(20300)

    def fight(**kw):
        assert kw == {'provoke': False, 'timeout': 37., 'shiny_action': 'abort'}
        assert (ui.minimap.observer is old) == (case in ('jp', 'other'))
        if case == 'interrupted':
            raise RuntimeError('interrupted')
        return case if case in ('shiny', 'avoid') else 'win'

    ui.field_fight.side_effect = fight
    guard = camps._guards(spec)[0]
    if case == 'interrupted':
        with pytest.raises(RuntimeError, match='interrupted'):
            camps._camp_fight(ui, spec, guard, 37.)
    else:
        result = camps._camp_fight(ui, spec, guard, 37.)
        assert result == (case if case in ('shiny', 'avoid') else 'win')
    assert ui.minimap.observer is old
    ui.device.screenshot_interval_set.assert_not_called()
