"""
The 挑战目标 line of a dungeon HUD, and fights driven by it.

Under the title 挑战目标 (top left of the HUD) a dungeon writes what to do now: 击败敌人波次 0/2 in a commission, a move
to learn in 入门训练 (切换角色，施放入场型星携技 0/1, then 再次切换…, then 使用传送阵，继续前进, live 12-17). The texts
are the game's words dungeon_show_<n> (tasks/combat/keywords DungeonObjective); a text of a newer client that the
table does not have yet is classified by its words the same way.

    objective = read_objective(self.device.image)       # Objective('切换角色，施放入场型星携技', 0/1, dungeon_show_86)
    objective_action(objective.text)                    # ObjectiveAction('switch')

ObjectiveFight (a mixin of Combat) does the move a step asks for on each look of a fight by hand (combat_manual_step),
with the techniques of tasks/combat/technique.py and the marker walk of tasks/combat/marker_walk.py; a step it has no
move for is fought as any fight.
"""
import re
import time
from collections import Counter
from dataclasses import dataclass
from difflib import SequenceMatcher
from os.path import commonprefix

from alasio.logger import logger

from assets.combat.objective.asset import OBJECTIVE_CHECK
from module.base.lang import game_lang
from module.base.words import has_any_word, has_word
from module.ocr.keyword import normalize
from module.ocr.ocr import Ocr
from tasks.combat.keywords import DungeonObjective
from tasks.combat.marker_walk import MarkerWalk
from tasks.combat.technique import REACT_WINDOW, CombatTechnique
from tasks.combat.wind_up import RING_SCORE, RING_SCORE_LESSON

# The first goal line under 挑战目标 (live 12-17: y 114-129, up to x ~600 for the longest texts)
OCR_OBJECTIVE = Ocr((24, 108, 720, 134), name='OCR_OBJECTIVE')
# A look reads the line at most this often after a move, the steps last seconds
OBJECTIVE_READ_EVERY = 1.0
# ... and this often on a walk or in a step without a move: a read takes 0.5-2 s on a slow host, all of them took 53 %
# of a lesson that ended 15 s too early (live 12-26)
OBJECTIVE_READ_CALM = 4.0
# ... and while a dodge / parry step waits for the enemy's wind-up: it comes every 7-9 s, a read takes up to 2 s and may
# miss it, and nothing is counted without a move
OBJECTIVE_READ_REACT = 12.0
# Seconds after a dodge / parry its count is read: the second strike of 触发连续完美招架 (2.06 s later) is over, the
# next attack not there yet
REACT_COUNTED = 3.0
# 触发完美招架反弹攻击: what flies at her lands later the farther away its enemy is. Milliseconds the parry waits, the
# next ones after a parry that was not counted. Without a wait 2 were counted, then none of nine (live 12-18); 12-26:
# 2 of 4 without, 1 of 3 at 200 ms, none of 4 at 400 and 600
REFLECT_WAITS = (0, 200)
# Windows of a dodge / parry step without a wind-up, or with one whose move was not counted, until she fights for some
# seconds, that brings the two together (195 s without one at 触发完美招架反弹攻击 2/3, live 12-18)
REACT_LOST = 3
REACT_MEET = 4.0
# ... and while the second goal of a step is done, all its lines take 1-2 s, or a step waits for energy or an enemy
OBJECTIVE_READ_GOALS = 3.0
# Reads in a row without the second goal until it is given up
GOAL_MISSED = 2
# The first characters of a line that name its step
STEP_CHARS = 10
PROGRESS = re.compile(r'(\d+)\s*[/／]\s*(\d+)')
# A counter whose / is lost or read as a 1, at the end of a line: 0/1 as 01, 011, 0/ and 0, 0/2 as 012 (live 12-25)
PROGRESS_SPOILT = re.compile(r'(\d[\d\s/／]*)\W*$')
# What the label of an enemy behind the end of a line adds to its words at most, Lv. of Lv.20 (live 12-17)
STEP_NOISE = 4
# Two readings this much alike are one step, if one of them is no row of the table
STEP_ALIKE = 0.8
# Characters of a line that may be read as others
STEP_MISREAD = 2
# Digits that tell two steps apart (第1波 / 第2波, 普攻第二段 / 普攻第三段)
STEP_DIGITS = frozenset('0123456789一二三四五六七八九十')
# A character of the words of a line, what an enemy's label (Lv.20) has none of
STEP_WORD = re.compile(r'[぀-ヿ一-鿿]')
# What stands behind the last of them, a counter read as letters (UI1)
STEP_TAIL = re.compile(r'[^぀-ヿ一-鿿]+$')
# The clock of a stage right of its goal line: 击败敌人波次1/2剩余04:27, JP 突破 1/202:27 without a gap. Its two
# digits of the minutes are not of the counter
STAGE_CLOCK = re.compile(
    r'\s*(?:(?:剩?余|残り)\s*[:：]?\s*(?:\d{1,2}[:：.]?\d{0,2})?'
    r'|\d{2}[:：]\d{2})[^぀-ヿ一-鿿\d]*$')
