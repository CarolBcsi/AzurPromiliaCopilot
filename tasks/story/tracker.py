"""
The quest tracker of the world HUD, under the minimap: one entry per tracked quest, an icon and the quest's name in
the colour of its type (星之旅谣 gold, 旅途 cream, 长路余音 blue), then what it asks in white, a bullet per target,
long lines wrap. A target on another map adds a yellow line 前往<map> with a pin; a step that waits for a time of day
says so after the target:

    美食更胜言语
      ◆ 寻找可疑的营地 (在10点到14点继续)
      ◆ 前往新芽山谷
    收取家园产出
      ◆ 在家园中枢一键收取10次产出(1/10)

The texts are the game's own: the name is a Quest, the line a QuestTarget of that quest (task_target desc), the
window words ui_taskcondition_* ("在10点到14点继续", "{0}天后的{1}点到{2}点可继续进行").
"""
import re
from dataclasses import dataclass, field
from functools import lru_cache

import numpy as np

from module.base.lang import game_lang
from module.base.words import new_kanji
from module.ocr.keyword import normalize
from module.ocr.ocr import Ocr
from tasks.map.keywords import MapPlane
from tasks.story.keywords import Quest, QuestTarget

# The tracker column, two entries with wrapped lines reach y ~420
OCR_TRACKER = Ocr((40, 215, 430, 480), name='OCR_QUEST_TRACKER')
# A line is a quest name when most of its bright pixels are coloured (max - min channel above COLOURED): the
# targets are white (chroma 1-9 on world_day / world_night / st07), names have the colour of their type. The OCR box
# of a name may take in its icon, white too, so only a part has to be coloured
COLOURED = 60
NAME_PART = 0.4
# Red minus blue of the coloured pixels: the gold of 星之旅谣 (#FFD013 in task_type) 191, 旅途 cream 105,
# 长路余音 blue -124
MAIN_COLOUR = 150
# "(在10点到14点继续)", the closing part may be cut off by the scene or wrap to the next line
GO_ON = r'\s*(?:可?继续?(?:进行?)?)?\s*[)）]?'
WINDOW_TODAY = re.compile(r'[(（]?\s*在\s*(\d{1,2})\s*点\s*到\s*(\d{1,2})\s*点' + GO_ON)
# "{0}天后的{1}点到{2}点可继续进行"
WINDOW_DAYS = re.compile(r'[(（]?\s*(\d+)\s*天后的\s*(\d{1,2})\s*点\s*到\s*(\d{1,2})\s*点' + GO_ON)
# JP "{0}日後の{1}時～{2}時に続行可能です。", cut like the CN one
WINDOW_JP = re.compile(r'[(（]?\s*(?:(\d+)\s*日後の)?\s*(\d{1,2})\s*時\s*[~～〜\-ー]\s*(\d{1,2})\s*時'
                       r'(?:に(?:続(?:行(?:可(?:能(?:で(?:す)?)?)?)?)?)?)?[。．.]?\s*[)）]?')
# The yellow line of a target on another map, ui_task_main_goto 前往{0}, JP {0}へ移動
GOTO_MAP = re.compile(r'^\W*(?:前往(.+)|(.+)[へヘ]移[動动])$')
# A line read cut short matches the targets its first characters start, this many at least
PREFIX_MIN = 5
# What a target of several parts has done, at the end of its line: "在客厅中四处走走 0/4", "(1/10)"
COUNT = re.compile(r'[(（]?\s*(\d+)\s*/\s*(\d+)\s*[)）]?\s*$')
# The white diamond before each target, x 85-91 whatever the entry; a wrapped line has none. Pixels brighter than
# 190 in all channels there: 18-21 before a target on world_day / world_night / st07, 0-2 before a wrapped line
BULLET_X = (84, 93)
BULLET_PIXELS = 12


@dataclass
class TimeWindow:
    """When a step can go on, game hours [start, end) of the day `days` days from today"""
    start: int
    end: int
    days: int = 0

    def __str__(self):
        day = f'+{self.days}d ' if self.days else ''
        return f'{day}{self.start}-{self.end}h'

    def contains(self, hour):
        """
        Args:
            hour (float): Game time of today, 0 to 24

        Returns:
            bool: If the step can go on now
        """
        if self.days:
            return False
        if self.start <= self.end:
            return self.start <= hour < self.end
        # A window over midnight, 20点到4点
        return hour >= self.start or hour < self.end


