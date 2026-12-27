"""
Game time. The world has a clock that a player may move on (时间调整, system 95, opened by 夏露露村见闻): the sun
next to the level on the main menu opens the dialog 时间调整:

    左右拖动调整时间
    当前 6:28
    ---------------[7:00]-----9:00-----11:00-----13:0 [次日 »]
               取消            确定

The coming hours lie on a timeline, the time chosen is the white bubble over the knob (7:00, the next whole hour, when
the dialog opens at 6:28), dragging moves it, later hours run on into the next day (次日). 确定 sets the clock.

A step that waits for a time of day ("寻找可疑的营地 (在10点到14点继续)", 等到第二天白天, 在附近等待夜晚降临) goes
on once the clock is in its window: a player moves the clock instead of waiting (owner 12-03: "游戏时间可以自己调整的").
"""
import re

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.story.time.asset import TIME_CANCEL, TIME_CHECK, TIME_CONFIRM
from module.ocr.ocr import Ocr
from tasks.base.page import MENU_GOTO_TIME, page_menu, page_time
from tasks.base.ui import UI

# 当前6:28
OCR_TIME_NOW = Ocr((590, 184, 690, 211), name='OCR_TIME_NOW')
# The hour labels under the timeline, the chosen one in its bubble
OCR_TIME_LINE = Ocr((300, 418, 1000, 452), name='OCR_TIME_LINE')
TIME_PATTERN = re.compile(r'(\d{1,2})\s*[:：.]\s*(\d{2})')
# The timeline, where the knob is dragged along
TIMELINE_Y = 412
TIMELINE_X = (330, 950)
# Screen px per hour of the timeline: 7:00 at 640, 9:00 at 742, 11:00 at 845 (survey menu_sun_icon_2)
PX_PER_HOUR = 51.3
# The bubble of the chosen time is white: pixels brighter than 220 in all channels in its OCR box (~450 on the survey
# capture), the other labels are grey on the dark dialog (none)
BUBBLE_WHITE = 100
# Drags at most before giving up a time
TIME_DRAGS = 6


def parse_time(text):
    """
    Args:
        text (str): '当前6:28', '7:00'

    Returns:
        float | None: Hours, 6.4667
    """
    matched = TIME_PATTERN.search(text or '')
    if matched is None:
        return None
    hour, minute = int(matched.group(1)), int(matched.group(2))
    if not (0 <= hour <= 24 and 0 <= minute < 60):
        return None
    return hour % 24 + minute / 60


def hours_ahead(hour, now):
    """
    Returns:
        float: Hours from `now` to the next time the clock shows `hour`, 0 to 24
    """
    return (hour - now) % 24


def window_hour(window, now):
    """
    The hour a player sets for a window: none if the clock is in it, its start otherwise.

    Args:
        window (TimeWindow):
        now (float): Game time, hours

    Returns:
        int | None: Hour to set, None if the step can go on now
    """
    if window.contains(now):
        return None
    return window.start % 24


class GameTime(UI):
    def game_time_now(self):
        """
        Returns:
            float | None: The clock, hours, None if unreadable

        Pages:
            in: page_time
        """
        return parse_time(OCR_TIME_NOW.ocr_single_line(self.device.image))

    def game_time_chosen(self):
        """
        Returns:
            tuple[float, float] | None: The time in the bubble (hours) and the bubble's screen x, None if not found

        Pages:
            in: page_time
        """
        best = None
        for result in OCR_TIME_LINE.detect_and_ocr(self.device.image):
            hour = parse_time(result.ocr_text)
            if hour is None:
                continue
            x1, y1, x2, y2 = (int(v) for v in result.box)
            white = int((self.device.image[y1:y2, x1:x2].min(axis=2) > 220).sum())
            if white < BUBBLE_WHITE:
                continue
            if best is None or white > best[2]:
                best = (hour, (x1 + x2) / 2, white)
        if best is None:
            return None
        return best[0], best[1]

    def game_time_read(self, skip_first_screenshot=True):
        """
        The clock and the time chosen once two reads agree (the dialog fades in).

        Returns:
            tuple[float, float, float] | None: now, the chosen time and the bubble x

        Pages:
            in: page_time
        """
        last = None
        timeout = Timer(5, count=10).start()
        for _ in self.loop(skip_first=skip_first_screenshot):
            if timeout.reached():
                logger.warning('Game time not readable')
                return None
            if not self.appear(TIME_CHECK):
                continue
            now = self.game_time_now()
            chosen = self.game_time_chosen()
            if now is None or chosen is None:
                last = None
                continue
            read = (now, chosen[0], chosen[1])
            if last is not None and last[:2] == read[:2]:
                logger.attr('GameTime', f'now {now:.2f}, chosen {chosen[0]:.2f} at x {chosen[1]:.0f}')
                return read
            last = read

    def game_time_look(self):
        """
        The clock, and nothing is moved. An account that has no 时间调整 yet stays on the menu: ui_ensure() would wait.

        Returns:
            float | None: Hours

        Pages:
            in: Any
            out: page_main
        """
        self.ui_ensure(page_menu)
        now = None
        timeout = Timer(5, count=10).start()
        for _ in self.loop():
            if timeout.reached():
                break
            if self.appear(TIME_CHECK):
                read = self.game_time_read()
                now = read[0] if read is not None else None
                self.game_time_close(TIME_CANCEL)
                break
            if self.ui_page_appear(page_menu, interval=2):
                self.device.click(MENU_GOTO_TIME)
                continue
        self.ui_goto_main()
        return now

    def game_time_set(self, hour):
        """
        Move the game clock on to a whole hour, the next time it shows it.

        Args:
            hour (int): 0 to 23

        Returns:
            bool: True if the clock was set to it, False if it is there already or the timeline did not get there

        Pages:
            in: Any
            out: page_menu
        """
        logger.hr(f'Game time set {hour}:00', level=2)
        self.ui_ensure(page_time)
        # Drag the knob by the hours left, the px per hour measured by each drag (the timeline may scroll under a
        # fixed knob, a drag then moves the time the other way)
        gain = PX_PER_HOUR
        for _ in range(TIME_DRAGS):
            read = self.game_time_read()
            if read is None:
                break
            now, chosen, x = read
            if int(now) == hour % 24:
                logger.info(f'Game time is {now:.2f} already')
                self.game_time_close(TIME_CANCEL)
                return False
            left = hours_ahead(hour, now) - hours_ahead(chosen, now)
            if abs(left) < 0.5:
                self.game_time_close(TIME_CONFIRM)
                logger.info(f'Game time set to {hour}:00')
                return True
            dx = left * gain
            end = min(max(x + dx, TIMELINE_X[0]), TIMELINE_X[1])
            self.device.drag((x, TIMELINE_Y), (end, TIMELINE_Y), point_random=(0, 0, 0, 0), name='TIME_DRAG')
            moved = self.game_time_read()
            if moved is None:
                break
            change = hours_ahead(moved[1], now) - hours_ahead(chosen, now)
            if abs(change) >= 0.5:
                gain = (end - x) / change
            else:
                # Nothing moved: the time cannot go before the next hour, the drag went the wrong way
                gain = -gain
            logger.attr('TimeDrag', f'{end - x:+.0f} px: {change:+.1f} h, {gain:.1f} px/h')
        logger.warning(f'Game time could not be set to {hour}:00')
        self.game_time_close(TIME_CANCEL)
        return False

    def game_time_close(self, button):
        """
        Pages:
            in: page_time
            out: page_menu
        """
        for _ in self.loop():
            if self.ui_page_appear(page_menu):
                return
            if self.appear_then_click(button, interval=2):
                continue
