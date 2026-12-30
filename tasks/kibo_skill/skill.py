"""
奇波技能调查: casts the kibo skill for the survey tasks of 星临图志, 累计释放<kibo>主动战斗技能 3/10/15/25/50 次 (each
10 survey exp; the survey levels pay 尤尼 and 源脉果, the claim is 调查奖励). Issue #57.

What counts and where it is free (live 12-18):
- A cast counts for the species of the kibo of the member on the field. The kibo skill is the button at (970, 401) of
  the fight HUD (the controller calls that ring its ultimate); it is dim out of a fight in the world.
- In a daily commission stage every member's kibo is charged when the stage starts, and the cast needs no enemy: the
  stage is entered (单人挑战), each member casts once, the door leaves it. Entering and leaving cost nothing, the
  stamina is only spent by 领取结算 of the chest, which never comes. About 3 casts in 30-50 s.

The kibo are put on a preset of their own (KiboSkill.Preset, an empty one by default: squads 1-4 are the player's and
TeamSet's), made active for the casts, and the squad active before is made active again at the end. A kibo can be on
several presets at once, the player's squads keep theirs. The plan is in
tasks/kibo_skill/plan.py.
"""
import math
import re
import time
from dataclasses import dataclass
from itertools import permutations
from typing import Optional, Tuple

import numpy as np
from alasio.base.scheduler.task_entry import alasio_task
from alasio.logger import logger

from assets.combat.finish.asset import CHEST_CHECK
from assets.kibo_skill.asset import KIBO_SLOT_EMPTY
from assets.team.asset import SQUAD_LIST_CHECK
from module.base.button import ClickButton, get_button
from module.base.lang import game_lang
from module.base.server_day import server_day
from module.ocr.ocr import Ocr
from module.turns import turn_stopped
from tasks.codex.detail import KiboCodexDetailUI
from tasks.codex.keywords import CodexEntry
from tasks.codex.record import CodexRecord
from tasks.combat.field import ring_fill
from tasks.combat.team import SIDE_PORTRAITS
from tasks.dungeon.dungeon import Dungeon
from tasks.dungeon.keywords import DailyDungeon
from tasks.freebies.codex import CodexReward
from tasks.kibo.box_record import marks_drop
from tasks.kibo.name_votes import split_look
from tasks.kibo_skill.plan import (
    MISS_LIMIT, RETRY_LIMIT, SKILL_TIERS, SLOTS, SkillProgress, SkillRecord, choose, goals, parse_counter, unchecked)
from tasks.kibo_skill.survey import LEVEL_EXP, SKILL_SPECIES
from tasks.map.keywords import Teleport
from tasks.tool import team_picker
from tasks.tool.team import (
    KIBO_CARD_CLOSE, KIBO_CELL_DX, KIBO_CELL_X0, KIBO_CELL_Y, KIBO_ICON_X, KIBO_NEXT, KIBO_PAGE_MAX, LIST_BLANK,
    OCR_KIBO_CELLS, PRESET_X, SLOT_X, SLOT_Y, Card, TeamSet, team_file)

# The kibo skill of the member on the field and the ring of its charge, full when it can be cast
KIBO_SKILL = ClickButton((958, 389, 982, 413), name='KIBO_SKILL')
KIBO_SKILL_RING = ((970, 401), 36)
# The stage the casts are made in: the first daily commission, open to every account that has the dailies
CAST_STAGE = DailyDungeon.find(101)
# Seconds left for a batch to start, at most half of the setting: codex pages and kibo changes are 150 s, a visit of the
# stage 47 s for up to 3 casts (12-20 to 12-24: a second batch with less left had 1 or 2 visits, every day)
BATCH_MIN = 300
# Seconds to wait for a charged kibo, and for its ring to empty after the tap
CAST_READY_WAIT = 4
CAST_DONE_WAIT = 3
# Nodes where the world loads fast, see skill_quiet_place(): 壬阳关·简易节点 and 迹影崖谷·星脉节点. Near one of them is
# good too, and fewer visits than this are not worth the 20 s of the teleport
QUIET_NODES = (1010009, 1000005)
QUIET_METRES = 150
PLACE_VISITS = 4
# Minutes until the task comes back when 编队 stays refused
RETRY_MINUTES = 30
LIST_SHUT = (
    '奇波技能调查：没有读到奇波列表，所以没有释放技能，不代表没有任务了 / '
    'KiboSkill: the kibo list could not be read, so nothing was cast. That does not mean that no task is left / '
    'キボスキル調査：キボ一覧を読み取れず、スキルを使えませんでした。課題が残っていないという意味ではありません')