def parse_window(text):
    """
    Args:
        text (str): A tracker line, the target and its suffix

    Returns:
        tuple[str, TimeWindow | None]: The line without the suffix, the window it gives
    """
    matched = WINDOW_DAYS.search(text)  # cn-only: WINDOW_JP below
    if matched is not None:
        days, start, end = (int(v) for v in matched.groups())
        return (text[:matched.start()] + text[matched.end():]).strip(), TimeWindow(start, end, days)
    matched = WINDOW_TODAY.search(text)  # cn-only: WINDOW_JP below
    if matched is not None:
        start, end = (int(v) for v in matched.groups())
        return (text[:matched.start()] + text[matched.end():]).strip(), TimeWindow(start, end)
    matched = WINDOW_JP.search(new_kanji(text))
    if matched is not None:
        days, start, end = (int(v or 0) for v in matched.groups())
        return (text[:matched.start()] + text[matched.end():]).strip(), TimeWindow(start, end, days)
    return text.strip(), None


def text_count(text):
    """
    Args:
        text (str): A target line

    Returns:
        tuple[int, int] | None: (done, total) at the end of the line, None if it has none
    """
    matched = COUNT.search(text or '')
    if matched is None:
        return None
    return int(matched.group(1)), int(matched.group(2))


def line_colour(image, box):
    """
    Args:
        image (np.ndarray): Screenshot, RGB
        box (tuple): Area of an OCR result

    Returns:
        float | None: Red minus blue of the text if it is coloured, None if it is white (or too small to tell)
    """
    x1, y1, x2, y2 = (int(v) for v in box)
    crop = image[max(y1, 0):y2, max(x1, 0):x2].reshape(-1, 3).astype(np.int16)
    bright = crop[crop.max(axis=1) > 200]
    if len(bright) < 20:
        return None
    coloured = bright[(bright.max(axis=1) - bright.min(axis=1)) > COLOURED]
    if len(coloured) < NAME_PART * len(bright):
        return None
    return float((coloured[:, 0] - coloured[:, 2]).mean())


@dataclass
class TrackerEntry:
    """A tracked quest on the HUD"""
    # Its name as read
    name: str
    # Red minus blue of the name, MAIN_COLOUR or more for 星之旅谣
    colour: float
    # Its lines in white, the targets; a wrapped line is joined to the one before
    lines: list = field(default_factory=list)
    # 前往<map>: the target is on another map
    goto: str = ''
    # Area of the name line
    box: tuple = ()

    @property
    def is_main_colour(self):
        return self.colour >= MAIN_COLOUR

    @property
    def text(self):
        """The targets as one text, the suffix of a time window included"""
        return ''.join(self.lines)

    def __str__(self):
        goto = f', goto={self.goto}' if self.goto else ''
        return f'TrackerEntry({self.name}: {" / ".join(self.lines)}{goto})'

    __repr__ = __str__


@lru_cache(maxsize=2)
def _quest_texts(lang):
    """
    Args:
        lang (str): game_lang()

    Returns:
        tuple[frozenset, frozenset]: Normalised names of the quests, normalised texts of their targets
    """
    names = frozenset(name for q in Quest.instances.values() for name in q.keywords(lang))
    targets = frozenset(text for t in QuestTarget.instances.values() for text in t.keywords(lang))
    return names, targets


def line_kind(text):
    """
    Args:
        text (str): A line of the tracker as read

    Returns:
        str: 'name' if the line is the name of a quest and no target's text, 'target' the other way round, '' if
            the data does not tell (a quest not in the data, a suffix, a misread)
    """
    names, targets = _quest_texts(game_lang())
    key = normalize(text)
    stripped = normalize(COUNT.sub('', parse_window(text)[0]))
    name = key in names
    target = key in targets or stripped in targets
    if name and not target:
        return 'name'
    if target and not name:
        return 'target'
    return ''


