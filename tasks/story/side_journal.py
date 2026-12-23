"""
The side quests (长路余音) of the quest log: whether a quest is in it, and which one is tracked.

The log opens at the top of the list with the tracked quest first and selected (live 12-23): a pin at the left of its
row, and a yellow pin over the tab. With none tracked the first row has a diamond, and its panel the button 追踪目标.
One side quest is tracked at a time, tracking another one takes its place.

A task that tracks a quest (a visit to a duel master, SideQuest) notes the player's before and puts it back at the end,
whatever became of the run. If that fails the note stays, and the next run of any of them puts it back:

    self.track_end(later=True)          # at the start of the task
    try:
        self.track_begin(self.journal_tracked(), names)
        ...
    finally:
        self.track_end()
"""
import difflib

import cv2

from alasio.base.image.imfile import crop
from alasio.logger import logger

from assets.story.quest.asset import QUEST_TAB_SIDE_TRACKED, QUEST_TRACK_TARGET, QUEST_TRACKED_ROW
from module.base.button import ClickButton
from module.base.words import has_any_word
from module.config.config_file import ConfigFile
from module.ocr.keyword import normalize
from module.ocr.ocr import Ocr
from tasks.base.page import page_quest
from tasks.base.ui import UI
from tasks.story.journal import JOURNAL_EMPTY, OCR_JOURNAL_EMPTY, QUEST_TAB

# The list of side quests in the quest log, and the screens of it read at most
JOURNAL_AREA = (85, 84, 380, 572)
OCR_JOURNAL_LIST = Ocr(JOURNAL_AREA, name='OCR_JOURNAL_LIST')
# Mean difference of two looks at a list that stands still: 0.1 at most live (12-23), 8 after one pixel
JOURNAL_STILL = 1.
JOURNAL_SCREENS = 12
# A swipe on it, from y to y: 4 of its 8 rows, a glide of 3 more leaves a row on both screens
JOURNAL_LOW = (470, 230)
# Ratio from which a line of the list is the name of a quest: a character misread is no other quest
JOURNAL_SIMILAR = 0.8
# Last character of the quests of a series
NUMERALS = set('一二三四五六七八九十')
# The pin of the first row of the list is above this y
JOURNAL_TOP = 130
# Name and map of the quest selected, on the bar of its panel
OCR_JOURNAL_PANEL = Ocr((470, 110, 1210, 138), name='OCR_JOURNAL_PANEL')
# 取消追踪 of the tracked quest, where another one has 追踪目标
TRACK_CANCEL = ClickButton((984, 500, 1174, 533), name='TRACK_CANCEL')
# From the pin of the tracked quest to the line of its name: x of the line, y from the top of the pin
TRACKED_NAME = (84, 385, -9, 13)
# config/<config name>.tracked.json, see TrackedNote
TRACKED_FILE = 'tracked'


def quests_listed(texts, quests):
    """
    Args:
        texts (list[str]): Lines of the quest log
        quests (tuple[str, ...]): quest_names()

    Returns:
        bool: If one of them is one of the quests
    """
    return any(name_in(normalize(name), normalize(text)) for text in texts for name in quests)


def name_in(name, text):
    """
    Returns:
        bool: If the name is in the text, a character of it may be misread. ·一 is not ·二 of the same quest
    """
    if name in text:
        return True
    parts = [text[i:i + len(name)] for i in range(max(len(text) - len(name), 0) + 1)]
    return any(difflib.SequenceMatcher(None, name, part, autojunk=False).ratio() >= JOURNAL_SIMILAR
               and not (part[-1] != name[-1] and {part[-1], name[-1]} <= NUMERALS) for part in parts if part)


def same_look(before, look):
    """
    Args:
        before (np.ndarray | None):
        look (np.ndarray):

    Returns:
        bool: If nothing moved between two looks at the list
    """
    return before is not None and float(cv2.absdiff(before, look).mean()) < JOURNAL_STILL


def screens_joined(last, texts):
    """
    Args:
        last (list[str]): Lines of the list on a screen
        texts (list[str]): Lines after a swipe

    Returns:
        bool: If a row is on both, so none between them was missed: two lines, its name and its map. A map alone is
            on many rows
    """
    pairs = set(zip(last, last[1:]))
    return any(pair in pairs for pair in zip(texts, texts[1:]))


def closest(name, rows):
    """
    Args:
        name (str): Name of a quest as read before
        rows (list[tuple[str, tuple]]): (text, box) of the lines of the list

    Returns:
        tuple | None: Box of the line that is the name, the most similar one: ·一 and ·二 of a quest are close
    """
    name = normalize(name)
    best = max(rows, key=lambda row: difflib.SequenceMatcher(None, name, normalize(row[0]), autojunk=False).ratio(),
               default=None)
    return best[1] if best is not None and quests_listed([best[0]], (name,)) else None


