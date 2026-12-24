"""
How often a boss or elite can still be fought today, by the game: 「本日剩余挑战次数 5/5」 on its big map panel.

The own count (BossDailyRecord) knows only the kills of this program: not the ones by hand or on another device, and not
a fight whose end it did not see. The number of the game wins over it. It is read once before each visit, so that nobody
walks to a boss with nothing left.

Seen on CN only (12-25: 森彩灵蝶, 菇噜噜, 巨刺凶鸟, all 5/5). The place of the row is told by the round ? at its right
end, no words of a client, so JP is read the same way. A panel that looks different is unreadable, and the own count
goes on.
"""
import time

from alasio.logger import logger

from assets.map.bigmap.asset import BIGMAP_BOSS_COUNT, BIGMAP_DETAIL_CHECK, BIGMAP_MARK_CHECK
from module.base.button import ClickButton, get_button
from module.base.frames import save_frame
from module.base.server_day import server_day
from module.ocr.ocr import DigitCounter, Ocr
from tasks.base.page import BIGMAP_PANEL_CLOSE
from tasks.combat.boss_catch import boss_name_fits
from tasks.kibo.farm import BOSS_DAILY_LIMIT

# Title of the panel of a boss: 16 px lower than the one of a teleport (OCR_BIGMAP_TITLE cuts it in half)
OCR_BOSS_TITLE = Ocr((945, 44, 1255, 80), name='OCR_BIGMAP_BOSS_TITLE')
# The number from the top left of the ? right of it
COUNT_BOX = (-66, 0, -4, 26)
# Seconds from the tap to the panel with its number (1.5 s live)
PANEL_WAIT = 6
# Seconds after 04:00 in which the panel is not asked: with a clock that is a little ahead, the 0 of yesterday would
# take the boss away for the whole new day
RESET_QUIET = 600


class BossCountMixin:
    """
    Mixin of the open-world tasks that fight bosses and elites (requires BigMap).
    """
    # WorldBoss ids whose panel could not be read in this run, they are not looked at again
    _boss_count_unread = frozenset()

    def boss_count_panel(self, boss):
        """
        Args:
            boss (WorldBoss):

        Returns:
            int | None: Fights left today on the panel shown, None if it is not the panel of `boss`, or not readable

        Pages:
            in: page_bigmap_detail
        """
        if not self.appear(BIGMAP_BOSS_COUNT):
            return None
        title = OCR_BOSS_TITLE.ocr_single_line(self.device.image)
        if not boss_name_fits(title, boss):
            logger.info(f'The panel says {title!r}, not {boss.cn}')
            return None
        x, y = get_button(BIGMAP_BOSS_COUNT).area[:2]
        area = (x + COUNT_BOX[0], y + COUNT_BOX[1], x + COUNT_BOX[2], y + COUNT_BOX[3])
        left, _, total = DigitCounter(area, name='OCR_BIGMAP_BOSS_COUNT').ocr_single_line(self.device.image)
        if total != BOSS_DAILY_LIMIT or not 0 <= left <= total:
            return None
        return left

    def boss_count_read(self, boss):
        """
        Look at the panel of a boss on the big map. Nothing on it is tapped, no 传送 and no 追踪.

        Args:
            boss (WorldBoss):

        Returns:
            int | None: Fights left today, None if it cannot be told: the map does not open or cannot be brought there,
                the boss is not known yet (未知气息·头目), the number is not readable

        Pages:
            in: Any
            out: page_main
        """
        left = None
        if self.bigmap_plane_set(boss.plane_id):
            point = self.bigmap_goto(boss.position)
            if point is not None:
                x, y = (int(round(v)) for v in point)
                self.device.click(ClickButton((x - 2, y - 2, x + 3, y + 3), name='BIGMAP_BOSS'))
                left = self._boss_count_wait(boss)
        self.ui_goto_main()
        # One tap each, of a look that is over: a few looks in a row are no stuck screen
        self._map_clicks_forget('BIGMAP_BOSS', BIGMAP_PANEL_CLOSE)
        return left

    def _boss_count_wait(self, boss):
        """
        Returns:
            int | None: Fights left today once two pictures in a row say the same, the panel slides in
        """
        last = None
        panel = False
        for _ in self.loop(timeout=PANEL_WAIT):
            if self.appear(BIGMAP_MARK_CHECK):
                logger.info(f'{boss.cn} is not drawn on the map')
                return None
            if not self.appear(BIGMAP_DETAIL_CHECK):
                continue
            panel = True
            left = self.boss_count_panel(boss)
            if left is not None and left == last:
                return left
            last = left
        if panel:
            logger.warning(f'No count of today on the panel at {boss.cn}, '
                           f'kept as {save_frame(self.device.image, "boss_count", boss.id)}')
        return None

    def boss_left_today(self, boss, record, now=None):
        """
        Ask the game before a visit how often a boss can still be fought today. The own count takes its number over.

        Args:
            boss (WorldBoss):
            record (BossDailyRecord): The own count
            now (float): time.time() if None

        Returns:
            int: Fights left today, by the own count where the game cannot be asked

        Pages:
            in: Any
            out: page_main if the game was asked
        """
        # The day of the look, also if 04:00 comes in the middle of it
        now = time.time() if now is None else now
        left = record.remaining(boss.id, now=now)
        if not left or boss.id in self._boss_count_unread or server_day(now) != server_day(now - RESET_QUIET):
            return left
        read = self.boss_count_read(boss)
        if read is None:
            logger.info(f'{boss.cn}: fights left today not readable, {left} by our own count')
            self._boss_count_unread = self._boss_count_unread | {boss.id}
            return left
        logger.attr('BossLeftToday', f'{boss.cn} {read}/{BOSS_DAILY_LIMIT}')
        if read != left:
            logger.info(f'{boss.cn}: {left} left by our own count, the number of the game is taken')
            record.set_left(boss.id, read, now=now)
            record.save()
        if not read:
            logger.info(f'{boss.cn}: no fight left today, it is skipped until 04:00')
        return read
