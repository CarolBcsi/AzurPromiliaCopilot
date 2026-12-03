"""
The homestead scene (家园): the 3D homestead itself, where the fields and the buildings stand and 栗栗花 sells seeds.

It is entered with the house icon at the top left of the world HUD (or 家园 of the main menu) and 是否要进入家园？, and
left with the same icon and 是否要离开家园？. Its HUD is the world HUD (page_main) with the level banner
「36 星临者的家园」. Nothing fights there and its HUD has no HP bar, so walks run without the fight check; the big map
has no texture of it, a lost position is not looked up there. A scene chore always leaves the scene again: the
other tasks start from page_main in the open world.

Buildable areas (可建造区域) light up when the character walks in. Inside one:
- 耕作模式, the pill above the skill buttons: the hoe 开垦 cultivates a field where the character stands, the soil
  cards at the bottom count 旱田 / 良田 placed of the caps of the home level (24/44, 0/20). It costs nothing; with
  吸附对齐 on the fields snap to the grid next to each other. Walking out of the area ends the mode. The farm kibo
  sow a new field at once.
- the 快捷栏 (shortcut bar) holds the buildings crafted at the 工作台; a tap starts 建造模式 with the building on the
  character, ✓ places it where it fits (the status line reads 建筑重合 / 离开建设区域 / 超出放置区域 when it does not).
Outside the areas lies land of the next expansion: 「家园扩建等级2级后解锁」, opened by the 家园扩建 quests of 栗栗花.
"""
import re
import time

from alasio.logger import logger

from assets.base.page.asset import MENU_CLOSE
from assets.base.popup.asset import POPUP_CONFIRM
from assets.home.scene.asset import (
    BUILD_CHECK, BUILD_CONFIRM, EXPAND_SUBMIT, FARM_GUIDE_CLOSE, FARM_MODE_ENTER, FARM_MODE_EXIT, FARM_SNAP_OFF,
    FARM_SNAP_ON, RARE_BUY, RARE_COIN, SCENE_CHECK, SEED_SHOP_CHECK)
from module.base.button import ClickButton
from module.ocr.ocr import Digit, DigitCounter, Ocr
from tasks.base.page import page_home, page_home_rare_shop, page_main
from tasks.home.base import HomeUI
from tasks.map.keywords import MapPlane
from tasks.map.world.world import World

SCENE_PLANE = 701001
# 栗栗花 by the spawn (world_markers 701301), her talk menu: 家园扩建, 栗栗花小铺, 栗栗花
SEED_SHOP_SPOT = (-69.33, -2.98)
OCR_TALK_MENU = Ocr((735, 295, 1030, 440), name='OCR_TALK_MENU')
# Where the scene starts after entering it, at the junction of the paths by 栗栗花
SCENE_SPAWN = (-66.6, -1.2)
# The house icon at the top left of the HUD: enters the homestead from the world, leaves it in the homestead
SCENE_TOGGLE = ClickButton((195, 160, 230, 195), name='SCENE_TOGGLE')
OCR_SCENE_DIALOG = Ocr((440, 335, 840, 380), name='OCR_SCENE_DIALOG')
# 耕作模式: the soil cards "24/44" (旱田) and "0/20" (良田), the hoe, the 复原 button is never used
OCR_FIELD_DRY = DigitCounter((556, 680, 630, 702), name='OCR_FIELD_DRY')
OCR_FIELD_GOOD = DigitCounter((644, 680, 716, 702), name='OCR_FIELD_GOOD')
FIELD_CARD_DRY = ClickButton((556, 622, 630, 700), name='FIELD_CARD_DRY')
FIELD_CARD_GOOD = ClickButton((644, 622, 718, 700), name='FIELD_CARD_GOOD')
FIELD_HOE = ClickButton((1020, 495, 1095, 570), name='FIELD_HOE')
# Joystick steps of the farm mode, relative to the camera: about half a field each
FIELD_STEPS = {'right': (370, 520), 'left': (230, 520), 'down': (300, 590), 'up': (300, 450)}
FIELD_STEP_MS = 450


