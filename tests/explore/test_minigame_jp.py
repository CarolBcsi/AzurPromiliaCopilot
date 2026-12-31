import numpy as np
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
    assert runner.find_safe_interact_row(None)[1] == 'インタラクト'
    _rows(monkeypatch, '挑戦開始')
    assert runner.find_safe_interact_row(None)[1] == '挑戦開始'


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
    assert runner.find_safe_interact_row(None, keywords=cn_keywords)[1] == row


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
    assert runner.find_safe_interact_row(None, keywords=('深藏器中',)) == ('器に隠れる・ウミィ', '器に隠れる・ウミィ')


def test_minigame_drawer_header_and_start_in_jp():
    from tasks.base import popup
    # the drawer of ドゥルラン: 報酬条件 under the description (the box of the CN header reads only 件 there)
    assert popup.is_minigame_reward_header('報酬条件')
    assert not popup.is_minigame_reward_header('件')


@pytest.mark.parametrize('text', [
    'ソザンカのはしごを', 'ソザンカのはしごを組', 'ソザンカのはしごを紀', 'ソザンカのはしごを組み立てる'])
def test_long_jp_row_under_the_action_buttons_is_still_the_row(monkeypatch, text):
    # the row slides under the buttons at the right: OCR reads its first characters, with a stray one at times
    from module.base.words import is_row
    assert is_row(text, '搭建祖赞卡之梯')
    _rows(monkeypatch, text)
    assert runner.find_safe_interact_row(None, keywords=('搭建祖赞卡之梯',))[1] == text


def test_prefix_rows_never_match_other_words(monkeypatch):
    from module.base.words import is_row
    assert not is_row('調べる', '搭建祖赞卡之梯') and not is_row('ソザンカ', '搭建祖赞卡之梯')
    assert not is_row('ソザンカのはしごを組み立てるための材料', '搭建祖赞卡之梯')
    assert is_row('搭建祖赞卡之梯', '搭建祖赞卡之梯') and not is_row('搭建祖赞', '搭建祖赞卡之梯')


def test_push_row_in_jp(monkeypatch):
    _rows(monkeypatch, '押す')
    assert runner.find_safe_interact_row(None, keywords=('推动',)) == ('推动', '押す')


def test_a_jp_row_is_given_as_the_cn_word_it_is(monkeypatch):
    # the solvers compare rows with CN words (== / in): the JP row comes back as that word
    _rows(monkeypatch, '読む')
    assert runner.find_safe_interact_row(None, keywords=('阅读',))[0] == '阅读'
    _rows(monkeypatch, 'クロディーメを数える')
    assert runner.find_safe_interact_row(None, keywords=('数浮云',))[0] == '数浮云'
    _rows(monkeypatch, '花びらに触れる')
    assert runner.find_safe_interact_row(None, keywords=('触摸花瓣',))[0] == '触摸花瓣'
    _rows(monkeypatch, 'コンテンツ解放')
    assert runner.find_safe_interact_row(None, keywords=('开启玩法', 'コンテンツ解放'))[0] == '开启玩法'
    # a row that only holds a word stays as read
    _rows(monkeypatch, '器に隠れる・ウミィ')
    assert runner.find_safe_interact_row(None, keywords=('深藏器中',))[0] == '器に隠れる・ウミィ'


@pytest.mark.parametrize('down', (0, 200))
def test_the_drawer_header_goes_down_with_the_description(request, down):
    # 20042 on JP has eight lines of flight rules above it (12-31)
    from assets.explore.asset import MG_DRAWER_HEADER_JP
    from module.base.button import get_button
    from module.base.lang import set_game_lang
    request.addfinalizer(lambda: set_game_lang('cn'))
    set_game_lang('jp')
    button = get_button(MG_DRAWER_HEADER_JP)
    template = button.templates[0]
    frame = np.zeros((720, 1280, 3), np.uint8)
    x1, y1, x2, y2 = template.area
    frame[y1 + down:y2 + down, x1:x2] = template.image
    assert button.match(frame)
