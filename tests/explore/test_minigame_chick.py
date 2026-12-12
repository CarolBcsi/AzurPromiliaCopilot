"""T05. Reconcile transformation and seed pickup with the actual challenge HUD."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from tasks.explore.minigames import chick
from tasks.explore.minigames.data import minigame_spec, minigame_specs
from tasks.map.world.world import DONE, FAILED, SKIP


def _ui():
    ui = MagicMock()
    ui.loop.side_effect = lambda **kwargs: range(5)
    ui.is_in_main.return_value = True
    ui.appear.side_effect = lambda button: button == chick.MG_SUBMAP_CHALLENGE_CHECK
    ui.interact_rows.return_value = [SimpleNamespace(center=(825, 365), button='奇波变身')]
    ui.handle_guide_card.return_value = False
    ui._mg_move_to.return_value = True
    ui._mg_claim_all_rewards.return_value = DONE
    ui._mg_is_challenge_hud.return_value = False
    ui.minimap.position = None
    ui.minimap.update.return_value = SimpleNamespace(position=(0, 0), similarity=.9, inlier=.8)
    ui.nav_height_here.return_value = None
    ui.is_field_combat.return_value = False
    return ui


def test_t05_all_layouts_use_seed_tags_and_tiers(monkeypatch):
    layouts = minigame_specs(types=[5])
    assert len(layouts) == 7
    seen = []
    monkeypatch.setattr(chick, '_start', lambda ui, total: True)
    monkeypatch.setattr(chick, '_collect', lambda ui, spec, seeds: seen.append(seeds) or FAILED)
    for spec in layouts:
        ui = _ui()
        assert chick.chick_seeds(ui, spec) == FAILED
        expected = [spec.object_world_pos(o) for o in spec.objects_by_spawner(6021410)]
        assert seen[-1] == expected
        assert len(expected) == int(spec.parsed_params()['tier3'])
        assert ui._mg_move_to.call_args.args[1] == spec.object_world_pos(spec.objects_by_tag('npc')[0])
        ui.device.click.assert_called_once_with('奇波变身')
        ui._mg_claim_all_rewards.assert_not_called()


def test_t05_incomplete_layout_never_acts():
    spec = minigame_spec(10101)
    ui = _ui()
    assert chick.chick_seeds(ui, replace(spec, int_param='maxGoals#18|tier3#3')) == SKIP
    assert chick.chick_seeds(ui, replace(spec, objects=spec.objects[1:])) == SKIP
    ui._mg_move_to.assert_not_called()


@pytest.mark.parametrize('bad', ['empty', 'two_rows', 'moving', 'stuck'])
def test_t05_only_one_confirmed_transform_row_is_tapped(bad):
    spec = minigame_spec(10101)
    ui = _ui()
    if bad == 'moving':
        ui.interact_rows.side_effect = [[SimpleNamespace(center=(805, y))] for y in range(285, 386, 20)]
    elif bad == 'stuck':
        ui._mg_move_to.return_value = False
    else:
        ui.interact_rows.return_value *= 0 if bad == 'empty' else 2
    assert chick.chick_seeds(ui, spec) == FAILED
    ui.device.click.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()


def test_t05_unknown_dialog_never_confirms_or_chases_rewards():
    ui = _ui()
    ui.appear.side_effect = lambda btn: btn == chick.POPUP_CONFIRM
    assert chick.chick_seeds(ui, minigame_spec(10101)) == FAILED
    ui._mg_try_start_intro_drawer.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()
    assert ui._mg_move_to.call_count == 1


def test_t05_pl10101_realign_outside_the_pair_before_two_identical_reads():
    spec = minigame_spec(10101)
    ui = _ui()
    ui.minimap.position = (-364.73, -351.90)
    ui.minimap.update.return_value.position = ui.minimap.position
    ui.nav_height_here.return_value = 105.3
    row = SimpleNamespace(center=(825, 365), button='奇波变身')
    ui.interact_rows.side_effect = [[], [], [], [], [], [row], [row]]
    assert chick._engage(ui, spec, spec.pos)
    assert ui._mg_move_to.call_count == 2
    alternate = ui._mg_move_to.call_args.args[1]
    assert alternate[0] > spec.pos[0] and alternate[1] > spec.pos[1]
    assert ui._mg_move_to.call_args.kwargs['speed'] == 'walk'
    assert ui._mg_move_to.call_args.kwargs['timeout'] <= 5
    ui._mg_face_nearby.assert_called_once()
    assert ui.interact_rows.call_count == 7
    ui.device.click.assert_called_once_with('奇波变身')


def test_t05_no_extra_movement_on_wrong_layer_or_missing_fix():
    spec = minigame_spec(10101)
    ui = _ui()
    ui.minimap.position = spec.pos[:2]
    ui.nav_height_here.return_value = spec.pos[2] + 8
    assert not chick._engage(ui, spec, spec.pos)
    ui._mg_move_to.assert_not_called()
    ui.nav_height_here.return_value = spec.pos[2]
    ui.minimap.update.return_value.position = None
    ui.interact_rows.return_value = []
    assert not chick._engage(ui, spec, spec.pos)
    assert ui._mg_move_to.call_count == 1
    ui._mg_face_nearby.assert_not_called()
    ui.device.click.assert_not_called()


def test_t05_reposition_alone_never_confirms_missing_prompt():
    spec = minigame_spec(10101)
    ui = _ui()
    ui.minimap.update.return_value.position = (-364.73, -351.90)
    ui.interact_rows.return_value = []
    assert not chick._engage(ui, spec, spec.pos)
    assert ui._mg_move_to.call_count == 2
    assert ui.interact_rows.call_count == 10
    ui.device.click.assert_not_called()


def test_t05_waits_for_matching_total_and_two_zeroes(monkeypatch):
    ui = _ui()
    ui.is_in_main.return_value = False
    ui.appear.side_effect = lambda btn: btn in (chick.MG_EXIT, chick.MG_CHALLENGE_CHECK)
    ui._mg_try_start_intro_drawer.return_value = True
    samples = iter([(0, 10, 10), (0, 18, 18), (0, 18, 18)])
    monkeypatch.setattr(chick.OCR_SEEDS, 'ocr_single_line', lambda _: next(samples))
    assert chick._start(ui, 18)
    ui._mg_try_start_intro_drawer.assert_called_once()
    ui._mg_move_to.assert_not_called()


@pytest.mark.parametrize('reply, times', [
    ('我就不能辜负菜鸡的期待了。', 1), ('帮助呱呱', 0), ('购买', 0),
])
def test_t05_only_takes_the_seed_challenge_reply_twice_seen(monkeypatch, reply, times):
    ui = _ui()
    ui.is_in_main.return_value = False
    ui.appear.side_effect = lambda btn: btn in (chick.STORY_HIDE, chick.STORY_SKIP)
    ui.loop.side_effect = lambda **kwargs: range(2)
    rows = [SimpleNamespace(ocr_text='抱歉，我还有点事...', button='leave'),
            SimpleNamespace(ocr_text=reply, button='accept')]
    monkeypatch.setattr(chick.OCR_REPLIES, 'detect_and_ocr', lambda image: rows)
    assert not chick._start(ui, 18)
    assert ui.click_interval.call_count == times
    if times:
        ui.click_interval.assert_called_once_with('accept', interval=2)


def test_t05_no_minimap_means_no_dead_reckoning_or_loot():
    ui = _ui()
    ui.is_in_main.return_value = False
    assert chick._collect(ui, minigame_spec(10101), [(0, 0, 2)]) == FAILED
    ui._mg_move_to.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('bad', ['unchanged', 'unknown', 'incorrect_total', 'moved', 'lost'])
def test_t05_never_runs_the_whole_path_without_confirmed_pickup(monkeypatch, bad):
    spec = minigame_spec(10101)
    ui = _ui()
    if bad == 'lost':
        ui.minimap.update.return_value.position = None
    if bad == 'moved':
        ui._mg_move_to.return_value = False
    score = {'unchanged': (0, 2, 2), 'incorrect_total': (1, 2, 3)}.get(bad, (0, 0, 0))
    monkeypatch.setattr(chick.OCR_WORLD_SEEDS, 'ocr_single_line', lambda _: score)
    assert chick._collect(ui, spec, [(1, 1, 100), (3, 5, 101)]) == FAILED
    assert ui._mg_move_to.call_count == (0 if bad == 'lost' else 1)
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('reward', [DONE, FAILED])
def test_t05_stacked_seeds_need_matching_count_then_gold_reward(monkeypatch, reward):
    spec = minigame_spec(10101)
    ui = _ui()
    ui._mg_claim_all_rewards.return_value = reward
    samples = iter([(2, 1, 3)] * 2 + [(3, 0, 3)] * 2)
    monkeypatch.setattr(chick.OCR_WORLD_SEEDS, 'ocr_single_line', lambda _: next(samples))
    seeds = [(1, 0, 109), (1, 0, 106), (4, 0, 109)]
    assert chick._collect(ui, spec, seeds) == reward
    assert [c.args[1] for c in ui._mg_move_to.call_args_list] == [(1, 0, 106), (4, 0, 109)]
    ui._mg_claim_all_rewards.assert_called_once_with(spec, require_chest=True)


def test_t05_watchdog_prevents_stale_input_after_timeout(clock):
    ui = _ui()
    ui._mg_move_to.side_effect = lambda *a, **k: clock.tick(181) or True
    assert chick._collect(ui, minigame_spec(10101), [(1, 0, 106)]) == FAILED
    ui._mg_claim_all_rewards.assert_not_called()
