import pytest
from alasio.testing.screenshot import image

from assets.home.hatch.asset import HATCH_CANCEL, HATCH_CHECK, HATCH_IDLE, HATCH_START
from module.base.lang import set_game_lang
from module.base.words import has_word
from tasks.base.page import page_home_hatch
from tasks.home.hatch import HomeHatch, egg_candidates, nest_place
from tasks.home.home import HomeHatchTask


@pytest.fixture(autouse=True)
def jp():
    set_game_lang('jp')
    yield
    set_game_lang('cn')


class TestHatchJP:
    @image('home/jp_hatch_idle.webp')
    def test_idle_hatchery(self, main: HomeHatchTask):
        assert main.appear(HATCH_CHECK) is True
        assert main.appear(HATCH_START) is True
        assert main.ui_page_appear(page_home_hatch) is True
        assert len(main.match_multi(HATCH_IDLE, search=None)) == 4

    @image('home/jp_hatch_slotted.webp')
    def test_slotted_egg_shows_the_cancel_button(self, main: HomeHatchTask):
        # 孵化キャンセル must never be read as 孵化開始: a tap on it asks to cancel the egg
        assert main.appear(HATCH_CHECK) is True
        assert main.appear(HATCH_START) is False
        assert len(main.match_multi(HATCH_IDLE, search=None)) == 1
        assert main.appear(HATCH_CANCEL) is True

    @image('home/jp_hatch_slotted.webp')
    def test_golden_eggs_are_free(self, main: HomeHatchTask):
        # the bottom of a golden egg has the orange of the 待機列に pill: those eggs never came up (JP, and two on CN)
        assert [nest_place(nest.area) for nest in main.hatch_free_eggs()] == list(range(3, 25))

    @image('home/jp_hatch_nokibo.webp')
    def test_hatchery_without_kibo(self, main: HomeHatchTask):
        assert main.appear(HATCH_CHECK) is True
        assert main.appear(HATCH_START) is True

    @image('home/jp_hatch_confirm.webp')
    def test_confirm_dialog_text_is_two_lines(self, main: HomeHatchTask):
        from tasks.home.hatch import OCR_POPUP_TEXT
        text = ''.join(r.ocr_text for r in OCR_POPUP_TEXT.detect_and_ocr(main.device.image))
        assert '孵化' in text and has_word(text, '本次孵') and has_word(text, '消耗')
        assert not has_word(text, '用尽')

    @image('home/jp_hatch_popup_cards_out.webp')
    def test_cards_out(self, main: HomeHatchTask):
        # 選択していたステラカードはゲーム内ですべて消費されました。… キャンセル / 調整へ (JP 12-18, was taken for
        # the cost dialog and its 確認 never came)
        main.hatch_cards_out = False
        assert main.handle_hatch_popup()
        assert str(main.device.clicks[-1]) == 'POPUP_ADJUST'

    @image('home/jp_hatch_cards.webp')
    def test_card_chooser(self, main: HomeHatchTask):
        # 使用するステラカードを選択 with 特殊なステラカード selected: its name is longer than the read (JP 12-18,
        # the tile was tapped over and over)
        from assets.home.hatch.asset import HATCH_CARDS_CHECK, HATCH_CARDS_USE
        from module.ocr.keyword import normalize
        from tasks.home.hatch import OCR_CARD_NAME
        from tasks.kibo.card import CARDS
        assert main.appear(HATCH_CARDS_CHECK) and main.appear(HATCH_CARDS_USE)
        name = normalize(OCR_CARD_NAME.ocr_single_line(main.device.image))
        assert normalize(CARDS[1].jp)[:5] in name
        assert normalize(CARDS[0].jp)[:5] not in name


def test_cut_egg_labels_name_every_language():
    # the grid cuts a long name to five characters (普通のキボ…), the JP label is every egg that starts with it
    names = {egg.cn for egg in egg_candidates('普通のキボ…')}
    assert {'普通奇波蛋·火', '普通奇波蛋·水'} <= names
    assert [egg.cn for egg in egg_candidates('ホークルの…')] == ['柔风鹰蛋']
    assert 'HomeHatch' in HomeHatch.__name__


class TestHatchReadyJP:
    @image('home/jp_hatch_ready.webp')
    def test_four_rows_ready_and_the_collect_button(self, main: HomeHatchTask):
        from assets.home.hatch.asset import HATCH_COLLECT, HATCH_READY
        assert len(main.match_multi(HATCH_READY, search=None)) == 4
        assert main.appear(HATCH_COLLECT) is True
        assert main.appear(HATCH_START) is False
