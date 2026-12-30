import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.freebies.asset import JOURNEY_CHECK
from module.base.button import ClickButton
from module.ocr.ocr import DigitCounter, Ocr
from tasks.base.page import page_journey
from tasks.base.popup import CLAIMS_MAX
from tasks.base.ui import UI
from tasks.freebies.notice import red_dots

# Left tabs of 星之旅录, red dot at the upper right corner of a tab, the tab is ~70 px high below it.
# The dot of the selected tab merges into its coral frame and is not found, which is fine:
# the selected tab is claimed first.
JOURNEY_TAB_DOTS = (185, 75, 235, 470)
# A strip at the left edge of the task rows. A finished row that can be claimed is orange,
# (253, 221, 167); rows in progress are white (253, 249, 243), claimed rows grey (231, 223, 215).
JOURNEY_ROW_STRIP = (265, 90, 290, 600)
# Points of 旅录积分, e.g. "213/300"
OCR_JOURNEY_POINTS = DigitCounter((135, 628, 251, 669), name='OCR_JOURNEY_POINTS')
# Milestones of the points track: x range of the threshold pill, x centre of the chest.
# The pill is orange once the points reach it, the chest turns dark with a green check once claimed.
# Only milestones 50 / 120 / 190 / 220 / 260 (regular gacha tickets 501000) are claimed automatically;
# the 300-point grand prize (1520901 时光留驻之约, 10-choose-1 5-star 灵子 selector box) is deliberately
# skipped so players always claim and pick it themselves.
JOURNEY_CHESTS = (
    (300, 335, 376),
    (443, 483, 523),
    (593, 632, 672),
    (743, 780, 822),
    (890, 930, 970),
)


def orange_mask(image, area):
    x1, y1, x2, y2 = area
    pixels = image[y1:y2, x1:x2].astype(np.int16)
    r, g, b = pixels[..., 0], pixels[..., 1], pixels[..., 2]
    return (r > 235) & (g > 150) & (r - b > 55)


class JourneyReward(UI):
    def journey_claimable_row(self):
        """
        Returns:
            ClickButton | None: The first orange task row
        """
        mask = orange_mask(self.device.image, JOURNEY_ROW_STRIP)
        x1, y1, _, _ = JOURNEY_ROW_STRIP
        groups = []
        for y in np.where(mask.sum(axis=1) >= 15)[0]:
            if groups and y - groups[-1][1] <= 2:
                groups[-1][1] = y
            else:
                groups.append([y, y])
        for top, bottom in groups:
            if bottom - top >= 30:
                return ClickButton((300, top + y1 + 5, 560, bottom + y1 - 5), name='JOURNEY_ROW')
        return None

    def journey_tabs(self):
        """
        Returns:
            list[tuple[str, ClickButton]]: Title and button of the unselected tabs with a red dot
        """
        tabs = []
        for _, y in red_dots(self.device.image, JOURNEY_TAB_DOTS):
            # The label is 20-40 px below the dot, e.g. 筑梦据点, 旅仲間の手記 of JP is wider
            title = Ocr((100, y + 15, 222, y + 50), name='OCR_JOURNEY_TAB').ocr_single_line(self.device.image)
            tabs.append((title, ClickButton((60, y + 10, 200, y + 60), name='JOURNEY_TAB')))
        return tabs

    def journey_tab_open(self, title, button):
        """
        Click a tab until it is selected: its dot is no longer found, it merges into the frame
        of the selected tab. A click right after a claim is ignored while the list animates.

        Pages:
            in: page_journey
            out: page_journey, the tab opened
        """
        self.interval_clear(button)
        clicked = False
        for _ in self.loop(timeout=15):
            if self.handle_reward():
                continue
            if not self.appear(JOURNEY_CHECK):
                continue
            if title not in [t for t, _ in self.journey_tabs()]:
                break
            # Some tabs (e.g. 大冒险家) keep a visible red dot even after selection until their row is claimed;
            # since journey_claim_all() drains the previous tab first, seeing an orange claimable row confirms
            # the newly clicked tab is already open.
            if clicked and self.journey_claimable_row() is not None:
                break
            if self.get_interval_timer(button, interval=2).reached():
                self.device.click(button)
                self.interval_reset(button, interval=2)
                clicked = True
        else:
            logger.warning(f'Journey tab {title} not opened')
        # The rows of the tab slide in
        settle = Timer(1, count=2).start()
        for _ in self.loop():
            if settle.reached():
                break

    def journey_claimable_chest(self):
        """
        Returns:
            ClickButton | None: The first chest the points reach and that is not claimed yet
        """
        image = self.device.image
        for x1, x2, x in JOURNEY_CHESTS:
            if orange_mask(image, (x1, 656, x2, 668)).sum() < 40:
                # Not reached, neither are the next ones
                break
            r, g, b = self.image_color((x - 10, 650, x + 10, 670))
            if r < 110:
                # Claimed: dark chest with a green check, (73, 116, 99); not claimed: light, (133, 166, 168).
                # The page is dark while it fades in, a dark chest is never clicked:
                # clicking a claimed chest opens the item info of its reward
                continue
            return ClickButton((x - 25, 636, x + 25, 686), name=f'JOURNEY_CHEST_{x}')
        return None

    def journey_claim_page(self):
        """
        Claim the orange rows of the opened tab and the reached chests of the points track.

        Returns:
            int: Rewards claimed

        Pages:
            in: page_journey
            out: page_journey
        """
        claimed = 0
        confirm = Timer(1.5, count=3)
        for _ in self.loop():
            if self.handle_reward():
                confirm.clear()
                continue
            if not self.appear(JOURNEY_CHECK):
                confirm.clear()
                continue
            button = self.journey_claimable_row() or self.journey_claimable_chest()
            if button is not None:
                if claimed >= CLAIMS_MAX:
                    logger.warning(f'{button} still there after {claimed} claims, leave it')
                    break
                confirm.clear()
                if self.get_interval_timer(button, interval=2).reached():
                    self.claims_forget(button)
                    logger.info(f'Journey claim {button}')
                    self.device.click(button)
                    self.interval_reset(button, interval=2)
                    claimed += 1
                continue
            if not confirm.started():
                confirm.start()
            if confirm.reached():
                break
        return claimed

    def journey_claim_all(self):
        """
        Claim the finished tasks of every tab of 星之旅录 and the chests of its points track.

        Returns:
            int: Rewards claimed

        Pages:
            in: Any
            out: page_journey
        """
        logger.hr('Journey record', level=2)
        self.ui_ensure(page_journey)
        # The page fades in
        settle = Timer(1.5, count=3).start()
        for _ in self.loop():
            if settle.reached():
                break
        claimed = self.journey_claim_page()
        visited = set()
        for _ in range(8):
            tabs = [tab for tab in self.journey_tabs() if tab[0] not in visited]
            if not tabs:
                break
            title, button = tabs[0]
            logger.info(f'Journey tab with a red dot: {title}')
            visited.add(title)
            self.journey_tab_open(title, button)
            claimed += self.journey_claim_page()

        points, _, total = OCR_JOURNEY_POINTS.ocr_single_line(self.device.image)
        logger.attr('JourneyPoints', f'{points}/{total}')
        logger.attr('JourneyClaimed', claimed)
        return claimed
