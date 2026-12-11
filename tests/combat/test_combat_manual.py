from alasio.testing.screenshot import image

from tasks.combat.combat import Combat


def _combat():
    return Combat.__new__(Combat)


def test_second_manual_fight_stops_leaving_at_the_chest():
    combat = _combat()
    combat.combat_cleared_by_hand = True
    combat.combat_leave_at_chest = True
    combat.combat_manual_confirm()
    assert combat.combat_leave_at_chest is False


def test_first_manual_fight_still_leaves_at_the_chest():
    combat = _combat()
    combat.combat_cleared_by_hand = False
    combat.combat_leave_at_chest = True
    combat.combat_manual_confirm()
    assert combat.combat_leave_at_chest is True


class TestHudJP:
    @image('dungeon/jp_cleared_by_hand.webp')
    def test_hud_over_a_bright_background(self, main: Combat):
        # 挑戦目標 over the bright sky scored 0.83 (the other JP frames 0.9+): the HUD is still the HUD
        from module.base.lang import set_game_lang
        set_game_lang('jp')
        try:
            assert main.is_combat_executing()
        finally:
            set_game_lang('cn')
