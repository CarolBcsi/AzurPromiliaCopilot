"""Low T41 scores may skip old rewards. Neither the score nor arrival can count as a chest."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from assets.base.popup.asset import GET_REWARD, POPUP_CONFIRM
from assets.explore.asset import MG_RACE_CRYSTAL
from module.config.config_file import ConfigFile
from tasks.explore.minigames import cloud_rewards as lower
from tasks.explore.minigames import count_cloud
from tasks.explore.minigames.data import minigame_spec
from tasks.map.route.record import RouteRecord
from tasks.map.world.world import FAILED


def _session(tmp_path, spec, opened):
    record = RouteRecord(ConfigFile('apc', 'route', folder=str(tmp_path)))
    record.entries[spec.to_route_target().key] = {
        'status': 'skipped', 'time': 100, 'until': 0, 'rewards': {'opened': opened},
    }
    ui = Mock()
    ui._active_route_record = record
    ui.chest_count = 8
    ui.appear.return_value = False
    ui.is_in_main.return_value = True
    for method in (ui.is_field_combat, ui.is_combo, ui._mg_is_challenge_hud, ui.is_auto_fighting, ui.is_flying,
                   ui.is_mounted):
        method.return_value = False
    return ui, record


@pytest.mark.parametrize('pl,stable,result,taps', [
    (20403, 9, (9, 14), 15), (20406, 20, (20, 27), 29),
    (20403, 4, (6, 14), 11), (20406, 7, (7, 27), 10),
])
def test_two_lower_chests_never_send_a_walk_or_mark_complete(tmp_path, pl, stable, result, taps):
    spec = minigame_spec(pl)
    ui, record = _session(tmp_path, spec, 2)
    assert lower.collect_lower_rewards(ui, spec, stable, result, taps) == FAILED
    assert ui.chest_count == 8
    assert record.entries[spec.to_route_target().key]['rewards'] == {'opened': 2}
    ui._mg_move_to.assert_not_called()
    ui.device.click.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('bad', [
    'jp', 'other', 'stale', 'no_record', 'different_key', 'done', 'taken', 'pending', 'zero', 'three',
    'float', 'text', 'bool', 'unread', 'wrong_denominator', 'below_bronze', 'above_taps', 'gold', 'prior_gold',
    'bronze_only', 'different_tier', 'bad_fraction', 'no_stable_score',
])
def test_ambiguous_evidence_preserves_existing_handling(tmp_path, monkeypatch, bad):
    spec = minigame_spec(20406)
    ui, record = _session(tmp_path, spec, 2)
    key = spec.to_route_target().key
    entry = record.entries[key]
    score, result, taps = 20, (20, 27), 29
    if bad == 'jp':
        monkeypatch.setattr(lower, 'game_lang', lambda: 'jp')
    if bad == 'other':
        spec = minigame_spec(20405)
    if bad == 'stale':
        spec = replace(spec, objects=spec.objects[:-1])
    if bad == 'no_record':
        ui._active_route_record = None
    if bad == 'different_key':
        record.entries[minigame_spec(20403).to_route_target().key] = record.entries.pop(key)
    if bad == 'done':
        entry['status'] = 'done'
    if bad == 'taken':
        entry['taken'] = 1
    if bad == 'pending':
        entry['rewards']['gold'] = True
    if bad in ('zero', 'three', 'float', 'text', 'bool'):
        entry['rewards']['opened'] = {'zero': 0, 'three': 3, 'float': 2., 'text': '2', 'bool': True}[bad]
    if bad == 'unread':
        result = None
    if bad == 'wrong_denominator':
        result = 20, 26
    if bad == 'below_bronze':
        score, result = 6, (6, 27)
    if bad == 'above_taps':
        taps = 19
    if bad == 'gold':
        score, result = 21, (21, 27)
    if bad == 'prior_gold':
        score = 21
    if bad == 'bronze_only':
        entry['rewards']['opened'] = 1
        score, result = 11, (11, 27)
    if bad == 'different_tier':
        score = 13
    if bad == 'bad_fraction':
        result = 20, '27'
    if bad == 'no_stable_score':
        score = None
    assert lower.collect_lower_rewards(ui, spec, score, result, taps) is None
    ui._mg_move_to.assert_not_called()
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('case', [
    'reward', 'crystals', 'missing', 'unreached', 'global', 'weak', 'wrong_plane', 'far', 'popup', 'battle',
    'mounted', 'early', 'duplicate', 'moving', 'row_stays', 'no_animation', 'only_one_return', 'shift', 'stale',
])
def test_one_confirmed_chest_checks_only_silver_and_credits_once(tmp_path, case):
    spec = minigame_spec(20406)
    ui, record = _session(tmp_path, spec, 1)
    key = spec.to_route_target().key
    silver = spec.object_world_pos(spec.objects_by_tag('chest_1')[0])
    ui.i = -1
    ui._mg_move_to.return_value = case != 'unreached'

    def frames(**kw):
        for ui.i in range(4 if case == 'only_one_return' else 5):
            yield None

    def locate(*a, **k):
        pos = silver[:2] if ui.i >= 0 else spec.pos[:2]
        if case == 'far' and ui.i >= 0:
            pos = spec.pos[:2]
        if case == 'shift' and ui.i >= 3:
            pos = pos[0] + .5, pos[1]
        return SimpleNamespace(position=pos, local=case != 'global', similarity=.97,
                               inlier=.3 if case == 'weak' else .7, plane=0 if case == 'wrong_plane' else spec.plane)

    def appear(asset):
        if asset == GET_REWARD:
            return (ui.i == 2 and case not in ('no_animation', 'crystals')) or (case == 'early' and ui.i == -1)
        if asset == MG_RACE_CRYSTAL:
            return case == 'crystals' and ui.i == 2
        return asset == POPUP_CONFIRM and case == 'popup' and ui.i == 1

    def rows(_):
        if case == 'stale' and ui.i == 4:
            record.entries[key]['rewards']['gold'] = True
        if case == 'missing' or ui.i > 1 and case != 'row_stays':
            return []
        y = 420 if case == 'moving' and ui.i == 1 else 364
        return [SimpleNamespace(center=(827, y), button='row')] * (2 if case == 'duplicate' else 1)

    ui.loop = frames
    ui.minimap.update.side_effect = locate
    ui.appear.side_effect = appear
    ui.interact_rows.side_effect = rows
    ui.is_field_combat.return_value = case == 'battle'
    ui.is_mounted.return_value = case == 'mounted'
    assert lower.collect_lower_rewards(ui, spec, 20, (20, 27), 29) == FAILED
    if case in ('global', 'weak', 'wrong_plane', 'early', 'battle', 'mounted'):
        ui._mg_move_to.assert_not_called()
    else:
        ui._mg_move_to.assert_called_once_with(spec.plane, silver, threshold=.8, allow_fly=False,
                                              speed='walk', timeout=12.)
    if case in ('reward', 'crystals'):
        ui.device.click.assert_called_once_with('row')
        assert ui.chest_count == 9
        assert RouteRecord(record.file).entries[key]['rewards'] == {'opened': 2}
    else:
        assert ui.device.click.call_count <= 1
        assert ui.chest_count == 8
        assert record.entries[key]['rewards']['opened'] == 1
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('fraction,claimed', [('09/14', False), ('09/15', True), ('11/14', True)])
def test_20403_exit_and_world_checks_precede_the_shortcut(tmp_path, monkeypatch, fraction, claimed):
    spec = minigame_spec(20403)
    ui, _ = _session(tmp_path, spec, 2)
    ui.now = 0
    monkeypatch.setattr(count_cloud, 'time', SimpleNamespace(monotonic=lambda: ui.now))
    monkeypatch.setattr(count_cloud, '_result_panel', lambda _: ((300, 400, 355, 455), False))
    monkeypatch.setattr(count_cloud.OCR_CLOUD_RESULT, 'ocr_single_line', lambda _: fraction)
    ui._mg_claim_all_rewards.return_value = FAILED
    ui.is_in_main.side_effect = lambda: ui.now >= 6

    def frames(**kw):
        for ui.now in range(1, 8):
            yield None

    ui.loop = frames
    assert count_cloud._finish(ui, spec, 9, 15, 4, 11) == FAILED
    assert ui.now == 7
    ui.device.click.assert_called_once()
    assert ui._mg_claim_all_rewards.call_count == int(claimed)
