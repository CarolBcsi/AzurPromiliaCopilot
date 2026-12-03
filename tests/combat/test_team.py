import pytest
from alasio.testing.screenshot import image
from alasio.testing.screenshot_device import ScreenshotNotProvided

from tasks.base.page import page_main
from tasks.combat.team import ACTIVE_BADGE, ACTIVE_DIGITS, CombatTeam


class TestTeam:
    @image('combat/team_s1_start.webp')
    def test_slot_3_on_field(self, main: CombatTeam):
        assert main.ui_page_appear(page_main)
        assert main.team_side_slots() == [1, 2]
        assert main.team_active_slot() == 3
        # The badge at the end of the HP bar agrees
        assert main._digit_read(ACTIVE_DIGITS, ACTIVE_BADGE) == 3

    @image('combat/team_s1_switch1.webp')
    def test_slot_1_on_field(self, main: CombatTeam):
        assert main.team_side_slots() == [2, 3]
        assert main.team_active_slot() == 1
        assert main._digit_read(ACTIVE_DIGITS, ACTIVE_BADGE) == 1
        # Already on the field, nothing to click
        assert main.team_active_set(1)
        assert not main.device.clicks

    @image('combat/team_t00.webp')
    def test_slot_1_on_field_grass(self, main: CombatTeam):
        # Another place and time of day, white rings around some badges
        assert main.team_side_slots() == [2, 3]
        assert main.team_active_slot() == 1

    @image('combat/team_s1_start.webp')
    def test_switch_taps_portrait(self, main: CombatTeam):
        # Slot 1 is the top portrait, the next screenshot would confirm the swap
        main.device.click_record_remove = lambda button: None
        with pytest.raises(ScreenshotNotProvided):
            main.team_active_set(1)
        assert str(main.device.clicks[-1]) == 'TEAM_SIDE_TOP'

    @image('combat/team_s1_start.webp')
    def test_switch_taps_bottom_portrait(self, main: CombatTeam):
        main.device.click_record_remove = lambda button: None
        with pytest.raises(ScreenshotNotProvided):
            main.team_active_set(2)
        assert str(main.device.clicks[-1]) == 'TEAM_SIDE_BOTTOM'


class TestSideHp:
    @image('combat/team_s1_start.webp')
    def test_side_hp(self, main: CombatTeam):
        # Slots 1 and 2 beside their portraits, 2 a little hurt
        top, bottom = main.team_side_hp()
        assert top == 1. and 0.9 < bottom < 0.97

    @image('combat/team_t00.webp')
    def test_swapped_out(self, main: CombatTeam):
        # Slot 2 just swapped out: greyed under a lock, its bar dark
        top, bottom = main.team_side_hp()
        assert top is None and bottom == 1.

    @image('combat/field_loot.webp')
    def test_after_elite(self, main: CombatTeam):
        top, bottom = main.team_side_hp()
        assert 0.85 < top < 0.93 and 0.5 < bottom < 0.58
