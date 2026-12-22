"""
试炼, the endless trial of a training sim: a fight with the lent team for points, on top of the final score of an
ending that was reached. Two missions ask for its total.
"""
import re

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.event.sim.asset import SIM_ENDLESS_RESULT
from module.base.button import ClickButton
from module.ocr.ocr import Ocr
from tasks.event.sim.fight import SimFight
from tasks.event.sim.page import SIM_TRIAL_GO
from tasks.event.sim.reward import SimReward

SIM_HUB_ENDLESS = ClickButton((1112, 455, 1126, 485), name='SIM_HUB_ENDLESS')
# The arrow of 前往试炼
SIM_ENDLESS_GO = ClickButton((1200, 636, 1222, 658), name='SIM_ENDLESS_GO')
OCR_SIM_ENDLESS_SCORE = Ocr((770, 246, 930, 296), name='OCR_SIM_ENDLESS_SCORE')
SIM_ENDLESS_LEAVE = ClickButton((950, 610, 1050, 630), name='SIM_ENDLESS_LEAVE')
# What a fight adds at least, 700 on 12-22
SIM_ENDLESS_POINTS = 700


class SimEndless(SimReward):
    def sim_endless(self, missions):
        """
        Args:
            missions (list[SimQuest]): Missions that are left

        Returns:
            bool: If a fight was fought

        Pages:
            in: page of the sim
            out: page of the sim
        """
        record = self.sim_record()
        best = max([record.get('best', 0)] + [row.have for row in missions if not row.is_endless and row.have > 1000])
        needs = [row.need for row in missions if row.is_endless and row.need <= best + SIM_ENDLESS_POINTS]
        if not needs or record.get('tried', 0) >= best:
            return False
        logger.hr(f'Sim endless trial, {best} for {needs}', level=2)
        self.sim_record_set(tried=best)
        score = self.sim_endless_fight()
        logger.attr('SimEndlessScore', score)
        return True

    def sim_endless_fight(self):
        """
        Returns:
            int: Its total

        Pages:
            in: page of the sim
            out: page of the sim
        """
        fighting = fought = False
        score = 0
        counted = Timer(4, count=6)
        for _ in self.loop():
            page = self.sim_page()
            if page == 'hub':
                if fought:
                    return score
                self.click_interval(SIM_HUB_ENDLESS, interval=6)
                continue
            if self.appear(SIM_ENDLESS_RESULT):
                fighting, fought = False, True
                # The score counts up
                if counted.start().reached():
                    text = OCR_SIM_ENDLESS_SCORE.ocr_single_line(self.device.image)
                    score = int(''.join(re.findall(r'\d', text)) or 0)
                    self.click_interval(SIM_ENDLESS_LEAVE, interval=5)
                continue
            if self.handle_sim_guide():
                continue
            if page == 'trial_team':
                if self.click_interval(SIM_TRIAL_GO, interval=5):
                    fighting = True
                continue
            if fighting:
                SimFight(config=self.config, device=self.device).combat_execute()
                fighting = False
                continue
