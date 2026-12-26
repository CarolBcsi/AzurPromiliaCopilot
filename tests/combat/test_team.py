import pytest
from alasio.base.image.imfile import image_load
from alasio.testing.screenshot import image
from alasio.testing.screenshot_device import ScreenshotDevice, ScreenshotNotProvided

from module.config.config import Config
from tasks.base.page import page_main
from tasks.combat.team import ACTIVE_BADGE, ACTIVE_DIGITS, CombatTeam
from tests.home.test_sale import collection
from tests.jp_util import jp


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

    @pytest.mark.usefixtures(jp.__name__)
    @pytest.mark.parametrize('file, sides, active', [
        # In a stage the badges stand a pixel higher than in the world, the 2 was read at 0.842 and 0.846: KiboSkill did
        # not see its third member on the field and cast with one kibo less a visit (JP, 12-26)
        ('dungeon/jp_cleared_by_hand', [2, 3], 1), ('combat/jp_auto_combo', [1, 3], 2),
        ('kibo_skill/jp_stage_kibo_ready', [1, 3], 2), ('abyss/jp_fight_hud', [2, 3], 1)])
    def test_sides_of_the_jp_client(self, file, sides, active):
        main = CombatTeam(Config('template'), device=ScreenshotDevice(image_load(collection(f'{file}.webp'))))
        assert main.team_side_slots() == sides
        assert main.team_active_slot() == active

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
