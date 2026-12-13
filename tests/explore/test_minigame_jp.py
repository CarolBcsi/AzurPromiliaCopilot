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


@pytest.mark.parametrize('cn_keywords, row', [
    (('奇波变身', '滚地飞犰'), 'キボ変身'),             # bowling sign: the row is the kibo transform
    (('奇波变身', '滚地飞犰'), 'ごろごろグラゴ'),
    (('坐骑挑战', '开启挑战', '挑战开始', '开始挑战'), 'マウントの試練'),
    (('坐骑挑战', '开启挑战', '挑战开始', '开始挑战'), '挑戦開始'),
    (('坐骑挑战', '开启挑战', '挑战开始', '开始挑战'), 'チャレンジ開始'),
    (('嘟噜回巢', '挑战开始', '对话'), '話しかける'),
    (('嘟噜回巢', '挑战开始', '对话'), '巣に帰るドゥル'),
    (('传送', '进入石门'), 'ワープ'),
])
def test_explicit_cn_keywords_match_the_jp_row_of_the_game_table(monkeypatch, cn_keywords, row):
    # the solvers name their trigger rows in CN; the JP texts come from the game's own world_interact table
    _rows(monkeypatch, row)
    assert runner.find_safe_interact_row(None, keywords=cn_keywords)[0] == row


def test_explicit_keywords_still_ignore_other_rows_and_guards(monkeypatch):
    _rows(monkeypatch, '調べる', '宝箱を開ける')
    assert runner.find_safe_interact_row(None, keywords=('奇波变身', '滚地飞犰')) is None
    _rows(monkeypatch, 'キボ変身を購入')
    assert runner.find_safe_interact_row(None, keywords=('奇波变身',)) is None


def test_altar_objective_in_jp():
    from tasks.explore.minigames import altar
    assert altar.repaired([_Result('石柱を修復する 2/3')]) == 2
    assert altar.repaired([_Result('松明を灯す 3/3')]) is None


def test_crate_game_row_in_both_languages(monkeypatch):
    from tasks.explore.minigames.runner import _is_t31_row
    assert _is_t31_row('深藏器中·乌咪') and _is_t31_row('器に隠れる・ウミィ') and _is_t31_row('器に隠れる·ウミィ')
    assert not _is_t31_row('調べる') and not _is_t31_row('')
    _rows(monkeypatch, '器に隠れる・ウミィ')
    assert runner.find_safe_interact_row(None, keywords=('深藏器中',))[0] == '器に隠れる・ウミィ'


def test_minigame_drawer_header_and_start_in_jp():
    from tasks.base import popup
    # the drawer of ドゥルラン: 報酬条件 under the description (the box of the CN header reads only 件 there)
    assert popup.is_minigame_reward_header('報酬条件')
    assert not popup.is_minigame_reward_header('件')