class HomeScene(World, HomeUI):
    """
    Pages:
        the homestead scene is page_main with SCENE_CHECK
    """

    def is_in_scene(self):
        return self.is_in_main() and self.appear(SCENE_CHECK)

    """
    No fights and no big map in the homestead
    """

    def hp_ratio(self):
        if self.appear(SCENE_CHECK):
            return 1.
        return super().hp_ratio()

    def is_field_combat(self):
        if self.appear(SCENE_CHECK):
            return False
        return super().is_field_combat()

    def world_relocate(self):
        if self.minimap.plane == SCENE_PLANE or self.is_in_scene():
            logger.warning('Position lost in the homestead, it has no big map to look it up')
            return False
        return super().world_relocate()

    def world_position(self):
        self.ui_goto_main()
        if self.minimap.plane == SCENE_PLANE or self.is_in_scene():
            # the homestead has no big map: the minimap only, searched on the whole plane if it was not set
            if self.minimap.plane != SCENE_PLANE:
                self.map_init(SCENE_PLANE)
            return self.world_locate(timeout=8)
        return super().world_position()

    def teleport_nearest(self, plane, position):
        # no teleports in the homestead
        if MapPlane.find(plane).id == SCENE_PLANE:
            return None
        return super().teleport_nearest(plane, position)

    """
    Entering and leaving
    """

    def scene_dialog(self, word):
        """
        Returns:
            bool: If the dialog 是否要进入家园？ / 是否要离开家园？ asks for `word` ('进入' or '离开')
        """
        return self.appear(POPUP_CONFIRM) and word in OCR_SCENE_DIALOG.ocr_single_line(self.device.image)

    def scene_enter(self):
        """
        Pages:
            in: Any
            out: page_main in the homestead scene, the tracker on its map
        """
        logger.hr('Scene enter', level=2)
        self.ui_ensure(page_main)
        # the scene loads for 10-15 s after the confirm
        for _ in self.loop(skip_first=False, timeout=90):
            if self.is_in_scene():
                break
            if self.scene_dialog('进入'):
                self.appear_then_click(POPUP_CONFIRM, interval=3)
                continue
            if self.is_in_main():
                if self.get_interval_timer(SCENE_TOGGLE, interval=5).reached():
                    self.device.click(SCENE_TOGGLE)
                    self.get_interval_timer(SCENE_TOGGLE, interval=5).reset()
                continue
            # the loading screen
            self.device.stuck_record_clear()
            self.ui_additional()
        # settle on the spawn
        for _ in self.loop(skip_first=False, timeout=2):
            pass
        self.map_init(SCENE_PLANE, position=SCENE_SPAWN, radius=30)

    def scene_leave(self):
        """
        Pages:
            in: the homestead scene, or already out of it
            out: page_main in the open world
        """
        logger.hr('Scene leave', level=2)
        for _ in self.loop(skip_first=False, timeout=90):
            if self.is_in_main() and not self.appear(SCENE_CHECK):
                break
            if self.scene_dialog('离开'):
                self.appear_then_click(POPUP_CONFIRM, interval=3)
                continue
            if self.is_in_scene():
                if self.get_interval_timer(SCENE_TOGGLE, interval=5).reached():
                    self.device.click(SCENE_TOGGLE)
                    self.get_interval_timer(SCENE_TOGGLE, interval=5).reset()
                continue
            self.device.stuck_record_clear()
            if self.ui_additional():
                continue
            if self.appear_then_click(FARM_MODE_EXIT, interval=3):
                continue
            # a shop of the scene left open, 栗栗花小铺
            if self.appear(SEED_SHOP_CHECK) and self.appear_then_click(MENU_CLOSE, interval=3):
                continue
            if self.appear(BUILD_CHECK) and self.appear_then_click(BUILD_CANCEL, interval=3):
                continue
        self.minimap.plane = None

    """
    耕作模式
    """

    def farm_mode_enter(self):
        """
        Returns:
            bool: If in 耕作模式, False outside a buildable area

        Pages:
            in: the homestead scene, in a buildable area
            out: 耕作模式, 吸附对齐 on
        """
        for _ in self.loop(skip_first=False, timeout=10):
            if self.appear(FARM_MODE_EXIT):
                break
            # the guide pages of the first time
            if self.appear_then_click(FARM_GUIDE_CLOSE, interval=2):
                continue
            if self.appear_then_click(FARM_MODE_ENTER, interval=3):
                continue
        else:
            logger.warning('No 耕作模式 here, not in a buildable area')
            return False
        for _ in self.loop(skip_first=False, timeout=5):
            if self.appear(FARM_SNAP_ON):
                break
            if self.appear_then_click(FARM_SNAP_OFF, interval=2):
                continue
        return True

    def farm_mode_exit(self):
        for _ in self.loop(skip_first=False, timeout=10):
            if not self.appear(FARM_MODE_EXIT):
                break
            if self.appear_then_click(FARM_MODE_EXIT, interval=3):
                continue

    def field_counts(self):
        """
        Returns:
            tuple[tuple[int, int], tuple[int, int]]: (placed, cap) of 旱田 and of 良田, (0, 0) when unreadable

        Pages:
            in: 耕作模式
        """
        dry, _, dry_cap = OCR_FIELD_DRY.ocr_single_line(self.device.image)
        good, _, good_cap = OCR_FIELD_GOOD.ocr_single_line(self.device.image)
        return (dry, dry_cap), (good, good_cap)

    def field_step(self, direction):
        x, y = FIELD_STEPS[direction]
        self.device.adb_shell(f'input swipe 300 520 {x} {y} {FIELD_STEP_MS}')
        for _ in self.loop(skip_first=False, timeout=1):
            pass

    def field_cultivate(self, good):
        """
        Cultivate a field where the character stands.

        Args:
            good (bool): 良田, else 旱田

        Returns:
            bool | None: If a field was made, None if the farm mode ended (the character left the area)
        """
        self.device.screenshot()
        if not self.appear(FARM_MODE_EXIT):
            return None
        before = self.field_counts()[1 if good else 0][0]
        self.device.click_record_clear()
        self.device.click(FIELD_HOE)
        # the character digs for about 2 s
        for _ in self.loop(skip_first=False, timeout=2.2):
            pass
        if not self.appear(FARM_MODE_EXIT):
            return None
        return self.field_counts()[1 if good else 0][0] > before

    def field_row(self, good, count, direction, first=False):
        """
        Make fields stepping one way; a field taken or the edge of the area makes a step fail, three failures in a row
        end the row.

        Returns:
            int | None: Fields made, None if the farm mode ended
        """
        made = 0
        misses = 0
        if first:
            result = self.field_cultivate(good)
            if result is None:
                return None
            made += int(result)
        while made < count and misses < 3:
            self.field_step(direction)
            result = self.field_cultivate(good)
            if result is None:
                return None
            if result:
                made += 1
                misses = 0
            else:
                misses += 1
        return made

    def field_fill(self, good, count, width=6):
        """
        Cultivate up to `count` fields in snake rows from where the character stands: a row to the right, a step
        down, a row to the left ...

        Returns:
            int: Fields made

        Pages:
            in: 耕作模式
            out: 耕作模式, or the scene if the character left the area
        """
        card = FIELD_CARD_GOOD if good else FIELD_CARD_DRY
        self.device.click(card)
        time.sleep(0.5)
        made = 0
        rows = [('right', True), ('down', False), ('left', False), ('down', False)]
        index = 0
        stale = 0
        while made < count and stale < 2:
            direction, first = rows[index % len(rows)]
            want = 1 if direction == 'down' else width
            result = self.field_row(good, min(want, count - made), direction, first=first and index == 0)
            if result is None:
                logger.info('Out of the buildable area')
                break
            made += result
            stale = stale + 1 if not result else 0
            index += 1
        logger.attr('FieldsMade', f'{made} {"良田" if good else "旱田"}')
        return made