# The number fields of a words row, {1}/{2} or {3}
FIELDS = re.compile(r'\{\d+\}\s*[/／]\s*\{\d+\}|\{\d+\}')
# Holds and taps of the moves of 角色训练 (live 12-18): a guard held past its 3 s, a held attack released at its flash,
# a third attack held, a whole attack chain, the taps of a follow-up in its timing
HOLD_GUARD = 3600
HOLD_FLASH = 1600
# 艾妮丝's 重击第二型 had just begun when a hold of 2.5 s after her third attack ended, 3.5 s after the first tap: 2 of
# 36 tries were counted (live 12-25, 12-26)
HOLD_KEEP = 5000
HOLD_THROW = 1800
CHAIN_FULL = 9
FOLLOWUP_TAPS = 5
FOLLOWUP_GAP = 550
# Taps of 红宝石's whole 强化普攻 chain: three attacks before the first shot, her 12 rounds, and some that are lost
# (9 taps were 5 shots, live 12-25)
CHAIN_SHOTS = 18
# A move after some attacks that is not counted: one attack less, one more, in turn with the number in the words.
# 艾妮丝's third attack held was counted at one of 15 tries, none of the nine with the number itself (live 12-25)
AFTER_VARY = (0, -1, 0, 1)
# 施放星决技造成超限伤害 (红宝石): the heavy attack gives a mark, once in 10 s, and the ultimate uses it up. Her skill
# does too: the fight cast it 2-5 s after each ultimate that was not counted, and the step took 2 min (live 12-26).
# Seconds from one heavy attack to the next, and between the attacks meanwhile: two of them were all the fight did
# before the one that was counted
MARK_EVERY = 10.5
MARK_ATTACK = 1.2
# A step whose count is full waits for the game to go on, seconds without a touch. 20 of 21 in the logs went on by
# themselves after 1.6 to 8.9 s. 红宝石's waited for the second goal below them
FULL_WAIT = 15.
# The second line of a goal that wraps (the link 重新观看引导 below it at y ~163)
OCR_OBJECTIVE_NEXT = Ocr((24, 133, 640, 155), name='OCR_OBJECTIVE_NEXT')


class GoalLines(Ocr):
    merge_thres_x = 60


# All goals of a step, a line every ~23 px: 红宝石's refill 1/1 has 施放整套强化普攻连段 0/1 below it (live 12-25)
OCR_OBJECTIVE_ALL = GoalLines((24, 108, 720, 215), name='OCR_OBJECTIVE_ALL')
# Seconds between two tries of a move that the game may not take at once (a switch has a cooldown, 切换角色冷却中)
MOVE_EVERY = {
    'switch': 3.5,
    'skill': 2.5,
    'ultimate': 2.5,
    'heavy': 2.5,
    'charge': 4.5,
    'chain': 3.0,
    'move_chain': 3.5,
    'kibo': 2.0,
    'special': 2.5,
    # A dodge / parry without a flash read: every second, the enemy swings every 2-3 s
    'react_dodge': 1.0,
    'react_parry': 1.0,
    # A hit to draw an enemy that does not come at her, while she waits for its swing to dodge
    'engage': 8.0,
    # Attacks between two marks
    'mark_attack': MARK_ATTACK,
    # Attacks after a step that is full, between two waits for the game to go on
    'full': 10.0,
}


@dataclass
class Objective:
    # The line as read, without its progress
    text: str
    done: int = 0
    total: int = 0
    keyword: DungeonObjective = None
    # The counter as read, '' for a line without one
    count: str = ''

    @property
    def flat(self):
        """
        Returns:
            str: The words alone, as they stand in the table if they are in it
        """
        return row_words(self.keyword) if self.keyword is not None else normalize(self.text)

    @property
    def step(self):
        """
        Returns:
            str: What tells one step from another: the words of its row, else its first words
        """
        return self.flat if self.keyword is not None else self.flat[:STEP_CHARS]

    @property
    def full(self):
        """
        Returns:
            bool: If the step is done as often as it asks for
        """
        return 0 < self.total <= self.done

    @property
    def words(self):
        """
        Returns:
            str: The CN words of the step, what objective_action reads: a line of the JP client reads as the CN text
                of its words row, a CN line (or one the table does not have) as read
        """
        if self.keyword is not None and game_lang() != 'cn':
            return FIELDS.sub('', self.keyword.cn).strip()
        return self.text

    def same_step(self, other):
        """
        Returns:
            bool: If both are readings of one step, whatever their counters
        """
        if other is None:
            return False
        if self.keyword is not None and other.keyword is not None:
            return self.step == other.step
        alike = SequenceMatcher(None, self.flat, other.flat, autojunk=False)
        for change, a1, a2, b1, b2 in alike.get_opcodes():
            # Another digit in its place is another step, one more is noise (an enemy's 32 read into the line)
            if change == 'replace' and STEP_DIGITS.issuperset(self.flat[a1:a2] + other.flat[b1:b2]):
                return False
        return self.step == other.step or alike.ratio() >= STEP_ALIKE

    def same(self, other):
        # The count of the total is not compared: an enemy's Lv.20 read into it gives 0/120 (live 12-18)
        return self.same_step(other) and self.done == other.done

    def __str__(self):
        key = self.keyword.key if self.keyword is not None else '-'
        return f'Objective({self.text!r}, {self.done}/{self.total}, {key})'


