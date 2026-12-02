"""
星结: catch the wild kibo near the player.

How it goes on the Android client (CN 1.0.1, 1280x720, found live on 2026-12-02):

- The star-link button of the world HUD, the selected 星结卡 with its count, enters star-link mode at once,
  with or without a kibo near. The world HUD hides (no spiral menu, no minimap), so it is not page_main.
- Star-link mode: the cards in a column on the left, weakest first, the selected one drawn bigger with its
  count under each card; the throw button 长按瞄准 at the bottom right; a red X leaves the mode. The crosshair
  is the centre of the screen.
- Aim: hold the throw button. The camera turns with the offset of the finger from where it went down, about
  AIM_GAIN px of scene per px of finger, settled within 0.4 s, and turns back when the finger does.
- With the crosshair on a kibo its success rate shows above the crosshair in white (「100%」) with a coloured
  arc around it. The rate lingers a moment after the crosshair left the kibo, a lock is confirmed on a still
  camera before throwing.
- Releasing throws. A miss costs nothing, the card comes back and the mode stays. A hit plays the star-link
  for ~6 s and leaves the mode by itself. A new species then shows its showcase (name, level, NEW,
  一键放生 / 选择小屋 / 查看详情), closed by tapping the blank area; a species caught before shows a StarLink
  banner (星结成功！) on the world HUD that turns into a notice: Lv.9 嘟噜, 奇波星结进度 3/5, +50.
- Riding a mount works the same, the throw button sits 35 px further left.
"""
import re
from dataclasses import dataclass

import cv2
import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.kibo.card.asset import CARD_BIG, CARD_SMALL
from assets.kibo.catch.asset import (
    CATCH_NOTICE, GET_PET_CHECK, GET_PET_CLOSE, LOCK_BONUS, STARLINK_CHECK, STARLINK_ENTER, STARLINK_EXIT,
    STARLINK_SUCCESS)
from module.base.button import ClickButton, get_button
from module.device.control import TouchBuilder
from module.ocr.ocr import Digit, Ocr
from tasks.base.ui import UI
from tasks.kibo.card import FAMILIES
from tasks.kibo.keywords import KiboSpecies

# Where the throw button is held, the centre of its glyph; riding a mount it is at (1023, 526)
THROW_POINT = (1057, 527)
# px of scene the camera turns per px the finger moves while the throw button is held
AIM_GAIN = 4.1
# The success rate of the target under the crosshair, white text above it
RATE_AREA = (580, 300, 660, 345)
# White pixels of the rate, ~330 with a target locked, < 150 without or while it fades out
RATE_WHITE = 200


class OcrRate(Ocr):
    def pre_process(self, image):
        # White digits over the scene, a fading rate is grey and reads as nothing
        _, mask = cv2.threshold(image.min(axis=2), 215, 255, cv2.THRESH_BINARY_INV)
        return cv2.cvtColor(mask, cv2.COLOR_GRAY2RGB)

    def format_result(self, result):
        """
        Returns:
            float: Success rate in percent, 0 if unreadable. 「100%」, 「48.3%」
        """
        res = re.search(r'(\d{1,3}(?:\.\d)?)', result.replace(',', '.'))
        if res is None:
            return 0.
        rate = float(res.group(1))
        return rate if rate <= 100 else 0.


OCR_RATE = OcrRate((560, 296, 670, 348), name='OCR_STARLINK_RATE')
# Name of the kibo on its showcase, e.g. 嘟噜
OCR_GET_PET_NAME = Ocr((125, 64, 265, 98), name='OCR_GET_PET_NAME')
# Level and name on the notice of a catch, e.g. Lv.9 嘟噜
OCR_CATCH_NOTICE_NAME = Ocr((110, 382, 350, 410), name='OCR_CATCH_NOTICE_NAME')


def aim_sweep(left=300, right=210, step=12, rows=(0, 24)):
    """
    Finger offsets of the aim, one continuous stroke: from straight ahead to the right in the first row, back
    across to the left in the second row (a bit lower, for the kibo closer to the feet), then back to the middle.
    The finger stays on the screen: from the throw button it reaches ~210 px to the right and ~300 px to the
    left, the camera turns ~4 px of scene per px, which with the width of the screen covers ~200 degrees.

    Yields:
        tuple[int, int]: (dx, dy) px from where the finger went down
    """
    top, low = rows
    for dx in range(0, right + 1, step):
        yield dx, top
    for dx in range(right, -left - 1, -step):
        yield dx, low
    for dx in range(-left, 1, step):
        yield dx, top


@dataclass
class CardSlot:
    # Position in the column, 0 is the weakest card
    index: int
    # One of FAMILIES, '' if the colour is not known
    family: str
    count: int
    selected: bool
    button: ClickButton

    def __str__(self):
        mark = '*' if self.selected else ''
        return f'CardSlot({self.index}{mark}, {self.family}, {self.count})'

    __repr__ = __str__


