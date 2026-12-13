"""The nearest physical chest need not be the one selected by the interaction row."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import rewards
from tasks.explore.minigames.data import minigame_spec
from tasks.map.world.world import DONE, FAILED
from tests.explore.test_challenge_progress import scored_board


@pytest.mark.parametrize('bad', [
    None, 'silver', 'other_reward', 'nonrace', 'jp', 'popup', 'lost_position', 'remote', 'global', 'weak',
    'drift', 'overlay', 'wrong_plane', 'combat', 'active', 'no_icon', 'lost_icon', 'missing', 'single',
    'wrong_number', 'switch', 'frozen', 'reencoded',
])
def test_10048_twice_confirmed_race_drop_near_the_finish(monkeypatch, bad):
    spec = minigame_spec(10048)
    if bad == 'other_reward':
        spec = replace(spec, reward='6001301|6001201|6001503')
    if bad == 'nonrace':
        spec = replace(spec, type=12)
    monkeypatch.setattr(rewards, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    ui = scored_board(spec)
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    last = False

    def frames(**kw):
        nonlocal last
        yield
        if bad == 'single':
            return
        last = True
        if bad != 'frozen':
            ui.device.image[358:375, 620:651] = 8 if bad == 'reencoded' else 148
        yield

    def locate(*args, **kw):
        position = (-645.33, -129.07)
        if last:
            position = {'lost_position': None, 'remote': (-640., -130.), 'drift': (-645.9, -129.)}.get(bad, position)
        return SimpleNamespace(plane=101000 if bad == 'wrong_plane' else spec.plane, position=position,
                               local=bad != 'global', similarity=.58 if bad == 'weak' else .89, inlier=.82)

    ui.loop = frames
    ui.minimap.update = locate
    ui.is_in_main = lambda: not (bad == 'overlay' and last)
    ui.is_field_combat = lambda: bad == 'combat'
    ui._mg_is_challenge_hud = lambda: bad == 'active'
    ui.appear = lambda a: ((a == rewards.MG_RACE_CRYSTAL and bad != 'no_icon' and not (bad == 'lost_icon' and last))
                           or (a == rewards.POPUP_CONFIRM and bad == 'popup'))
    amount = {'missing': '', 'wrong_number': '115', 'silver': '10'}.get(bad, '15')
    monkeypatch.setattr(rewards.OCR_RACE_CRYSTALS, 'ocr_single_line',
                        lambda _: '10' if bad == 'switch' and last else amount)
    slots = [spec.object_world_pos(o) for o in spec.objects_by_tag('chest_0', 'chest_1', 'chest_2')]
    expected = {None: 'chest_2', 'silver': 'chest_1'}.get(bad)
    assert rewards._race_reward_tier(ui, spec, slots) == expected


@pytest.mark.parametrize('case', ['gold', 'stale', 'silver', 'unknown', 'two'])
def test_10048_count_actual_openings_and_resolve_ambiguous_stance(monkeypatch, case):
    spec = minigame_spec(10048)
    ui = scored_board(spec)
    ui.minimap.position = (-645.3, -129.)
    ui.appear = lambda a: a == rewards.MG_RACE_CRYSTAL and case == 'stale'

    def opened(ui, spec, tag, **kw):
        if tag != ('chest_2' if case == 'silver' else 'chest_1'):
            return False
        ui.chest_count += 2 if case == 'two' else 1
        return True

    monkeypatch.setattr(rewards, 'open_reward', opened)
    tier = Mock(return_value={'silver': 'chest_1', 'unknown': None}.get(case, 'chest_2'))
    monkeypatch.setattr(rewards, '_race_reward_tier', tier)
    assert rewards.claim_scored_rewards(ui, spec) == (DONE if case == 'gold' else FAILED)
    assert tier.call_count == int(case not in ('stale', 'two'))
    assert ui.chest_count == (2 if case == 'two' else 1)
    assert getattr(ui, '_mg_race_gold', None) == (spec.id if case == 'gold' else None)


@pytest.mark.parametrize('bad', [
    None, 'stale', 'silver', 'other_finish', 'partial', 'no_claim', 'stale_icon', 'ambiguous', 'no_result',
])
def test_verified_gold_outweighs_a_late_local_clock_only_for_this_run(monkeypatch, clock, bad):
    from tasks.explore.minigames import race

    spec = minigame_spec(10048)
    ui = scored_board(spec)
    ui.minimap.position = (-645.3, -129.)
    ui._mg_race_gold = spec.id
    ui.is_mounted = ui.is_flying = lambda: False
    ui.appear = lambda a: a == rewards.MG_RACE_CRYSTAL and bad == 'stale_icon'
    monkeypatch.setattr(race, '_start', lambda *_: True)
    monkeypatch.setattr(race, '_active', lambda _: False)
    monkeypatch.setattr(race, '_race', lambda *args: clock.tick(51.) or bad != 'partial')
    monkeypatch.setattr(rewards, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(rewards, '_race_reward_tier', lambda *args: (
        None if bad == 'stale' else 'chest_1' if bad == 'silver' else 'chest_2'))

    def opened(ui, spec, tag, **kw):
        if tag != 'chest_2' or bad == 'no_claim':
            return False
        ui.chest_count += 2 if bad == 'ambiguous' else 1
        return True

    def collect(s, require_chest):
        result = rewards.claim_scored_rewards(ui, s)
        if bad == 'other_finish':
            ui._mg_race_gold = 10039
        return FAILED if bad == 'no_result' else result

    monkeypatch.setattr(rewards, 'open_reward', opened)
    ui._mg_claim_all_rewards = Mock(side_effect=collect)
    assert race.mount_race(ui, spec) == (DONE if bad is None else FAILED)
    if bad == 'partial':
        ui._mg_claim_all_rewards.assert_not_called()
    else:
        assert ui._mg_race_gold is None
