from alasio.testing.screenshot import image
import numpy as np

from assets.kibo.catch.asset import STARLINK_SUCCESS

from tasks.base.page import page_get_pet, page_main, page_starlink
from tasks.kibo.catch import CardSlot, KiboCatchUI, boss_aim_sweep, card_family
from tasks.kibo.keywords import KiboSpecies

# The cards of the account the screenshots were taken on, weakest first:
# 奇特 (green) 73, 珍贵 (blue) 7, 出众 (blue, framed) 10, purple 4, gold 5
COLUMN = [('green', 73), ('blue', 7), ('blue', 10), ('purple', 4), ('gold', 5)]


def column(main):
    slots = main.starlink_cards()
    return [(slot.family, slot.count) for slot in slots], [slot.index for slot in slots if slot.selected]


class TestStarlinkMode:
    @image('kibo/starlink_day.webp')
    def test_day(self, main: KiboCatchUI):
        assert main.is_in_starlink()
        assert not main.is_in_main()
        assert main.ui_get_current_page() == page_starlink
        assert not main.is_target_locked()
        assert main.starlink_rate() == 0
        assert column(main) == (COLUMN, [0])

    @image('kibo/starlink_night.webp')
    def test_night(self, main: KiboCatchUI):
        assert main.is_in_starlink()
        assert main.ui_get_current_page() == page_starlink
        assert not main.is_target_locked()
        assert column(main) == (COLUMN, [0])

    @image('kibo/starlink_card2.webp')
    def test_second_card_selected(self, main: KiboCatchUI):
        # The selected card is drawn bigger, the cards before it move up
        assert main.is_in_starlink()
        assert column(main) == (COLUMN, [1])

    @image('kibo/starlink_bright.webp')
    def test_bright_scene(self, main: KiboCatchUI):
        # The white fur of the mount behind the translucent buttons: the card column tells
        assert main.is_in_starlink()
        assert main.ui_get_current_page() == page_starlink
        assert main.handle_starlink_exit()
        assert [button.name for button in main.device.clicks] == ['STARLINK_EXIT']

    @image('kibo/starlink_mounted.webp')
    def test_mounted(self, main: KiboCatchUI):
        # Riding a mount the throw button sits further left, a kibo is near the crosshair
        assert main.is_in_starlink()
        assert main.ui_get_current_page() == page_starlink
        assert column(main) == ([('green', 73), ('blue', 7), ('blue', 10), ('purple', 4), ('gold', 5)], [0])

    @image('kibo/world_catch_notice.webp')
    def test_catch_notice(self, main: KiboCatchUI):
        # A kibo of a species caught before: no showcase, the notice on the world HUD
        assert main.is_in_main()
        assert main.handle_catch_notice()
        assert main.caught_kibo == KiboSpecies.find('嘟噜')

    @image('kibo/world_after_catch.webp')
    def test_world(self, main: KiboCatchUI):
        # The world HUD after a catch, with the 新发现 notice of the new species
        assert not main.is_in_starlink()
        assert main.is_in_main()
        assert main.ui_get_current_page() == page_main


class TestTarget:
    @image('kibo/starlink_locked_day.webp')
    def test_locked(self, main: KiboCatchUI):
        assert main.is_target_locked()
        assert main.is_target_aimed()
        assert main.starlink_rate() == 100

    @image('kibo/starlink_locked_held.webp')
    def test_locked_aiming(self, main: KiboCatchUI):
        # While the throw button is held its glyph follows the finger, the column stays
        assert main.is_in_starlink()
        assert main.is_target_locked()
        assert main.is_target_aimed()
        assert main.starlink_rate() == 100
        assert column(main) == (COLUMN, [0])

    @image('kibo/starlink_selected_progress.webp')
    def test_selected_progress_row(self, main: KiboCatchUI):
        # Night, a species caught before: the orange 奇波星结进度 row 5/5 pushes the bonus rows down
        assert main.is_in_starlink()
        assert main.is_target_locked()
        assert main.is_target_aimed()
        assert main.starlink_rate() == 64.2

    @image('kibo/starlink_lock_fading.webp')
    def test_fading(self, main: KiboCatchUI):
        # The crosshair left the kibo (behind a tree), the rate fades to grey: no throw here
        assert not main.is_target_locked()
        assert not main.is_target_aimed()
        assert main.starlink_rate() == 0