@dataclass
class ObjectiveAction:
    # walk, switch, skill, ultimate, heavy, charge, chain, react, kibo, special
    move: str
    # heavy / charge: attacks first; switch: the member's name; react: 'dodge' / 'parry'
    arg: object = None
    # heavy / charge: ms the attack is held, 0 for the move's own; chain: taps
    hold: int = 0
    # The skill first, its effect is what the move needs (施放星鸣技或星决技获得「蓄电」效果。「蓄电」效果期间，…)
    skill_first: bool = False
    # The skill after it (施放派生重击后，施放强化星鸣技)
    skill_after: bool = False
    # The ultimate after it
    ultimate_after: bool = False
    # chain: from the second try on a heavy attack and the skill first, they fill 红宝石's rounds
    refill: bool = False
    # Heavy attacks of a refill
    refill_heavies: int = 1
    # heavy: every second try comes after the skill in place of the attacks (普攻最后一段、星鸣技、星决技后，长按攻击键)
    skill_turns: bool = False
    # chain: ms between taps, 0 for the move's own (a follow-up in its timing: 看准时机点按攻击键)
    gap: int = 0


def row_words(keyword):
    """
    Returns:
        str: The words of a row without its counter, normalized
    """
    return normalize(FIELDS.sub('', keyword.text(game_lang())))


def match_objective(text):
    """
    Returns:
        DungeonObjective | None: The words row of a line, None for a text the table does not have
    """
    flat = normalize(text)
    lang = game_lang()
    found = []
    for keyword in DungeonObjective.instances.values():
        if not keyword.cn:
            continue
        pattern = keyword.pattern(lang)
        if pattern.search(text) or pattern.search(flat):
            found.append(keyword)
    # A short row inside a longer line (击败当前敌人) gives way to the row of the whole line
    return max(found, key=lambda k: len(k.text(lang)), default=None)


def is_whole_row(text):
    """
    Returns:
        bool: If a line is a whole row that has no counter (使用传送阵，继续前进): nothing of it is in the second line
    """
    keyword = match_objective(text)
    return (keyword is not None and not FIELDS.search(keyword.text(game_lang()))
            and row_words(keyword) == normalize(text))


def match_objective_cut(words):
    """
    A line whose end is lost: the second line of it not read, or the label of an enemy behind it (闪避，触Lv.20). A line
    that ends in other words than a row is a row the table does not have

    Args:
        words (str): The line without its counter

    Returns:
        DungeonObjective | None: The one row that begins like it
    """
    flat = normalize(words)
    best, length = [], STEP_CHARS - 1
    for keyword in DungeonObjective.instances.values():
        same = len(commonprefix([flat, row_words(keyword)]))
        if same > length:
            best, length = [keyword], same
        elif same == length:
            best.append(keyword)
    rest = flat[length:]
    if len(rest) > STEP_NOISE or STEP_WORD.search(rest) or len({row_words(keyword) for keyword in best}) != 1:
        return None
    return best[0]


def match_objective_near(words):
    """
    A line with a character or two read as another one (「縁結び值」 for 「縁結び値」): without its row a JP line has no
    CN words, and the lesson was given another move than it asks for.

    Args:
        words (str): The line without its counter

    Returns:
        DungeonObjective | None: The one row that differs in STEP_MISREAD characters at most, none of them a digit
    """
    flat = normalize(words)
    if len(flat) < STEP_CHARS:
        return None
    best = []
    for keyword in DungeonObjective.instances.values():
        row = row_words(keyword)
        if len(row) != len(flat):
            continue
        wrong = [pair for pair in zip(row, flat) if pair[0] != pair[1]]
        if len(wrong) <= STEP_MISREAD and not any(STEP_DIGITS.intersection(pair) for pair in wrong):
            best.append((len(wrong), row, keyword))
    best.sort(key=lambda found: found[0])
    if not best or len({row for count, row, _ in best if count == best[0][0]}) != 1:
        return None
    return best[0][2]


def cut_clock(text):
    """
    >>> cut_clock('击败敌人波次1/2剩余05:28')
    '击败敌人波次1/2'
    """
    return STAGE_CLOCK.sub('', text).strip()


def split_count(text):
    """
    Returns:
        tuple[str, str]: The words of a goal line and its counter as read, '' for a line without one
    """
    found = PROGRESS.search(text)
    if found:
        return PROGRESS.sub('', text).strip(), found.group(0)
    found = PROGRESS_SPOILT.search(text)
    if found:
        return text[:found.start()].strip(), found.group(1).strip()
    return text, ''


def count_done(count, total):
    """
    Args:
        count (str): A counter as read
        total (int): Total of the step, 0 if it was never read

    Returns:
        int | None: How often the step is done, None if the counter can not be read as one of that total
    """
    found = PROGRESS.search(count)
    if found:
        done = int(found.group(1))
        return done if done <= (total or int(found.group(2))) else None
    digits = re.sub(r'\D', '', count)
    fits = [done for done in range(total + 1) if total and digits in (f'{done}{total}', f'{done}1{total}')]
    return fits[0] if len(fits) == 1 else None


