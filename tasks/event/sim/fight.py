"""
The trial at the end of a phase of a training sim: a dungeon with a team the game lends, fought by hand.

Seen on JP 2026-12-22 (刃鸣！狩猎盛典！, trial 1): the story of the trial, a walk ahead to the place of the enemies, then
two minutes for as much score as can be had, a wave after the other. CHALLENGE FAILED below 3,000 points with 再挑战
for free, BATTLE RESULTS above.
"""
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from assets.combat.state.asset import COMBAT_EXIT
from assets.event.sim.asset import SIM_RESULT_CHECK, SIM_RUN_CHECK
from module.ocr.ocr import Ocr
from tasks.combat.combat import Combat
from tasks.combat.enemy import enemy_bars

# The only question of a trial: 该剧情已经看过, 是否跳过
OCR_SIM_FIGHT_QUESTION = Ocr((250, 328, 1030, 358), name='OCR_SIM_FIGHT_QUESTION')
SKIP_WORDS = ('跳过', 'スキップ')


class SimFight(Combat):
    combat_auto_exists = False
    combat_manual_reason = 'A trial of a training sim has no auto battle, fight by hand'
    # The first enemies were met, the walk ahead is over
    sim_fight_met = False

    def is_combat_executing(self):
        # The goals stand lower than in a dungeon, over whatever is behind them
        return self.appear(COMBAT_EXIT)

    def is_combat_approach(self):
        return not self.sim_fight_met

    def combat_manual_reset(self):
        super().combat_manual_reset()
        self.sim_fight_met = False

    def combat_manual_step(self):
        if not self.sim_fight_met and (enemy_bars(self.device.image) or self.is_combo()):
            self.sim_fight_met = True
        super().combat_manual_step()

    def combat_progress_update(self, hud=True):
        # The clock of the trial ends it
        return 0.

    def handle_combat_popup(self):
        if not self.appear(POPUP_CONFIRM, interval=2):
            return False
        text = OCR_SIM_FIGHT_QUESTION.ocr_single_line(self.device.image)
        if any(word in text for word in SKIP_WORDS):
            logger.info('Skip the story of the trial')
            self.device.click(POPUP_CONFIRM)
            return True
        return False

    def combat_execute_end(self):
        if self.appear(SIM_RESULT_CHECK) or self.appear(SIM_RUN_CHECK):
            return True
        return super().combat_execute_end()
