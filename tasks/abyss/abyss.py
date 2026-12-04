import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Optional, Tuple

import cv2
import numpy as np
from alasio.base.scheduler.task_entry import alasio_task
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.abyss.combat.asset import (
    ABYSS_APPROACH, ABYSS_BUFF_CLOSE, ABYSS_DEFEAT, ABYSS_EXIT, ABYSS_GOAL, ABYSS_RESULT_BACK, ABYSS_RESULT_WON,
)
from assets.abyss.page.asset import (
    ABYSS_PRESET, ABYSS_PRESET_CHECK, ABYSS_REWARDS_CHECK, ABYSS_STAGES_CHECK, ABYSS_START, ABYSS_TEAM_EMPTY,
)
from assets.abyss.stage.asset import ABYSS_STAGE_LOCK
from assets.base.page.asset import MENU_BACK
from assets.combat.finish.asset import DEFEAT_EXIT
from module.base.button import ClickButton
from module.ocr.ocr import Digit, DigitCounter, Ocr
from module.ui.draggable_list import DragList
from tasks.abyss.keywords import AbyssMode, AbyssStage
from tasks.base.page import page_abyss, page_abyss_stages
from tasks.combat.combat import Combat
from tasks.combat.controller import parse_clock

# Name labels of the modes on the mode page, they float a little with the 3D ring
OCR_ABYSS_MODES = (60, 240, 1200, 560)
# Title of the stage list, the name of the mode
OCR_ABYSS_TITLE = (60, 70, 330, 130)
# Labels under the stage cards, e.g. "塑流圜影IV"
OCR_ABYSS_CARDS = (0, 440, 1280, 600)
# Stars of the mode under the cards, e.g. "3/21"
OCR_ABYSS_STARS = (732, 598, 828, 634)
# TIME on BATTLE RESULTS: the game clock the stage took, "TIME: 0:24"
OCR_ABYSS_RESULT_TIME = (740, 372, 900, 408)
# Level of the boss on the stage panel, "Lv.40" left of its name
OCR_ABYSS_BOSS_LEVEL = (512, 358, 600, 390)
# Preset numbers ("01") in the preset list over the stage panel
OCR_ABYSS_PRESETS = (40, 120, 120, 640)
# The state column of the milestone rows: 领取 / 进行中
OCR_ABYSS_REWARD_STATES = (900, 95, 1050, 640)
# The stage list of a mode: cards I-VII from left to right, five on screen. Drags start on the cards.
# Drags away from the edges of the screen: one from x 30 did not move the list (live 12-04)
ABYSS_CARD_LIST = DragList('ABYSS_CARD_LIST', area=(100, 150, 1180, 600), direction='right')
# Cards are 250 px apart (labels at x 211, 461, 711, 962, 1215 when the list opens)
CARD_SPACING = 250
# From the top left of a card's label text: where its lock is searched, where the card is tapped
CARD_LOCK = (50, -175, 105, -120)
CARD_TAP = (75, -150)
# From the top left of a card's label text: its three stars (gold when earned, dark gray when not), the middle of
# its first-clear box (gold with a red badge when ready, gray before the first clear, a check once claimed)
CARD_STAR_BAND = (-20, -24, 95, -3)
CARD_BOX = (137, -15)
# A star is ~19 columns wide, a gap of a single empty column or two is inside one (its thin arms)
STAR_WIDTH = 8
STAR_GAP = 2
# Pixels of a box ready to claim (live 12-04: 713)
BOX_PIXELS = 200
# The red badge of 奖励馈赠 when a milestone is ready
REWARDS_BADGE = (938, 620, 958, 640)
# The member slots of the stage panel, three silhouettes with a + when empty
TEAM_SLOTS = (740, 320, 1200, 390)
# The check mark of a preset row, from the top left of its number
PRESET_APPLY = (453, 9)
# A scene whose minimap draws no map: indoors (the 弗利斯 manor where the story stops: the quest star 26 m away on dark
# grey), and its big map does not open (stroll, 12-04 14:46). A fight of 日渡尘影 brings the character back where it
# was (live 12-04 16:05-16:24: the open world, the homestead), so a run started indoors ends indoors and the World
# tasks after it find no map. The ring around the arrow is grey there (saturation 21), 65 and more everywhere in the
# world, the fog, the villages and the homestead included (collection/map/minimap)
MINIMAP_CENTER = (133, 112)
MINIMAP_RING = (22, 70)
MINIMAP_GREY = 40
# Where the character goes from such a scene: 日渡尘影·日渡塔遗迹, the teleport outside the tower in 新芽山谷
# (activated by the story that opens 日渡尘影), or the nearest activated one
TOWER_TELEPORT = 100101
# A stage that gained nothing this many times in a row waits for the team to grow, or for MISS_DAYS days
MISS_TIMES = 2
MISS_DAYS = 2
ROMAN = ['', 'I', 'II', 'III', 'IV', 'V', 'VI', 'VII']
# OCR of the numerals: Ⅱ comes as II, a small I as l, | or 1
NUMERAL_TABLE = str.maketrans({'Ⅰ': 'I', 'Ⅱ': 'II', 'Ⅲ': 'III', 'Ⅳ': 'IV', 'Ⅴ': 'V', 'Ⅵ': 'VI', 'Ⅶ': 'VII',
                               'l': 'I', '|': 'I', '1': 'I', 'i': 'I', 'v': 'V'})