def read_objective(image):
    """
    Returns:
        Objective | None: The goal line, None if the HUD shows no 挑战目标. ObjectiveFight.objective_follow() puts its
            counter right
    """
    text = cut_clock(OCR_OBJECTIVE.ocr_single_line(image))
    if not text:
        return None
    if not PROGRESS.search(text) and not is_whole_row(text):
        # A long goal wraps, its progress on the second line (敌人攻击时，在恰当的时机进行闪避，触 / 发完美闪避 0/1)
        more = OCR_OBJECTIVE_NEXT.ocr_single_line(image).strip()
        if more and not has_word(more, '重新观看'):
            text = text + more
    bare, count = split_count(text)
    if not normalize(bare):
        # The counter alone tells no step
        return None
    # Without a / the counter is no counter for the pattern of a row
    keyword = match_objective(text) or match_objective(f'{bare} 0/1')
    if keyword is None:
        keyword = match_objective_cut(bare) or match_objective_near(bare)
        if keyword is not None:
            bare = FIELDS.sub('', keyword.text(game_lang())).strip()
    progress = PROGRESS.search(count)
    done, total = (int(progress.group(1)), int(progress.group(2))) if progress else (0, 0)
    if done > total:
        done = total = 0
    return Objective(text=bare, done=done, total=total, keyword=keyword, count=count)


def read_goals(image):
    """
    Slower than read_objective(), for a step whose first goal is full

    Returns:
        list[Objective]: The goals under 挑战目标 from above, a step can have a second one. A counter that is misread is
            in `count`, `done` and `total` are 0 then
    """
    lines = [cut_clock(line.ocr_text) for line in OCR_OBJECTIVE_ALL.detect_and_ocr(image)]
    lines = [line for line in lines if normalize(line) and not has_word(line, '重新观看')]
    rows = {row_words(keyword) for keyword in DungeonObjective.instances.values()}
    goals, text = [], ''
    for line, below in zip(lines, lines[1:] + ['']):
        text += line
        bare, count = split_count(text)
        found = PROGRESS.search(count)
        if not found and below and not STEP_WORD.search(below):
            # The counter alone in the next line
            continue
        if not found and normalize(STEP_TAIL.sub('', bare)) in rows:
            bare = STEP_TAIL.sub('', bare)
        if not normalize(bare) or not (found or normalize(bare) in rows):
            # A goal that wraps goes on in the next line
            continue
        keyword = match_objective(text) or match_objective(f'{bare} 0/1')
        if keyword is not None:
            # Without what is left of a goal above it that was misread
            bare = FIELDS.sub('', keyword.text(game_lang())).strip()
        done, total = (int(found.group(1)), int(found.group(2))) if found else (0, 0)
        if done > total:
            done = total = 0
        goals.append(Objective(text=bare, done=done, total=total, keyword=keyword, count=count))
        text = ''
    return goals


CN_DIGITS = {'一': 1, '二': 2, '三': 3, '四': 4, '五': 5, '六': 6}


def _after(text):
    """
    Returns:
        int: The attack of the chain a heavy attack comes after: 普攻第二段 -> 2, 普攻第四/五段 -> 4, 0 if none
    """
    # Objective.words is the CN line of the table for a JP line too
    found = re.search(r'普攻第([一二三四五六])', text)  # cn-only: Objective.words
    if found:
        return CN_DIGITS[found.group(1)]
    if '普攻最后一段' in text:  # cn-only: Objective.words
        return 5
    if '派生重击' in text:  # cn-only: Objective.words
        # 连按攻击键触发持续攻击，期间长按攻击键，施放派生重击 (芃芃, 芃式截拳: 在普攻第四段过程中长按攻击键)
        return 4
    return 0