# Where the field rows of this homestead start: the edge of the buildable area north-east of the spawn
FIELD_SPOT = (-57.6, 8.7)
# The cells of the 快捷栏 in a buildable area, the count of the building in each under its picture. A cell emptied by
# a placement stays empty, the others do not move up
SHORTCUT_X = (442, 521, 600, 679, 758, 837)
SHORTCUT_SLOT = ClickButton((410, 602, 476, 676), name='SHORTCUT_SLOT')
OCR_SHORTCUT_COUNT = Digit((410, 656, 476, 680), name='OCR_SHORTCUT_COUNT')


def shortcut_cell(index):
    x = SHORTCUT_X[index]
    return ClickButton((x - 32, 602, x + 32, 676), name=f'SHORTCUT_{index}')
# 建造模式: its X, the status line (建筑重合 / 离开建设区域 / 超出放置区域 while it does not fit)
BUILD_CANCEL = ClickButton((980, 380, 1026, 426), name='BUILD_CANCEL')
OCR_BUILD_STATUS = Ocr((360, 82, 930, 108), name='OCR_BUILD_STATUS')
# Where the buildings go: free ground of the buildable area north-east of the spawn (the 锻造铺 stood at its far
# side on 2026-12-03), searched outwards in steps of the joystick
BUILD_SPOT = (-41.2, 9.7)
BUILD_SEARCH = ('down', 'down', 'left', 'left', 'up', 'up', 'up', 'right', 'right', 'right', 'right', 'down',
                'down', 'down', 'down')
