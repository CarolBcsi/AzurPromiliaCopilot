from alasio.base.timer import Timer
from alasio.logger import logger

from assets.freebies.asset import ACHIEVEMENT_CHECK, ACHIEVEMENT_REWARD_CHECK
from module.base.button import ClickButton
from module.base.words import variants
from module.ocr.ocr import DigitCounter, Ocr
from tasks.base.page import page_achievement
from tasks.base.ui import UI

# The badge under the chest: achievement points and the points of the next milestone, e.g. "+610/700".
# Points come in by themselves as achievements are reached, the milestones (achievement_award, every
# 100 points from 100..2200: 100 秘虹晶 + 2000 尤尼, then more) wait for a tap on the chest.
# Box x=264..384 covers 3- and 4-digit counters like "610/700" and "1200/1300" without clipping trailing digits.
OCR_ACHIEVEMENT_POINTS = DigitCounter((264, 652, 384, 680), name='OCR_ACHIEVEMENT_POINTS')
ACHIEVEMENT_CHEST = ClickButton((286, 602, 338, 650), name='ACHIEVEMENT_CHEST')
# 成就奖励, the list of the milestones the chest opens: a milestone that can be claimed has 领取
OCR_ACHIEVEMENT_REWARD = Ocr((340, 140, 960, 600), name='OCR_ACHIEVEMENT_REWARD')
ACHIEVEMENT_CLAIM_TEXTS = variants('领取')
# A tap beside the list closes it
ACHIEVEMENT_REWARD_CLOSE = ClickButton((1060, 600, 1240, 690), name='ACHIEVEMENT_REWARD_CLOSE')
# Official achievement_award.json milestones are multiples of 100 (100..2200); guard against clipped OCR like 610/70
ACHIEVEMENT_MILESTONE_STEP = 100
ACHIEVEMENT_REWARD_SWIPE_START = (640, 520)
ACHIEVEMENT_REWARD_SWIPE_END = (640, 260)


def is_valid_achievement_milestone(total: int) -> bool:
    """True when `total` matches an official achievement_award.json milestone (positive multiple of 100)."""
    return total >= ACHIEVEMENT_MILESTONE_STEP and total % ACHIEVEMENT_MILESTONE_STEP == 0


class AchievementReward(UI):
    def achievement_points(self):
        """
        Returns:
            tuple[int, int]: Achievement points and the points of the next milestone, (0, 0) if unreadable

        Pages:
            in: page_achievement
        """
        # The badge fades in with the page; reject clipped totals (e.g. "610/70" instead of "610/700")
        for _ in self.loop(timeout=3):
            if not self.appear(ACHIEVEMENT_CHECK):
                continue
            current, _, total = OCR_ACHIEVEMENT_POINTS.ocr_single_line(self.device.image)
            if is_valid_achievement_milestone(total):
                return current, total
            if total:
                logger.warning(f'Ignoring clipped achievement counter {current}/{total}')
        return 0, 0

    def achievement_claim_milestone(self):
        """
        Tap the chest of a reached milestone and take its reward.
        Scrolls down the 成就奖励 list if top rows (100/200/300) are already claimed.

        Returns:
            bool: If a reward was received

        Pages:
            in: page_achievement
            out: page_achievement
        """
        claimed = False
        listed = False
        scrolls = 0
        back = Timer(2, count=4)
        self.interval_clear(ACHIEVEMENT_CHEST)
        self.interval_clear(ACHIEVEMENT_REWARD_CLOSE)
        for _ in self.loop(timeout=30):
            if self.handle_reward():
                claimed = True
                back.clear()
                continue
            if self.appear(ACHIEVEMENT_REWARD_CHECK):
                back.clear()
                listed = True
                buttons = OCR_ACHIEVEMENT_REWARD.matched_ocr(self.device.image, ACHIEVEMENT_CLAIM_TEXTS)
                buttons = [b for b in buttons if b.ocr_text in ACHIEVEMENT_CLAIM_TEXTS]
                if buttons:
                    self.claims_forget(buttons[0].button)
                    if self.click_interval(buttons[0].button, interval=3):
                        logger.info('Achievement milestone claim')
                    continue
                if not claimed and scrolls < 4:
                    scrolls += 1
                    logger.info(f'Achievement milestone list: no 领取 visible, scrolling down ({scrolls}/4)')
                    self.device.swipe(
                        ACHIEVEMENT_REWARD_SWIPE_START,
                        ACHIEVEMENT_REWARD_SWIPE_END,
                        name='ACHIEVEMENT_REWARD_SCROLL',
                    )
                    continue
                if self.click_interval(ACHIEVEMENT_REWARD_CLOSE, interval=3):
                    continue
                continue
            if self.appear(ACHIEVEMENT_CHECK):
                if claimed or listed:
                    # Back on the page after the reward, or the list had nothing
                    back.start()
                    if back.reached():
                        break
                    continue
                if self.click_interval(ACHIEVEMENT_CHEST, interval=3):
                    logger.info('Achievement milestone reached, open its chest')
                continue
        return claimed

    def achievement_claim(self):
        """
        Claim the achievement point milestones that are reached.

        Returns:
            int: Milestones claimed

        Pages:
            in: Any
            out: page_achievement
        """
        logger.hr('Achievement', level=2)
        self.ui_ensure(page_achievement)
        claimed = 0
        # Several milestones may wait, each is shown after the previous one is taken
        for _ in range(5):
            points, milestone = self.achievement_points()
            logger.attr('AchievementPoints', f'{points}/{milestone}')
            if not milestone or points < milestone:
                break
            if not self.achievement_claim_milestone():
                logger.warning(f'Achievement milestone {milestone} reached but nothing was received')
                break
            claimed += 1
        logger.attr('AchievementClaimed', claimed)
        return claimed