# The line at the end of a run: done, and why the others are not cast further (CN, EN, JP)
SUMMARY = {
    'done': ('已完成', 'finished', '完了'),
    'time': ('今天的时间用完了，之后继续', 'time of today used up, goes on', '本日の時間切れ、次回続行'),
    'busy': ('只有在家园工作或骑乘中的', 'only one at work in the homestead or ridden', '農園で作業中か騎乗中のみ'),
    'absent': ('奇波列表里没有，抓到后才能放', 'not in the kibo list, to be caught first',
               'キボ一覧にいない、捕まえてから'),
    'unsure': ('奇波列表里没有，或是没认出的 {untold} 只里的',
               'not in the kibo list, or among the {untold} not recognised',
               'キボ一覧にいないか、認識できなかった {untold} 匹のどれか'),
    'missing': ('图鉴里还没有', 'not in your codex yet', '図鑑に未登録'),
    'same': ('列表里只有一只可能是它（同名或同图，异色 / 星彩的分不出），没有放',
             'only one of the list may be it (same name or picture, not told apart in 异色 / 星彩), not cast',
             '一覧に候補は1匹だけ（同名か同じ画像、異彩 / 星彩は区別できず）、発動せず'),
    'unread': ('图鉴页没读出来', 'codex page not read', '図鑑ページを読み取れず'),
    'refused': ('放不进编队', 'not taken by the squad', '編成に入れられず'),
    'uncounted': ('放了技能但图鉴没有计数', 'cast, but not counted by the codex', '発動したが図鑑に反映されず'),
    'top': ('调查等级已满，不再有奖励', 'survey level at the top, no reward left', '調査レベル最大、報酬なし'),
    'unseen': ('这次没有看奇波列表', 'the kibo list was not looked at this time', '今回はキボ一覧を未確認'),
}
# Squad list: the numbers 01-10 at the left of its rows, the title row of a squad is tapped
OCR_PRESET_ROWS = Ocr((40, 95, 110, 690), name='OCR_PRESET_ROWS')
# Codex detail page: 下一等级(a/b), the a/N under the skill task (the first card of 生态记录, one line
# of text or two), the check over AXP of a finished task
OCR_SURVEY_EXP = Ocr((975, 122, 1100, 146), name='OCR_CODEX_SURVEY_EXP')
OCR_SKILL_COUNTER_ONE = Ocr((965, 305, 1060, 325), name='OCR_CODEX_SKILL_COUNTER')
OCR_SKILL_COUNTER_TWO = Ocr((965, 316, 1060, 340), name='OCR_CODEX_SKILL_COUNTER_2')
SKILL_TEXT_TOP = (966, 280, 1100, 287)
SKILL_CHECK_AREA = (864, 292, 906, 318)
# The whole text of that card, one line or two and the counter: 累计释放暗夜守望者主动战斗技 / 能50次, JP モーモの
# アクティブスキルを / 50回発動する / 36/50. The card below it has the level, 46/50 there is no count of casts
OCR_SKILL_TEXT = Ocr((960, 280, 1216, 342), name='OCR_CODEX_SKILL_TEXT')
SKILL_TEXT_WORDS = ('释放', '技能', 'スキル', '発動')
SKILL_TEXT_TIER = re.compile(r'(\d+)\s*[次回]')
# Looks at a detail page until its card is read
PAGE_LOOKS = 3
# Old entries of the record whose pages are read again in one go, when nothing else is left to cast
RECHECK = 6
# Cells of a species that are tried for a slot, and the change of the slot that says it took one
CELL_TRIES = 3
SLOT_CHANGED = 4


def skill_text_two_lines(image):
    """The text of the skill task takes two lines (a long kibo name): it starts higher, its counter is lower"""
    x1, y1, x2, y2 = SKILL_TEXT_TOP
    return int((image[y1:y2, x1:x2].max(axis=2) < 130).sum()) > 60


def skill_task_checked(image):
    """The green check over AXP: the task on the card is done, the 50-cast one once the chain is finished"""
    x1, y1, x2, y2 = SKILL_CHECK_AREA
    area = image[y1:y2, x1:x2].astype(np.int16)
    green = (area[..., 1] - area[..., 0] > 50) & (area[..., 1] - area[..., 2] > 50)
    return int(green.sum()) > 30


def skill_text_tier(lines):
    """
    Args:
        lines (list[str]): The text of the first card of 生态记录

    Returns:
        int: Casts it asks for, 0 if it is not the card of the skill, or not read
    """
    text = ''.join(lines)
    tier = SKILL_TEXT_TIER.search(text)
    if tier is None or not any(word in text for word in SKILL_TEXT_WORDS):
        return 0
    # 「能50次」 without a letter lost: 5 of 50 is none of the chain
    return int(tier.group(1)) if int(tier.group(1)) in SKILL_TIERS else 0


def parse_survey_exp(text):
    """'下一等级(10/30)' -> (10, 30), None if unreadable"""
    digits = ''.join(ch if ch.isdigit() else ' ' for ch in str(text).split('(')[-1].split('（')[-1])
    parts = digits.split()
    if len(parts) >= 2 and int(parts[1]) in (0, *LEVEL_EXP) and int(parts[0]) <= int(parts[1]):
        return int(parts[0]), int(parts[1])
    return None


def species_by_name():
    """
    Returns:
        dict[str, int]: Name in the game's language -> codex species, names of two cards (苗鸡, NO.12 and NO.12A) left
            out: only their pictures tell them, see cell_kibo()
    """
    lang = game_lang()
    names = {}
    for entry in CodexEntry.instances.values():
        name = getattr(entry, lang, '') or ''
        if name:
            names.setdefault(name, []).append(entry.species)
    return {name: species[0] for name, species in names.items() if len(species) == 1}


def resolve_species(text, table):
    """
    A kibo name of the kibo list: exact, or one wrong character of a name as long. Not in a name of two: 竖耳
    (竖耳蝠 cut off) and 绒花 (雪绒花) both were 绒耳, 炎甲 was 炎豹 (a player's list, 12-30).
    """
    # 异色 or 星彩 before the name (JP 星彩のクロディーメ, live 12-19)
    text = split_look(text)[1]
    if not text:
        return None
    if text in table:
        return table[text]
    if len(text) < 3:
        return None
    near = [n for n in table if len(n) == len(text) and sum(1 for a, b in zip(text, n) if a != b) <= 1]
    return table[near[0]] if len(near) == 1 else None


def name_groups():
    """
    Returns:
        dict[int, tuple[int, ...]]: Species -> the codex species of the same name, itself among them
    """
    groups = {}
    for entry in CodexEntry.instances.values():
        groups.setdefault(entry.cn, []).append(entry.species)
    return {species: tuple(group) for group in groups.values() for species in group}


@dataclass
class CellKibo:
    """A kibo of the list: codex species (0 if not told), whether it works or is ridden, and its name as read"""
    species: int = 0
    busy: bool = False
    # The codex cards it may be, if they have one name or one picture and nothing tells them
    maybe: Tuple[int, ...] = ()
    # None if the picture was enough
    text: Optional[str] = None