def tracker_entries(image, results, is_name=None):
    """
    Args:
        image (np.ndarray): Screenshot, RGB
        results (list[BoxedResult]): OCR of OCR_TRACKER, top to bottom
        is_name (callable): is_name(text) -> bool, if a line the data does not know is the name of the quest being
            done, read without its end

    Returns:
        list[TrackerEntry]: Tracked quests, top to bottom
    """
    entries = []
    for result in results:
        text = result.ocr_text.strip()
        if not text:
            continue
        # 前往<map> under a target: the yellow line with a pin, gold or at least without a bullet (it is a target's
        # text too, 前往新芽山谷)
        matched = GOTO_MAP.match(text)
        goto = (matched.group(1) or matched.group(2)) if matched else ''
        if goto and entries and entries[-1].lines and MapPlane.find_ocr(goto):
            colour = line_colour(image, result.box)
            if (colour is not None and colour >= MAIN_COLOUR) or not has_bullet(image, result.box):
                entries[-1].goto = goto
                continue
        # The data tells a name from a target first: over the white pavement of 弗利斯城 the name 欢迎来到弗利斯 has
        # white left of it like a bullet (live 12-04). Else a target starts with its white bullet, whatever is behind
        # its text (live 12-04: a kibo's glowing blue spikes behind 带驮驮龙回去 made the line look coloured, a name)
        kind = line_kind(text)
        if not kind and is_name is not None and is_name(text):
            # White over a bright scene, the marker over its end: 一期の縁結び of 一期の縁結び・2 was taken for a target
            # of the entry above (JP live 12-27)
            kind = 'name'
        bullet = kind == 'target' or (kind != 'name' and has_bullet(image, result.box))
        colour = None if bullet else line_colour(image, result.box)
        if kind == 'name' and colour is None:
            # white over a bright scene: the colour of its type
            colour = float(MAIN_COLOUR) if any(
                is_story(q) for q in Quest.instances.values() if normalize(text) in q.keywords(game_lang())) else 0.
        if colour is not None:
            if not kind and len(normalize(text)) < 2:
                # The icon left of the line, read as 文 (JP live 12-26): it took the target below from its quest
                continue
            entries.append(TrackerEntry(name=text, colour=colour, box=result.box))
            continue
        if not entries:
            # A white line above every name: the scene, or the entry above is out of the area
            continue
        entry = entries[-1]
        # A line without a bullet is the one above wrapped
        if entry.lines and not bullet:
            entry.lines[-1] += text
        else:
            entry.lines.append(text)
    return entries


def has_bullet(image, box):
    """
    Args:
        image (np.ndarray): Screenshot, RGB
        box (tuple): Area of a white OCR line of the tracker

    Returns:
        bool: If the white diamond of a target is left of the line
    """
    y1, y2 = int(box[1]), int(box[3])
    x1, x2 = BULLET_X
    return int((image[y1:y2, x1:x2].min(axis=2) > 190).sum()) >= BULLET_PIXELS


@dataclass
class QuestState:
    """Where a quest stands, as the tracker or the quest log shows it"""
    quest: Quest
    # The target matched, None if the line matches none of the quest
    target: QuestTarget = None
    # What was read, without the window suffix
    text: str = ''
    window: TimeWindow = None
    # 前往<map>: the target is on another map
    goto: str = ''
    # Every target of the quest with the line's text, in play order: 61 lines repeat within a main quest (继续前进
    # x7 in 见习骑士的邂逅, 前往庄园 for 10201026 and 10201027), the reader picks one of them (StoryQuest.story_resolve)
    candidates: tuple = ()

    @property
    def step(self):
        return self.target.step_keyword if self.target is not None else None

    def __str__(self):
        target = self.target.name if self.target is not None else '?'
        window = f', window={self.window}' if self.window else ''
        goto = f', goto={self.goto}' if self.goto else ''
        return f'QuestState({self.quest.cn}, {target} {self.text}{window}{goto})'

    __repr__ = __str__

    def same(self, other):
        """
        Returns:
            bool: If two reads are the same step
        """
        if other is None or self.quest != other.quest or self.target != other.target:
            return False
        # A count that went up is progress within the step (在客厅中四处走走 0/4 -> 1/4, live 12-04)
        count, other_count = text_count(self.text), text_count(other.text)
        if count is not None and other_count is not None and count != other_count:
            return False
        # The same target: the same step, whatever the OCR dropped from the line (找莉莉 / 寻找莉莉, live 12-04)
        return self.target is not None or normalize(self.text) == normalize(other.text)


