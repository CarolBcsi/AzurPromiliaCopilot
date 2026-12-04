"""
游记灵子领取, the page of the 特别记忆礼盒 (common_item 1520900): the 进阶 reward of 游记 level 30
(battle_pass_reward.soulessenceMark) is a box of five 五星灵子 to choose one from, 一键领取 opens the choice at
once.

The five work for one profession each (soulessence.validProfession) and have the same stats otherwise
(soulessence_value at Lv.100: 604 / 152 / 3420 and one stat of the profession), so the choice is the team's, the
one a player makes: the 灵子 of the profession most members of the team have (the profession tags of 编队), the
leftmost of a tie. BattlePass reads the team before the claim that crosses level 30. A choice is made only with the
team read and the 灵子 under the selection read back by its name; anything else closes the page by its X, the box
waits in the bag (BattlePass.SoulBox).
"""
from collections import Counter

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.battle_pass.asset import SOUL_CHOICE_CHECK, SOUL_CHOICE_CLOSE
from module.base.button import ClickButton
from module.ocr.ocr import Ocr
from tasks.base.page import page_team
from tasks.base.ui import UI
from tasks.grow.keywords import Soul

# The profession table: id -> its tag on 编队
PROFESSIONS = {1: '爆发', 2: '破坏', 3: '猛攻', 4: '增幅', 5: '赋予'}
# Level of 游记 whose 进阶 reward is the box (battle_pass_reward.soulessenceMark)
SOUL_BOX_LEVEL = 30
# common_item 1520900 特别记忆礼盒, giftBagReward: the cards from the left, 碧水激浪 爆发, 林间舞会 赋予,
# 破坏大王 破坏, 夜栖鸮语 增幅, 猛攻对决 猛攻
SOUL_BOX = (10237, 10240, 10238, 10241, 10239)
# The cards of the page, slanted parallelograms side by side: a tap in the middle of each
SOUL_CARDS = tuple(ClickButton((x - 50, 260, x + 50, 460), name=f'SOUL_CARD_{index + 1}')
                   for index, x in enumerate((205, 425, 645, 865, 1085)))
# The page under its title and above the UID strip: the name of the selected 灵子
OCR_SOUL_PAGE = Ocr((0, 60, 1280, 688), name='OCR_SOUL_PAGE')
# Under the cards: the button that takes the selected one
OCR_SOUL_CONFIRM = Ocr((250, 560, 1280, 688), name='OCR_SOUL_CONFIRM')
SOUL_CONFIRM_TEXTS = ('确认', '确定', '领取')
# Above the team on 编队: level, name and the tags of each member. The avatar is named by the player, so nothing
# read there is logged but the profession tags
TEAM_TAGS = (240, 140, 1160, 230)


class TeamTagOcr(Ocr):
    def _log(self, result, start_time):
        # The names of the area are not logged, the avatar's is the player's own
        pass


def soul_pick(souls, professions):
    """
    Args:
        souls (list[Soul]): The cards from the left
        professions (Counter): Profession id -> members of the team with it

    Returns:
        Soul: The 灵子 of the profession most members have, the leftmost of a tie.
            None if no member has the profession of any of them
    """
    best = max(souls, key=lambda soul: (professions.get(soul.profession, 0), -souls.index(soul)))
    if not professions.get(best.profession, 0):
        return None
    return best