# Where field rows are tried, in order: the block of 2026-12-03 north-east of the spawn, then the far side of that
# area where the expansion of 家园扩建·一 opened ground
FIELD_SPOTS = (FIELD_SPOT, BUILD_SPOT)
# Where buildings are tried, in order: the four quarters of the homestead framed by its paths (north-east, the one of
# the fields first), the middle of each; a quarter not opened yet shows no 耕作模式 and is passed
BUILD_SPOTS = ((-36.8, 25.5), (-18.2, 25.5), (-8.0, 20.0), (-8.0, 35.0), (-36.8, -23.2), (42.2, 25.5),
               (42.2, -23.2), BUILD_SPOT)


class HomeBuild(HomeScene):
    def build_fields(self):
        """
        Cultivate the fields the caps of the home level allow and the hub counts as 未开垦, 旱田 first, and place the
        buildings crafted at the 工作台 that wait in the 快捷栏 (HomeBuild.Waiting). A try that finds no free land
        waits for the next home level (the land of the next expansion is locked).

        Returns:
            int: Fields and buildings placed

        Pages:
            in: Any
            out: page_main in the open world
        """
        conf = self.config.HomeBuild
        unplaced = self.hub_chips.get('plots', 0)
        level = self.config.HomeLevel.Value
        fields = unplaced > 0 and not (conf.NoLandLevel and conf.NoLandLevel == level)
        if unplaced > 0 and not fields:
            logger.info(f'{unplaced} fields to place, no free land found at home level {level}')
        if not fields and not conf.Waiting:
            return 0
        logger.hr('Build homestead', level=1)
        made = 0
        self.scene_enter()
        if fields:
            # the free ground of the areas, one after the other while fields are left to place
            for spot in FIELD_SPOTS:
                if not self.world_goto(SCENE_PLANE, spot, threshold=2) or not self.farm_mode_enter():
                    continue
                (dry, dry_cap), (good, good_cap) = self.field_counts()
                logger.attr('Fields', f'旱田 {dry}/{dry_cap}, 良田 {good}/{good_cap}')
                if dry < dry_cap:
                    made += self.field_fill(good=False, count=dry_cap - dry)
                if good < good_cap and self.appear(FARM_MODE_EXIT):
                    made += self.field_fill(good=True, count=good_cap - good)
                self.farm_mode_exit()
                if made >= unplaced:
                    break
            conf.NoLandLevel = 0 if made else level
        logger.attr('FieldsPlaced', made)
        if conf.Waiting:
            placed = self.build_buildings()
            # what did not fit waits for land
            conf.Waiting = 0 if placed else conf.Waiting
            made += placed
        self.scene_leave()
        return made

    def build_shortcut_count(self):
        """
        Returns:
            int: Buildings in the 快捷栏, 0 when it is empty

        Pages:
            in: the homestead scene, in a buildable area
        """
        return sum(self.build_shortcut_cells().values())

    def build_shortcut_cells(self):
        """
        Returns:
            dict[int, int]: Cell index -> buildings in it, of the cells that hold some
        """
        out = {}
        for index, x in enumerate(SHORTCUT_X):
            count = Digit((x - 32, 656, x + 32, 680), name='OCR_SHORTCUT_COUNT').ocr_single_line(self.device.image)
            if count > 0:
                out[index] = count
        return out

    def build_place_one(self, cell=0):
        """
        Put the building of a cell of the 快捷栏 where it fits, searching around the character.

        Returns:
            bool: If placed

        Pages:
            in: the homestead scene, in a buildable area, a building in the shortcut bar
            out: the homestead scene
        """
        slot = shortcut_cell(cell)
        for _ in self.loop(skip_first=False, timeout=6):
            if self.appear(BUILD_CHECK):
                break
            if self.get_interval_timer(slot, interval=2).reached():
                self.device.click(slot)
                self.get_interval_timer(slot, interval=2).reset()
        else:
            logger.warning('建造模式 did not open')
            return False
        placed = False
        for direction in (None,) + BUILD_SEARCH:
            if direction is not None:
                self.field_step(direction)
                self.device.screenshot()
            if self.appear(BUILD_CONFIRM):
                logger.info('The building fits here, place it')
                self.device.click(BUILD_CONFIRM)
                for _ in self.loop(skip_first=False, timeout=6):
                    if not self.appear(BUILD_CHECK):
                        placed = True
                        break
                break
            logger.info(f'No fit: {OCR_BUILD_STATUS.ocr_single_line(self.device.image)}')
        if not placed:
            logger.warning('No free spot fits the building')
            for _ in self.loop(skip_first=False, timeout=6):
                if not self.appear(BUILD_CHECK):
                    break
                if self.get_interval_timer(BUILD_CANCEL, interval=2).reached():
                    self.device.click(BUILD_CANCEL)
                    self.get_interval_timer(BUILD_CANCEL, interval=2).reset()
        return placed

    def build_buildings(self):
        """
        Place the buildings crafted at the 工作台 that wait in the 快捷栏, on free ground. Nothing placed is moved.

        Returns:
            int: Buildings placed

        Pages:
            in: the homestead scene
            out: the homestead scene
        """
        placed = 0
        for spot in BUILD_SPOTS:
            if not self.world_goto(SCENE_PLANE, spot, threshold=2):
                continue
            for _ in self.loop(skip_first=False, timeout=1.5):
                pass
            if not self.appear(FARM_MODE_ENTER):
                logger.info(f'{spot} is no buildable area')
                continue
            for _ in range(6):
                self.device.screenshot()
                cells = self.build_shortcut_cells()
                if not cells:
                    break
                if not self.build_place_one(min(cells)):
                    break
                placed += 1
                # the next one goes beside it: a few steps away from the new building
                for direction in ('down', 'down', 'down', 'left', 'left'):
                    self.field_step(direction)
            self.device.screenshot()
            if not self.build_shortcut_count():
                break
        logger.attr('BuildingsPlaced', placed)
        return placed