def game_day(now=None):
    """
    Returns:
        str: The game day, 'YYYY-MM-DD', it starts at 04:00
    """
    now = now or datetime.now()
    return (now - timedelta(hours=4)).date().isoformat()


def misses_load(text):
    """
    Args:
        text (str): Abyss.Misses, "stage:times:level:day" joined by ";"

    Returns:
        dict[int, tuple[int, int, str]]: Stage id to (times in a row, weakest team level then, game day of the last)
    """
    misses = {}
    for item in text.split(';'):
        try:
            stage, times, level, day = item.split(':')
            misses[int(stage)] = (int(times), int(level), day)
        except ValueError:
            continue
    return misses


def misses_dump(misses):
    return ';'.join(f'{stage}:{times}:{level}:{day}' for stage, (times, level, day) in sorted(misses.items()))


def mode_text(text, mode):
    """
    Args:
        text (str): OCR of a label, e.g. '·塑流圜影V' (the dot of the label pill comes first)
        mode (AbyssMode):

    Returns:
        str | None: The text from the mode name on, None if it is not about the mode.
            The third character of the name comes back as 圜 園 圆 圈, the first two are read right
    """
    text = text.replace(' ', '')
    start = text.find(mode.cn[:2])
    if not 0 <= start <= 2:
        return None
    return text[start:]


def card_numeral(text, mode):
    """
    Args:
        text (str): OCR of a card label, e.g. '塑流圜影IV'
        mode (AbyssMode):

    Returns:
        int | None: 1 to 7, None if the text is no stage of the mode or its numeral is not readable
    """
    text = mode_text(text, mode)
    if text is None:
        return None
    _, sep, suffix = text.partition('影')
    if not sep:
        return None
    suffix = suffix.translate(NUMERAL_TABLE)
    if suffix in ROMAN[1:]:
        return ROMAN.index(suffix)
    return None


def gold_pixels(image, area):
    """
    Pixels of the gold of an earned star or of a first-clear box ready to claim

    Args:
        image (np.ndarray): Screenshot, RGB
        area (tuple[int, int, int, int]):

    Returns:
        int:
    """
    x1, y1, x2, y2 = area
    hsv = cv2.cvtColor(image[y1:y2, x1:x2], cv2.COLOR_RGB2HSV)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    return int(((h >= 12) & (h <= 35) & (s >= 80) & (v >= 150)).sum())


def dark_pixels(image, area):
    """
    Pixels of the dark gray of a star not earned
    """
    x1, y1, x2, y2 = area
    gray = cv2.cvtColor(image[y1:y2, x1:x2], cv2.COLOR_RGB2GRAY)
    return int((gray <= 80).sum())


def red_pixels(image, area):
    """
    Pixels of the red of a badge
    """
    x1, y1, x2, y2 = area
    hsv = cv2.cvtColor(image[y1:y2, x1:x2], cv2.COLOR_RGB2HSV)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    return int((((h <= 8) | (h >= 170)) & (s >= 120) & (v >= 150)).sum())


@dataclass
class AbyssCard:
    # 1 to 7
    index: int
    # OCR box of its label
    label: Tuple[int, int, int, int]
    # None if its lock is off screen
    locked: Optional[bool]
    # Stars earned, None if not readable
    stars: Optional[int] = None
    # The first-clear box is gold, ready to claim
    box: bool = False

    @property
    def button(self):
        x, y = self.label[0] + CARD_TAP[0], self.label[1] + CARD_TAP[1]
        return ClickButton((x - 20, y - 20, x + 20, y + 20), name=f'ABYSS_CARD_{ROMAN[self.index]}')

    @property
    def box_button(self):
        x, y = self.label[0] + CARD_BOX[0], self.label[1] + CARD_BOX[1]
        return ClickButton((x - 18, y - 18, x + 18, y + 18), name=f'ABYSS_BOX_{ROMAN[self.index]}')

    def state(self):
        """
        What two reads of the list must agree on, the label a few pixels apart
        """
        return round(self.label[0] / 8), self.locked, self.stars, self.box


