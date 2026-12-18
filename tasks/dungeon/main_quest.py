import re
from dataclasses import dataclass

import cv2

from alasio.logger import logger

from assets.base.page.asset import MENU_BACK
from assets.combat.prepare.asset import SETUP_CHECK
from assets.dungeon.page.asset import MAIN_QUEST_CARD_LOCK
from module.base.button import ClickButton, get_button
from module.ocr.keyword import names_of, normalize
from module.ocr.ocr import Ocr
from module.ui.draggable_list import DragList
from tasks.base.page import page_main_quest
from tasks.combat.combat import Combat
from tasks.dungeon.keywords import MainQuestChapter, MainQuestStage

# The chapter tabs at the bottom of page_main_quest, and the codes on the stage cards ("2-5")
OCR_MAIN_QUEST_CHAPTERS = (80, 645, 1240, 690)
OCR_MAIN_QUEST_STAGES = (430, 190, 1240, 250)
# The stage cards, three at a time in the right half (x 670-1085): a drag that starts left of them, on the art of
# the chapter, moves nothing (live 12-03 23:38)
MAIN_QUEST_CARD_LIST = DragList('MAIN_QUEST_CARD_LIST', area=(650, 150, 1240, 540), direction='right')
STAGE_CODE = re.compile(r'(\d)-(\d{1,2})')
# A card from the centre of its code: the three stars 42 px below it 25 px apart (gold once earned, a pale outline
# before), the padlock of a stage not unlocked yet ~110 px below it, under the name (live 12-16)
CARD_STAR_DY = 42
CARD_STAR_PITCH = 25
CARD_STAR_HALF = 11
# Gold pixels of an earned star: 85-150 on the 22x22 box, 0 on a pale one
CARD_STAR_GOLD = 30
CARD_LOCK_SEARCH = (-32, 85, 32, 140)


@dataclass
class MainQuestCard:
    # '3-1'
    code: str
    # Area of the code on screen
    area: tuple
    # Stars earned, 0 to 3
    stars: int
    # The stage is not unlocked yet
    locked: bool

    @property
    def button(self):
        return ClickButton(self.area, name=f'MAIN_QUEST_CARD_{self.code}')

    @property
    def cleared(self):
        return self.stars > 0


def saturated_gold(image, area):
    """
    Returns:
        int: Pixels of a saturated gold: an earned star, a chest ready (tasks/abyss/abyss.py gold_pixels counts the
            washed-out gold of the cloud stream too since 12-18, the pale page and the empty stars of these pages)
    """
    x1, y1, x2, y2 = area
    hsv = cv2.cvtColor(image[y1:y2, x1:x2], cv2.COLOR_RGB2HSV)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    return int(((h >= 12) & (h <= 35) & (s >= 80) & (v >= 150)).sum())


def card_stars(image, center):
    """
    Args:
        image (np.ndarray): Screenshot, RGB
        center (tuple[int, int]): Centre of the code on the card

    Returns:
        int: Gold stars under the code
    """
    x, y = center
    y += CARD_STAR_DY
    stars = 0
    for n in (-1, 0, 1):
        sx = x + n * CARD_STAR_PITCH
        area = (sx - CARD_STAR_HALF, y - CARD_STAR_HALF, sx + CARD_STAR_HALF, y + CARD_STAR_HALF)
        if saturated_gold(image, area) >= CARD_STAR_GOLD:
            stars += 1
    return stars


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

    def main_quest_cards(self):
        """
        Returns:
            dict[str, MainQuestCard]: Stage cards on screen by their code, with their stars and lock

        Pages:
            in: page_main_quest
        """
        lock = get_button(MAIN_QUEST_CARD_LOCK)
        cards = {}
        for code, result in self.main_quest_stages().items():
            x1, y1, x2, y2 = result.box
            center = ((x1 + x2) // 2, (y1 + y2) // 2)
            dx1, dy1, dx2, dy2 = CARD_LOCK_SEARCH
            search = (center[0] + dx1, center[1] + dy1, center[0] + dx2, center[1] + dy2)
            locked = bool(lock.match(self.device.image, search=search))
            cards[code] = MainQuestCard(code=code, area=result.box, stars=card_stars(self.device.image, center),
                                        locked=locked)
        return cards

    def main_quest_chapter_set(self, chapter, skip_first_screenshot=True):
        """
        Args:
            chapter (int): 1 to 4

        Returns:
            bool: If the stage cards of the chapter show

        Pages:
            in: page_main_quest
        """
        name = MainQuestChapter.find(chapter).cn
        for _ in self.loop(skip_first=skip_first_screenshot, timeout=20):
            if any(code.startswith(f'{chapter}-') for code in self.main_quest_stages()):
                logger.info(f'Main quest chapter {chapter} {name}')
                return True
            for result in Ocr(OCR_MAIN_QUEST_CHAPTERS, name='MainQuestChapters').detect_and_ocr(self.device.image):
                if any(n in normalize(result.ocr_text) for n in names_of(name)):
                    self.click_interval(result.button, interval=2)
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
        dragged = False
        # Codes on screen before the last drag: the same after it is the end of the list (the cards look alike,
        # the image of a moved list can compare as unmoved)
        before = None
        for _ in self.loop(timeout=40):
            if self.appear(SETUP_CHECK):
                stage = MainQuestStage.find_code(code)
                logger.info(f'Main quest stage {code} {stage.cn}')
                self.combat_enemies = stage.enemy_elements
                if dragged:
                    # Drags that repeat on purpose, out of the record of clicks
                    self.device.click_record_clear()
                return True
            stages = self.main_quest_stages()
            if code in stages:
                self.click_interval(stages[code].button, interval=2)
                continue
            if stages:
                if before is not None and set(stages) == before:
                    break
                before = set(stages)
                # Three cards at a time, the list scrolls sideways
                shown = [int(c.split('-')[1]) for c in stages if c.startswith(f'{chapter}-')]
                dragged = True
                MAIN_QUEST_CARD_LIST.drag(self, forward=not (shown and index < min(shown)))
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