def objective_action(text):
    """
    The move a step asks for, from its words.

    Args:
        text (str): The goal line, both of its lines when it wraps

    Returns:
        ObjectiveAction | None: None for a step fought as any fight (defeat the enemies, marks, bursts)
    """
    if not text:
        return None
    # A line of a newer client is not in the table yet: its words in either language
    if has_any_word(text, '传送阵', '继续前进', '前往', '到达', '进入指定位置'):
        return ObjectiveAction('walk')
    if has_word(text, '切换') and has_any_word(text, '星携技', '入场', '留场', '切换至'):
        found = re.search(r'切换(?:至)?([一-龥]{2,4}?)[，,并]', text)  # cn-only: Objective.words
        name = found.group(1) if found and found.group(1) not in ('角色',) else None
        return ObjectiveAction('switch', name)
    if has_word(text, '被敌方命中'):
        # 「意志」效果存在期间，被敌方命中，自动触发1次精准防御 (莉莉): stand in the enemy's way, it hits her
        return ObjectiveAction('take_hit')
    if has_word(text, '方向键') and has_word(text, '攻击'):
        # 按住任意方向键并连按攻击键，施放普攻连段中的移动射击 (西芙莉雅): walking and attacking at once
        return ObjectiveAction('move_chain', hold=CHAIN_FULL)
    if has_word(text, '闪避'):
        return ObjectiveAction('react', 'dodge')
    if has_word(text, '防御姿态') and has_word(text, '持续'):
        # 长按攻击键进入防御姿态，持续3秒或者被攻击后，松开攻击键，发动反击 (卡塔露, live 12-18)
        return ObjectiveAction('charge', 0, hold=HOLD_GUARD)
    if has_word(text, '招架') or has_word(text, '精准防御') or has_word(text, '防御姿态'):
        return ObjectiveAction('react', 'parry')
    if has_word(text, '星结合击') or has_word(text, '合击') or has_word(text, '架势槽'):
        return ObjectiveAction('kibo')
    if has_word(text, '奇波特技'):
        # 施放炎晶甲的奇波特技与忒拉拉的星鸣技，获得2枚火印记
        return ObjectiveAction('special', skill_first=has_word(text, '星鸣技'))
    skill_name = re.search(  # cn-only: Objective.words
        r'^(?:施放|使用|释放)?星鸣技(?:[或、]星决技)?(?:后|获得|[，,])', text)
    skill_first = bool(skill_name) and (
        has_word(text, '重击') or has_word(text, '蓄力') or has_word(text, '长按') or has_word(text, '连按'))
    if has_word(text, '蓄力'):
        return ObjectiveAction('charge', 3 if has_word(text, '普攻第三段') else 0, skill_first=skill_first)
    if has_word(text, '闪光后松开'):
        # 长按攻击键至闪光后松开 (佩佩): the release at the flash of a held attack
        return ObjectiveAction('charge', 0, hold=HOLD_FLASH, skill_first=skill_first)
    if has_word(text, '填充弹药') and has_word(text, '星鸣技') and has_word(text, '超限'):
        # 施放星鸣技造成超限伤害后，可填充弹药 (红宝石): the skill uses up the mark a heavy attack gives
        return ObjectiveAction('heavy', 0, skill_after=True)
    if has_word(text, '填充弹药') and has_word(text, '星决技') and has_word(text, '超限'):
        return ObjectiveAction('heavy', 0, ultimate_after=True)
    if has_word(text, '整套强化普攻'):
        # 连按或长按攻击键，施放整套强化普攻连段 (红宝石), no heavy attack
        return ObjectiveAction('chain', hold=CHAIN_SHOTS, refill=True)
    if has_word(text, '1次强化普攻'):
        # 按攻击键，施放1次强化普攻 (红宝石): the fourth attack, with a round
        return ObjectiveAction('chain', hold=CHAIN_FULL, refill=True)
    if has_word(text, '普攻第三段时') and has_word(text, '长按'):
        # 施放普攻第三段时，长按攻击键并保持 (艾妮丝): held after the third attack, as her skill says (施放普攻第三段后
        # 长按攻击键并保持); after the second it was never counted (live 12-18)
        return ObjectiveAction('heavy', 3, hold=HOLD_KEEP, skill_first=skill_first)
    if has_word(text, '投枪'):
        # 已获得「勇毅」效果时，长按攻击键触发1次投枪攻击 (夏儿): a long hold
        return ObjectiveAction('heavy', 0, hold=HOLD_THROW)
    if has_word(text, '完整的普攻连段') and has_word(text, '长按'):
        # 「与君结缘」效果期间，连按或长按攻击键，施放完整的普攻连段 (涂山小玉): no heavy attack, 31 of them never
        # counted (live 01-01). The effect ends after a while: three heavy attacks bring it back, one before each
        # chain did not in three minutes
        return ObjectiveAction('chain', hold=CHAIN_FULL, refill=True, refill_heavies=3)
    if has_word(text, '重击') or text.endswith('长按') or has_word(text, '长按攻击键'):
        # A line wrapped after 长按 (普攻最后一段、星鸣技、星决技后，长按 / 攻击键，施放特殊重击, live 12-18)
        skill_after = bool(re.search(r'重击后[，,]施放[^，,]*星鸣技', text))  # cn-only: Objective.words
        skill_turns = bool(re.search(r'普攻最后一段、星鸣技', text))  # cn-only: Objective.words
        return ObjectiveAction(
            'heavy', _after(text), skill_first=skill_first, skill_after=skill_after, skill_turns=skill_turns)
    if has_word(text, '追击'):
        # 施放追击第一段后，继续看准时机点按攻击键 (法兰塔): taps in the follow-up's own timing
        return ObjectiveAction('chain', hold=FOLLOWUP_TAPS, gap=FOLLOWUP_GAP, skill_first=has_word(text, '星鸣技'))
    if has_word(text, '星决技') and not has_word(text, '星鸣技'):
        return ObjectiveAction('ultimate')
    if has_word(text, '星鸣技') and not has_word(text, '星决技'):
        return ObjectiveAction('skill')
    if has_any_word(text, '连按', '普攻连段', '普攻最后一段', '完整的'):
        return ObjectiveAction('chain', hold=CHAIN_FULL)
    found = re.search(r'普攻第([一二三四五六])段', text)  # cn-only: Objective.words
    if found:
        # 获得火印记后，施放普攻第五段，消耗火印记 (忒拉拉): the chain to that attack
        return ObjectiveAction('chain', hold=CN_DIGITS[found.group(1)])
    return None


