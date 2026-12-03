import re

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.page.asset import MENU_BACK
from assets.combat.prepare.asset import SETUP_CHECK
from module.ocr.ocr import Ocr
from tasks.base.page import page_main_quest
from tasks.combat.combat import Combat

# Chapters of 主线委托 (dungeon_entrust_group), as their tabs at the bottom name them
MAIN_QUEST_CHAPTERS = {1: '萨满手札', 2: '祖赞卡神话', 3: '狼神传说', 4: '狂风将至'}
# Stages (dungeon_entrust): code on the card, title, recommended level. Every one costs 30 at the claim
MAIN_QUEST_STAGES = {
    '1-1': ('离故土', 10), '1-2': ('寻生机', 15), '1-3': ('涉万里', 20), '1-4': ('居陌谷', 22),
    '1-5': ('衍子民', 24), '1-6': ('御灾陨', 26), '1-7': ('惘百约', 28), '1-8': ('逢星临', 30),
    '2-1': ('天地混沌', 30), '2-2': ('七灵初生', 32), '2-3': ('世界以成', 34), '2-4': ('万灵懵懂', 36),
    '2-5': ('灾厄环伺', 38), '2-6': ('鏖战求生', 40), '2-7': ('铭继图腾', 42),
    '3-1': ('银河星途', 44), '3-2': ('眸光所向', 45), '3-3': ('无岸之桥', 46), '3-4': ('前路茫茫', 47),
    '3-5': ('悠长回声', 48), '3-6': ('诚祈庇护', 49), '3-7': ('狼神守望', 50),
    '4-1': ('守新土', 50), '4-2': ('祭己身', 51), '4-3': ('镇狂灵', 52), '4-4': ('轮回世', 53),
    '4-5': ('重相逢', 54), '4-6': ('杀机起', 55), '4-7': ('生意灭', 56), '4-8': ('联异族', 57),
    '4-9': ('合众心', 58), '4-10': ('除狂厄', 60),
}
MAIN_QUEST_COST = 30
# The chapter tabs at the bottom of page_main_quest, and the codes on the stage cards ("2-5")
OCR_MAIN_QUEST_CHAPTERS = (80, 645, 1240, 690)
OCR_MAIN_QUEST_STAGES = (430, 190, 1240, 250)
STAGE_CODE = re.compile(r'(\d)-(\d{1,2})')


class MainQuest(Combat):
    """
    主线委托: combat stages of the story in four chapters. A cleared stage can be fought again for its
    drops and the weekly task 完成5次主线委托 of the battle pass; new stages are story, left to the player.
    A stage card opens the same 单人挑战 setup page as the daily commissions, the 30 stamina are paid
    at the chest.
    """
    # True while fighting a main quest: it has no catalog, its fights come back to the setup page
    main_quest_running = False

    def is_combat_ready(self):
        if super().is_combat_ready():
            return True
        return self.main_quest_running and (self.appear(SETUP_CHECK) or self.ui_page_appear(page_main_quest))

    def main_quest_stages(self):
        """
        Returns:
            dict[str, OcrResult]: Stage cards on screen by their code
        """
        stages = {}
        for result in Ocr(OCR_MAIN_QUEST_STAGES, name='MainQuestStages').detect_and_ocr(self.device.image):
            match = STAGE_CODE.fullmatch(result.ocr_text.replace(' ', ''))
            if match:
                stages[f'{match.group(1)}-{match.group(2)}'] = result
        return stages

    def main_quest_chapter_set(self, chapter, skip_first_screenshot=True):
        """
        Args:
            chapter (int): 1 to 4

        Returns:
            bool: If the stage cards of the chapter show

        Pages:
            in: page_main_quest
        """
        name = MAIN_QUEST_CHAPTERS[chapter]
        click_timer = Timer(2, count=3)
        for _ in self.loop(skip_first=skip_first_screenshot, timeout=20):
            if any(code.startswith(f'{chapter}-') for code in self.main_quest_stages()):
                logger.info(f'Main quest chapter {chapter} {name}')
                return True
            if not click_timer.reached():
                continue
            for result in Ocr(OCR_MAIN_QUEST_CHAPTERS, name='MainQuestChapters').detect_and_ocr(self.device.image):
                if name in result.ocr_text:
                    self.device.click(result.button)
                    click_timer.reset()
                    break
        logger.warning(f'Main quest chapter {chapter} {name} not shown')
        return False

    def main_quest_stage_set(self, code, skip_first_screenshot=True):
        """
        Open the setup page of a stage.

        Args:
            code (str): '1-1'

        Returns:
            bool: If the setup page of the stage is on screen

        Pages:
            in: page_main_quest
            out: setup page of the stage
        """
        chapter, index = (int(v) for v in code.split('-'))
        if not self.main_quest_chapter_set(chapter, skip_first_screenshot=skip_first_screenshot):
            return False
        click_timer = Timer(2, count=3)
        for _ in self.loop(timeout=40):
            if self.appear(SETUP_CHECK):
                logger.info(f'Main quest stage {code} {MAIN_QUEST_STAGES[code][0]}')
                return True
            if not click_timer.reached():
                continue
            stages = self.main_quest_stages()
            if code in stages:
                self.device.click(stages[code].button)
            elif stages:
                # Three cards at a time, the list scrolls sideways
                shown = [int(c.split('-')[1]) for c in stages if c.startswith(f'{chapter}-')]
                if shown and index < min(shown):
                    self.device.drag((640, 400), (1180, 400), name='MAIN_QUEST_PREV')
                else:
                    self.device.drag((1180, 400), (640, 400), name='MAIN_QUEST_NEXT')
            click_timer.reset()
        logger.warning(f'Main quest stage {code} not found')
        return False

    def main_quest_leave(self, skip_first_screenshot=True):
        """
        Back from the setup page of a stage, which is not a page of the page graph

        Pages:
            in: setup page of a stage, or page_main_quest
            out: page_main_quest
        """
        for _ in self.loop(skip_first=skip_first_screenshot, timeout=30):
            if self.ui_page_appear(page_main_quest):
                return True
            if self.appear(SETUP_CHECK) and self.appear_then_click(MENU_BACK, interval=2):
                continue
            if self.ui_additional():
                continue
        return False