def is_story(quest):
    """
    Returns:
        bool: A quest of 星之旅谣: the main quests (type 1) and their parts the quest log does not list (type 11 of
            tab 1, e.g. 跟踪米蒂, the quest of a story dungeon, its steps on the HUD while inside)
    """
    return quest.type == 1 or (quest.type == 11 and quest.tab == 1)


def match_quest(name, main=None):
    """
    Args:
        name (str): A quest name as read
        main (bool): True for 星之旅谣 only (and its parts), False for the others, None for any

    Returns:
        Quest | None:
    """
    candidates = [q for q in Quest.instances.values() if q.cn and (main is None or is_story(q) == main)]
    # Quests that share a name (圆月破碎之时 106017 / 106027, the parts of 鬼魂沉没于此): the line tells them apart
    found = Quest.find_ocr(name, candidates=candidates)
    if found is not None and found.type == 11:
        # The main quest of the name first, the line decides between them
        for quest in candidates:
            if quest.cn == found.cn and quest.is_main:
                return quest
    return found


def match_target(quest, text):
    """
    Args:
        quest (Quest):
        text (str): The target line read, without its window suffix

    Returns:
        QuestTarget | None: A target of the quest or of a quest of the same name (one name, several quests)
    """
    if not text:
        return None
    candidates = []
    for other in Quest.instances.values():
        if other.cn == quest.cn and is_story(other) == is_story(quest):
            candidates += [t for t in other.target_keywords if t.cn]
    # A count the game appends, (1/10): the target text has its own count when it is part of the text
    target = QuestTarget.find_ocr(text, candidates=candidates)
    if target is None:
        stripped = COUNT.sub('', text).strip()
        if stripped != text:
            target = QuestTarget.find_ocr(stripped, candidates=candidates)
    if target is None:
        target = match_prefix(text, candidates)
    return target


def match_prefix(text, candidates):
    """
    A line cut short: the HUD marker drawn over its end is blanked before the OCR (跟随小麦穗游览弗利斯城 read as
    跟随小麦穗游览克, live 12-04). The read, without up to two last characters, starts the text of the targets.

    Returns:
        QuestTarget | None: The first of them in play order if they all have one text
    """
    key = normalize(text)
    for cut in range(0, 3):
        part = key[:len(key) - cut] if cut else key
        if len(part) < PREFIX_MIN:
            break
        found = [t for t in candidates if any(name.startswith(part) for name in t.keywords(game_lang()))]
        if found and len({t.cn for t in found}) == 1:
            return found[0]
        if found:
            break
    return None


def quest_state(entry, main=True):
    """
    Args:
        entry (TrackerEntry):
        main (bool): True to accept 星之旅谣 only

    Returns:
        QuestState | None: None if the entry is not a quest of the kind
    """
    quest = match_quest(entry.name, main=main if main else None)
    if quest is None:
        return None
    text, window = parse_window(entry.text)
    target = match_target(quest, text)
    if target is not None and target.quest != quest.id:
        quest = Quest.instances.get(target.quest, quest)
    return QuestState(quest=quest, target=target, text=text, window=window, goto=entry.goto,
                      candidates=same_text(quest, target))


def in_play(quest, target):
    """
    Returns:
        bool: If the target's step is a node of the quest's graph that the play reaches: not one that no node leads
            to and that leads nowhere (10201516 of 欢迎来到弗利斯, the line of the follow, taken for the step live
            12-04)
    """
    graph = quest.graph
    if graph is None:
        return True
    node = graph.node_of_step(target.step)
    return node is None or bool(node.prev or node.next) or node.id == graph.root


def same_text(quest, target):
    """
    Returns:
        tuple[QuestTarget, ...]: The targets of the quest with the text of `target` that the play reaches, in play
            order; () if none
    """
    if target is None:
        return ()
    return tuple(t for t in quest.target_keywords if t.cn == target.cn and in_play(quest, t))