class SoulChoice(UI):
    # Counter of profession ids of the team, None until read in this run
    team_professions = None

    def team_professions_read(self):
        """
        The professions of the team, from the tags above its members on 编队.

        Returns:
            Counter: Profession id -> members, empty if none was read

        Pages:
            in: Any
            out: page_team
        """
        self.ui_ensure(page_team)
        ocr = TeamTagOcr(TEAM_TAGS, name='OCR_TEAM_TAGS')
        ids = {name: ident for ident, name in PROFESSIONS.items()}
        # The members walk in after the page opens: read until two reads agree
        last = None
        timeout = Timer(10, count=20).start()
        for _ in self.loop():
            tags = Counter(ids[r.matched_keyword] for r in ocr.matched_ocr(self.device.image, list(ids)))
            if tags and tags == last:
                break
            last = tags
            if timeout.reached():
                logger.warning('Team professions not stable')
                break
        self.team_professions = last or Counter()
        logger.attr('TeamProfessions', {PROFESSIONS[k]: v for k, v in self.team_professions.items()})
        return self.team_professions

    def soul_choice_close(self):
        """
        Close 游记灵子领取 by its X, the box waits in the bag.

        Pages:
            in: SOUL_CHOICE_CHECK
            out: the page gone
        """
        logger.info('灵子 choice left for later, the box waits in the bag')
        self.config.BattlePass.SoulBox = True
        for _ in self.loop(timeout=15):
            if self.appear_then_click(SOUL_CHOICE_CLOSE, interval=2):
                continue
            if not self.appear(SOUL_CHOICE_CHECK):
                break

    def soul_selected(self, souls):
        """
        Returns:
            Soul: The 灵子 whose name the page shows, None if none or several
        """
        found = {r.matched_keyword for r in OCR_SOUL_PAGE.matched_ocr(self.device.image, Soul, candidates=souls)}
        return found.pop() if len(found) == 1 else None

    def soul_select(self, target, souls):
        """
        Tap the card of `target` until the page shows its name.

        Returns:
            bool: If selected
        """
        card = SOUL_CARDS[souls.index(target)]
        self.interval_clear(card)
        for _ in self.loop(timeout=10):
            if not self.appear(SOUL_CHOICE_CHECK):
                continue
            selected = self.soul_selected(souls)
            if selected == target:
                return True
            if selected is not None:
                # The cards are not in the order of the box
                logger.warning(f'Card of {target.cn} shows {selected.cn}')
                return False
            self.click_interval(card, interval=2)
        logger.warning(f'灵子 {target.cn} not selected')
        return False

    def soul_confirm(self):
        """
        Take the selected 灵子: the button under the cards, then the popups.

        Returns:
            bool: If taken

        Pages:
            in: SOUL_CHOICE_CHECK, the 灵子 selected
            out: the page gone
        """
        taken = False
        for _ in self.loop(timeout=30):
            if self.handle_reward():
                taken = True
                continue
            if self.handle_popup_confirm():
                continue
            if self.appear(SOUL_CHOICE_CHECK):
                buttons = OCR_SOUL_CONFIRM.matched_ocr(self.device.image, list(SOUL_CONFIRM_TEXTS))
                if buttons:
                    self.click_interval(buttons[-1].button, interval=3)
                    continue
                continue
            if taken:
                break
        return taken

    def soul_choose(self):
        """
        Take the 灵子 that suits the team, or leave the box when that is not certain.

        Returns:
            bool: If a 灵子 was taken

        Pages:
            in: SOUL_CHOICE_CHECK
            out: the page gone
        """
        logger.hr('Battle pass 灵子', level=2)
        souls = [Soul.instances[ident] for ident in SOUL_BOX]
        target = None
        if self.config.BattlePass.SoulChoice:
            target = soul_pick(souls, self.team_professions or Counter())
            if target is None:
                logger.info('Team professions not read in this run')
        if target is None:
            self.soul_choice_close()
            return False
        logger.attr('SoulChoice', f'{target.cn} ({PROFESSIONS[target.profession]})')
        if not self.soul_select(target, souls):
            self.soul_choice_close()
            return False
        if not self.soul_confirm():
            return False
        logger.info(f'灵子 taken: {target.cn}')
        self.config.BattlePass.SoulBox = False
        return True

    def handle_soul_choice(self):
        """
        Returns:
            bool: If the page of the 灵子 choice was handled
        """
        if self.appear(SOUL_CHOICE_CHECK):
            self.soul_choose()
            return True
        return False
