"""
游记灵子领取, the page of the 特别记忆礼盒 (common_item 1520900): the 进阶 reward of 游记 level 30
(battle_pass_reward.soulessenceMark) is a box of five 五星灵子 to choose one from, 一键领取 opens the choice at
once. Closed by its X the box waits in the bag (道具, 打开 opens the same page).

The five work for one profession each (soulessence.validProfession) and have the same stats otherwise
(soulessence_value at Lv.100: 604 / 152 / 3420 and one stat of the profession), so the choice is the team's, the
one a player makes: of those a member can use (the profession tags of 编队) one the account does not own, then the
profession most members have, then the leftmost. BattlePass reads the team before the claim that crosses level 30.

The page (live 12-04): a tap selects a card, in colour with 已拥有:N / 最高星级:N at its bottom right, and shows
确认领取; that asks 是否确认选择灵子<name>？, confirmed only for the picked name; 获得灵子 shows the 灵子 a few
seconds later. Without the team read, with BattlePass.SoulChoice off, or when a card or the dialog does not read
as expected, the page is closed by its X and BattlePass.SoulBox sends the next run to the bag.
"""
import re
from collections import Counter

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CANCEL, POPUP_CONFIRM
from assets.battle_pass.asset import (
    BAG_OPEN, BAG_SOUL_BOX, SOUL_CHOICE_CHECK, SOUL_CHOICE_CLOSE, SOUL_CONFIRM, SOUL_GET)
from module.base.button import ClickButton
from module.base.words import new_kanji, word_pattern
from module.ocr.keyword import normalize
from module.ocr.ocr import Ocr
from tasks.base.page import page_bag, page_battle_pass, page_team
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
# A selected card is in colour with 已拥有:N and 最高星级:N at its bottom right, these x from the left; 确认领取 shows
# under the cards (SOUL_CONFIRM)
OCR_SOUL_OWNED = Ocr((0, 540, 1280, 620), name='OCR_SOUL_OWNED')
SOUL_OWNED_X = (174, 394, 620, 845, 1069)
# 确认领取 asks 提示 是否确认选择灵子猛攻对决？ (取消 / 确认, the popup buttons)
OCR_SOUL_DIALOG = Ocr((300, 330, 980, 385), name='OCR_SOUL_DIALOG')
# The item panel of the bag: the name of the selected item
OCR_BAG_ITEM = Ocr((950, 228, 1222, 258), name='OCR_BAG_ITEM_NAME')
SOUL_BOX_NAMES = ('特别记忆礼盒', '特別記憶ギフトボックス')
# 已拥有：{0}, JP 所持済み：{0}
SOUL_OWNED = re.compile(word_pattern('已拥有') + r'\D*(\d+)')
# 是否确认选择灵子{0}？, JP アニマ{0}を選択してよろしいですか？
SOUL_DIALOG = re.compile(r'选择灵子(.+?)[?？]|アニマ(.+?)を選択')
BAG_GRID = ClickButton((100, 130, 900, 680), name='BAG_GRID')
# Above the team on 编队: level, name and the profession tag of each member. Read in narrow windows, the detector
# misses a small tag in a wide area; the avatar is named by the player, nothing read there is logged but the tags
TEAM_TAG_BANDS = ((140, 195), (175, 230))
TEAM_TAG_X = (200, 1240)
TEAM_TAG_WIDTH = 280
TEAM_TAG_STEP = 220
# Members of a team
TEAM_SIZE = 3


class TeamTagOcr(Ocr):
    def _log(self, result, start_time):
        # The names of the area are not logged, the avatar's is the player's own
        pass


def team_tags(image):
    """
    Args:
        image: Screenshot of 编队

    Returns:
        list[tuple[int, int]]: (profession id, x) of the tags read, from the left
    """
    ids = {name: ident for ident, name in PROFESSIONS.items()}
    found = []
    for y1, y2 in TEAM_TAG_BANDS:
        for x in range(TEAM_TAG_X[0], TEAM_TAG_X[1], TEAM_TAG_STEP):
            area = (x, y1, min(x + TEAM_TAG_WIDTH, TEAM_TAG_X[1]), y2)
            for result in TeamTagOcr(area, name='OCR_TEAM_TAGS').matched_ocr(image, list(ids)):
                center = (result.box[0] + result.box[2]) // 2
                # A tag read twice by overlapping windows
                if all(abs(center - x0) > 30 for _, x0 in found):
                    found.append((ids[result.matched_keyword], center))
    return sorted(found, key=lambda tag: tag[1])


def soul_dialog_name(text):
    """
    Args:
        text (str): The dialog after 确认领取, read as one line

    Returns:
        str | None: The 灵子 it asks about, None if the text is not (yet) that question
    """
    found = SOUL_DIALOG.search(text)
    return next(filter(None, found.groups())) if found else None


