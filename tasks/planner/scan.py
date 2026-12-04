"""
What the Planner reads on the screen: the planned characters on 角色 (level, HP, kibo, 灵子) with Grow's readers.
"""
from alasio.base.timer import Timer
from alasio.logger import logger

from module.ocr.ocr import Ocr, to_halfwidth
from tasks.combat.keywords import CharacterKit
from tasks.grow.character import ROSTER_VISIBLE
from tasks.grow.keywords import GearQuality
from tasks.grow.soul import GrowSoul
from tasks.planner.model import AVATAR, CharacterState, SoulState


class OcrCharacterName(Ocr):
    """
    The name of the selected character on 详情, as its CharacterKit. The avatar's name there is the player's own:
    the text never leaves this class (the log shows the result), a name of no character is the avatar.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.has_text = False

    def after_process(self, result):
        # Never log raw text here so the player's avatar name stays out of logs
        return to_halfwidth(result).strip()

    def format_result(self, result):
        """
        Returns:
            CharacterKit | None: None for the avatar
        """
        self.has_text = bool(result)
        kit = CharacterKit.find_or_none(result) if result else None
        if kit is not None and kit.cn == AVATAR:
            return None
        return kit


# The big name right of the character, "末音"; the avatar's shows the player's name
OCR_CHAR_NAME = OcrCharacterName((950, 130, 1125, 180), name='OCR_CHAR_NAME')


class PlannerScan(GrowSoul):
    def character_name(self):
        """
        Returns:
            str: CharacterKit cn of the selected character, AVATAR for the avatar

        Pages:
            in: page_character, tab 详情
        """
        kit = OCR_CHAR_NAME.ocr_single_line(self.device.image)
        return kit.cn if kit is not None else AVATAR

    def character_detail(self, row):
        """
        Select a character of the roster and read 详情.

        Args:
            row (int): Roster row from the top

        Returns:
            tuple[int, int, str, int, int]: (level, exp, name, HP, kibo level), level 0 if the row has no character

        Pages:
            in: Any
            out: page_character, tab 详情, the character selected
        """
        self.character_enter()
        level, exp, _ = self.character_select(row)
        if not level:
            return 0, 0, '', 0, 0
        # The name and the stats come with the level: two equal reads once text and HP are present
        last, now = None, None
        stable = Timer(0.5, count=2).start()
        wait_text = Timer(2, count=3).start()
        for _ in self.loop(timeout=6):
            now = (self.character_name(), self.character_stats_read().hp, self.character_kibo_level())
            ready = now[1] > 0 and (now[0] != AVATAR or OCR_CHAR_NAME.has_text or wait_text.reached())
            if not ready or now != last:
                last = now
                stable.reset()
                continue
            if stable.reached():
                break
        return (level, exp) + now

    def planner_character(self, row):
        """
        Read a character of the roster: its level, name, HP, kibo and 灵子.

        Args:
            row (int): Roster row from the top

        Returns:
            CharacterState | None: None if the row has no character

        Pages:
            in: Any
            out: page_character
        """
        level, exp, name, hp, kibo = self.character_detail(row)
        if not level:
            return None
        soul_level, cap, soul_exp, _ = self.soul_peek(row)
        soul = None
        if soul_level:
            keyword = self.soul_peeked
            soul = SoulState(soul=keyword.id if keyword is not None else 0, level=soul_level, exp=soul_exp, cap=cap)
        state = CharacterState(name=name, level=level, exp=exp, kibo=kibo, soul=soul, hp=hp, row=row)
        logger.attr('PlannerCharacter', state)
        return state

    def planner_team(self):
        """
        Returns:
            list[CharacterState]: The members of the current team, in the order of their slots

        Pages:
            in: Any
            out: page_character
        """
        self.character_enter()
        states = []
        for row in self.roster_team_rows():
            state = self.planner_character(row)
            if state is not None:
                states.append(state)
        return states

    def star_read(self):
        """
        Returns:
            tuple[int, list[tuple[str, str]]]: The 临阶度 (0 if unreadable) and the (state, name) of its five runes,
                the state '可赐予' / '未赐予' or '' when it has no label

        Pages:
            in: page_character, tab 星赐
        """
        image = self.device.image
        rank = parse_roman(OCR_STAR_RANK.ocr_single_line(image))
        runes = [(Ocr(state, name='StarRuneState').ocr_single_line(image),
                  Ocr(name, name='StarRuneName').ocr_single_line(image)) for state, name in STAR_RUNES]
        return rank, runes

    def gear_title_read(self):
        """
        Returns:
            tuple[str, int]: Name and level of the piece on 装备替换

        Pages:
            in: 装备替换 of a piece of gear
        """
        return parse_gear_title(OCR_GEAR_TITLE.ocr_single_line(self.device.image))

    def gear_quality_read(self):
        """
        Returns:
            GearQuality | None: 品阶 of the piece on 装备替换 (新手 .. 传奇)

        Pages:
            in: 装备替换 of a piece of gear
        """
        text = OCR_GEAR_QUALITY.ocr_single_line(self.device.image)
        return GearQuality.find_or_none(text) if text else None

    def planner_find(self, name, names):
        """
        A character of the roster by its name.

        Args:
            name (str): CharacterKit cn, AVATAR for the avatar
            names (dict[int, str]): Names of the roster rows already looked at, filled on the way

        Returns:
            int | None: Its roster row, None if it is not on the roster

        Pages:
            in: Any
            out: page_character
        """
        for row, known in names.items():
            if known == name:
                return row
        for row in range(ROSTER_VISIBLE):
            if row in names:
                continue
            level, _, known, _, _ = self.character_detail(row)
            if not level:
                break
            names[row] = known
            if known == name:
                return row
        logger.warning(f'{name} not found on the roster')
        return None


"""
Gear and 星赐 of a character
"""

# 装备替换 of a piece of gear: its name and level "卓行先锋之戒+0" (x >= 995 skips the left arch line) and 品阶 pill
OCR_GEAR_TITLE = Ocr((995, 120, 1195, 160), name='OCR_GEAR_TITLE')
OCR_GEAR_QUALITY = Ocr((1065, 220, 1170, 252), name='OCR_GEAR_QUALITY')
# The tab 星赐: the current 临阶度 over the runes, "III"
OCR_STAR_RANK = Ocr((860, 70, 965, 128), name='OCR_STAR_RANK')
# The five runes of the rank: (state "可赐予" / "未赐予", name "狼神之影·烁"), the same places on every rank
STAR_RUNES = (
    ((735, 245, 800, 265), (680, 335, 790, 357)),
    ((920, 215, 985, 235), (860, 305, 970, 332)),
    ((820, 342, 885, 362), (760, 435, 870, 458)),
    ((1085, 278, 1150, 298), (1030, 368, 1140, 392)),
    ((1008, 398, 1073, 418), (950, 490, 1060, 515)),
)
ROMAN_VALUES = {'I': 1, 'V': 5, 'X': 10}


def parse_gear_title(text):
    """
    Args:
        text (str): '卓行先锋之戒+0'

    Returns:
        tuple[str, int]: ('卓行先锋之戒', 0), the level 0 if there is none
    """
    name, plus, level = text.replace(' ', '').rpartition('+')
    if not plus:
        return text.strip(), 0
    digits = ''.join(c for c in level if c.isdigit())
    return name, int(digits) if digits else 0


def parse_roman(text):
    """
    Args:
        text (str): 'III', 'IV', 'XII', the full-width Ⅳ too

    Returns:
        int: The number, 0 if it is none
    """
    import unicodedata
    text = unicodedata.normalize('NFKC', text).upper().replace('L', 'I').replace('1', 'I').replace('|', 'I')
    letters = [ROMAN_VALUES[c] for c in text if c in ROMAN_VALUES]
    total = 0
    for index, value in enumerate(letters):
        if index + 1 < len(letters) and value < letters[index + 1]:
            total -= value
        else:
            total += value
    return max(total, 0)
