import pytest

from module.base.lang import set_game_lang
from tasks.base.popup import is_minigame_start_label
from tasks.explore.minigames import runner


@pytest.fixture(autouse=True)
def jp():
    set_game_lang('jp')
    yield
    set_game_lang('cn')


class _Result:
    def __init__(self, text):
        self.ocr_text = text
        self.button = text


def _rows(monkeypatch, *texts):
    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', lambda image: [_Result(t) for t in texts])


def test_jp_interaction_rows_are_found(monkeypatch):
    _rows(monkeypatch, 'インタラクト', '調べる')
    assert runner.find_safe_interact_row(None)[0] == 'インタラクト'
    _rows(monkeypatch, '挑戦開始')
    assert runner.find_safe_interact_row(None)[0] == '挑戦開始'


def test_jp_rows_that_spend_or_leave_are_never_clicked(monkeypatch):
    # a purchase / release / log-out row stays untouched even when it holds a trigger word
    _rows(monkeypatch, '購入して開く', 'お別れ', 'ログアウト', 'アカウント')
    assert runner.find_safe_interact_row(None) is None


def test_cn_words_are_not_matched_on_a_jp_screen_by_accident(monkeypatch):
    _rows(monkeypatch, 'ミニマップ', '編成')
    assert runner.find_safe_interact_row(None) is None


def test_start_label_in_both_languages():
    assert is_minigame_start_label('开始') and is_minigame_start_label('挑戦開始')
    assert not is_minigame_start_label('購入')
