"""Reacquire PL20403 after settlement and verify just the outstanding chest."""
from types import SimpleNamespace

import numpy as np
import pytest

from assets.base.popup.asset import GET_REWARD, POPUP_CONFIRM
from assets.explore.asset import MG_RACE_CRYSTAL
from tasks.chest import indicator
from tasks.explore.minigames import cage_delivery, camps, cloud_rewards, rewards
from tasks.explore.minigames.data import minigame_spec
from tasks.map.world.world import DONE, FAILED
from tests.explore.test_cloud_rewards import _session


@pytest.mark.parametrize('bad', [
    None, 'reward', 'one_frame', 'frozen', 'repeated', 'wrong_drop', 'stale_drop', 'row_stays', 'popup',
    'special', 'different_plane', 'global', 'gate', 'lost', 'other_chest', 'two_rows', 'no_row', 'drift',
    'moved', 'only_one_icon', 'only_one_clear', 'old_marker', 'no_reward', 'no_location',
])
def test_last_gold_needs_local_marker_row_and_new_drop(tmp_path, monkeypatch, bad):
    s = minigame_spec(20403)
    ui, record = _session(tmp_path, s, 2)
    record.entries[s.to_route_target().key]['rewards']['gold'] = True
    ui.minimap.plane = s.plane
    ui.minimap.position = None
    ui._has_nav_context.return_value = ui.is_hp_bar.return_value = ui.is_in_main.return_value = True
    ui.nav_flight_clear_of_gates.return_value = True
    ui.hp_ratio.return_value = 1.
    ui.joystick.is_down = False
    for fn in (ui.is_world_dead, ui.is_mounted, ui.is_flying, ui.is_field_combat, ui.is_combo, ui.is_auto_fighting,
               ui._mg_is_challenge_hud, ui.nav_gate_at):
        fn.return_value = False
    ui.field_special_kibo.return_value = ('rare',) if bad == 'special' else None
    ui.field_kibo_plates.return_value = []
    ui.nav_gate_at.return_value = bad == 'gate'
    ui.scene, ui.index = 'world', -1
    actions = ['near', 'near', 'reward' if bad == 'reward' else 'drop', 'clear', 'clear']
    if bad == 'one_frame':
        actions = actions[:1]
    if bad == 'only_one_clear':
        actions.pop()
    if bad == 'repeated':
        actions = ['near'] * 6
    if bad == 'moved':
        actions[:0] = ['far', 'far']
    if bad == 'no_reward':
        actions[2] = 'clear'
    row = SimpleNamespace(center=(809, 364), button='open')

    def frames(**kw):
        for i, stage in enumerate(actions):
            ui.index, ui.scene = i, stage
            ui.device.image = np.full((720, 1280, 3), 0 if bad == 'frozen' else i*31, np.uint8)
            yield

    def locate(*args, **kw):
        pos = (209.18, 1089.74)
        if ui.scene == 'far':
            pos = (207.3, 1089.)
        if bad == 'no_location' or (bad == 'lost' and ui.index == 1):
            pos = None
        if bad == 'drift' and ui.index >= 2:
            pos = (210.2, 1090.3)
        return SimpleNamespace(position=pos, local=bad != 'global',
                               plane=100000 if bad == 'different_plane' else s.plane, similarity=.98, inlier=.51)

    def appear(asset):
        return ((asset == POPUP_CONFIRM and bad == 'popup' and ui.index == 1)
                or (asset == MG_RACE_CRYSTAL and (ui.scene == 'drop' or bad == 'stale_drop'))
                or (asset == GET_REWARD and ui.scene == 'reward'))

    def icons(_):
        out = [SimpleNamespace(distance=22)]
        if (ui.scene == 'near' and not (bad == 'only_one_icon' and ui.index != 0)) or bad == 'old_marker':
            out.append(SimpleNamespace(distance=2))
        if bad == 'other_chest':
            out.append(SimpleNamespace(distance=1))
        return out

    ui.loop.side_effect = frames
    ui.minimap.update.side_effect = locate
    ui.appear.side_effect = appear
    ui.interact_rows.side_effect = lambda _: ([row, row] if bad == 'two_rows' else [row]) if (
        ui.scene == 'near' or bad == 'row_stays') else []
    monkeypatch.setattr(cage_delivery, '_row', lambda _: None if bad == 'no_row' else row)
    monkeypatch.setattr(camps, '_close_plate', lambda _: False)
    monkeypatch.setattr(indicator, 'chest_indicators', icons)
    monkeypatch.setattr(rewards.OCR_RACE_CRYSTALS, 'ocr_single_line', lambda _: '10' if bad == 'wrong_drop' else '15')
    success = bad in (None, 'reward', 'moved')
    before = ui.chest_count
    assert rewards.claim_scored_rewards(ui, s) == (DONE if success else FAILED)
    assert ui.chest_count == before + int(success)
    touched = success or bad in ('wrong_drop', 'row_stays', 'drift', 'old_marker', 'only_one_clear',
                                 'repeated', 'no_reward')
    assert ui.device.click.call_count == int(touched)
    if touched:
        ui.device.click.assert_called_once_with('open')
    if bad == 'moved':
        ui._mg_move_to.assert_called_once()
    if bad in ('no_location', 'global', 'different_plane'):
        assert ui.minimap.set_plane.call_count == 2
        ui._mg_move_to.assert_not_called()
    assert record.entries[s.to_route_target().key]['status'] != DONE


@pytest.mark.parametrize('case', ['jp', 'other', 'missing', 'partial', 'invalid', 'taken', 'done', 'no_record'])
def test_last_gold_keeps_other_claims_unchanged(tmp_path, monkeypatch, case):
    spec = minigame_spec(20406 if case == 'other' else 20403)
    ui, record = _session(tmp_path, spec, 1 if case == 'partial' else 2)
    entry = record.entries[spec.to_route_target().key]
    if case != 'missing':
        entry['rewards']['gold'] = 1 if case == 'invalid' else True
    if case == 'taken':
        entry['taken'] = 1
    if case == 'done':
        entry['status'] = DONE
    if case == 'no_record':
        ui._active_route_record = None
    if case == 'jp':
        monkeypatch.setattr(cloud_rewards, 'game_lang', lambda: 'jp')
    assert cloud_rewards.last_cloud_chest(ui, spec, {}) is None
    ui.device.click.assert_not_called()
    ui.minimap.set_plane.assert_not_called()
