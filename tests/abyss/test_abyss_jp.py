from alasio.testing.screenshot import image

from module.base.lang import set_game_lang
from tasks.abyss.abyss import Abyss
from tasks.abyss.keywords import AbyssMode
from tasks.base.page import page_abyss

HIKYU = AbyssMode.find(2)


class TestAbyssJP:
    """The JP client: Unicode Roman numerals, IV read as V, three modes with 創流の円環 cleared"""

    @image('abyss/jp_modes.webp')
    def test_modes(self, main: Abyss):
        set_game_lang('jp')
        try:
            assert main.ui_get_current_page() == page_abyss
            label = main.abyss_mode_label(AbyssMode.find(1))
            assert label is not None and label.box[0] < 400
            assert main.abyss_mode_label(HIKYU) is not None
        finally:
            set_game_lang('cn')

    @image('abyss/jp_stages_mode2.webp')
    def test_cards_placed_by_the_unicode_numerals(self, main: Abyss):
        set_game_lang('jp')
        try:
            cards = main.abyss_cards(HIKYU)
            # I is open, II to IV locked; the V read from IV did not shift the cards
            assert cards[1].locked is False
            assert all(cards[i].locked for i in (2, 3, 4))
            assert 5 in cards
        finally:
            set_game_lang('cn')