class TestCardChoice:
    @image('kibo/starlink_day.webp')
    def test_cheapest(self, main: KiboCatchUI):
        slots = main.starlink_cards()
        assert main.card_choose(slots).index == 0
        assert main.card_choose(slots, reserve=72).index == 0
        # 73 green cards kept, the next card above the reserve is the weakest blue one
        assert main.card_choose(slots, reserve=73) is None
        assert main.card_choose(slots, reserve=6).index == 0

    @image('kibo/starlink_day.webp')
    def test_family(self, main: KiboCatchUI):
        slots = main.starlink_cards()
        assert main.card_choose(slots, card='blue').index == 1
        assert main.card_choose(slots, card='blue', reserve=7).index == 2
        assert main.card_choose(slots, card='gold').index == 4
        assert main.card_choose(slots, card='gold', reserve=5) is None
        assert main.card_choose(slots, card='white') is None

    @image('kibo/starlink_day.webp')
    def test_boss_choice_and_chromatic_excluded(self, main: KiboCatchUI):
        slots = main.starlink_cards()
        # 'boss' chooses purple before gold
        assert main.card_choose(slots, card='boss', reserve=3).family == 'purple'
        # When purple hits reserve=4, falls back to gold (count=5 > 4)
        assert main.card_choose(slots, card='boss', reserve=4).family == 'gold'
        # Both purple (4) and gold (5) <= reserve=5 -> None
        assert main.card_choose(slots, card='boss', reserve=5) is None

        # Chromatic (`1000091`) and unknown slots must NEVER be chosen by any mode
        chromatic = CardSlot(index=9, family='chromatic', count=99, selected=False, button=None)
        unknown = CardSlot(index=10, family='', count=99, selected=False, button=None)
        assert main.card_choose([chromatic, unknown], card='cheapest', reserve=0) is None
        assert main.card_choose([chromatic, unknown], card='boss', reserve=0) is None
        assert main.card_choose([chromatic, unknown], card=('purple', 'gold'), reserve=0) is None

    def test_card_family_detects_chromatic_pastel(self):
        # Simulate 1000091 幻彩的星结卡 pastel highlight pixels (magenta/cyan/gold/blue blend)
        img = np.zeros((100, 100, 3), dtype=np.uint8)
        img[:, :] = (110, 140, 220)       # Base cyan-blue hue ~105
        img[:35, :] = (240, 175, 225)     # Pastel pink highlight
        img[35:65, :] = (235, 215, 160)   # Pale gold highlight
        assert card_family(img, (10, 10, 90, 90)) == 'chromatic'


class TestGetPet:
    @image('kibo/get_pet.webp')
    def test_get_pet(self, main: KiboCatchUI):
        assert main.is_get_pet()
        assert not main.is_in_starlink()
        assert main.ui_get_current_page() == page_get_pet
        assert main.handle_get_pet()
        assert main.caught_kibo == KiboSpecies.find('嘟噜')
        assert [button.name for button in main.device.clicks] == ['GET_PET_CLOSE']


class TestSuccess:
    @image('kibo/world_starlink_success.webp')
    def test_banner(self, main: KiboCatchUI):
        # Riding a mount, a kibo caught before: the StarLink banner on the world HUD, no showcase follows
        assert main.appear(STARLINK_SUCCESS)
        assert main.is_in_main()
        assert not main.is_in_starlink()

    @image('kibo/starlink_locked_day.webp')
    def test_no_banner(self, main: KiboCatchUI):
        assert not main.appear(STARLINK_SUCCESS)


class TestSweep:
    def test_one_stroke(self):
        from tasks.kibo.catch import aim_sweep
        points = list(aim_sweep())
        # From straight ahead to the right, across to the left a row lower, back to the middle
        assert points[0] == (0, 0)
        assert max(p[0] for p in points) == 210 and min(p[0] for p in points) == -300
        assert {p[1] for p in points} == {0, 24}
        assert points[-1] == (0, 0)
        steps = [abs(b[0] - a[0]) + abs(b[1] - a[1]) for a, b in zip(points, points[1:])]
        assert max(steps) <= 32

    def test_boss_aim_sweep(self):
        points = list(boss_aim_sweep())
        assert points[0] == (0, -18)
        assert max(p[0] for p in points) <= 210 and min(p[0] for p in points) >= -300
        assert {p[1] for p in points} == {-18, 0, 24}
        assert 12 < len(points) <= 45