# 家园扩建·一: the permit 家园扩建许可 of 闪亮奇珍 (珍品道具, 100000 闪亮的硬币, 星识等级 25), handed in to 栗栗花
PERMIT = '家园扩建许可'
PERMIT_PRICE = 100000
# Coins that stay after buying the permit (coordinator, 2026-12-03)
PERMIT_RESERVE = 50000
RARE_TAB_ITEMS = ClickButton((80, 430, 146, 500), name='RARE_TAB_ITEMS')
OCR_RARE_GRID = Ocr((195, 120, 1215, 610), name='OCR_RARE_GRID')
OCR_RARE_COINS = Digit((1090, 25, 1185, 52), name='OCR_RARE_COINS')
OCR_RARE_CARD_TITLE = Ocr((265, 200, 560, 236), name='OCR_RARE_CARD_TITLE')
OCR_RARE_PRICE = Ocr((735, 463, 800, 488), name='OCR_RARE_PRICE')
TALK_EXPAND = '家园扩建'


def parse_wan(text):
    """
    Returns:
        int: "10万" -> 100000, "5000" -> 5000, 0 when unreadable
    """
    text = text.replace(' ', '')
    res = re.search(r'(\d+(?:\.\d+)?)(万?)', text)
    if not res:
        return 0
    value = float(res.group(1))
    return int(value * 10000) if res.group(2) else int(value)


