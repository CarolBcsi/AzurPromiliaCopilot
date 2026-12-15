"""PL12055: the world menu vanishes but Escape still acts on the game session."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from alasio.base.exception import GameStuckError

from assets.base.popup.asset import GET_REWARD, POPUP_CONFIRM
from assets.explore.asset import MG_SUBMAP_CHALLENGE_CHECK
from assets.explore.mole.asset import MG_MOLE_GOAL, MG_MOLE_TIMER
from tasks.explore.minigames import mole, runner
from tasks.explore.minigames.data import minigame_spec
from tasks.map.world.world import DONE, FAILED
from tests.explore.test_minigame_mole import _playback, _session


def _mole_exit(monkeypatch, frames, readings):
    ui = runner.WorldMinigames.__new__(runner.WorldMinigames)
    ui.device = SimpleNamespace(click=Mock(), key_back=Mock(side_effect=AssertionError), image='game',
                                stuck_record_clear=Mock())

    def loop(**kwargs):
        for i, frame in enumerate(frames):
            ui.device.image = frame
            ui.now = i * 4.
            yield i

    ui.loop = loop
    ui.appear = lambda a: ((a in (MG_MOLE_GOAL, MG_MOLE_TIMER) and ui.device.image == 'game')
                           or (a in (MG_SUBMAP_CHALLENGE_CHECK, MG_MOLE_TIMER) and ui.device.image == 'masked')
                           or (a == GET_REWARD and ui.device.image == 'reward')
                           or (a == POPUP_CONFIRM and ui.device.image == 'confirm'))
    ui.is_in_main = lambda: ui.device.image == 'world'
    ui._mg_safe_exit = Mock(side_effect=AssertionError)
    monkeypatch.setattr(mole, '_clock_sample', Mock(side_effect=readings))
    monkeypatch.setattr(mole, '_failure_exit', lambda img: (365, 595, 408, 639) if img == 'result' else None)
    monkeypatch.setattr(mole, 'time', SimpleNamespace(monotonic=lambda: ui.now))
    return ui


@pytest.mark.parametrize('readings, clears', [([62., 58.], 1), ([62., 62.], 0), ([62., 20.], 0), ([None, 58.], 0)])
def test_mole_skip_never_backs_out_of_world(monkeypatch, readings, clears):
    ui = _mole_exit(monkeypatch, ['game', 'game', 'result', 'result', 'result', 'world'], readings)
    assert mole.wait_mole_end(ui, minigame_spec(12055)) is True
    assert ui.device.stuck_record_clear.call_count == clears
    ui.device.click.assert_called_once()
    assert ui.device.click.call_args.args[0].name == 'T24_RESULT_EXIT'


def test_mole_inconclusive_results_never_click(monkeypatch):
    ui = _mole_exit(monkeypatch, ['result', 'other', 'result', 'confirm'], [])
    assert mole.wait_mole_end(ui, minigame_spec(12055)) is False
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('bad', ['popup', 'reward', 'wrong_owner', 'clicked', 'one_frame', 'frozen', None])
def test_20016_fade_at_end_of_round_never_uses_generic_exit(monkeypatch, bad):
    spec = minigame_spec(20016)
    frames = ['fade', 'result', 'result', 'world']
    if bad == 'popup':
        frames[2] = 'confirm'
    if bad == 'reward':
        frames[2] = 'reward'
    if bad == 'one_frame':
        frames = frames[:2]
    ui = _mole_exit(monkeypatch, frames, [])
    ui.device.image = 'fade'
    ui._mole_sign_read = 12055 if bad == 'wrong_owner' else spec.id
    ui._mole_exit_sent = spec.id if bad == 'clicked' else None
    if bad == 'frozen':
        ui.loop = Mock(side_effect=GameStuckError('no progress'))
    assert mole.wait_mole_end(ui, spec) is {None: True, 'clicked': True, 'wrong_owner': None}.get(bad, False)
    assert ui.device.click.call_count == int(bad is None)
    ui.device.key_back.assert_not_called()
    ui._mg_safe_exit.assert_not_called()
    ui.device.stuck_record_clear.assert_not_called()


def test_20267_lost_goal_interleaved_with_the_result_requires_a_fresh_pair(monkeypatch):
    spec = minigame_spec(20267)
    ui = _mole_exit(monkeypatch, ['game', 'result', 'masked', 'result', 'confirm'], [39.82, 31.7])
    ui.device.image = 'masked'
    assert not mole._round_hud(ui, spec)
    assert mole.wait_mole_end(ui, spec) is False
    ui.device.stuck_record_clear.assert_called_once()
    ui.device.click.assert_not_called()
    ui.device.key_back.assert_not_called()


def test_stale_result_after_exit_cannot_click_again_or_wait_a_second_round(monkeypatch):
    ui = _mole_exit(monkeypatch, ['result'] * 12 + ['world'], [])
    assert mole.wait_mole_end(ui, minigame_spec(20505)) is False
    ui.device.click.assert_called_once()
    assert ui.now == 16.
    ui.device.key_back.assert_not_called()


def test_20267_timer_without_a_goal_cannot_trigger_input_or_count_as_the_end(monkeypatch):
    ui, _, holes, _ = _playback(monkeypatch, [0, 0, 0])
    ui.appear = lambda a: a in (MG_MOLE_TIMER, MG_SUBMAP_CHALLENGE_CHECK)
    ui.minimap.update = Mock(side_effect=AssertionError)
    monkeypatch.setattr(mole, '_failure_exit', Mock(side_effect=AssertionError))
    assert mole._play(ui, minigame_spec(20267), holes) == FAILED
    ui.field_attack.assert_not_called()
    ui.device.click.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()
    mole.run_and_strike.assert_not_called()
    mole.run_pulse.assert_not_called()


@pytest.mark.parametrize('bad', ['global', 'other_plane', None])
def test_mole_exit_owned_only_after_confirming_the_sign(monkeypatch, bad):
    ui, spec = _session(monkeypatch, 20016)
    sign = spec.object_world_pos(spec.objects_by_spawner(6040761)[0])
    ui._mole_sign_read = 20016
    ui._mole_exit_sent = 20016
    ui.minimap.update = lambda *a, **k: SimpleNamespace(
        position=sign[:2], plane=100000 if bad == 'other_plane' else spec.plane, local=bad != 'global',
        similarity=.96, inlier=.75)
    assert mole.observe_mole(ui, spec) == FAILED
    assert ui.device.click.call_count == int(bad is None)
    assert ui._mole_sign_read == (None if bad else spec.id)
    assert ui._mole_exit_sent is None


@pytest.mark.parametrize('stars', [0, 1])
def test_wait_exits_a_complete_panel_and_opens_the_chests(monkeypatch, stars):
    """12055 09:15: the round had ended at 4/10 with one star, the wait saw neither a clock nor a failure panel."""
    ui = _mole_exit(monkeypatch, ['game', 'complete', 'complete', 'complete', 'world'], [62., 58.])
    monkeypatch.setattr(mole, '_complete_exit',
                        lambda img: ((425, 570, 540, 596), stars) if img == 'complete' else None)
    ui._mg_claim_all_rewards = Mock(return_value=DONE)
    assert mole.wait_mole_end(ui, minigame_spec(12055)) is True
    ui.device.click.assert_called_once()
    assert tuple(ui.device.click.call_args.args[0].button) == (425, 570, 540, 596)
    assert ui._mg_claim_all_rewards.call_count == (1 if stars else 0)
