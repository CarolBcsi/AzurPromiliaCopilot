import re

from alasio.base.scheduler.task_entry import alasio_task
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.crisis.page.asset import CRISIS_TIER_SELECTED
from module.base.button import get_button
from module.ocr.ocr import DigitCounter, Ocr
from tasks.base.page import page_crisis
from tasks.combat.combat import Combat
from tasks.crisis.keywords import CrisisStage

# The tier column at the left, it scrolls
OCR_CRISIS_TIER = (20, 85, 100, 560)
# Stage rows of the selected tier
OCR_CRISIS_ROWS = (190, 140, 570, 520)
# Title of the stage card on the right, the card is a bit tilted
OCR_CRISIS_TITLE = (800, 70, 1110, 160)
# 消耗： [ticket] 1 on the card
OCR_CRISIS_COST = (1152, 446, 1175, 477)
# Key counters at the top: 异辉晶钥石 (currency 412, surprise stages, x/5) on the left,
# 晶钥石 (currency 411, regular stages, x/10) on the right
OCR_TICKET = {
    'catalog': {412: (850, 22, 935, 53), 411: (1005, 22, 1100, 53)},
    'chest': {412: (1015, 30, 1075, 63), 411: (1165, 30, 1228, 63)},
}
TICKET_TOTAL = {412: 5, 411: 10}
ROMAN = ['', 'I', 'II', 'III', 'IV', 'V', 'VI']


def normalize_tier(text):
    """
    The tier numerals come back as 'II', 'Ⅱ', 'Ⅲ', '1' ...
    """
    text = text.replace(' ', '').replace('Ⅰ', 'I').replace('Ⅱ', 'II').replace('Ⅲ', 'III')
    text = text.replace('1', 'I').replace('l', 'I').replace('|', 'I')
    if text in ('I', 'II', 'III', 'IV', 'V'):
        return text
    return ''


def normalize_name(text):
    # Rows end with a dotted leader, OCR mixes full and half width commas
    return re.sub(r'[\s.。·…,，、]', '', text)