def card_family(image, area):
    """
    Colour of a card of the column by the median hue of its coloured pixels

    Args:
        image: Screenshot
        area (tuple): The card, (x1, y1, x2, y2)

    Returns:
        str: One of FAMILIES, '' if none fits
    """
    x1, y1, x2, y2 = area
    card = image[y1:y2, x1:x2]
    hsv = cv2.cvtColor(card, cv2.COLOR_RGB2HSV)
    coloured = (hsv[..., 1] > 80) & (card.max(axis=2) > 60)
    if coloured.mean() < 0.1:
        return 'white'
    hue = float(np.median(hsv[..., 0][coloured]))
    if 5 <= hue < 40:
        return 'gold'
    if 45 <= hue < 86:
        return 'green'
    if 86 <= hue < 121:
        return 'blue'
    if 121 <= hue < 165:
        return 'purple'
    return ''


class KiboCatchUI(UI):
    # Species of the last kibo caught, None if unknown
    caught_kibo: 'KiboSpecies | None' = None
    # If the last catch() locked on a kibo, caught or not
    kibo_seen = False

    """
    Star-link mode
    """

    def is_in_starlink(self, interval=0):
        """
        Returns:
            bool: In star-link mode: the throw button not held, or the selected card of the column
                (the throw button is translucent and may not match over a bright scene)
        """
        return self.appear(STARLINK_CHECK, interval=interval) or self.appear(CARD_BIG, interval=interval)

    def is_target_locked(self):
        """
        Returns:
            bool: If the success rate of a kibo shows above the crosshair
        """
        x1, y1, x2, y2 = RATE_AREA
        white = int((self.device.image[y1:y2, x1:x2].min(axis=2) >= 230).sum())
        return white >= RATE_WHITE

    def is_target_aimed(self):
        """
        Returns:
            bool: If the crosshair is on a kibo right now: its rate shows and the bonus rows beside it.
                The rate lingers a moment after the crosshair left the kibo, the bonus rows do not
        """
        return self.is_target_locked() and self.appear(LOCK_BONUS)

    def starlink_rate(self):
        """
        Returns:
            float: Success rate of the target under the crosshair in percent, 0 if none
        """
        if not self.is_target_locked():
            return 0.
        return OCR_RATE.ocr_single_line(self.device.image)

    def handle_starlink_enter(self, interval=3):
        """
        Click the star-link button of the world HUD. It is the picture of the selected card,
        clicked by its place.

        Returns:
            bool: If clicked
        """
        if not self.is_in_main():
            return False
        timer = self.get_interval_timer(STARLINK_ENTER, interval=interval)
        if not timer.reached():
            return False
        self.device.click(STARLINK_ENTER)
        timer.reset()
        return True

    def starlink_enter(self, skip_first_screenshot=True):
        """
        Pages:
            in: page_main
            out: star-link mode
        """
        logger.info('Star-link enter')
        for _ in self.loop(skip_first=skip_first_screenshot):
            if self.is_in_starlink():
                break
            if self.handle_starlink_enter():
                continue
            if self.ui_additional():
                continue

    def handle_starlink_exit(self, interval=3):
        """
        Click the red X of star-link mode. Over a bright background the X does not match, it is clicked by
        its place, the same for riding a mount.

        Returns:
            bool: If clicked
        """
        if not self.is_in_starlink():
            return False
        timer = self.get_interval_timer(STARLINK_EXIT, interval=interval)
        if not timer.reached():
            return False
        self.device.click(STARLINK_EXIT)
        timer.reset()
        return True

    def starlink_leave(self, skip_first_screenshot=True):
        """
        Pages:
            in: star-link mode
            out: page_main
        """
        logger.info('Star-link leave')
        for _ in self.loop(skip_first=skip_first_screenshot):
            if self.is_in_main():
                break
            if self.handle_starlink_exit():
                continue
            if self.handle_get_pet():
                continue

    """
    Cards
    """

    def starlink_cards(self):
        """
        The cards of the column, weakest first.

        Returns:
            list[CardSlot]:

        Pages:
            in: star-link mode
        """
        image = self.device.image
        marks = [(button, False) for button in self.match_multi(CARD_SMALL, search=None)]
        marks += [(button, True) for button in self.match_multi(CARD_BIG, search=None)]
        marks.sort(key=lambda m: m[0].area[1])
        slots = []
        for index, (button, selected) in enumerate(marks):
            x1, y1, x2, y2 = button.area
            if selected:
                card = (x1 - 11, y1 - 27, x2 + 10, y2 + 22)
                count = (x1 + 1, y2 + 5, x2 - 1, y2 + 20)
            else:
                card = (x1 - 9, y1 - 17, x2 + 8, y2 + 12)
                count = (x1 - 4, y2 + 3, x2 + 6, y2 + 19)
            number = Digit(count, name=f'OCR_CARD_{index}').ocr_single_line(image)
            slots.append(CardSlot(index=index, family=card_family(image, card), count=number, selected=selected,
                                  button=ClickButton(card, name=f'CARD_SLOT_{index}')))
        logger.attr('StarlinkCards', slots)
        return slots

    @staticmethod
    def card_choose(slots, card='cheapest', reserve=0):
        """
        Args:
            slots (list[CardSlot]): The column
            card (str): 'cheapest' for the weakest card with more than the reserve,
                or a family of FAMILIES for the weakest card of that colour
            reserve (int): Cards of a kind to keep

        Returns:
            CardSlot | None: None if no card may be thrown
        """
        if card != 'cheapest' and card not in FAMILIES:
            raise ValueError(f'Unknown card choice: {card}')
        for slot in slots:
            if card != 'cheapest' and slot.family != card:
                continue
            if slot.count > reserve:
                return slot
        return None

    def starlink_card_set(self, card='cheapest', reserve=0, skip_first_screenshot=True):
        """
        Select the card to throw.

        Returns:
            CardSlot | None: The card selected, None if no card may be thrown

        Pages:
            in: star-link mode
        """
        logger.info(f'Star-link card: {card}, reserve {reserve}')
        timeout = Timer(5, count=10).start()
        for _ in self.loop(skip_first=skip_first_screenshot):
            if timeout.reached():
                logger.warning('Star-link card cannot be selected')
                return None
            slots = self.starlink_cards()
            if not slots:
                continue
            want = self.card_choose(slots, card=card, reserve=reserve)
            if want is None:
                logger.warning(f'No {card} card with more than {reserve} left')
                return None
            if want.selected:
                logger.info(f'Card selected: {want}')
                return want
            if self.get_interval_timer(want.button, interval=2).reached():
                self.device.click(want.button)
                self.interval_reset(want.button, interval=2)
        return None

    """
    Aim and throw
    """

    def _aim_send(self, builder):
        builder.send()
        self.device.stuck_record_clear()

    def starlink_aim(self, sweep=None, confirm=350):
        """
        Hold the throw button and sweep the camera until the crosshair is on a kibo, then release: the throw.
        The camera turns while the finger moves, the screenshots in between show when the crosshair passes a
        kibo (its rate and the 星结卡加成 row); the sweep then stops and the lock has to hold on a still camera,
        stepping back a little if the camera went past. When no kibo comes under the crosshair the finger goes
        back and is released there, which throws at nothing: a miss costs no card.

        Args:
            sweep: Finger offsets to go through, see aim_sweep()
            confirm (int): ms of still camera the crosshair has to stay on the kibo

        Returns:
            bool: If thrown at a kibo

        Pages:
            in: star-link mode, the throw button not held
            out: star-link mode, the card thrown
        """
        if sweep is None:
            sweep = aim_sweep()
        # The throw button of the last match, it moves when riding a mount
        if self.appear(STARLINK_CHECK):
            x1, y1, x2, y2 = get_button(STARLINK_CHECK).button
            origin = ((x1 + x2) // 2, (y1 + y2) // 2)
        else:
            origin = THROW_POINT
        logger.info(f'Star-link aim from {origin}')
        builder = TouchBuilder(self.device, contact=3)
        point = origin
        trail = []

        def move(target, wait=0):
            nonlocal point
            target = (int(np.clip(target[0], 700, 1272)), int(np.clip(target[1], 200, 712)))
            distance = np.hypot(target[0] - point[0], target[1] - point[1])
            steps = max(int(distance // 12), 1)
            for i in range(1, steps + 1):
                t = i / steps
                builder.move(point[0] + (target[0] - point[0]) * t,
                             point[1] + (target[1] - point[1]) * t).commit().wait(15)
            if wait:
                builder.wait(wait)
            self._aim_send(builder)
            point = target

        def confirmed():
            # The camera settles, the crosshair has to be on the kibo still
            builder.wait(confirm)
            self._aim_send(builder)
            self.device.screenshot()
            return self.is_target_aimed()

        locked = False
        try:
            builder.down(*origin).commit().wait(300)
            self._aim_send(builder)
            for dx, dy in sweep:
                move((origin[0] + dx, origin[1] + dy))
                trail.append(point)
                self.device.screenshot()
                if not self.is_target_locked():
                    continue
                if confirmed():
                    locked = True
                else:
                    # The camera went past the kibo while the screenshot was taken, step back
                    for back in trail[-2:-4:-1]:
                        move(back)
                        if confirmed():
                            locked = True
                            break
                if locked:
                    rate = OCR_RATE.ocr_single_line(self.device.image)
                    logger.info(f'Star-link target locked at {point[0] - origin[0]:+d},{point[1] - origin[1]:+d}, '
                                f'rate {rate}%')
                    break
            if not locked:
                logger.info('No kibo under the crosshair')
                move(origin, wait=300)
        finally:
            builder.up().commit()
            self._aim_send(builder)
        return locked

    """
    Result
    """

    def is_get_pet(self):
        return self.appear(GET_PET_CHECK)

    def handle_get_pet(self, interval=3):
        """
        The showcase of a kibo just caught: remember which kibo, close it.

        Returns:
            bool: If handled
        """
        if not self.is_get_pet():
            return False
        if self.caught_kibo is None:
            name = OCR_GET_PET_NAME.ocr_single_line(self.device.image)
            try:
                self.caught_kibo = KiboSpecies.find_ocr(name)
            except Exception:
                logger.warning(f'Unknown kibo caught: {name!r}')
            logger.attr('KiboCaught', self.caught_kibo)
        # Tap the blank area at the bottom, 一键放生 of the button row above must never be hit
        if self.appear_then_click(GET_PET_CLOSE, interval=interval):
            return True
        return True

    def handle_catch_notice(self):
        """
        The notice of a catch on the world HUD, for a kibo whose species was caught before.

        Returns:
            bool: If the notice shows
        """
        if not self.appear(CATCH_NOTICE):
            return False
        if self.caught_kibo is None:
            name = OCR_CATCH_NOTICE_NAME.ocr_single_line(self.device.image)
            try:
                self.caught_kibo = KiboSpecies.find_ocr(name)
            except Exception:
                logger.warning(f'Unknown kibo caught: {name!r}')
            logger.attr('KiboCaught', self.caught_kibo)
        return True

    def catch(self, card='cheapest', reserve=0, throws=3, skip_first_screenshot=True):
        """
        Catch the kibo in front of the player.

        Args:
            card (str): 'cheapest' or a card family, see card_choose()
            reserve (int): Cards of a kind to keep
            throws (int): Throws at a kibo before giving up

        Returns:
            str: 'caught';
                'none' if no kibo came under the crosshair;
                'missed' if every throw missed;
                'no_card' if no card is left above the reserve;
                'refused' if star-link mode does not open, e.g. in a fight

        Pages:
            in: page_main, a wild kibo in front of the player within ~25 m
            out: page_main
        """
        logger.hr('Kibo catch', level=2)
        self.caught_kibo = None
        self.kibo_seen = False
        result = None
        thrown = 0
        entered = 0
        card_checked = False
        # After a hit the star-link plays 6 s or more with the rate gone for a while, a kibo caught before
        # ends on the StarLink banner without a showcase; after a miss the plain crosshair stays
        miss_timer = Timer(8, count=16)
        # Back on the world HUD after a throw, the notice of the catch follows the StarLink banner
        notice_timer = Timer(6, count=12)
        for _ in self.loop(skip_first=skip_first_screenshot):
            if result is not None and self.is_in_main():
                break
            if self.handle_get_pet():
                result = 'caught'
                continue
            if thrown and result is None and self.appear(STARLINK_SUCCESS):
                logger.info('Star-link success')
                result = 'caught'
                continue
            if self.is_in_main():
                if result is not None:
                    break
                if thrown:
                    # Star-link mode closes by itself after a catch
                    if self.handle_catch_notice():
                        result = 'caught'
                        break
                    if not notice_timer.started():
                        notice_timer.start()
                    if notice_timer.reached():
                        logger.warning('Star-link mode closed without a catch')
                        result = 'missed'
                        break
                    continue
                if entered >= 3:
                    logger.warning('Star-link mode does not open')
                    result = 'refused'
                    break
                if self.handle_starlink_enter():
                    entered += 1
                continue
            notice_timer.clear()
            if not self.is_in_starlink():
                # The star-link playing over the HUD, a popup
                if self.ui_additional():
                    continue
                continue
            # In star-link mode
            entered = 0
            if result is not None:
                self.handle_starlink_exit()
                continue
            if thrown:
                if self.is_target_locked():
                    # The kibo is still under the crosshair, or the star-link plays
                    miss_timer.clear()
                    continue
                if not miss_timer.started():
                    miss_timer.start()
                if not miss_timer.reached():
                    continue
                logger.info('Star-link missed')
                miss_timer.clear()
                if thrown >= throws:
                    logger.warning(f'Kibo not caught after {thrown} throws')
                    result = 'missed'
                    continue
            if not card_checked:
                if self.starlink_card_set(card=card, reserve=reserve) is None:
                    result = 'no_card'
                    continue
                card_checked = True
            if not self.starlink_aim():
                result = 'missed' if thrown else 'none'
                continue
            thrown += 1
            self.kibo_seen = True

        logger.attr('KiboCatch', f'{result}, {self.caught_kibo}')
        return result
