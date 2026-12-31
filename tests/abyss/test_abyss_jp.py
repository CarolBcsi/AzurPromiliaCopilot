import pytest
from alasio.testing.screenshot import image

from module.base.lang import set_game_lang
from assets.abyss.combat.asset import ABYSS_ROOM_CLEAR
from assets.base.popup.asset import POPUP_CANCEL
from tasks.abyss.abyss import OCR_ABYSS_CONFIRM_BODY, SAVE_PROGRESS_WORDS, Abyss, AbyssOverToday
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

    @image('abyss/jp_stages_scrolled_end.webp')
    def test_cards_of_the_list_scrolled_to_its_end(self, main: Abyss):
        # III to VII, Ⅶ is read as ⅤⅡ: the Ⅱ inside it must not place the cards
        set_game_lang('jp')
        try:
            cards = main.abyss_cards(HIKYU)
            assert {3, 4, 5, 6, 7} <= set(cards)
            assert all(cards[i].locked for i in (3, 4, 5, 6, 7))
            assert cards[7].label[0] > cards[3].label[0]
        finally:
            set_game_lang('cn')

    @pytest.mark.parametrize('art', (False, True))
    @image('abyss/jp_stages_mode2.webp')
    def test_numerals_read_from_the_big_glyph(self, main: Abyss, art):
        from module.ocr.ocr import Ocr
        from tasks.abyss.abyss import OCR_ABYSS_CARDS, card_numeral_glyph
        set_game_lang('jp')
        try:
            found = {}
            for result in Ocr(OCR_ABYSS_CARDS, name='AbyssCards').detect_and_ocr(main.device.image):
                if '円環' in result.ocr_text:
                    if art:
                        # The art of 創流 is white right below the glyph: I, II, IV and V were not read (12-31)
                        x, y = result.box[:2]
                        main.device.image[y - 262:y - 200, max(x, 0):x + 115] = 255
                    found[result.box[0]] = card_numeral_glyph(main.device.image, result.box)
            # I II III IV from the left, the fifth card is cut by the edge of the screen
            assert [found[x] for x in sorted(found)][:4] == [1, 2, 3, 4]
        finally:
            set_game_lang('cn')

    @image('abyss/jp_team_not_full.webp')
    def test_team_not_full_question_is_confirmed(self, main: Abyss):
        set_game_lang('jp')
        try:
            assert main.handle_combat_popup() is True
            assert [str(getattr(b, 'name', b)) for b in main.device.clicks] == ['POPUP_CONFIRM']
        finally:
            set_game_lang('cn')

    @image('abyss/jp_room_clear.webp')
    def test_room_clear_goes_on_to_the_next_room(self, main: Abyss):
        set_game_lang('jp')
        try:
            assert main.handle_combat_popup() is True
            assert [str(getattr(b, 'name', b)) for b in main.device.clicks] == ['ABYSS_ROOM_NEXT']
            # the same page matches without the JP language: the title is English
            set_game_lang('cn')
            assert main.appear(ABYSS_ROOM_CLEAR)
        finally:
            set_game_lang('cn')

    @image('abyss/jp_duel_defeat.webp')
    def test_duel_defeat_is_left_with_the_exit_button(self, main: Abyss):
        set_game_lang('jp')
        try:
            assert main.combat_execute_end() is False
        finally:
            set_game_lang('cn')

    @image('abyss/jp_save_progress.webp')
    def test_leaving_the_stage_keeps_its_progress(self, main: Abyss):
        set_game_lang('jp')
        try:
            assert main.appear(POPUP_CANCEL)
            text = OCR_ABYSS_CONFIRM_BODY.ocr_single_line(main.device.image)
            assert any(word in text for word in SAVE_PROGRESS_WORDS)
        finally:
            set_game_lang('cn')

    @image('abyss/jp_resume_prompt.webp')
    def test_stage_in_progress_is_resumed(self, main: Abyss, monkeypatch):
        set_game_lang('jp')
        try:
            monkeypatch.setattr(Abyss, 'abyss_tries_left', lambda self: 3)
            main.config.Abyss.Misses = ''
            assert main.handle_abyss_resume() is True
            assert [str(getattr(b, 'name', b)) for b in main.device.clicks] == ['ABYSS_SAVE_EXIT']
            assert main.abyss_resumed is True
            # 悠久の円環Ⅰ·第2室
            stage, room = main._abyss_saved
            assert (stage.id, room) == (20001, 1)
        finally:
            set_game_lang('cn')

    @image('abyss/jp_resume_prompt.webp')
    def test_stage_in_progress_after_a_loss_is_closed(self, main: Abyss, monkeypatch):
        set_game_lang('jp')
        try:
            monkeypatch.setattr(Abyss, 'abyss_tries_left', lambda self: 0)
            with pytest.raises(AbyssOverToday):
                main.handle_abyss_resume()
            assert [str(getattr(b, 'name', b)) for b in main.device.clicks] == ['ABYSS_DIALOG_CLOSE']
            assert main.abyss_resumed is False
        finally:
            set_game_lang('cn')

    @image('abyss/jp_modes.webp')
    def test_mode_page_is_not_a_resume_prompt(self, main: Abyss):
        set_game_lang('jp')
        try:
            assert main.handle_abyss_resume() is False
            assert main.device.clicks == []
        finally:
            set_game_lang('cn')


class TestAbyssCardsJP:
    @image('abyss/jp_stages_suliu_end.webp')
    def test_cards_with_a_glyph_misread(self, main: Abyss):
        # 創流の円環 III-VII, all three stars: a glyph at the edge read one off (origins -881, -383, -383, -380, -136,
        # JP 12-19) does not throw the cards away
        set_game_lang('jp')
        try:
            cards = main.abyss_cards(AbyssMode.find(1))
            assert set(cards) == {3, 4, 5, 6, 7}
            assert all(card.stars == 3 for card in cards.values())
        finally:
            set_game_lang('cn')
