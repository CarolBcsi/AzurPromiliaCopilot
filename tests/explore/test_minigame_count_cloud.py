"""T41 must not tap scenery on a dialogue page or on a false numeric score."""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from assets.base.popup.asset import POPUP_CONFIRM
from assets.explore.asset import MG_DRAWER_GOLD, MG_DRAWER_SILVER, MG_DRAWER_START
from assets.story.asset import STORY_HIDE, STORY_SKIP
from tasks.explore.minigames import count_cloud, runner, solvers_extra
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.runner import WorldMinigames
from tasks.map.world.world import FAILED
from tasks.story.story import STORY_SCENE_LINE


def _session(monkeypatch, scenes):
    ui = WorldMinigames.__new__(WorldMinigames)
    ui.device = SimpleNamespace(click=Mock(), image=np.full((720, 1280, 3), 255, np.uint8))
    ui._mg_dismount = Mock()
    ui._mg_move_to = Mock(return_value=True)
    ui._mg_face_nearby = Mock()
    ui.click_interval = Mock(return_value=True)
    ui.handle_guide_card = Mock(return_value=False)
    ui._mg_diag = Mock()
    ui.page = ''
    pages = iter(['world', 'world', *scenes])

    def loop(**kw):
        for scene in pages:
            ui.page = scene
            yield None

    ui.loop = loop
    ui.is_in_main = lambda: ui.page == 'world'

    def visible(asset):
        if ui.page in ('drawer', 'incomplete'):
            return asset == MG_DRAWER_GOLD or (ui.page == 'drawer' and asset == MG_DRAWER_SILVER)
        if ui.page == 'confirm':
            return asset == POPUP_CONFIRM
        return ui.page not in ('world', 'view') and asset in (STORY_HIDE, STORY_SKIP)

    ui.appear = visible
    ui.appear_then_click = Mock(return_value=True)
    monkeypatch.setattr(runner, 'find_safe_interact_row', lambda *a, **k: ('数浮云', 'trigger'))
    monkeypatch.setattr(count_cloud.OCR_CLOUD_LINE, 'detect_and_ocr', lambda _: [SimpleNamespace(ocr_text=ui.page)])
    return ui


def test_t41_20403_900028_enters_only_after_the_help_branch(monkeypatch):
    lines = ['呱呱,你怎么了?', '呱呱的头好晕呱…', '浮云们和其他奇波混在一起了呱，呱呱数来数去，总是数不清楚呱。',
             '你可以帮呱呱数一下吗，现在田里究竟有几只浮云呱？', '谢谢你呱！']
    ui = _session(monkeypatch, [s for s in lines for _ in range(2)] + ['drawer'])
    replies = [SimpleNamespace(ocr_text='抱歉，我还有点事…', button='leave'),
               SimpleNamespace(ocr_text='帮助呱呱。', button='help')]
    monkeypatch.setattr(count_cloud.OCR_CLOUD_CHOICES, 'detect_and_ocr', lambda _: replies)
    assert count_cloud.start_cloud_challenge(ui, minigame_spec(20403))
    ui.device.click.assert_called_once_with('trigger')
    assert [c.args[0] for c in ui.click_interval.call_args_list] == [STORY_SCENE_LINE] * 3 + ['help', STORY_SCENE_LINE]
    ui.appear_then_click.assert_called_once_with(MG_DRAWER_START, interval=2.)


def test_t41_20403_second_line_after_a_separate_speaker_name(monkeypatch):
    ui = _session(monkeypatch, ['dialogue'] * 2)
    rows = [SimpleNamespace(ocr_text='呱呱'), SimpleNamespace(ocr_text='呱呱的头好晕呱...')]
    monkeypatch.setattr(count_cloud.OCR_CLOUD_LINE, 'detect_and_ocr', lambda _: rows)
    assert not count_cloud.start_cloud_challenge(ui, minigame_spec(20403))
    ui.click_interval.assert_called_once_with(STORY_SCENE_LINE, interval=1.5)


@pytest.mark.parametrize('pl', [20404, 20405, 20406])
def test_t41_other_boards_need_no_guagua_dialogue(monkeypatch, pl):
    ui = _session(monkeypatch, ['drawer'])
    assert count_cloud.start_cloud_challenge(ui, minigame_spec(pl))
    ui.click_interval.assert_not_called()
    assert ui._mg_move_to.call_args.args[1] == minigame_spec(pl).pos


@pytest.mark.parametrize('page', ['confirm', 'incomplete', '随便一段对白。', '呱呱,你怎么了?'])
def test_t41_unknown_dialogue_or_incomplete_medals_never_confirm(monkeypatch, page):
    ui = _session(monkeypatch, [page])
    assert not count_cloud.start_cloud_challenge(ui, minigame_spec(20403))
    ui.click_interval.assert_not_called()
    ui.appear_then_click.assert_not_called()


def test_t41_never_clicks_a_generic_prompt_or_unrelated_help(monkeypatch):
    ui = _session(monkeypatch, ['drawer'])
    monkeypatch.setattr(runner, 'find_safe_interact_row', lambda *a, **k: ('调查', 'unknown'))
    assert not count_cloud.start_cloud_challenge(ui, minigame_spec(20403))
    ui.device.click.assert_not_called()
    ui = _session(monkeypatch, ['帮我把嘟噜找回来。'] * 2)
    monkeypatch.setattr(count_cloud.OCR_CLOUD_CHOICES, 'detect_and_ocr', lambda _: [
        SimpleNamespace(ocr_text='帮助呱呱。', button='help')])
    assert not count_cloud.start_cloud_challenge(ui, minigame_spec(20403))
    ui.click_interval.assert_not_called()


def test_t41_white_blob_and_integer_cannot_trigger_clicks_or_rewards(monkeypatch):
    ui = _session(monkeypatch, ['drawer', 'view', 'view'])
    monkeypatch.setattr(solvers_extra.OCR_T41_SCORE, 'ocr_single_line', lambda _: '11')
    monkeypatch.setattr(solvers_extra, 'detect_t41_white_sheep_blobs', lambda _: [(600, 300, 240)])
    ui._mg_claim_all_rewards = Mock()
    assert ui.solve_t41_count_cloud(minigame_spec(20404)) == FAILED
    ui.device.click.assert_called_once_with('trigger')
    ui._mg_claim_all_rewards.assert_not_called()
