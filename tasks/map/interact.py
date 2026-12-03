"""
The interaction rows of the world HUD (SRC tasks/combat/interact.py:10 CombatInteract).

In range of something to interact with, the world HUD lists one light row each right of the character,
49 px apart around y 364: an icon and a text, 特殊兑换 / 激活星脉节点 / 奇波对决·燎焰 / 宝箱. A tap on a row does it.
The texts are the interactions of the game data (tasks/map/keywords Interaction, table world_interact); a talk
row shows the name of the NPC instead of 对话, a gather row the name of the plant (tasks/gather/interact.py).

    from tasks.map.keywords import Interaction_31          # 激活星脉节点
    class Explore(WorldInteract, ...):
        if self.interact_row(Interaction_31) is not None:  # the ClickButton of the row, None if not in range
            ...
        if self.interact_until_gone(Interaction_31):       # tapped until the row went away
            ...
"""
from alasio.base.timer import Timer
from alasio.logger import logger

from module.ocr.ocr import Ocr
from tasks.base.ui import UI
from tasks.map.keywords import Interaction, Interaction_23


class OcrInteract(Ocr):
    OCR_MATCH = {'cn': [
        # The random chests of the field show 宝箱, not the 开启宝箱 of their interaction (chest/row.webp)
        (Interaction_23, '宝箱'),
    ]}


# Column of the row texts, the list grows up and down from y 364
OCR_INTERACT = OcrInteract((735, 110, 1010, 620), name='OCR_INTERACT')


class WorldInteract(UI):
    def interact_rows(self):
        """
        Returns:
            list[OcrResultButton]: The rows that are interactions, from top to bottom, `.matched_keyword` an
                Interaction

        Pages:
            in: page_main
        """
        return OCR_INTERACT.matched_ocr(self.device.image, Interaction)

    def interact_row(self, keyword):
        """
        Args:
            keyword (Interaction | list[Interaction]):

        Returns:
            ClickButton | None: The row of the interaction, None if it is not in range

        Pages:
            in: page_main
        """
        keywords = keyword if isinstance(keyword, (list, tuple)) else [keyword]
        for row in self.interact_rows():
            if row.matched_keyword in keywords:
                return row.button
        return None

    def interact_until_gone(self, keyword, wait=3, taps=3, retap=2.5, settle=0):
        """
        Tap the row of an interaction until it goes away and the world HUD is back: a chest opened, a node
        activated. What the interaction plays meanwhile (rewards, a story) goes to ui_additional().
        An interaction that opens a page of its own (a shop, the duel) is tapped with interact_row() until that
        page shows instead (SRC tasks/combat/interact.py:21 combat_enter_from_map).

        Args:
            keyword (Interaction | list[Interaction]):
            wait (int, float): Seconds the row may take to show, the list fills a moment after the character stops
            taps (int): Taps at most, a row still there after them can not be done from here
            retap (int, float): Seconds a row may stay after a tap before it is tapped again
            settle (int, float): Seconds the world HUD has to stay without the row after the tap (and 3
                screenshots), e.g. while an activation plays

        Returns:
            bool: True if the row was tapped and went away. False if it did not show within `wait`, or it stays

        Pages:
            in: page_main, near the interaction
            out: page_main
        """
        logger.info(f'Interact until gone: {keyword}')
        wait_timer = Timer(wait, count=3).start()
        retap_timer = Timer(retap)
        settle_timer = Timer(settle, count=2)
        tapped = 0
        for _ in self.loop():
            if not self.is_in_main():
                # The interaction plays, or its popups: rewards and story go to the standard handling
                settle_timer.clear()
                self.ui_additional()
                continue

            row = self.interact_row(keyword)
            if row is not None:
                settle_timer.clear()
                if tapped and not retap_timer.reached():
                    continue
                if tapped >= taps:
                    logger.warning(f'{keyword} stays after {tapped} taps')
                    return False
                self.device.click(row)
                tapped += 1
                retap_timer.reset()
                continue

            if not tapped:
                if wait_timer.reached():
                    logger.info(f'No row of {keyword}')
                    return False
                continue
            settle_timer.start()
            if settle_timer.reached():
                logger.info(f'{keyword} done')
                return True