class AbyssUI(Combat):
    """
    The pages of 日渡尘影: the mode page, the stage list of a mode, the stage panel with its team, its fight and the
    star milestones (奖励馈赠).

    A fight costs nothing (no stamina, no chest, no attempt count: 7 fights with 30 stamina on 12-04). 日渡尘影 has
    no auto battle, not even on a cleared stage (V fought again on 12-04): every fight is by hand
    (Combat.combat_manual_step).
    """
    # The fight of a stage ends on its own pages, there is no chest goal to leave at
    combat_leave_at_chest = False
    combat_manual_reason = '日渡尘影 has no auto battle, not even on a cleared stage: fight by hand'
    combat_auto_exists = False

    """
    The fight, hooks of Combat
    """

    def is_combat_ready(self):
        """
        Returns:
            bool: On the panel of a stage, or on the stage list a fight comes back to
        """
        return self.appear(ABYSS_START) or self.appear(ABYSS_STAGES_CHECK)

    def handle_combat_ready(self, interval=5):
        return self.appear_then_click(ABYSS_START, interval=interval)

    def combat_resource_get(self):
        # The pages of 日渡尘影 show 晦影星沙, a fight costs no stamina
        return None

    def is_combat_executing(self):
        """
        The HUD of a stage: the door left of its name (塑流圜影I 第1间) and the star goals under 挑战目标.
        No auto toggle on a stage never cleared, no damage row.
        """
        return self.appear(ABYSS_EXIT) and self.appear(ABYSS_GOAL)

    def is_combat_approach(self):
        return self.appear(ABYSS_APPROACH)

    def combat_exit_button(self):
        return ABYSS_EXIT

    def handle_combat_popup(self):
        # The buff of the stage when its fight begins, 点击任意处关闭
        return self.appear_then_click(ABYSS_BUFF_CLOSE, interval=2)

    def combat_progress_update(self, hud=True):
        # No damage row on this HUD, the timer of the stage ends a fight that does not progress
        return 0.

    def combat_execute_end(self):
        # BATTLE RESULTS with TRIAL COMPLETED, the stars of the goals reached and 返回 / 下一关. The art of the member
        # on the field is behind the pale gold letters, only their shape is compared
        if self.match_white(ABYSS_RESULT_WON, threshold=200):
            return True
        # DUEL DEFEAT: the timer ran out or the team fell, 退出挑战 / 重新挑战
        if self.appear(ABYSS_DEFEAT) and self.appear(DEFEAT_EXIT):
            return False
        return super().combat_execute_end()

    # Game clock of the last stage won (TIME on BATTLE RESULTS), seconds
    abyss_result_time = None
    _abyss_result_reads = ()

    def handle_combat_result(self):
        """
        BATTLE RESULTS: its TIME read twice the same (it counts up while the page comes in), then 返回, a loading
        screen, the stage list.
        """
        if not self.appear(ABYSS_RESULT_BACK):
            return False
        if self.abyss_result_time is None and len(self._abyss_result_reads) < 8:
            seconds = parse_clock(Ocr(OCR_ABYSS_RESULT_TIME, name='AbyssResultTime').ocr_single_line(self.device.image))
            reads = self._abyss_result_reads
            if seconds is not None and reads and reads[-1] == seconds:
                self.abyss_result_time = seconds
                logger.attr('AbyssResultTime', f'{seconds // 60}:{seconds % 60:02d}')
            self._abyss_result_reads = reads + (seconds,)
            if self.abyss_result_time is None:
                return True
        return self.appear_then_click(ABYSS_RESULT_BACK, interval=3)

    def combat_defeat_exit(self, skip_first_screenshot=True):
        """
        DUEL DEFEAT is left with 退出挑战, never 重新挑战: a loading screen, then the stage list.
        (The page of a lost kibo duel has the same title, page_duel_result, its 退出挑战 is elsewhere.)

        Pages:
            in: DUEL DEFEAT
            out: page_abyss_stages
        """
        logger.hr('Abyss defeat exit', level=2)
        for _ in self.loop(skip_first=skip_first_screenshot, timeout=60):
            # End
            if self.appear(ABYSS_STAGES_CHECK) or self.appear(ABYSS_START):
                break
            if self.appear(ABYSS_DEFEAT) and self.appear_then_click(DEFEAT_EXIT, interval=3):
                continue

    def combat_leftover(self, skip_first_screenshot=True):
        """
        A fight of 日渡尘影 left on screen when the task starts: one still running is fought to its end, a result
        page is left to the stage list. Commission pages are Combat's.

        Returns:
            bool: If a combat page was handled
        """
        if not skip_first_screenshot or not self.device.has_cached_screenshot():
            self.device.screenshot()
        end = self.combat_execute_end()
        if end is None and not self.is_combat_executing() and not self.appear(ABYSS_BUFF_CLOSE):
            return super().combat_leftover(skip_first_screenshot=True)
        logger.hr('Abyss leftover', level=1)
        if end is None:
            end = self.combat_execute()
        if end:
            self.combat_finish()
        else:
            self.combat_defeat_exit()
        return True

    def is_minimap_blank(self):
        """
        Returns:
            bool: If the minimap of the world HUD draws no map: indoors, where the big map does not open

        Pages:
            in: page_main
        """
        image = self.device.image
        cx, cy = MINIMAP_CENTER
        r1, r2 = MINIMAP_RING
        crop = image[cy - r2:cy + r2, cx - r2:cx + r2]
        yy, xx = np.mgrid[-r2:r2, -r2:r2]
        ring = (np.hypot(xx, yy) > r1) & (np.hypot(xx, yy) < r2)
        saturation = cv2.cvtColor(crop, cv2.COLOR_RGB2HSV)[..., 1][ring].mean()
        return bool(saturation < MINIMAP_GREY)

    def abyss_end_outdoors(self, skip_first_screenshot=True):
        """
        The task ends where the big map opens, for the World tasks after it: a run started indoors comes back
        indoors. Live 12-04 15:59-16:04: the menu's 家园中枢 is a page that moves nobody, the homestead scene and back
        lands indoors again; from the homestead its big map opens and a teleport lands in the open world.

        Returns:
            bool: If the character was moved out

        Pages:
            in: any
            out: page_main, where the big map opens
        """
        self.ui_goto_main()
        if not skip_first_screenshot:
            self.device.screenshot()
        if not self.is_minimap_blank():
            return False
        logger.info('Indoors, the big map does not open here: through the homestead to the teleport of 日渡塔遗迹')
        from tasks.home.scene import HomeScene
        from tasks.map.keywords import Teleport
        scene = HomeScene(config=self.config, device=self.device)
        scene.scene_enter()
        tower = Teleport.find(TOWER_TELEPORT)
        scene.teleport_nearest(tower.plane_id, tower.position)
        self.ui_goto_main()
        self.device.screenshot()
        if self.is_minimap_blank():
            logger.warning('Still in a scene without a map')
        return True

    def abyss_fight(self):
        """
        Fight the stage of the panel, by hand.

        Returns:
            bool: If won

        Pages:
            in: page_abyss_prepare, the team set
            out: page_abyss_stages
        """
        logger.hr('Abyss fight', level=2)
        self.abyss_result_time = None
        self._abyss_result_reads = ()
        self.combat_cost = 0
        self.combat_limit = 1
        self.combat_reserve = 0
        self.combat_claim = False
        self.combat_done = 0
        self.combat_claimed = 0
        self.combat_resource = None
        self.combat_defeated = False
        if not self.combat_prepare():
            return False
        if not self.combat_execute():
            self.combat_defeated = True
            self.combat_defeat_exit()
            return False
        self.combat_finish()
        return True

    """
    Pages
    """

    def abyss_mode_enter(self, mode, skip_first_screenshot=True):
        """
        Args:
            mode (AbyssMode):

        Returns:
            bool: If the stage list of the mode shows, False if the mode is locked

        Pages:
            in: page_abyss, or the stage list of any mode
            out: page_abyss_stages of the mode
        """
        logger.hr(f'Abyss mode {mode.cn}', level=2)
        click_timer = Timer(3, count=3)
        clicks = 0
        misses = 0
        for _ in self.loop(skip_first=skip_first_screenshot, timeout=40):
            if self.appear(ABYSS_STAGES_CHECK):
                title = Ocr(OCR_ABYSS_TITLE, name='AbyssTitle').ocr_single_line(self.device.image)
                if mode_text(title, mode) is not None:
                    logger.info(f'Abyss mode {mode.cn} entered')
                    return True
                self.appear_then_click(MENU_BACK, interval=3)
                continue
            if self.ui_page_appear(page_abyss):
                if not click_timer.reached():
                    continue
                for result in Ocr(OCR_ABYSS_MODES, name='AbyssModes').detect_and_ocr(self.device.image):
                    if mode_text(result.ocr_text, mode) is not None:
                        self.device.click(result.button)
                        click_timer.reset()
                        clicks += 1
                        break
                else:
                    # The labels come after the ring of the page has turned in
                    misses += 1
                    if misses > 1:
                        logger.warning(f'Abyss mode {mode.cn} not on the mode page')
                    click_timer.reset()
                # A locked mode only toasts 需要通关上一难度才能解锁
                if clicks > 3:
                    logger.info(f'Abyss mode {mode.cn} does not open, it is locked')
                    return False
                continue
        logger.warning(f'Abyss mode {mode.cn} not entered')
        return False

    def abyss_stars(self):
        """
        Returns:
            int | None: Stars of the mode, from its stage list

        Pages:
            in: page_abyss_stages
        """
        current, _, total = DigitCounter(OCR_ABYSS_STARS, name='AbyssStars').ocr_single_line(self.device.image)
        if total != 21 or current > total:
            return None
        return current

    def abyss_cards(self, mode):
        """
        The cards of the stage list on this screenshot. Numerals with a V (IV-VII) are read right, I II and III come
        back as one another (II as I, III as IⅢ): the cards are placed from the labels with a V, 250 px apart.

        Args:
            mode (AbyssMode):

        Returns:
            dict[int, AbyssCard]: Cards by index, empty if no label with a V was read

        Pages:
            in: page_abyss_stages
        """
        labels = []
        for result in Ocr(OCR_ABYSS_CARDS, name='AbyssCards').detect_and_ocr(self.device.image):
            if mode_text(result.ocr_text, mode) is not None:
                labels.append((result, card_numeral(result.ocr_text, mode)))
        origins = [result.box[0] - (index - 1) * CARD_SPACING for result, index in labels
                   if index is not None and index >= 4]
        if not origins:
            logger.warning('No card label with a V read')
            return {}
        origins.sort()
        origin = origins[len(origins) // 2]
        if origins[-1] - origins[0] > CARD_SPACING // 4:
            logger.warning(f'Card labels do not agree: {origins}')
            return {}
        width = self.device.image.shape[1]
        cards = {}
        for result, _ in labels:
            index = round((result.box[0] - origin) / CARD_SPACING) + 1
            if not 1 <= index <= 7:
                continue
            x, y = result.box[:2]
            lock = (x + CARD_LOCK[0], y + CARD_LOCK[1], x + CARD_LOCK[2], y + CARD_LOCK[3])
            locked = bool(self.match_multi(ABYSS_STAGE_LOCK, search=lock)) if lock[2] <= width else None
            cards[index] = AbyssCard(index=index, label=result.box, locked=locked,
                                     stars=self.abyss_card_stars(result.box), box=self.abyss_card_box(result.box))
        logger.attr('AbyssCards', {ROMAN[i]: ('locked' if c.locked else ('?' if c.locked is None else 'open'))
                                   + f' stars={c.stars}' + (' box' if c.box else '')
                                   for i, c in sorted(cards.items())})
        return cards

    def abyss_cards_stable(self, mode, skip_first_screenshot=True):
        """
        The cards once two reads in a row agree. The list scrolls by itself to the newest stage when it opens, and
        a claim leaves sparks over the cards: one read of a card with two stars counted three (live 12-04).

        Returns:
            dict[int, AbyssCard]: Empty if the reads never agreed

        Pages:
            in: page_abyss_stages
        """
        prev = None
        for _ in self.loop(skip_first=skip_first_screenshot, timeout=10):
            if not self.appear(ABYSS_STAGES_CHECK):
                prev = None
                continue
            cards = self.abyss_cards(mode)
            state = {i: c.state() for i, c in cards.items()}
            if cards and state == prev:
                return cards
            prev = state
        logger.warning('Stage cards not stable')
        return {}

    def abyss_card_stars(self, label):
        """
        The three stars over a card label, found where they are: the OCR box of the label moves by a few pixels
        from read to read (with or without the dot of its pill), stars at fixed offsets from it took the gold of
        the second star for the third (live 12-04). Each star is a run of columns with gold or dark gray pixels, the
        stars are 2-5 empty columns apart; a star is earned when it has more gold than dark gray.

        Args:
            label (tuple): OCR box of the card label

        Returns:
            int | None: Stars earned, None if three stars are not found (off screen, covered)
        """
        x, y = label[:2]
        x1, y1, x2, y2 = x + CARD_STAR_BAND[0], y + CARD_STAR_BAND[1], x + CARD_STAR_BAND[2], y + CARD_STAR_BAND[3]
        # A card at the edge of the screen: three stars must still be found in what shows
        x1, x2 = max(x1, 0), min(x2, self.device.image.shape[1])
        crop = self.device.image[y1:y2, x1:x2]
        hsv = cv2.cvtColor(crop, cv2.COLOR_RGB2HSV)
        gold = (hsv[..., 0] >= 12) & (hsv[..., 0] <= 35) & (hsv[..., 1] >= 80) & (hsv[..., 2] >= 150)
        dark = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY) <= 80
        # A column of a star has two of its pixels at least, a stray one is no star
        columns = (gold | dark).sum(axis=0) >= 2
        runs = []
        start = None
        gap = 0
        for i, filled in enumerate(columns.tolist() + [False] * (STAR_GAP + 1)):
            if filled:
                if start is None:
                    start = i
                gap = 0
                end = i
            elif start is not None:
                gap += 1
                if gap > STAR_GAP:
                    runs.append((start, end + 1))
                    start = None
        runs = [(a, b) for a, b in runs if b - a >= STAR_WIDTH]
        if len(runs) != 3:
            return None
        return sum(1 for a, b in runs if gold[:, a:b].sum() > dark[:, a:b].sum())

    def abyss_card_box(self, label):
        """
        Returns:
            bool: If the first-clear box of the card is ready to claim
        """
        x, y = label[0] + CARD_BOX[0], label[1] + CARD_BOX[1]
        if x + 18 > self.device.image.shape[1]:
            return False
        return gold_pixels(self.device.image, (x - 18, y - 18, x + 18, y + 18)) >= BOX_PIXELS

    def abyss_cards_all(self, mode, skip_first_screenshot=True):
        """
        All seven cards: the list is read where it stands (it opens scrolled to the newest stage), then dragged to
        its start and to its end.

        Returns:
            dict[int, AbyssCard]:

        Pages:
            in: page_abyss_stages
        """
        cards = {}

        def merge(read):
            # A card at the edge of the screen has its lock or stars cut, the read of a later view has them
            for index, card in read.items():
                if index not in cards or cards[index].locked is None or cards[index].stars is None:
                    cards[index] = card

        merge(self.abyss_cards_stable(mode, skip_first_screenshot=skip_first_screenshot))
        for forward, end in [(False, 1), (True, 7)]:
            for _ in range(4):
                if end in cards and cards[end].locked is not None and cards[end].stars is not None:
                    break
                ABYSS_CARD_LIST.drag(self, forward=forward)
                merge(self.abyss_cards_stable(mode))
        logger.attr('AbyssStageStars', {ROMAN[i]: c.stars for i, c in sorted(cards.items())})
        return cards

    def abyss_stage_opened(self, mode):
        """
        The stage of the panel on screen, told by the level of its boss: the stages of a mode have levels of
        their own (塑流 Lv.40-70). OCR drops the numeral of the title (塑流圜影I read 塑流圜影, live 12-04).

        Returns:
            int | None: 1 to 7, None if not readable

        Pages:
            in: page_abyss_prepare
        """
        level = Digit(OCR_ABYSS_BOSS_LEVEL, name='AbyssBossLevel').ocr_single_line(self.device.image)
        for stage in [AbyssStage.find(stage_id) for stage_id in mode.stages]:
            if stage.level == level:
                return stage.index
        return None

    def abyss_stage_open(self, mode, index, skip_first_screenshot=True):
        """
        Args:
            mode (AbyssMode):
            index (int): 1 to 7

        Returns:
            bool: If the panel of the stage shows

        Pages:
            in: page_abyss_stages
            out: page_abyss_prepare
        """
        logger.hr(f'Abyss stage {mode.cn}{ROMAN[index]}', level=2)
        click_timer = Timer(3, count=3)
        drags = 0
        for _ in self.loop(skip_first=skip_first_screenshot, timeout=60):
            if self.appear(ABYSS_START):
                opened = self.abyss_stage_opened(mode)
                if opened == index:
                    return True
                if opened is not None:
                    logger.warning(f'Opened {ROMAN[opened]} instead of {ROMAN[index]}, back')
                    self.appear_then_click(MENU_BACK, interval=3)
                continue
            if self.appear(ABYSS_STAGES_CHECK):
                if not click_timer.reached():
                    continue
                cards = self.abyss_cards(mode)
                if index in cards:
                    self.device.click(cards[index].button)
                    click_timer.reset()
                    continue
                if cards and drags < 4:
                    ABYSS_CARD_LIST.drag(self, forward=index > max(cards))
                    drags += 1
                    continue
        logger.warning(f'Abyss stage {mode.cn}{ROMAN[index]} not opened')
        return False

    def abyss_team_fill(self, preset, skip_first_screenshot=True):
        """
        A stage has a team of its own, empty until a player sets it, then kept for the next stages. An empty one is
        filled from a preset of the player (预设编队): no preset, member, kibo or gear is edited, and a team set
        on the stage is kept as it is.

        Args:
            preset (int): 1 to 4, the row of 预设编队

        Returns:
            bool: If the stage has a team

        Pages:
            in: page_abyss_prepare
            out: page_abyss_prepare
        """
        if not skip_first_screenshot:
            self.device.screenshot()
        empty = len(self.match_multi(ABYSS_TEAM_EMPTY, search=TEAM_SLOTS))
        if empty < 3:
            logger.info(f'The stage has its team ({3 - empty} of 3 members)')
            return True
        logger.hr(f'Abyss team from preset {preset:02d}', level=2)
        applied = False
        click_timer = Timer(2, count=3)
        for _ in self.loop(timeout=30):
            if self.appear(ABYSS_PRESET_CHECK):
                if applied:
                    # The list stays open after the check mark, the return arrow closes it
                    self.appear_then_click(MENU_BACK, interval=3)
                    continue
                if not click_timer.reached():
                    continue
                for result in Ocr(OCR_ABYSS_PRESETS, name='AbyssPresets').detect_and_ocr(self.device.image):
                    # '01 /DETAIL': the number of the row, then a small caption
                    number = re.match(r'0(\d)', result.ocr_text.replace(' ', ''))
                    if number and int(number.group(1)) == preset:
                        x, y = result.box[0] + PRESET_APPLY[0], result.box[1] + PRESET_APPLY[1]
                        self.device.click(ClickButton((x - 12, y - 12, x + 12, y + 12), name=f'ABYSS_PRESET_{preset}'))
                        logger.info(f'Apply preset {preset:02d} to the empty team of the stage')
                        applied = True
                        click_timer.reset()
                        break
                else:
                    logger.warning(f'Preset {preset:02d} not in the list')
                    click_timer.reset()
                continue
            if self.appear(ABYSS_START):
                empty = len(self.match_multi(ABYSS_TEAM_EMPTY, search=TEAM_SLOTS))
                if empty < 3:
                    logger.info(f'The stage has its team from preset {preset:02d} ({3 - empty} of 3 members)')
                    return True
                if applied:
                    logger.error(f'Preset {preset:02d} is empty, set a team in it or choose another one')
                    return False
                self.appear_then_click(ABYSS_PRESET, interval=3)
                continue
        logger.warning('The team of the stage was not set')
        return False

    def abyss_boxes_claim(self, mode, skip_first_screenshot=True):
        """
        Claim the first-clear boxes of the cards on screen (5000 尤尼 or 2 items, 40 晦影星沙 each).

        Returns:
            int: Boxes claimed

        Pages:
            in: page_abyss_stages
            out: page_abyss_stages
        """
        claimed = 0
        for _ in range(7):
            if self.handle_reward_wait():
                continue
            cards = self.abyss_cards_stable(mode, skip_first_screenshot=skip_first_screenshot)
            skip_first_screenshot = True
            ready = [card for card in cards.values() if card.box]
            if not ready:
                break
            logger.info(f'Claim the first-clear box of {mode.cn}{ROMAN[ready[0].index]}')
            self.device.click(ready[0].box_button)
            claimed += 1
            self.handle_reward_wait()
        logger.attr('AbyssBoxes', claimed)
        return claimed

    def handle_reward_wait(self, skip_first_screenshot=True):
        """
        Close the 获得 popup of a claim, it comes after an animation

        Returns:
            bool: If closed one
        """
        closed = False
        appear = Timer(2, count=4).start()
        for _ in self.loop(skip_first=skip_first_screenshot, timeout=10):
            if self.handle_reward():
                closed = True
                appear.reset()
                continue
            if self.appear(ABYSS_STAGES_CHECK) or self.appear(ABYSS_REWARDS_CHECK):
                if appear.reached():
                    break
        return closed

    def abyss_rewards_ready(self):
        """
        Returns:
            bool: If the red badge of 奖励馈赠 says a milestone is ready

        Pages:
            in: page_abyss_stages
        """
        return red_pixels(self.device.image, REWARDS_BADGE) >= 40

    def abyss_rewards_claim(self, skip_first_screenshot=True):
        """
        Claim the star milestones of the mode (奖励馈赠) the stars reached, when its badge says one is ready.
        A claimed row goes to the end of the list, the next one comes first.

        Returns:
            int: Milestones claimed

        Pages:
            in: page_abyss_stages
            out: page_abyss_stages
        """
        if not skip_first_screenshot:
            self.device.screenshot()
        if not self.abyss_rewards_ready():
            logger.info('No star milestone ready')
            return 0
        logger.hr('Abyss rewards', level=2)
        claimed = 0
        click_timer = Timer(2, count=3)
        empty = Timer(2, count=3)
        for _ in self.loop(timeout=60):
            if self.handle_reward():
                click_timer.reset()
                empty.clear()
                continue
            if self.appear(ABYSS_REWARDS_CHECK):
                if not click_timer.reached():
                    continue
                for result in Ocr(OCR_ABYSS_REWARD_STATES, name='AbyssRewardStates').detect_and_ocr(self.device.image):
                    if result.ocr_text.replace(' ', '') == '领取':
                        self.device.click(result.button)
                        claimed += 1
                        click_timer.reset()
                        empty.clear()
                        break
                else:
                    empty.start()
                    if empty.reached():
                        break
                continue
            if self.appear(ABYSS_STAGES_CHECK):
                if claimed:
                    break
                self.appear_then_click(ABYSS_STAGES_CHECK, interval=3)
                continue
        logger.attr('AbyssRewards', claimed)
        self.ui_ensure(page_abyss_stages)
        return claimed


