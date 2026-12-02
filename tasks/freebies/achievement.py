from alasio.base.timer import Timer
from alasio.logger import logger

from assets.freebies.asset import ACHIEVEMENT_CHECK, ACHIEVEMENT_REWARD_CHECK
from module.base.button import ClickButton
from module.ocr.ocr import DigitCounter, Ocr
from tasks.base.page import page_achievement
from tasks.base.ui import UI

# The badge under the chest: achievement points and the points of the next milestone, e.g. "+199/200".
# Points come in by themselves as achievements are reached, the milestones (achievement_award, every
# 100 points: 100 秘虹晶 + 2000 尤尼, then more) wait for a tap on the chest.
OCR_ACHIEVEMENT_POINTS = DigitCounter((278, 654, 354, 677), name='OCR_ACHIEVEMENT_POINTS')
ACHIEVEMENT_CHEST = ClickButton((286, 602, 338, 650), name='ACHIEVEMENT_CHEST')
# 成就奖励, the list of the milestones the chest opens: a milestone that can be claimed has 领取
OCR_ACHIEVEMENT_REWARD = Ocr((340, 140, 960, 600), name='OCR_ACHIEVEMENT_REWARD')
# A tap beside the list closes it
ACHIEVEMENT_REWARD_CLOSE = ClickButton((1060, 600, 1240, 690), name='ACHIEVEMENT_REWARD_CLOSE')


class AchievementReward(UI):
    def achievement_points(self):
        """
        Returns:
            tuple[int, int]: Achievement points and the points of the next milestone, (0, 0) if unreadable

        Pages:
            in: page_achievement
        """
        # The badge fades in with the page
        for _ in self.loop(timeout=3):
            if not self.appear(ACHIEVEMENT_CHECK):
                continue
            current, _, total = OCR_ACHIEVEMENT_POINTS.ocr_single_line(self.device.image)
            if total:
                return current, total
        return 0, 0

    def achievement_claim_milestone(self):
        """
        Tap the chest of a reached milestone and take its reward.

        Returns:
            bool: If a reward was received

        Pages:
            in: page_achievement
            out: page_achievement
        """
        claimed = False
        listed = False
        back = Timer(2, count=4)
        self.interval_clear(ACHIEVEMENT_CHEST)
        for _ in self.loop(timeout=30):
            if self.handle_reward():
                claimed = True
                back.clear()
                continue
            if self.appear(ACHIEVEMENT_REWARD_CHECK):
                back.clear()
                listed = True
                buttons = OCR_ACHIEVEMENT_REWARD.matched_ocr(self.device.image, '领取')
                buttons = [b for b in buttons if b.ocr_text == '领取']
                if buttons:
                    if self.get_interval_timer(buttons[0].button, interval=3).reached():
                        logger.info('Achievement milestone claim')
                        self.device.click(buttons[0].button)
                        self.interval_reset(buttons[0].button, interval=3)
                    continue
                if self.appear_then_click(ACHIEVEMENT_REWARD_CLOSE, interval=3):
                    continue
                continue
            if self.appear(ACHIEVEMENT_CHECK):
                if claimed or listed:
                    # Back on the page after the reward, or the list had nothing
                    if not back.started():
                        back.start()
                    if back.reached():
                        break
                    continue
                if self.get_interval_timer(ACHIEVEMENT_CHEST, interval=3).reached():
                    logger.info('Achievement milestone reached, open its chest')
                    self.device.click(ACHIEVEMENT_CHEST)
                    self.interval_reset(ACHIEVEMENT_CHEST, interval=3)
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