def soul_pick(souls, professions, owned=()):
    """
    Args:
        souls (list[Soul]): The cards from the left
        professions (Counter): Profession id -> members of the team with it
        owned (iterable[Soul]): Those the account has already, a second one only raises its star

    Returns:
        Soul: Of those a member can use, one not owned first, then the profession most members have, then the
            leftmost. None if no member has the profession of any of them
    """
    owned = set(owned)
    best = max(souls, key=lambda soul: (
        professions.get(soul.profession, 0) > 0 and soul not in owned,
        professions.get(soul.profession, 0),
        -souls.index(soul)))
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
        # The members walk in after the page opens and a tag hides behind another at times: the most of each
        # profession over a few reads, until the whole team is read
        professions = Counter()
        timeout = Timer(8, count=6).start()
        for _ in self.loop():
            tags = Counter(ident for ident, _ in team_tags(self.device.image))
            professions = professions | tags
            if sum(professions.values()) >= TEAM_SIZE:
                break
            if timeout.reached():
                logger.warning('Team professions not all read')
                break
        self.team_professions = professions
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

    def soul_selected(self):
        """
        Returns:
            tuple[int, int]: Index of the selected card and how many of its 灵子 the account has (已拥有),
                None if no card is selected
        """
        for result in OCR_SOUL_OWNED.detect_and_ocr(self.device.image):
            owned = SOUL_OWNED.search(new_kanji(result.ocr_text))
            if owned is None:
                continue
            center = (result.box[0] + result.box[2]) / 2
            index = min(range(len(SOUL_OWNED_X)), key=lambda i: abs(SOUL_OWNED_X[i] - center))
            if abs(SOUL_OWNED_X[index] - center) <= 60:
                return index, int(owned.group(1))
        return None

    def soul_select(self, index):
        """
        Tap a card until it is the selected one.

        Returns:
            int: How many of its 灵子 the account has, None if the card was not selected

        Pages:
            in: SOUL_CHOICE_CHECK
        """
        card = SOUL_CARDS[index]
        self.interval_clear(card)
        for _ in self.loop(timeout=10):
            if not self.appear(SOUL_CHOICE_CHECK):
                continue
            selected = self.soul_selected()
            if selected is not None and selected[0] == index:
                return selected[1]
            self.click_interval(card, interval=2)
        logger.warning(f'Card {index + 1} not selected')
        return None

    def handle_soul_get(self, interval=2):
        """
        获得灵子, the showcase of a 灵子 just taken, skipped by the button at its top right

        Returns:
            bool: If clicked
        """
        if self.appear_then_click(SOUL_GET, interval=interval):
            return True
        return False

    def soul_confirm(self, target):
        """
        Take the selected 灵子 with 确认领取: the dialog names it, confirmed only if it is `target`; the
        showcase 获得灵子 follows a few seconds after the page went.

        Returns:
            bool: If taken

        Pages:
            in: SOUL_CHOICE_CHECK, the card of `target` selected
            out: page_bag or page_battle_pass, where the box was opened
        """
        confirmed = False
        shown = False
        # Live 12-04 11:04: the bag showed again at once, the showcase some seconds later
        settle = Timer(10, count=10)
        for _ in self.loop(timeout=40):
            if self.handle_soul_get():
                shown = True
                continue
            if self.handle_reward():
                continue
            if self.appear(POPUP_CONFIRM):
                # The dialog fades in, its text is read once whole
                name = soul_dialog_name(OCR_SOUL_DIALOG.ocr_single_line(self.device.image))
                if name is None:
                    continue
                if normalize(new_kanji(name)) not in [new_kanji(word) for word in target.keywords()]:
                    logger.warning(f'The dialog asks for {name}, not {target}')
                    for _ in self.loop(timeout=10):
                        if not self.appear(POPUP_CONFIRM):
                            break
                        self.appear_then_click(POPUP_CANCEL, interval=2)
                    return False
                if self.appear_then_click(POPUP_CONFIRM, interval=3):
                    confirmed = True
                    settle.start()
                continue
            if self.appear(SOUL_CHOICE_CHECK):
                self.appear_then_click(SOUL_CONFIRM, interval=3)
                continue
            if confirmed and (self.ui_page_appear(page_bag) or self.ui_page_appear(page_battle_pass)):
                if shown or settle.reached():
                    return True
        logger.warning('灵子 confirm not finished')
        return confirmed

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
        if not self.config.BattlePass.SoulChoice or not self.team_professions:
            logger.info('灵子 choice: off, or the team not read in this run')
            self.soul_choice_close()
            return False
        if sum(self.team_professions.values()) < TEAM_SIZE:
            # One whose tag was not read would count as one who needs none of them
            logger.warning('灵子 choice: not every member of the team was read, the box is kept')
            self.soul_choice_close()
            return False
        # 已拥有 of each card shows when it is selected
        owned = []
        for index, soul in enumerate(souls):
            count = self.soul_select(index)
            if count is None:
                self.soul_choice_close()
                return False
            if count:
                owned.append(soul)
        target = soul_pick(souls, self.team_professions, owned)
        if target is None:
            self.soul_choice_close()
            return False
        logger.attr('SoulChoice', f'{target.cn} ({PROFESSIONS[target.profession]})')
        if self.soul_select(souls.index(target)) is None or not self.soul_confirm(target):
            self.soul_choice_close()
            return False
        logger.info(f'灵子 taken: {target.cn}')
        self.config.BattlePass.SoulBox = False
        return True

    def soul_box_open(self):
        """
        Open the 特别记忆礼盒 left in the bag and choose.

        Returns:
            bool: If a 灵子 was taken

        Pages:
            in: Any
            out: page_bag
        """
        logger.hr('Battle pass 灵子 box in the bag', level=2)
        self.ui_ensure(page_bag)
        # The grid fades in with the page
        self.wait_until_stable(BAG_GRID)
        for _ in self.loop(timeout=20):
            if self.appear(SOUL_CHOICE_CHECK):
                return self.soul_choose()
            if not self.ui_page_appear(page_bag):
                continue
            if OCR_BAG_ITEM.ocr_single_line(self.device.image).replace(' ', '') in SOUL_BOX_NAMES:
                self.appear_then_click(BAG_OPEN, interval=3)
                continue
            if self.appear_then_click(BAG_SOUL_BOX, interval=3):
                continue
            logger.info('No 灵子 box in the bag')
            self.config.BattlePass.SoulBox = False
            return False
        logger.warning('灵子 box not opened')
        return False

    def handle_soul_choice(self):
        """
        Returns:
            bool: If the page of the 灵子 choice was handled
        """
        if self.appear(SOUL_CHOICE_CHECK):
            self.soul_choose()
            return True
        return False