class Abyss(AbyssUI):
    """
    日渡尘影, the stages of 塑流圜影 one after another (abbys_level: Lv.40-70, one team, 5 min, three stars:
    击败所有敌人 / 无人倒地 / 剩余时间大于3分钟):

    - the first stage never cleared, then the one it unlocks, while they are won; the first loss ends the day
    - the first-clear box of each stage and every star milestone reached (奖励馈赠, 75 秘虹晶 each)
    - then one stage short of three stars is fought again, the lowest first, once a day
    - a stage that gained nothing twice in a row (lost, or won again without a new star) waits until the weakest
      member of the team gained a level (Grow) or for two days: no 5 min a day on a fight the team cannot win

    Nothing is charged, no stamina and no attempts; nothing is bought.
    恒溯圜影 and 汐变圜影 take two teams of Lv.60-80, they are not played yet.
    """

    def abyss_stage_waits(self, stage):
        """
        Args:
            stage (AbyssStage):

        Returns:
            bool: If the stage gained nothing too often in a row to be fought today
        """
        miss = misses_load(self.config.Abyss.Misses).get(stage.id)
        if miss is None or miss[0] < MISS_TIMES:
            return False
        times, level, day = miss
        now = self.config.GrowTeamLevel.Value
        if now and level and now != level:
            logger.info(f'{stage.cn} gained nothing {times} times in a row, the team grew '
                        f'(weakest Lv.{level} -> Lv.{now}): fight it again')
            return False
        try:
            days = (date.fromisoformat(game_day()) - date.fromisoformat(day)).days
        except ValueError:
            return False
        if days >= MISS_DAYS:
            logger.info(f'{stage.cn} gained nothing {times} times in a row, {days} days ago: fight it again')
            return False
        logger.info(f'{stage.cn} gained nothing {times} times in a row (last {day}), '
                    f'wait for the team to grow or for {MISS_DAYS} days')
        return True

    def abyss_stage_record(self, stage, gained, lost=False):
        """
        Remember a stage that gained nothing in a row, forget it once it gained a star

        Args:
            stage (AbyssStage):
            gained (bool): If the fight gave the stage a new star
            lost (bool): If the fight was lost, the day ends
        """
        if lost:
            self.config.AbyssLossesToday.add(1)
        misses = misses_load(self.config.Abyss.Misses)
        if gained:
            if misses.pop(stage.id, None) is not None:
                self.config.Abyss.Misses = misses_dump(misses)
            return
        times = misses.get(stage.id, (0, 0, ''))[0] + 1
        misses[stage.id] = (times, self.config.GrowTeamLevel.Value, game_day())
        self.config.Abyss.Misses = misses_dump(misses)
        if lost:
            logger.warning(f'Lost {stage.cn} (Lv.{stage.level}), {times} times in a row without a gain, '
                           f'the next try is tomorrow')
        else:
            logger.info(f'{stage.cn} won again without a new star, {times} times in a row')

    def abyss_stage_run(self, mode, stage):
        """
        Returns:
            bool | None: If won, None if the stage could not be opened or have a team

        Pages:
            in: page_abyss_stages
            out: page_abyss_stages
        """
        logger.hr(f'{stage.cn} Lv.{stage.level}', level=1)
        if not self.abyss_stage_open(mode, stage.index):
            return None
        if not self.abyss_team_fill(preset=self.config.Abyss.Preset):
            return None
        won = self.abyss_fight()
        if won:
            self.abyss_boxes_claim(mode, skip_first_screenshot=False)
        else:
            self.abyss_stage_record(stage, gained=False, lost=True)
        return won

    def abyss_mode_run(self, mode):
        """
        Pages:
            in: page_abyss
            out: page_abyss_stages
        """
        if not self.abyss_mode_enter(mode):
            return
        self.abyss_boxes_claim(mode)
        stages = [AbyssStage.find(stage_id) for stage_id in mode.stages]
        retried = False
        # A stage won and its stars before the fight, what it gained shows on the next read of the list
        fought = None
        while 1:
            self.config.AbyssLossesToday.update()
            if self.config.AbyssLossesToday.Value > 0:
                logger.info('A stage was lost today, the next try is tomorrow')
                break
            cards = self.abyss_cards_all(mode)
            stars = self.abyss_stars()
            if stars is not None:
                self.config.AbyssStars.set(stars)
            read = [cards[s.index].stars if s.index in cards else None for s in stages]
            if stars is None or None in read or sum(read) != stars:
                logger.warning(f'Stars of the stages {read} do not add up to {stars}, read again next time')
                break
            if fought is not None:
                stage, before = fought
                self.abyss_stage_record(stage, gained=read[stage.index - 1] > before)
                fought = None
            # The first stage never cleared, the stages unlock one after another
            progress = [s for s in stages if cards[s.index].locked is False and cards[s.index].stars == 0]
            if progress and not self.abyss_stage_waits(progress[0]):
                stage = progress[0]
            else:
                # One stage short of three stars, the lowest first, once a day
                self.config.AbyssRetriesToday.update()
                if retried or self.config.AbyssRetriesToday.Value > 0:
                    break
                missing = [s for s in stages if 0 < cards[s.index].stars < 3 and not self.abyss_stage_waits(s)]
                if not missing:
                    logger.info(f'{mode.cn}: no stage short of three stars to fight again today')
                    break
                stage = missing[0]
                logger.info(f'{stage.cn} has {cards[stage.index].stars} stars, fight it again for the others')
                self.config.AbyssRetriesToday.add(1)
                retried = True
            won = self.abyss_stage_run(mode, stage)
            if won is None:
                break
            if won:
                fought = (stage, cards[stage.index].stars)
        self.abyss_rewards_claim(skip_first_screenshot=False)
        stars = self.abyss_stars()
        if stars is not None:
            self.config.AbyssStars.set(stars)
        logger.attr('AbyssStars', stars)

    @alasio_task('Abyss')
    def run(self):
        self.combat_leftover()
        self.ui_ensure(page_abyss)
        self.abyss_mode_run(AbyssMode.find(1))
        # A run started indoors ends indoors: out, where the big map opens, for the World tasks after this one
        self.abyss_end_outdoors()
        self.config.task_delay(server_update=True)