def cell_kibo(image, row, col, table, scores=None, own=()):
    """
    The kibo of a cell of the kibo list. The small names are misread often (12-30: 130 of 535 were no name, 甲轨 for
    覆甲犰), so its picture tells it. The name is read if the picture is not clear (another colouring, the glow of the
    slot) or not enough (two cards of one picture or name), one that is busy has none.

    Args:
        image: Screenshot, RGB, 显示名字 on
        row (int):
        col (int):
        table (dict[str, int]): species_by_name()
        scores (list[tuple[float, int]]): Of the cell by team_picker.house_scores(), looked up here if None
        own (list[tuple[str, int]]): team_slots_kibo() of the squad on show, its kibo are dimmed in the list

    Returns:
        CellKibo:
    """
    if scores is None:
        scores = team_picker.house_scores(image, [(row, col)])[(row, col)]
    window = team_picker.cell_window(image, row, col)
    groups = name_groups()
    label = team_picker.label_shown(image, row, col)
    species = codex_twin(team_picker.sure_of(scores, team_picker.SPRITE_NOTE), groups)
    if label == 'name' and species and len(groups[species]) == 1 and len(codex_twins(species, groups)) < 2:
        return CellKibo(species)
    text = OCR_KIBO_CELLS[row][col].ocr_single_line(image) if label != 'busy' else ''
    if label == 'busy' or not label and team_picker.label_busy(text):
        species = team_picker.sure_of(scores) or team_picker.busy_species(window, scores)
        if not species and own and team_picker.cell_lit(image, row, col):
            species = team_picker.identify_own(window, 0, own)
        species, maybe = pair_told(window, codex_twin(species, groups), '', groups)
        return CellKibo(species, True, maybe)

    named = resolve_species(text, table)
    if named and not team_picker.sure_of(scores):
        return CellKibo(named, text=text)
    # The kibo of the last batch still stand on the squad (12-30: 兔耳鳐 read as 免耳解, 星鳐 as 星)
    species = 0
    if own and not team_picker.sure_of(scores) and team_picker.cell_lit(image, row, col):
        species = team_picker.identify_own(window, 0, own, text=text)
    # The name tells which sprites to ask first. All of them are only searched again if neither says anything
    species = codex_twin(species or team_picker.identify(window, text, scores=scores)[0], groups)
    if not species:
        # A pair in another colouring: the name alone, 星彩苗鸡
        name = split_look(text)[1]
        pair = next((group for group in groups.values() if len(group) > 1 and name in {
            getattr(CodexEntry.instances[s], game_lang()) for s in group}), ())
        return CellKibo(maybe=pair, text=text)
    species, maybe = pair_told(window, species, text, groups)
    return CellKibo(species, maybe=maybe, text=text)


def codex_twins(species, groups):
    """tuple[int, ...]: The codex species of the picture of `species`, 火花雀 and 小火球"""
    return tuple(s for s in team_picker.twins().get(species, (species,)) if s in groups)


def codex_twin(species, groups):
    """int: A codex species of that picture: 乌尔 has a second one that is no card of the codex. 0 if there is none"""
    return species if species in groups else next(iter(codex_twins(species, groups)), 0)


def pair_told(window, species, text, groups):
    """
    Args:
        window (np.ndarray): The picture of the cell
        species (int): By the picture, 0 if not told
        text (str): The name as read, '' for a busy one
        groups (dict): name_groups()

    Returns:
        tuple[int, tuple[int, ...]]: Which one of two cards with one name or one picture it is, or 0 and both of them
    """
    if not species:
        return 0, ()
    if len(pair := groups[species]) > 1:
        # The colours of the other look of 苗鸡 and 菜鸡 are not known
        told = 0 if split_look(text)[0] else team_picker.told_apart(window, species, [s for s in pair if s != species])
        return told, () if told else pair
    if len(twins := codex_twins(species, groups)) > 1:
        said = [s for s in team_picker.label_candidates(text, team_picker.fighters()) if s in twins]
        return (said[0], ()) if len(said) == 1 else (0, twins)
    return species, ()