class Crisis(Combat):
    crisis_stage: CrisisStage = None

    @property
    def crisis_tier(self):
        return ROMAN[self.crisis_stage.difficulty]

    @property
    def crisis_currency(self):
        # (('currency', 411, 1),)
        return self.crisis_stage.cost[0][1]

    def crisis_tiers(self):
        """
        Returns:
            dict[str, BoxedResult]: Visible tiers and where they are
        """
        tiers = {}
        for result in Ocr(OCR_CRISIS_TIER, name='CrisisTier').detect_and_ocr(self.device.image):
            tier = normalize_tier(result.ocr_text)
            if tier:
                tiers[tier] = result
        return tiers

    def crisis_tier_selected(self):
        """
        The selected tier is a white disc with a thumbs-up level badge right under it,
        detection OCR does not see its numeral, read it as a single line above the badge

        Returns:
            str | None:
        """
        if not self.appear(CRISIS_TIER_SELECTED):
            return None
        y = get_button(CRISIS_TIER_SELECTED).area[1]
        text = Ocr((28, y - 46, 92, y - 6), name='CrisisTierSelected').ocr_single_line(self.device.image)
        return normalize_tier(text) or None

    def crisis_tier_set(self, tier, skip_first_screenshot=True):
        """
        Pages:
            in: page_crisis
            out: page_crisis, tier selected
        """
        logger.hr('Crisis tier set', level=2)
        click_timer = Timer(2, count=3)
        swipe_timer = Timer(3, count=3)
        for _ in self.loop(skip_first=skip_first_screenshot, timeout=30):
            tiers = self.crisis_tiers()
            selected = self.crisis_tier_selected()
            logger.attr('CrisisTier', selected)
            if selected == tier:
                return True
            if tier in tiers:
                if click_timer.reached():
                    self.device.click(tiers[tier].button)
                    click_timer.reset()
                continue
            # Tier I is above the visible part of the column
            if swipe_timer.reached():
                self.device.drag((60, 200), (60, 420), name='CRISIS_TIER_SWIPE')
                swipe_timer.reset()
                continue
        logger.warning(f'Crisis tier {tier} not found')
        return False

    def crisis_stage_set(self, stage, skip_first_screenshot=True):
        """
        Pages:
            in: page_crisis, tier selected
            out: page_crisis, stage selected
        """
        logger.hr('Crisis stage set', level=2)
        names = [normalize_name(n.strip()) for n in (stage.cn, stage.jp) if n]
        click_timer = Timer(2, count=3)
        for _ in self.loop(skip_first=skip_first_screenshot, timeout=30):
            title = Ocr(OCR_CRISIS_TITLE, name='CrisisTitle').detect_and_ocr(self.device.image)
            if any(name in normalize_name(r.ocr_text) for r in title for name in names):
                logger.info(f'Stage selected: {stage.name}')
                return True
            if click_timer.reached():
                for row in Ocr(OCR_CRISIS_ROWS, name='CrisisRows').detect_and_ocr(self.device.image):
                    text = normalize_name(row.ocr_text)
                    if any(name in text or (len(text) >= 4 and text in name) for name in names):
                        self.device.click(row.button)
                        click_timer.reset()
                        break
                else:
                    logger.warning(f'Stage {stage.cn} not in the list')
                    click_timer.reset()
                continue
        logger.warning(f'Crisis stage {stage.name} not selected')
        return False

    def ticket_read(self, currency, where='catalog'):
        """
        Args:
            currency (int): 411 for 晶钥石, 412 for 异辉晶钥石
            where (str): catalog, chest

        Returns:
            int | None: Keys owned, None if not readable on this screenshot
        """
        area = OCR_TICKET[where].get(currency)
        if area is None:
            return None
        current, _, total = DigitCounter(area, name=f'Key{currency}').ocr_single_line(self.device.image)
        if total != TICKET_TOTAL[currency]:
            return None
        return current

    def ticket_get(self, where='catalog', currency=None, skip_first_screenshot=True):
        """
        Read a key counter, retrying for a moment while the page animates,
        and write it to the dashboard.

        Args:
            where (str): catalog, chest
            currency (int): Default to the currency of the stage to run

        Returns:
            int | None:
        """
        if currency is None:
            currency = self.crisis_currency
        for _ in self.loop(skip_first=skip_first_screenshot, timeout=2):
            ticket = self.ticket_read(currency, where)
            if ticket is not None:
                logger.attr(f'CrisisKey{currency}', ticket)
                record = self.config.CrisisKey if currency == 411 else self.config.CrisisKeySurprise
                record.set(ticket, error='cap')
                return ticket
        logger.warning(f'Crisis key {currency} not readable')
        return None

    def combat_resource_get(self):
        return self.ticket_get('catalog')

    def combat_resource_get_chest(self):
        return self.ticket_get('chest')

    @alasio_task('Crisis')
    def run(self):
        self.crisis_stage = CrisisStage.find(self.config.Crisis.Stage)
        logger.attr('CrisisStage', self.crisis_stage.name)
        self.config.CrisisRunsToday.update()
        limit = 0
        if self.config.Crisis.Runs:
            limit = self.config.Crisis.Runs - self.config.CrisisRunsToday.Value
            if limit <= 0:
                logger.info('Reached the runs of today')
                self.config.task_delay(server_update=True)
                return
        self.combat_leftover()
        self.ui_ensure(page_crisis)
        if not self.crisis_tier_set(self.crisis_tier) or not self.crisis_stage_set(self.crisis_stage):
            logger.error(f'Crisis stage {self.crisis_stage.cn} not found, '
                         f'it may not be unlocked yet, please choose another one')
            self.config.task_delay(server_update=True)
            return
        cost = self.crisis_stage.cost[0][2]
        done = self.combat(cost=cost, limit=limit)
        if self.combat_claimed:
            self.config.CrisisRunsToday.add(self.combat_claimed)
        if done:
            self.combat_call_quests()
        if self.combat_defeated:
            logger.error(f'Lost the fight of {self.crisis_stage.cn}, the team is not strong enough, '
                         f'please choose a stage of a lower tier')
        self.config.task_delay(server_update=True)