class HomeExpand(HomeBuild):
    def expand_buy_permit(self):
        """
        Buy the 家园扩建许可 at 闪亮奇珍 if it is unlocked and the coins stay above the reserve.

        Returns:
            str: 'bought', 'owned' (sold out: bought before), 'locked' (星识等级 too low), 'coins', 'failed'

        Pages:
            in: Any
            out: page_home
        """
        logger.hr('Expand: permit', level=2)
        self.ui_ensure(page_home_rare_shop)
        self.device.click(RARE_TAB_ITEMS)
        for _ in self.loop(skip_first=False, timeout=2):
            pass
        card = None
        state = 'failed'
        for result in OCR_RARE_GRID.detect_and_ocr(self.device.image):
            if PERMIT in result.ocr_text:
                x1, y1, x2, y2 = result.box
                card = ClickButton((x1 - 40, y1 - 110, x2 + 20, y1 - 10), name='PERMIT_CARD')
                # the state of the card: 已售罄 or the lock of the level over its picture, else its price
                below = [r.ocr_text for r in Ocr((x1 - 60, y1 - 100, x2 + 40, y2 + 45), name='OCR_PERMIT_CARD')
                         .detect_and_ocr(self.device.image)]
                below += [r.ocr_text for r in Ocr((x1 - 20, y1 - 75, x2 + 20, y1 - 45), name='OCR_PERMIT_STATE')
                          .detect_and_ocr(self.device.image)]
                if any('售罄' in t for t in below):
                    state = 'owned'
                elif any('解锁' in t for t in below):
                    state = 'locked'
                else:
                    state = 'open'
                break
        if card is None:
            logger.warning(f'No {PERMIT} in 闪亮奇珍')
            state = 'failed'
        elif state == 'open':
            state = self.expand_buy_card(card)
        logger.attr('Permit', state)
        self.ui_ensure(page_home)
        return state

    def expand_buy_card(self, card):
        for _ in self.loop(skip_first=False, timeout=6):
            if PERMIT in OCR_RARE_CARD_TITLE.ocr_single_line(self.device.image):
                break
            if self.get_interval_timer(card, interval=2).reached():
                self.device.click(card)
                self.get_interval_timer(card, interval=2).reset()
        else:
            return 'failed'
        for _ in self.loop(skip_first=False, timeout=1):
            pass
        image = self.device.image
        price = parse_wan(OCR_RARE_PRICE.ocr_single_line(image))
        coins = OCR_RARE_COINS.ocr_single_line(image)
        if coins <= 0:
            # 49.6万 on the bar: read the dashboard record instead
            coins = self.config.HomeCoin.Value
        if not self.appear(RARE_COIN) or price != PERMIT_PRICE:
            logger.warning(f'{PERMIT}: price {price} not 闪亮的硬币 {PERMIT_PRICE}, buy nothing')
            return 'failed'
        if coins - price < max(PERMIT_RESERVE, self.config.HomeFarm.CoinReserve):
            logger.info(f'Coins {coins} - {price} would go below the reserve')
            return 'coins'
        logger.info(f'Buy {PERMIT} for {price} 闪亮的硬币')
        for _ in self.loop(skip_first=False, timeout=10):
            if self.handle_reward():
                return 'bought'
            if self.appear_then_click(RARE_BUY, interval=3):
                continue
        return 'failed'

    def expand_hand_in(self):
        """
        Hand the permit to 栗栗花: 家园扩建 of her talk menu, 提交, the story scene skipped.

        Returns:
            bool: If handed in

        Pages:
            in: Any
            out: page_main in the open world
        """
        logger.hr('Expand: hand in', level=2)
        self.scene_enter()
        done = False
        if self.world_goto(SCENE_PLANE, SEED_SHOP_SPOT, threshold=1.5):
            for _ in self.loop(skip_first=False, timeout=60):
                if done and self.is_in_scene():
                    break
                if self.appear_then_click(EXPAND_SUBMIT, interval=3):
                    done = True
                    continue
                if done:
                    # the story scene of the expansion
                    self.device.stuck_record_clear()
                    self.ui_additional()
                    continue
                texts = OCR_TALK_MENU.detect_and_ocr(self.device.image)
                if any('小铺' in r.ocr_text for r in texts) and not any(TALK_EXPAND in r.ocr_text for r in texts):
                    # her menu without 家园扩建: handed in before
                    logger.info('No 家园扩建 at 栗栗花, the homestead is expanded already')
                    done = True
                    break
                for result in texts:
                    if TALK_EXPAND in result.ocr_text:
                        button = ClickButton(result.box, name='TALK_EXPAND')
                        if self.get_interval_timer(button, interval=3).reached():
                            self.device.click(button)
                            self.get_interval_timer(button, interval=3).reset()
                        break
        self.scene_leave()
        logger.attr('Expanded', done)
        return done

    def expand(self):
        """
        家园扩建·一 once: buy the permit when 星识等级 allows and the coins stay above the reserve, hand it in.
        A locked permit is tried again the next game day.

        Returns:
            bool: If the homestead was expanded
        """
        conf = self.config.HomeBuild
        if conf.Expanded or self.config.HomeLevel.Value < 30:
            return False
        today = time.strftime('%Y-%m-%d', time.localtime(time.time() - 4 * 3600))
        if conf.ExpandTried == today:
            return False
        conf.ExpandTried = today
        state = self.expand_buy_permit()
        if state not in ('bought', 'owned'):
            return False
        if self.expand_hand_in():
            conf.Expanded = 1
            # new ground: the fields wait no more
            conf.NoLandLevel = 0
            return True
        return False