class ObjectiveFight(CombatTechnique, MarkerWalk):
    """
    Mixin of Combat: a fight by hand whose 挑战目标 asks for moves. combat_manual_step does the move of the step on
    screen, the fight of Combat when the step asks for none.
    """
    # When the last move was sent to its end, and the last heavy attack for a mark
    _objective_moved_at = 0.
    _objective_marked = 0.
    # A step done is the progress here: a dummy can be hit for ever by the wrong move
    combat_combo_progress = False
    objective = None
    _objective_read_at = 0.
    _objective_moves = None
    # Tries of the move of the step on screen since its count rose, and when it was first seen full
    _objective_tries = 0
    _objective_full_at = None
    _objective_walking = False
    # Totals read off the counter of the step on screen
    _objective_totals = None
    # The first goal of the step on screen once it is full, the one below it is the step to do
    _objective_top = None
    _objective_missed = 0
    # Steps seen: the highest count, and how many steps were known when it was last on screen
    _objective_seen = None
    # A dodge / parry step: index in REFLECT_WAITS, windows without a wind-up, and until when she fights after them
    _objective_reflect = 0
    _objective_calm = 0
    _objective_meet = 0.

    def objective_reset(self):
        self.objective = None
        self._objective_read_at = 0.
        self._objective_moved_at = 0.
        self._objective_marked = 0.
        self._objective_moves = {}
        self._objective_tries = 0
        self._objective_full_at = None
        self._objective_walking = False
        self._objective_totals = Counter()
        self._objective_top = None
        self._objective_missed = 0
        self._objective_seen = {}
        self._objective_reflect = 0
        self._objective_calm = 0
        self._objective_meet = 0.
        self.marker_walk_reset()

    def objective_follow(self, objective):
        """
        A line just read, with what is known of the step on screen: a counter that is misread (0/1 as 01, 011, 0) is no
        new count, and a line that is spoilt no new step.

        Args:
            objective (Objective): As read

        Returns:
            Objective:
        """
        before = self.objective
        if not objective.same_step(before):
            self._objective_totals = Counter()
            before = None
        elif objective.keyword is None:
            objective.text, objective.keyword = before.text, before.keyword
        if objective.total:
            self._objective_totals[objective.total] += 1
        # The total read most often, the lower one of two (0/120 with an enemy's Lv.20 behind it)
        total = max(self._objective_totals.items(), key=lambda item: (item[1], -item[0]), default=(0, 0))[0]
        done = count_done(objective.count, total)
        if done is None:
            done = before.done if before is not None else 0
        objective.done, objective.total = done, total
        return objective

    def objective_read(self):
        """
        Returns:
            Objective | None: The goal to do on this frame: the first one, or the one below it once that is full. None
                if nothing is read
        """
        image, top = self.device.image, self._objective_top
        # The second goal, if that is the one being done
        second = self.objective if top is not None and not top.same_step(self.objective) else None
        if top is None:
            objective = read_objective(image)
            if objective is None:
                return None
            if self._objective_seen is None:
                self.objective_reset()
                self._objective_read_at = time.time()
            objective = self.objective_follow(objective)
            if not objective.full or objective_action(objective.words) is None:
                return objective
            top = self._objective_top = objective
        goals = read_goals(image)
        if not goals:
            # A line without a counter that is no row of the table: a step misread or of a newer client
            objective = read_objective(image)
            if objective is None or objective.same_step(top):
                return second or top
            self._objective_top = None
            return self.objective_follow(objective)
        first = next((goal for goal in goals if goal.same_step(top)), None)
        if first is not None:
            done = count_done(first.count, top.total)
            if done is not None and done < top.total:
                # It was misread as full, or it is there again as a new step
                self._objective_top = None
                return self.objective_follow(first)
        below = [goal for goal in goals if not goal.same_step(top)]
        if not below:
            self._objective_missed += 1
            return second if second is not None and self._objective_missed <= GOAL_MISSED else top
        self._objective_missed = 0
        if first is None and (second is None or not any(goal.same_step(second) for goal in below)):
            # The next step
            self._objective_top = None
        return self.objective_follow(next((goal for goal in below if not goal.full), below[-1]))

    def objective_is_progress(self, objective):
        """
        Args:
            objective (Objective): The step now, self.objective is the one of the last look

        Returns:
            bool: If the stage got on: a step never seen, a count never reached, or a step that comes again after a new
                one (使用传送阵，继续前进). Two steps in turn are none: 施放星鸣技，获得火印记 and what uses it up came
                70 times in a lesson that was not finished (live 12-18)
        """
        seen = self._objective_seen
        known = len(seen)
        best, then = seen.get(objective.step, (-1, known))
        again = then < known and not objective.same_step(self.objective)
        progress = again or objective.done > best
        seen.setdefault(objective.step, None)
        seen[objective.step] = (objective.done if again else max(best, objective.done), len(seen))
        return progress

    def objective_advanced(self):
        """
        A step done is progress, damage or not: a walk or a switch deals none
        """
        self.combat_progress_reset()

    def _objective_counting(self):
        """
        Returns:
            float | None: When the last dodge or parry was sent, None if the goal was read since
        """
        sent = self._tech_ring_at
        return sent if sent is not None and self._objective_read_at < sent else None

    def _objective_read_due(self, now):
        """
        Returns:
            bool: If it is time to read the goal line
        """
        since = now - self._objective_read_at
        if self.objective is None or self.objective.full:
            return since >= OBJECTIVE_READ_EVERY
        action = objective_action(self.objective.words)
        if action is not None and action.move == 'react':
            sent = self._objective_counting()
            if sent is not None and since < 2 * OBJECTIVE_READ_REACT:
                return now - sent >= REACT_COUNTED
            return since >= OBJECTIVE_READ_REACT
        if self._objective_top is None and self._objective_moved_at > self._objective_read_at:
            return now - self._objective_moved_at >= OBJECTIVE_READ_EVERY
        return since >= (OBJECTIVE_READ_CALM if action is None or action.move == 'walk' else OBJECTIVE_READ_GOALS)

    def objective_update(self):
        """
        Read the goal line on this frame if it is time

        Returns:
            Objective | None: The step now
        """
        now = time.time()
        if not self._objective_read_due(now) or not self.match_white(OBJECTIVE_CHECK):
            return self.objective
        self._objective_read_at = now
        objective = self.objective_read()
        if objective is None:
            return self.objective
        if not objective.same(self.objective):
            logger.attr('Objective', objective)
            self._objective_moves = {}
            self._objective_tries = 0
            self._objective_full_at = None
            self._objective_calm = 0
            if objective.same_step(self.objective) and objective.done > self.objective.done:
                self._objective_reflect = max(self._objective_reflect - 1, 0)
        progress = self.objective_is_progress(objective)
        self.objective = objective
        if progress:
            self.objective_advanced()
        return self.objective

    def _objective_due(self, move):
        now = time.time()
        if self._objective_moves is None:
            self._objective_moves = {}
        last = self._objective_moves.get(move, 0.)
        if now - last < MOVE_EVERY.get(move, 2.):
            return False
        self._objective_moves[move] = now
        return True

    def _objective_full(self):
        """
        The step on screen is done and still there: no touch for a while, then an attack chain now and then, for a game
        that waits for one

        Returns:
            str: The move done
        """
        now = time.time()
        if self._objective_full_at is None:
            self._objective_full_at = now
            self.control_release()
        if now - self._objective_full_at < FULL_WAIT or not self._objective_due('full'):
            return 'wait'
        self.tech_chain(taps=CHAIN_FULL)
        logger.info('Objective move: chain, its step is full')
        return 'chain'

    def _objective_reacted(self, done):
        """
        After a dodge or a parry: the attack right after it, if the step asks for one

        Returns:
            str: The move done
        """
        if '反击' in self.objective.words:
            # 触发完美闪避后，按攻击键进行极限反击 / 触发完美招架后，按攻击键进行反击: for a second, the first taps can
            # fall into the dodge
            self.tech_chain(taps=3)
        return done

    def _objective_lost(self):
        """
        Returns:
            bool: If she fights from now on, because nothing she did or saw in a dodge / parry step was counted
        """
        if self._objective_calm < REACT_LOST or self._objective_counting() is not None:
            return False
        self._objective_calm = 0
        self._objective_meet = time.time() + REACT_MEET
        logger.info('Objective move: fight, no attack to dodge or parry comes')
        return True

    def _objective_react(self, mode, watch=False):
        """
        A dodge or a parry, if the enemy winds up

        Args:
            mode (str): 'dodge' / 'parry'
            watch (bool): Wait for it, else this frame only

        Returns:
            str: The move done, '' if there was no wind-up
        """
        reflect = '反弹' in self.objective.words
        # The weak ones may be none while she fights because nothing was counted
        least = RING_SCORE if time.time() < self._objective_meet else RING_SCORE_LESSON
        after = REFLECT_WAITS[self._objective_reflect % len(REFLECT_WAITS)] if reflect else 0
        if watch:
            sent, seconds = self._objective_counting(), REACT_WINDOW
            if sent is not None:
                # Until the last one is counted
                seconds = min(max(REACT_COUNTED - (time.time() - sent), 1.), REACT_WINDOW)
            done = self.tech_react_window(mode, seconds, after=after, least=least)
            if not done and sent is None:
                self._objective_calm += 1
        else:
            done = self.tech_react(mode, after=after, least=least)
        if not done:
            return ''
        # As good as none until it is counted: with a flash taken for a wind-up on every look she fights 4 s in ~24
        self._objective_calm += 1
        if reflect:
            self._objective_reflect += 1
        return self._objective_reacted(done)

    def objective_step(self):
        """
        One look of a fight by hand driven by the goal line.

        Returns:
            str: The move done, '' if the step asks for none (the caller fights)
        """
        # The look at the enemy goes before the goal: the read takes 0.5-2 s, a wind-up shows for ~0.6 s and is on this
        # frame already. Two of nine were lost like this in one lesson (live 12-25)
        if self.objective is not None and not self.objective.full:
            action = objective_action(self.objective.words)
            if action is not None and action.move == 'react' and action.arg in ('dodge', 'parry'):
                done = self._objective_react(action.arg)
                if done:
                    return done
        objective = self.objective_update()
        action = objective_action(objective.words) if objective is not None else None
        if action is None or action.move != 'walk':
            if self._objective_walking:
                self.marker_walk_release()
                self._objective_walking = False
        if action is None:
            return ''
        move = action.move
        if move == 'walk':
            if not self._objective_walking:
                self._objective_walking = True
                self.marker_walk_reset()
            done = self.marker_walk_step()
            if done == 'interact':
                self._objective_moved_at = time.time()
            return f'walk:{done}'
        if objective.full:
            return self._objective_full()
        if move == 'take_hit':
            # Close to the enemy, no move of her own but a hit now and then to keep it at her
            if self._objective_due('engage'):
                self.tech_chain(taps=1)
                return 'engage'
            return 'wait'
        if move == 'react':
            if action.arg in ('dodge', 'parry'):
                if time.time() < self._objective_meet or self._objective_lost():
                    return ''
                done = self._objective_react(action.arg, watch=True)
                if done:
                    return done
                if self._objective_lost():
                    return ''
                # Wait for the enemy's swing without keeping on hitting it: an enemy that is hit does not wind up
                # (live 12-17, 闪避反制's wolf lunged every 7 s at a character standing still, once in 4 min at one
                # attacking), one that was never hit does not come (once in 3 min): a hit now and then to keep it
                # coming
                if self._objective_calm and self._objective_due('engage'):
                    self.tech_chain(taps=1)
                    return 'engage'
                return 'wait'
            done = self.tech_react(action.arg)
            if done:
                return self._objective_reacted(done)
        if move == 'kibo':
            # Attacks fill the stance gauge to the joint point, then the joint button shows
            if self._objective_due('kibo') and self.tech_joint():
                self._objective_moved_at = time.time()
                return 'joint'
            return ''
        if action.ultimate_after:
            return self._objective_mark()
        if move == 'ultimate' and not self.is_ultimate_ready():
            return ''
        after = action.arg if move in ('heavy', 'charge') else 0
        if self._objective_unread():
            # The attacks of the fight would be the first ones of the next chain
            return 'wait' if move in ('heavy', 'charge', 'chain', 'move_chain') else ''
        if not self._objective_due(move):
            return ''
        if after:
            after = max(after + AFTER_VARY[self._objective_tries % len(AFTER_VARY)], 1)
        skill_first = action.skill_first
        if action.skill_turns and self._objective_tries % 2 == 0:
            # 涂山小玉's was never counted after her attacks in three minutes (JP 01-01), a lag moves the last of them
            skill_first, after = True, 0
        if action.refill and self._objective_tries:
            for _ in range(action.refill_heavies):
                self.tech_heavy()
            self.tech_skill()
        self._objective_tries += 1
        if skill_first:
            self.tech_skill()
        if move == 'switch':
            self.tech_switch()
        elif move == 'skill':
            self.tech_skill()
        elif move == 'ultimate':
            self.tech_ultimate()
        elif move == 'heavy':
            if action.hold:
                self.tech_heavy(after=after or 0, hold_ms=action.hold)
            else:
                self.tech_heavy(after=after or 0)
            if action.skill_after:
                self.tech_skill()
        elif move == 'special':
            self.tech_kibo()
        elif move == 'charge':
            if action.hold:
                self.tech_charge(after=after or 0, hold_ms=action.hold)
            else:
                self.tech_charge(after=after or 0)
        elif move == 'chain':
            self.tech_chain(taps=action.hold or 6, gap_ms=action.gap or None)
        elif move == 'move_chain':
            self.tech_move_chain(taps=action.hold or 6)
        self._objective_moved_at = time.time()
        logger.info(f'Objective move: {move}{"" if action.arg is None else f" {after or action.arg}"}')
        return move

    def _objective_unread(self):
        """
        Returns:
            bool: If the last move ended a moment ago and its count was not read yet, a move longer than its own pause
                would be sent again at once
        """
        since = time.time() - self._objective_moved_at
        return self._objective_read_at < self._objective_moved_at and since < 2 * OBJECTIVE_READ_EVERY

    def _objective_mark(self):
        """
        A heavy attack for the mark and the ultimate that uses it up, only attacks until the next one

        Returns:
            str: The move done
        """
        now = time.time()
        ready = self.is_ultimate_ready()
        if not ready and now - self._objective_moved_at >= MARK_EVERY:
            # The fight fills it
            return ''
        if ready and now - self._objective_marked >= MARK_EVERY:
            self._objective_marked = now
            self.tech_heavy()
            self.tech_ultimate()
            self._objective_moved_at = time.time()
            logger.info('Objective move: heavy, ultimate')
            return 'heavy'
        if now - self._objective_moved_at >= MARK_ATTACK and self._objective_due('mark_attack'):
            self.tech_chain(taps=1)
            return 'attack'
        return 'wait'

    def combat_manual_step(self):
        if self.objective_step():
            self.device.stuck_record_clear()
            return
        super().combat_manual_step()