class KiboSkill(Dungeon, TeamSet, CodexReward, KiboCodexDetailUI):
    """
    Codex
    """

    def skill_codex_read(self, species):
        """
        Returns:
            SkillProgress | None: The skill chain of a species as its detail page shows it, None if unread

        Pages:
            in: any
            out: page_codex, the detail page of the species
        """
        entry = next((e for e in CodexEntry.instances.values() if e.species == species), None)
        if entry is None or not self.codex_detail_open(entry):
            return None
        # the cards of 生态记录 slide in
        self.wait_until_stable(ClickButton((860, 270, 1225, 420), name='CODEX_TASKS'))
        progress = None
        for _ in range(PAGE_LOOKS):
            progress = self.skill_detail_read(species)
            if progress is not None:
                break
            self.device.screenshot()
        if progress is None:
            logger.warning(f'{entry.label} {entry.cn}: skill task not read')
            return None
        logger.attr('KiboSkillCodex', f'{entry.label} {entry.cn}: '
                                      f'{"done" if progress.done else f"{progress.casts}/{progress.tier}"}, '
                                      f'survey {progress.exp}/{progress.need}')
        return progress

    def skill_detail_read(self, species):
        """
        Returns:
            SkillProgress | None: The skill chain on the detail page on screen, None if its card is not read for sure

        Pages:
            in: a detail page of the codex
        """
        image = self.device.image
        progress = SkillProgress(species=species, read=True)
        exp = parse_survey_exp(OCR_SURVEY_EXP.ocr_single_line(image))
        if exp is not None:
            progress.exp, progress.need = exp
        tier = skill_text_tier([row.ocr_text for row in OCR_SKILL_TEXT.detect_and_ocr(image)])
        if not tier:
            return None
        if skill_task_checked(image):
            # The check alone may be that of a lower tier: the chain is done with the 50 casts
            progress.casts = tier
            progress.tier = next((t for t in SKILL_TIERS if t > tier), tier)
            progress.done = tier == SKILL_TIERS[-1]
            return progress
        ocr = OCR_SKILL_COUNTER_TWO if skill_text_two_lines(image) else OCR_SKILL_COUNTER_ONE
        counter = parse_counter(ocr.ocr_single_line(image))
        if counter is None or counter[1] != tier:
            return None
        progress.casts, progress.tier = counter
        return progress

    def skill_codex_update(self, record, species_list):
        """
        Read the detail pages of species, in the order of the codex

        Returns:
            list[int]: Those that were not read
        """
        order = {e.species: e.order for e in CodexEntry.instances.values()}
        unread = []
        for species in sorted(species_list, key=lambda s: order.get(s, 0)):
            progress = self.skill_codex_read(species)
            if progress is None:
                unread.append(species)
                continue
            before = record.get(species)
            progress.follow(before)
            if before.done and not progress.done or before.pending and progress.total != before.total:
                logger.warning(f'KiboSkill: {species} has {progress.casts}/{progress.tier} in the codex, '
                               f'{before.total} by the record')
            record.set(progress)
        record.save()
        return unread

    """
    Squad
    """

    def skill_preset_rows(self):
        """
        Returns:
            dict[int, int]: Preset number -> y of its title row on the squad list (the rows slide, a list of 10)

        Pages:
            in: 预设编队 open
        """
        rows = {}
        for result in OCR_PRESET_ROWS.detect_and_ocr(self.device.image):
            text = result.ocr_text.strip()
            if len(text) >= 2 and text[:2].isdigit():
                rows[int(text[:2])] = result.center[1]
        return rows

    def skill_preset_select(self, index):
        """
        Show preset `index` of the squad list, scrolled to its row. The big number at the top right is a faint
        watermark under the edit pencil (05 read as 02, 09 as 00) and the name can be renamed: the list is read.

        Returns:
            bool: If its row was tapped

        Pages:
            in: page_team
            out: page_team, preset `index` on show
        """
        if index <= 4:
            return self.team_squad_select(index)
        if not self.team_squad_list_open():
            return False
        for _ in range(5):
            self.device.screenshot()
            rows = self.skill_preset_rows()
            logger.attr('PresetRows', rows)
            if index in rows:
                y = rows[index]
                self.device.click(ClickButton((PRESET_X - 200, y - 8, PRESET_X + 200, y + 8), name=f'PRESET_{index}'))
                self.team_settle(1.0)
                for _ in self.loop(timeout=10):
                    if not self.appear(SQUAD_LIST_CHECK):
                        return True
                    self.click_interval(LIST_BLANK, interval=2)
                return False
            # the rows past the ones read: drag the list up for a higher number, down for a lower one
            if not rows or max(rows) < index:
                self.device.swipe((PRESET_X, 600), (PRESET_X, 150))
            else:
                self.device.swipe((PRESET_X, 150), (PRESET_X, 600))
            # dragged on purpose, out of the record of repeated actions
            self.device.click_record_clear()
            self.team_settle(1.2)
        logger.warning(f'Preset {index} not found on the squad list')
        return False

    def skill_preset_activate(self, index):
        """
        Pages:
            in: page_team
            out: page_team, preset `index` active
        """
        return self.skill_preset_select(index) and self.team_squad_activate()

    def skill_team_members(self):
        """
        A preset with a free slot gets the first characters of 快捷编队 that are not in it (the highest levels come
        first). The casts need no fight, any member does; a card is found by its place and its slot badge, the same
        on every server. A full preset is kept as it is.

        Returns:
            bool: If the three slots hold a member

        Pages:
            in: 快捷编队
        """
        for _ in range(6):
            self.device.screenshot()
            cards = [Card(r, c, '') for r in range(2) for c in range(10) if self.team_cell_has_card(r, c)]
            for card in cards:
                card.slot = self.team_badge_read(card)
            filled = {card.slot for card in cards if card.slot}
            free = [card for card in cards if not card.slot]
            missing = [i for i in range(1, SLOTS + 1) if i not in filled]
            if not missing:
                return True
            if not free:
                return False
            i = missing[0]
            logger.info(f'Slot {i}: the card at ({free[0].row}, {free[0].col}) of 快捷编队')
            self.device.click(ClickButton((SLOT_X[i - 1] - 50, SLOT_Y - 55, SLOT_X[i - 1] + 50, SLOT_Y + 55),
                                          name=f'TEAM_SLOT_{i}'))
            self.team_settle(0.8)
            self.device.click(free[0].button)
            self.team_settle(0.8)
        return False

    def skill_kibo_scan(self):
        """
        Every kibo at hand by species. A kibo can be on several presets at once (live 12-19: 星云伊欧 put on squad 10
        stayed on squad 3), so the kibo of the player's squads are taken too, nothing changes for them. One that works
        in the homestead or is ridden has that word instead of its name and is not taken, others of its species are.

        Returns:
            dict[int, list[tuple]] | None: species -> (house, row, col) of each free kibo of it, None if the list could
                not be read. skill_busy and skill_same have the others

        Pages:
            in: 快捷编队
            out: the kibo list of slot 1
        """
        # 显示名字 off, as the player may have left it, has the levels where the names are read
        self.team_toggle_names(True)
        self.device.screenshot()
        own = self.team_slots_kibo()
        if any(not name and not self.skill_kibo_slot_empty(slot) for slot, (name, _) in enumerate(own, 1)):
            # A dimmed kibo may be the one of the slot that was not read, not the most similar of the others
            own = ()
        self.skill_slots = {}
        if not self.team_kibo_open(1):
            return None
        table = species_by_name()
        found, unknown = {}, []
        kibo = 0
        self.skill_busy, self.skill_same, self.skill_untold = set(), set(), 0
        self.skill_houses_unread = False
        self.team_kibo_goto(1)
        house = self.team_kibo_page()
        houses = 0
        while house and houses < KIBO_PAGE_MAX:
            houses += 1
            # One still picture of the house, its cells in one go
            image = self.device.image
            cells = [(r, c) for r in range(3) for c in range(10) if team_picker.cell_occupied(image, r, c)]
            scores = team_picker.house_scores(image, cells)
            shown = []
            for r, c in cells:
                kibo += 1
                cell = cell_kibo(image, r, c, table, scores[(r, c)], own)
                if cell.species and team_picker.cell_lit(image, r, c):
                    name = CodexEntry.instances[cell.species].cn
                    for slot, (carried, _) in enumerate(own, 1):
                        if carried == name:
                            self.skill_slots.setdefault(slot, (cell.species, (house, r, c)))
                self.skill_same.update(cell.maybe)
                if cell.species and cell.busy:
                    self.skill_busy.add(cell.species)
                elif cell.species:
                    found.setdefault(cell.species, []).append((house, r, c))
                elif not cell.maybe:
                    self.skill_untold += 1
                if not cell.species and not cell.busy:
                    unknown.append(f'{cell.text!r} {house}-{r + 1}-{c + 1}' + (f' {cell.maybe}' if cell.maybe else ''))
                name = CodexEntry.instances[cell.species].cn if cell.species else '?'
                shown.append(f'家{name}' if cell.busy else name)
            logger.info(f'[KiboHouse {house}] {" ".join(shown)}')
            # the next house, tapped again while the number on show stays; the last house stays (or goes round to
            # the first). 12-21: team_kibo_flip() took the house on show, the call without it raised TypeError under
            # the restore of the squad, which then stood in 编队's question until GameStuckError
            page = self.team_kibo_flip(KIBO_NEXT, house) if self.team_kibo_arrow(KIBO_NEXT) else house
            self.skill_houses_unread = not page
            house = page if page > house else 0
        logger.info(f'[KiboSkill] {len(found)} species at hand in {houses} houses, '
                    f'{len(self.skill_busy - set(found))} only at work or ridden, {self.skill_untold} kibo not told')
        if unknown:
            logger.info(f'[KiboSkill] {len(unknown)} kibo of the list not told, name as read and house-row-column: '
                        f'{", ".join(unknown)}')
        if not houses or (kibo and not found):
            # the number of the house or every name unread, which is not "no kibo"
            self.team_kibo_shut()
            return None
        return found

    def skill_kibo_slot_empty(self, slot):
        """
        Returns:
            bool: If squad slot `slot` has no kibo (the rabbit with a plus beside the member)

        Pages:
            in: 快捷编队, no stats card open
        """
        ix = KIBO_ICON_X[slot - 1]
        return get_button(KIBO_SLOT_EMPTY).match(self.device.image, search=(ix - 45, 125, ix + 45, 235)).match

    def skill_kibo_set(self, slot, species, spots):
        """
        Put a kibo of a species on squad slot `slot`, the next one of the species if the slot does not take one.

        Args:
            slot (int):
            species (int):
            spots (list[tuple]): (house, row, col) of its free kibo. One that is not taken is dropped from it

        Returns:
            bool: If the slot holds one of them

        Pages:
            in: 快捷编队
        """
        for _ in range(CELL_TRIES):
            if not spots:
                break
            if self.skill_kibo_put(slot, species, spots[0]):
                return True
            logger.info(f'Slot {slot}: the kibo {species} of house {spots[0]} is not taken')
            spots.pop(0)
        return False

    def skill_kibo_plan(self, targets, at_hand):
        """
        Which slot gets which kibo, with the fewest houses to turn: the list of a slot opens at the house of the kibo
        it has, at house 1 if it has none. A turn takes 1.5 s, 22 of them were a third of the 86 s of a batch (12-30).
        The free kibo of each species are sorted, the one next to its slot first.

        Args:
            targets (list[SkillProgress]):
            at_hand (dict[int, list[tuple]]): Their free kibo, sorted here

        Returns:
            list[SkillProgress]: For slot 1, 2, 3
        """
        def turns(slot, species):
            """Houses to turn for the nearest free kibo of a species"""
            _, (house, *_) = self.skill_slots.get(slot, (0, (1, 0, 0)))
            return min(abs(spot[0] - house) for spot in at_hand[species])

        def cost(order):
            same = sum(self.skill_slots.get(slot, (0,))[0] == p.species for slot, p in enumerate(order, 1))
            return sum(turns(slot, p.species) for slot, p in enumerate(order, 1)), -same

        best = min(permutations(targets), key=cost)
        for slot, progress in enumerate(best, 1):
            on, (house, *_) = self.skill_slots.get(slot, (0, (1, 0, 0)))
            there = self.skill_slots[slot][1] if on == progress.species else None
            at_hand[progress.species].sort(key=lambda spot: (spot != there, abs(spot[0] - house)))
        return list(best)

    def skill_kibo_put(self, slot, species, spot):
        """
        A tap on the kibo the slot has takes it off (live 12-19, a second batch with the same species left the slots
        empty): an empty slot after the tap gets the tap again. A slot that keeps the kibo of the batch before took
        nothing: its casts would be counted for another species.

        Returns:
            bool: If the slot holds the kibo at `spot`

        Pages:
            in: 快捷编队
        """
        name = CodexEntry.instances[species].cn
        if self.skill_slots.get(slot) == (species, spot):
            self.device.screenshot()
            if team_picker.slot_shows(self.device.image, slot, name) and not self.skill_kibo_slot_empty(slot):
                logger.info(f'Slot {slot}: {name} is on it already')
                return True
        self.skill_slots.pop(slot, None)
        _, row, col = spot
        cell = ClickButton((KIBO_CELL_X0 + col * KIBO_CELL_DX - 35, KIBO_CELL_Y[row] - 55,
                            KIBO_CELL_X0 + col * KIBO_CELL_DX + 35, KIBO_CELL_Y[row] - 5), name=f'TEAM_KIBO_{slot}')
        for _ in range(2):
            if not self.team_kibo_open(slot) or not self.team_kibo_goto(spot[0]):
                return False
            before = team_picker.slot_window(self.device.image, slot).copy()
            self.device.click(cell)
            self.team_settle(1.2)
            # its stats card covers the other slots until a tap on the scenery
            self.device.click(KIBO_CARD_CLOSE)
            self.team_settle(0.8)
            if self.skill_kibo_slot_empty(slot):
                logger.info(f'Slot {slot}: the tap took its kibo off, again')
                continue
            if self.skill_slot_took(slot, name, before):
                logger.info(f'Slot {slot}: {name} of house {spot[0]} ({row}, {col})')
                # A kibo that was on another slot has left it
                self.skill_slots = {s: kibo for s, kibo in self.skill_slots.items() if kibo[1] != spot}
                self.skill_slots[slot] = (species, spot)
                return True
            return False
        return False

    def skill_slot_took(self, slot, name, before):
        """
        Args:
            slot (int): Not empty
            name (str): CN name of the kibo tapped
            before (np.ndarray): slot_window() before the tap

        Returns:
            bool: If it holds that kibo. One in another colouring matches no picture, then it has to be a new one that
                is no other kibo for sure
        """
        image = self.device.image
        if team_picker.slot_shows(image, slot, name):
            return True
        changed = float(np.abs(team_picker.slot_window(image, slot).astype(int) - before.astype(int)).mean())
        other = team_picker.fighters().get(team_picker.slot_kibo(image, slot)[0])
        logger.info(f'Slot {slot}: {name} not seen on it, change {changed:.1f}, shows {other}')
        return changed > SLOT_CHANGED and other is None

    # The scan ended at a house whose number was not to be read, there are more behind it
    skill_houses_unread = False
    # The scan of this run: species of those not free, the species that nothing tells apart, and the kibo that were not
    # told at all, free or busy
    skill_busy = set()
    skill_same = set()
    skill_untold = 0
    # Slot of the squad -> (species, spot) of the kibo it has, as far as known
    skill_slots = {}
    # The place of the character was looked at in this run, see skill_quiet_place()
    skill_placed = False
    # Species with a free kibo, None if the list was not read in this run
    skill_at_hand = None
    # Species whose codex page was not read, and those no slot took, in this run
    skill_unread = set()
    skill_refused = set()
    # 编队 stayed shut in this run (战斗中不可调整编队, a running challenge, a mount that did not land)
    skill_team_refused = False

    def skill_team_goto(self):
        """
        page_team, out of a fight of the field first: 编队 does not open in one (12-23 08:00, right after KiboCatch,
        the task then waited until the next day). team_goto() looks for enemies behind the camera if it is refused.

        Returns:
            bool:

        Pages:
            in: any
            out: page_team, page_main if refused
        """
        if self.team_land() and self.field_leave_combat(fight=True) and self.team_goto():
            return True
        self.skill_team_refused = True
        return False

    def skill_team_open(self, preset):
        """
        Show the preset of the casts and open its editor, remember the squad to make active again.

        Returns:
            bool:

        Pages:
            in: any
            out: 快捷编队 of `preset`
        """
        if not self.skill_team_goto():
            return False
        state = team_file(self.config.config_name).load().get('kiboskill') or {}
        if not int(state.get('restore') or 0):
            # The player's squad, 1-4; the casts never start without knowing where to go back to
            restore = self.team_squad_active()
            if not restore:
                logger.warning('The active squad is not one of 1-4, the kibo are not changed')
                return False
            if restore != preset:
                self.team_state_save({'kiboskill': {'restore': restore, 'preset': preset}})
            logger.attr('KiboSkillRestore', restore)
        if not self.skill_preset_select(preset):
            return False
        return self.team_quick_open()

    def skill_team_restore(self):
        """
        Make the squad active before the casts active again.

        Pages:
            in: any
            out: page_main
        """
        state = team_file(self.config.config_name).load().get('kiboskill') or {}
        restore = int(state.get('restore') or 0)
        if not restore:
            return True
        logger.hr('KiboSkill squad back', level=2)
        if not self.skill_team_goto():
            return False
        ok = self.skill_preset_activate(restore)
        if ok:
            self.team_state_save({'kiboskill': {}})
            logger.info(f'Squad {restore} active again')
        self.ui_goto_main()
        return ok

    """
    Casts
    """

    def skill_on_field(self, slot):
        """
        Put squad slot `slot` on the field: its portrait at the side is tapped.

        Returns:
            bool: If it is the member on the field

        Pages:
            in: dungeon HUD
        """
        for _ in self.loop(skip_first=False, timeout=6):
            side = self.team_side_slots()
            if None not in side and slot not in side:
                return True
            if slot in side:
                self.click_interval(SIDE_PORTRAITS[side.index(slot)], interval=2)
        return False

    def skill_cast(self):
        """
        Cast the kibo skill of the member on the field once its ring is full.

        Returns:
            bool: If cast

        Pages:
            in: dungeon HUD
        """
        center, radius = KIBO_SKILL_RING
        tapped = False
        for _ in self.loop(skip_first=False, timeout=CAST_READY_WAIT + CAST_DONE_WAIT):
            fill = ring_fill(self.device.image, center, radius)
            if tapped and fill < 0.5:
                return True
            if fill > 0.9:
                self.click_interval(KIBO_SKILL, interval=1.5)
                tapped = True
        # Three visits without a cast end the run, their taps are no reason to restart the game before that
        self.device.click_record_remove(KIBO_SKILL)
        return False

    def skill_stage_leave(self):
        """
        Leave the stage without its reward, nothing is spent.

        Pages:
            in: dungeon HUD, or its chest when the fight went on by itself (native auto battle)
            out: the catalog of the stage
        """
        self.device.screenshot()
        if self.appear(CHEST_CHECK) or self.combat_execute_end() is not None:
            # combat_claim is False: 不领取结算
            self.combat_finish()
            return
        self.combat_leave()
        self.combat_defeat_exit()

    def skill_quiet_place(self):
        """
        Once a run: to a node whose surroundings load fast. The way out of the stage loads the world around the
        character, the longest part of a visit: 31 to 33 s in 弗利斯城, at 护林员之家 and in 夏露露村, 18 to 19 s at
        壬阳关 and 迹影崖谷, the same within 1 s in one place (12 runs, 12-20 to 12-30). A teleport to 壬阳关 in the
        middle of a run made it 19 s from 25.

        No special kibo is hunted on the way, the squad is the one of the casts: the next task goes back to it.

        Pages:
            in: any
            out: any
        """
        if self.skill_placed:
            return
        self.skill_placed = True
        # Indoors the casts work too, the way out through the homestead is two loads
        self.WORLD_LEAVE_INDOORS = False
        try:
            with self.special_watch_off():
                self.skill_quiet_go()
        finally:
            del self.WORLD_LEAVE_INDOORS

    def skill_quiet_go(self):
        """
        Pages:
            in: any
            out: any
        """
        self.world_teleports_load()
        nodes = [Teleport.find(node) for node in QUIET_NODES]
        nodes = [node for node in nodes if node not in self.teleport_locked]
        found = self.world_position()
        if found is None:
            return
        plane, position = found
        if any(node.arrival_plane == plane and math.dist(node.landing[:2], position) < QUIET_METRES for node in nodes):
            return
        for node in sorted(nodes, key=lambda node: node not in self.teleports_activated):
            if self.teleport(node):
                self.map_init(node.arrival_plane, node.landing)
                return

    def handle_combat_ready(self, interval=2.5):
        """
        The catalog that comes back after a visit does not take the first tap (410 of 410 since 12-20), again soon. A
        tap that is taken opens the setup page within 2.4 s, 5 of 293 took more than 1.8 s: a second tap then hits the
        card of a member there.
        """
        return super().handle_combat_ready(interval=interval)

    def combat_reopen(self):
        return self.dungeon_stage_open(CAST_STAGE, 1)

    def skill_cast_run(self, slots, wanted, deadline):
        """
        Enter the stage, cast with each member whose kibo still wants casts, leave; again until done or the deadline.

        Args:
            slots (dict[int, int]): species -> squad slot of its kibo
            wanted (dict[int, int]): species -> casts wanted
            deadline (float): time.time() to stop at

        Returns:
            dict[int, int]: species -> casts done
        """
        logger.hr('KiboSkill casts', level=2)
        if not self.combat_reopen():
            return {}
        self.combat_cost = 30
        self.combat_limit = 0
        self.combat_claim = False
        self.combat_reserve = 0
        self.combat_done = 0
        done = {s: 0 for s in wanted}
        stamina = None
        misses = 0
        while any(done[s] < wanted[s] for s in wanted) and time.time() < deadline and misses < 3 \
                and not turn_stopped(self.config):
            # The game may stay in the world after a visit, see combat_ready_wait()
            if not (self.combat_ready_wait() or self.combat_reopen()) or not self.combat_prepare():
                break
            if stamina is None:
                stamina = self.combat_resource
            cast = 0
            for species, slot in sorted(slots.items(), key=lambda kv: kv[1]):
                if done.get(species, 0) >= wanted.get(species, 0):
                    continue
                if self.skill_on_field(slot) and self.skill_cast():
                    done[species] += 1
                    cast += 1
            misses = 0 if cast else misses + 1
            logger.attr('KiboSkillCasts', done)
            self.skill_stage_leave()
        self.device.screenshot()
        after = self.stamina_get() if self.is_combat_ready() else None
        logger.attr('KiboSkillStamina', f'{stamina} -> {after}')
        return done

    """
    Run
    """

    def skill_batches(self, record, preset, deadline, day, batch_min=BATCH_MIN):
        """
        Set up the preset, then batch after batch: choose three species, read the pages of the ones never read, put
        their kibo on the preset, cast until their goals or the deadline.

        Pages:
            in: any
            out: anywhere, the preset of the casts active
        """
        if not self.skill_team_open(preset):
            logger.warning(f'Preset {preset} could not be opened')
            return
        if not self.skill_team_members():
            logger.warning(f'Preset {preset}: members not set')
            self.team_quick_close()
            return
        at_hand = self.skill_kibo_scan()
        if at_hand is None:
            self.team_quick_close()
            return
        self.skill_at_hand = set(at_hand)
        if not self.team_confirm() or not self.team_squad_activate():
            logger.warning(f'Preset {preset} could not be made active')
            return

        start = time.time()
        # the first batch has the preset and the scan behind it, only the ones after it ask for the time again
        first = True
        while first or deadline - time.time() > batch_min:
            if turn_stopped(self.config):
                return
            first = False
            targets = self.skill_targets(record, at_hand, day, deadline)
            if targets is None:
                return
            if not targets:
                if self.skill_houses_unread:
                    # the houses after it may have some, said and tried again like a list that was not read
                    self.team_list_shut = True
                else:
                    logger.info('No free kibo of the list has a skill task left that can be cast')
                return
            logger.attr('KiboSkillTargets', ', '.join(f'{p.species} {p.casts}/{p.tier}' for p in targets))

            # Their kibo on the preset
            if not self.skill_team_open(preset):
                return
            slots = {}
            for slot, progress in enumerate(self.skill_kibo_plan(targets, at_hand), 1):
                marks_drop(self.config, progress.species)
                if self.skill_kibo_set(slot, progress.species, at_hand[progress.species]):
                    slots[progress.species] = slot
                else:
                    # None of its kibo is taken: not chosen again in this run
                    at_hand.pop(progress.species)
                    self.skill_refused.add(progress.species)
            if not slots:
                logger.warning(f'Preset {preset}: no kibo could be put on it')
            if not slots or not self.team_confirm():
                self.team_quick_close()
                return
            self.ui_goto_main()

            wanted = goals([p for p in targets if p.species in slots])
            logger.attr('KiboSkillWanted', wanted)
            if max(wanted.values()) >= PLACE_VISITS:
                self.skill_quiet_place()
            done = self.skill_cast_run(slots, wanted, deadline)
            # Counted by the casts seen. The page is read before the species is cast with again
            for species, count in done.items():
                progress = record.get(species)
                progress.cast(count, day)
                record.set(progress)
            self.skill_pairs_book(record, at_hand, [s for s, count in done.items() if count])
            record.spend(day, time.time() - start)
            start = time.time()
            record.save()
            if not any(done.values()):
                logger.warning('No cast counted, stop')
                return

    def skill_targets(self, record, at_hand, day, deadline):
        """
        The species to cast with, each with its page read since its last cast. With none left the pages of old entries
        that are done by the own count only are read again.

        Args:
            record (SkillRecord):
            at_hand (dict[int, list]): One whose page is not read is dropped from it
            day (str):
            deadline (float): time.time() to stop at

        Returns:
            list[SkillProgress] | None: Empty if nothing is left to cast, None if the time is over

        Pages:
            in: any
            out: any
        """
        while time.time() < deadline and not turn_stopped(self.config):
            targets = choose(record, at_hand, day=day)
            unread = [p.species for p in targets if not p.checked]
            if not targets:
                unread = unchecked(record, at_hand)[:RECHECK]
                if unread:
                    logger.info(f'[KiboSkill] {len(unchecked(record, at_hand))} done by an old count, '
                                f'their pages are read again')
            if not unread:
                return targets
            # Two species of one name: both pages, to see which of them the casts count for
            groups = name_groups()
            pages = {s for one in unread for s in groups[one] if s == one or not record.get(s).checked}
            for species in self.skill_codex_update(record, sorted(pages)):
                if species in unread:
                    at_hand.pop(species, None)
                    self.skill_unread.add(species)
        return None

    def skill_pairs_book(self, record, at_hand, cast):
        """
        苗鸡 and 菜鸡 have two cards of one name, told by the colour of their leaves in the kibo list. Both pages are
        read right after the casts: they say for which one the casts count, nothing is booked by the picture. If it
        was the other one, the kibo are taken for that one from now on.

        Pages:
            in: any
            out: any
        """
        groups = name_groups()
        for species in cast:
            pair = groups[species]
            if len(pair) < 2:
                continue
            before = {s: record.get(s).total - (record.get(s).pending if s == species else 0) for s in pair}
            # One that is done has no count left to rise
            unread = self.skill_codex_update(record, [
                s for s in pair if s == species or not (record.get(s).done and record.get(s).checked)])
            if species in unread:
                # Not known where they went: the count of the record is taken back
                self.skill_unread.add(species)
                at_hand.pop(species, None)
                progress = record.get(species)
                progress.uncount()
                record.set(progress)
                continue
            rose = [s for s in pair if s not in unread and record.get(s).total > before[s]]
            logger.attr('KiboSkillPair', f'cast with {species}, the codex counts for {rose}')
            if rose and species not in rose and species in at_hand:
                logger.warning(f'KiboSkill: the kibo taken for {species} is {rose[0]}')
                spots = at_hand.pop(species)
                at_hand[rose[0]] = spots + [s for s in at_hand.get(rose[0], []) if s not in spots]
                self.skill_at_hand = (self.skill_at_hand or set()) - {species} | {rose[0]}

    def skill_summary(self, record):
        """
        Args:
            record (SkillRecord):

        Returns:
            dict[str, list[int]]: done, and why each open species is not cast further, the species of each group
        """
        codex = CodexRecord.for_config(self.config)
        groups = {key: [] for key in SUMMARY}
        for species in sorted(SKILL_SPECIES):
            progress = record.get(species)
            if progress.done:
                key = 'done'
            elif species in self.skill_unread:
                key = 'unread'
            elif species in self.skill_refused:
                key = 'refused'
            elif progress.need == 0:
                key = 'top'
            elif self.skill_at_hand is None:
                key = 'missing' if codex.is_missing(species) else 'unseen'
            elif species in self.skill_at_hand:
                key = 'uncounted' if progress.missed >= MISS_LIMIT else 'time'
            elif species in self.skill_busy:
                key = 'busy'
            elif species in self.skill_same:
                key = 'same'
            elif codex.is_missing(species):
                key = 'missing'
            else:
                key = 'unsure' if self.skill_untold else 'absent'
            groups[key].append(species)
        return groups

    def skill_summary_log(self, record):
        """One line for the player: a list without a kibo to cast with does not mean that the survey is finished"""
        groups = self.skill_summary(record)
        names = {key: ' '.join(CodexEntry.instances[s].label + getattr(CodexEntry.instances[s], game_lang())
                               for s in species) for key, species in groups.items() if key != 'done' and species}
        why = {key: [text.format(untold=self.skill_untold) for text in SUMMARY[key]] for key in names}
        for key, text in names.items():
            logger.info(f'[KiboSkillOpen] {why[key][1]}: {text}')
        done, still = len(groups['done']), sum(len(s) for key, s in groups.items() if key != 'done')
        parts = [', '.join(f'{why[key][lang]} {len(groups[key])}' for key in names) for lang in range(3)]
        logger.info(
            f'奇波技能调查：{done} 种全部完成，{still} 种还没完成{"（" + parts[0] + "）" if still else ""} / '
            f'KiboSkill: {done} kibo finished, {still} still open{" (" + parts[1] + ")" if still else ""} / '
            f'キボスキル調査：{done} 種が完了、{still} 種が未完了{"（" + parts[2] + "）" if still else ""}')

    @alasio_task('KiboSkill')
    def run(self):
        conf = self.config.KiboSkill
        self.skill_team_refused = self.team_list_shut = False
        self.skill_busy, self.skill_same, self.skill_untold, self.skill_at_hand = set(), set(), 0, None
        self.skill_unread, self.skill_refused = set(), set()
        self.skill_slots, self.skill_placed = {}, False
        record = SkillRecord.for_config(self.config.config_name)
        day = server_day()
        spent = record.spent(day)
        limit = int(conf.TimeLimit) * 60
        budget = limit - spent
        batch_min = min(BATCH_MIN, limit / 2)
        start = time.time()
        logger.attr('KiboSkillBudget', f'{max(budget, 0):.0f}s')
        try:
            if budget > batch_min:
                self.skill_batches(record, int(conf.Preset), start + budget, day, batch_min)
            logger.attr('KiboSkillClaimed', self.codex_claim())
        finally:
            # the batches counted their own time as they went, the rest (setup, claim, the way back) goes on top
            record.spend(day, max(time.time() - start - (record.spent(day) - spent), 0))
            record.save()
            self.skill_team_restore()
        self.skill_summary_log(record)
        if self.team_list_shut:
            logger.warning(LIST_SHUT)
        if (self.skill_team_refused or self.team_list_shut) and record.retry(day):
            record.save()
            reason = '编队 was refused' if self.skill_team_refused else 'The kibo list was not read'
            logger.info(f'{reason}, again in {RETRY_MINUTES} min ({record.retries} / {RETRY_LIMIT} today)')
            self.config.task_delay(minute=RETRY_MINUTES, server_update=True)
        else:
            self.config.task_delay(server_update=True)