class TrackedNote:
    """
    The side quest the player had tracked before a task tracked another one. One note for all tasks: the quest that a
    task left tracked must not be taken for the player's by the next one.
    """

    def __init__(self, file):
        """
        Args:
            file (ConfigFile):
        """
        self.file = file
        data = file.load() if file.exists() else {}
        # '' if the player tracked none, None if there is nothing to put back
        self.name = data.get('name')
        # Names of the quests the tasks tracked since
        self.ours = [str(name) for name in data.get('ours', [])]

    def add(self, tracked, names):
        """
        Args:
            tracked (str): The quest tracked now, the player's if there is no note yet
            names (tuple[str, ...]): Names of the quest a task is about to track
        """
        if self.name is None:
            self.name, self.ours = tracked, []
        self.ours += [name for name in names if name and name not in self.ours]
        self.save()

    def clear(self):
        self.name, self.ours = None, []
        self.save()

    def save(self):
        self.file.save({'name': self.name, 'ours': self.ours})


class SideJournal(UI):
    # (text, box) of the lines of the list as read last, and the list on that screen
    journal_rows = ()
    journal_image = None

    def journal_side(self):
        """
        Pages:
            in: Any
            out: page_quest, tab side
        """
        self.ui_ensure(page_quest)
        QUEST_TAB.set('side', main=self)
        self.journal_image = None

    def journal_screen(self):
        """
        Returns:
            list[str] | None: Lines of the list of side quests once it stands still, [] if the tab says it is empty,
                None if neither was read

        Pages:
            in: page_quest, tab side
        """
        before = None
        for _ in self.loop(timeout=8):
            look = crop(self.device.image, JOURNAL_AREA, copy=True)
            if not same_look(before, look):
                before = look
                continue
            if same_look(self.journal_image, look):
                # Read already, the swipe moved nothing
                return [text for text, _ in self.journal_rows]
            rows = [(row.ocr_text, row.box) for row in OCR_JOURNAL_LIST.detect_and_ocr(self.device.image)]
            if rows:
                self.journal_rows, self.journal_image = rows, look
                return [text for text, _ in rows]
            if has_any_word(OCR_JOURNAL_EMPTY.ocr_single_line(self.device.image), *JOURNAL_EMPTY):
                return []
        return None

    def journal_read(self, find=()):
        """
        Read the names of the side quests in the quest log, from the top to the end of the list. No answer if a row may
        have been missed: "not in the log" is a word to the player.

        Args:
            find (tuple[str, ...]): Names of a quest, the reading ends on the screen that shows it

        Returns:
            list[str] | None: Every line of the list, or the ones up to the quest. None if it was not read as a whole

        Pages:
            in: Any
            out: page_quest, tab side
        """
        self.journal_side()
        lines = texts = self.journal_screen()
        if texts == []:
            return []
        ways = [('top', (JOURNAL_LOW[1], JOURNAL_LOW[0])), ('end', JOURNAL_LOW)]
        if any(row.area[1] < JOURNAL_TOP for row in self.match_multi(QUEST_TRACKED_ROW, search=None)):
            # The tracked quest is the first one
            ways.pop(0)
        for way, (start, end) in ways:
            # Twice the same screen: one swipe may not have taken
            same = 0
            lines = texts
            for _ in range(JOURNAL_SCREENS):
                if not texts or same >= 2:
                    break
                if find and quests_listed(texts, find):
                    return lines
                self.device.swipe((220, start), (220, end), duration=(0.3, 0.4), name='JOURNAL_LIST')
                last, texts = texts, self.journal_screen()
                if texts and [normalize(t) for t in texts] == [normalize(t) for t in last]:
                    same += 1
                    continue
                same = 0
                if way == 'end' and texts:
                    if not screens_joined(last, texts):
                        logger.warning('Quest log: the list went on by more than a screen')
                        return None
                    lines = lines + texts
            if same < 2:
                logger.warning(f'Quest log: the {way} of the list was not reached')
                return None
        return lines

    def journal_tracked_look(self):
        """
        Returns:
            str | None: Name of the tracked side quest, '' if none is, None if this look does not tell

        Pages:
            in: page_quest, tab side, just opened
        """
        for row in self.match_multi(QUEST_TRACKED_ROW, search=None):
            x1, x2, up, down = TRACKED_NAME
            area = (x1, row.area[1] + up, x2, row.area[1] + down)
            return Ocr(area, name='OCR_JOURNAL_TRACKED').ocr_single_line(self.device.image) or None
        if not self.appear(QUEST_TAB_SIDE_TRACKED) and (self.appear(QUEST_TRACK_TARGET) or has_any_word(
                OCR_JOURNAL_EMPTY.ocr_single_line(self.device.image), *JOURNAL_EMPTY)):
            return ''
        return None

    def journal_tracked(self):
        """
        Returns:
            str | None: Name of the tracked side quest, '' if none is, None if not read

        Pages:
            in: Any
            out: page_quest, tab side, at the top of the list
        """
        # Opened anew, it stands on the tracked quest
        self.ui_goto_main()
        self.journal_side()
        last = None
        for _ in self.loop(timeout=8):
            name = self.journal_tracked_look()
            if name is not None and name == last:
                logger.attr('SideTracked', name or 'none')
                return name
            last = name
        logger.warning('Quest log: the tracked side quest was not read')
        return None

    def track(self, names):
        """
        Track a side quest, whatever was tracked before.

        Args:
            names (tuple[str, ...]): Names of the quest

        Returns:
            bool | None: If it is tracked, read from the log opened anew. None if it is not in the log

        Pages:
            in: Any
            out: page_quest, tab side
        """
        listed = self.journal_read(names)
        if listed is None:
            return False
        box = next((box for box in (closest(name, self.journal_rows) for name in names) if box), None)
        if not listed or box is None:
            return None
        row = ClickButton(box, name='JOURNAL_ROW')
        clicked = False
        for _ in self.loop(timeout=15):
            if clicked and not self.ui_page_appear(page_quest):
                # The big map opens on the quest
                break
            # Its panel, not the one of the quest selected before
            if quests_listed([OCR_JOURNAL_PANEL.ocr_single_line(self.device.image)], names):
                if self.appear_then_click(QUEST_TRACK_TARGET, interval=3):
                    clicked = True
            elif not clicked and self.click_interval(row, interval=3):
                continue
        tracked = self.journal_tracked()
        return bool(tracked) and quests_listed([tracked], names)

    def untrack(self):
        """
        Track no side quest.

        Returns:
            bool: If none is tracked, read from the log opened anew

        Pages:
            in: page_quest, tab side, just opened: the tracked quest is selected
            out: page_quest, tab side
        """
        for _ in self.loop(timeout=10):
            if self.appear(QUEST_TRACK_TARGET):
                break
            if self.appear(QUEST_TRACKED_ROW):
                self.click_interval(TRACK_CANCEL, interval=3)
        return self.journal_tracked() == ''

    def track_note(self):
        """
        Returns:
            TrackedNote: As it is in the file now
        """
        return TrackedNote(ConfigFile(self.config, TRACKED_FILE))

    def track_begin(self, tracked, names):
        """
        Track the quest of a task. The player's is noted before, track_end() puts it back.

        Args:
            tracked (str): journal_tracked()
            names (tuple[str, ...]): Names of the quest

        Returns:
            bool: If it is tracked

        Pages:
            in: Any
            out: page_quest, tab side
        """
        if quests_listed([tracked], names):
            return True
        self.track_note().add(tracked, names)
        return bool(self.track(names))

    def track_end(self, later=False):
        """
        Put back the quest the player had tracked. If that fails it stays noted, for the start of the next run.

        Args:
            later (bool): In a later run. A quest that no task tracked was chosen by the player since and stays

        Pages:
            in: Any
            out: page_main, or as it was if nothing is noted
        """
        note = self.track_note()
        if note.name is None:
            return
        name = note.name or 'none'
        # May follow an error, the game stuck on a page
        self.device.stuck_record_clear()
        self.device.click_record_clear()
        try:
            done = self.track_restore(note.name, ours=note.ours if later else ())
            if done:
                note.clear()
            self.ui_goto_main()
        except Exception as e:
            done = note.name is None
            logger.warning(f'Side quest tracked before: {e!r}')
        if done:
            logger.info(f'Side quest tracked before: {name}, settled')
        else:
            logger.warning(f'Side quest tracked before: {name}, not put back, tried again in the next run')

    def track_restore(self, name, ours=()):
        """
        Args:
            name (str): '' for none
            ours (list[str]): Names of the quests the tasks tracked, one that is none of them stays. Empty: none stays

        Returns:
            bool: If the quest is tracked again, or it is not to be: done meanwhile, or the player chose another one
        """
        tracked = self.journal_tracked()
        if tracked is None:
            return False
        if tracked == name or name and tracked and quests_listed([tracked], (name,)):
            return True
        if ours and tracked and not quests_listed([tracked], ours):
            logger.info(f'{tracked} is tracked since, it stays')
            return True
        if not name:
            return self.untrack()
        result = self.track((name,))
        if result is None:
            logger.info(f'{name} is not in the quest log any more')
        return result is not False
