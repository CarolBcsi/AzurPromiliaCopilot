import re

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.combat.prepare.asset import CHEST_STAMINA_ICON, STAMINA_ICON
from module.base.button import get_button
from module.ocr.ocr import DigitCounter, Ocr
from tasks.base.ui import UI

STAMINA_TOTAL = 300
# Stamina regenerates 1 point per 6 minutes
STAMINA_MINUTES = 6

# The cost sentence of the chest popup: 可能获得的奖励如下(获取宝箱需要消耗 [icon] 30)
OCR_CHEST_COST = (309, 238, 678, 264)


class StaminaCounter(DigitCounter):
    def after_process(self, result):
        result = super().after_process(result)
        # The drop icon may be read into the text, the counter is what is after it
        result = result.replace(' ', '')
        # The slash read as a 1 on the chest popup: '991300' for 99/300
        if '/' not in result and result.endswith(f'1{STAMINA_TOTAL}') and len(result) > 4:
            result = f'{result[:-4]}/{STAMINA_TOTAL}'
        return result


class CombatStamina(UI):
    """
    Stamina (原初之流), the "N/300" right of a drop icon at the top right.
    The text is right-aligned, so the icon moves with the digit count:
    find the icon first, then read what is right of it.
    """

    def _stamina_read(self, icon, right, top, bottom):
        if not self.appear(icon):
            return None
        area = get_button(icon).area
        ocr = StaminaCounter((area[2] + 1, top, right, bottom), name='Stamina')
        current, _, total = ocr.ocr_single_line(self.device.image)
        if total != STAMINA_TOTAL:
            return None
        return current

    def stamina_read_top(self):
        """
        Pages:
            in: a catalog or the setup page

        Returns:
            int | None: Stamina, None if not readable on this screenshot
        """
        return self._stamina_read(STAMINA_ICON, right=1160, top=21, bottom=53)

    def stamina_read_chest(self):
        """
        Pages:
            in: chest popup

        Returns:
            int | None:
        """
        return self._stamina_read(CHEST_STAMINA_ICON, right=1228, top=32, bottom=62)

    def stamina_get(self, chest=False, skip_first_screenshot=True):
        """
        Read the stamina, retrying for a moment while the page animates,
        and write it to the dashboard.

        Returns:
            int | None: None if it was not readable
        """
        timeout = Timer(2, count=4).start()
        for _ in self.loop(skip_first=skip_first_screenshot):
            stamina = self.stamina_read_chest() if chest else self.stamina_read_top()
            if stamina is not None:
                logger.attr('Stamina', stamina)
                self.config.Stamina.set(stamina, error='cap')
                return stamina
            if timeout.reached():
                logger.warning('Stamina not readable')
                return None
        return None

    def chest_get_cost(self, default):
        """
        Read the cost of the chest from 可能获得的奖励如下(获取宝箱需要消耗 30)

        Args:
            default (int): The cost known from the catalog, used if OCR fails

        Returns:
            int:
        """
        text = Ocr(OCR_CHEST_COST, name='ChestCost').ocr_single_line(self.device.image)
        res = re.search(r'消耗\D*(\d+)', text.replace(' ', ''))
        if res:
            cost = int(res.group(1))
            # The inline icon may be read as a leading 6, e.g. "630"
            if default and cost != default and str(cost).endswith(str(default)):
                cost = default
            if 0 < cost <= 300:
                return cost
        logger.warning(f'Chest cost not readable from {text!r}, assume {default}')
        return default
