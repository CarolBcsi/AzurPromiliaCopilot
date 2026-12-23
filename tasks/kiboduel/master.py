"""
强者对决: the side quests that open a region level (DuelArea.quest): talk to a master, win a duel against him, talk to
him again. All of it happens at one place with rows of the quest's own, so the row the master shows tells the step.

The quest log tells if the quest is there at all: its NPC is not placed before (忒拉拉, 12-23), and he has no row after.
Nothing is spent or claimed. A choice that is open in a dialogue ends the visit, as a page that is not known does. The
answers of these quests are two ways to say a line (story_text), SKIP on a line before one goes past it.

    master = master_of(gate)            # Master or None: a quest of another shape is the player's (弗利斯 Ⅸ)
    self.duel_master(master, record)    # KiboDuel
"""
import re
from dataclasses import dataclass
from typing import Tuple

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import GET_REWARD, GUIDE_CARD_CHECK
from assets.kiboduel.asset import DUEL_EDIT, DUEL_EXIT, DUEL_VICTORY_EXIT
from assets.story.asset import STORY_AUTO, STORY_HIDE, STORY_OPTION, STORY_SKIP, STORY_SKIP_QUESTION
from module.base.button import ClickButton
from module.base.words import variants
from module.ocr.keyword import normalize
from module.ocr.ocr import Ocr
from tasks.base.page import page_quest
from tasks.kiboduel.duel import KiboDuelUI
from tasks.map.interact import INTERACT_AREA
from tasks.map.world.world import World
from tasks.story.journal import QUEST_TAB

OCR_MASTER_ROWS = Ocr(INTERACT_AREA, name='OCR_MASTER_ROWS')
# Condition of an objective that a won duel meets: '50002|<kibo_duel id>'
DUEL_CONDITION = '50002|'
# Seconds on the world HUD without a row of the quest until the master has nothing (more) to say, and after a won duel,
# when a talk has to follow
MASTER_SETTLE = 5
MASTER_AFTER_DUEL = 20
# Seconds of a page nothing here knows until the visit ends, mean brightness below which it is a loading screen
MASTER_UNKNOWN = 30
MASTER_DARK = 12
# Seconds a talk may take
MASTER_TALK_TIMEOUT = 90
# Rows played at most in one visit: a talk, the duel, a talk. Taps on one of them until it is given up
MASTER_ROWS = 4
MASTER_TAPS = 4
# The list of side quests in the quest log, and the screens of it read at most
OCR_JOURNAL_LIST = Ocr((85, 84, 380, 572), name='OCR_JOURNAL_LIST')
JOURNAL_SCREENS = 12


@dataclass(frozen=True)
class Master:
    """A side quest of the shape talk, duel, talk with one NPC"""
    quest: int
    cn: str
    # kibo_duel id of the duel
    stage: int
    plane: int
    position: Tuple[float, float]
    height: float
    # Texts of the rows that talk, and of the row that opens the duel
    talk: Tuple[str, ...]
    duel: Tuple[str, ...]
    # Names of the quest in the log without its number (one of a region is open at a time), and of the quests of others
    # that have a row of the same text (忒拉拉 has 了解奇波对决 in 奇波对决地区等级, too)
    names: Tuple[str, ...] = ()
    others: Tuple[str, ...] = ()

    def __str__(self):
        return f'Master({self.cn}, duel {self.stage})'


def row_texts(target):
    """
    Args:
        target (QuestTarget):

    Returns:
        tuple[str, ...]: Texts the row of a target may have, the JP one is a word of the game or the target's own line
    """
    texts = variants(target.button)
    if target.jp and normalize(target.button) == normalize(target.cn):
        texts += (target.jp,)
    return texts


def quest_names(quest):
    """
    Returns:
        tuple[str, ...]: 新芽山谷强者对决, 芽吹の谷の強者対決
    """
    return tuple(re.split('[·・]', name)[0] for name in (quest.cn, quest.jp) if name)


def quests_listed(texts, quests):
    """
    Args:
        texts (list[str]): Lines of the quest log
        quests (tuple[str, ...]): quest_names()

    Returns:
        bool: If one of them is one of the quests
    """
    return any(normalize(name) in normalize(text) for text in texts for name in quests)


def master_of(gate):
    """
    Args:
        gate (DuelArea): A region level whose next level waits for its quest

    Returns:
        Master | None: None if the quest is not a talk, one duel and a talk at one place outdoors
    """
    from tasks.map.route.walk import load_walk
    from tasks.kiboduel.keywords import DuelArea
    from tasks.story.keywords import Quest, QuestTarget
    from tasks.story.objective import form_name, step_objectives
    quest = Quest.find(gate.quest)
    talk, duel, stages, places = [], [], set(), set()
    for target in quest.target_keywords:
        for objective in step_objectives(quest, target.step_keyword, target)[:1]:
            places.add((objective.plane, tuple(objective.position)))
            if objective.condition.startswith(DUEL_CONDITION):
                stages.add(int(objective.condition.removeprefix(DUEL_CONDITION)))
                duel += row_texts(target)
            elif form_name(objective.form) == 'talk':
                talk += row_texts(target)
            else:
                return None
    if len(stages) != 1 or len(places) != 1:
        return None
    (plane, (x, y, z)), = places
    if load_walk(plane) is None:
        return None
    gates = {area.quest for area in DuelArea.instances.values()}
    others = {t.quest for t in QuestTarget.instances.values()
              if t.quest not in gates and any(normalize(t.button) == normalize(text) for text in talk + duel)}
    return Master(quest=quest.id, cn=quest.cn, stage=stages.pop(), plane=plane, position=(x, z), height=y,
                  talk=tuple(dict.fromkeys(talk)), duel=tuple(dict.fromkeys(duel)), names=quest_names(quest),
                  others=tuple(name for other in sorted(others) for name in quest_names(Quest.find(other))))


def master_row(rows, master):
    """
    Args:
        rows (list[tuple[str, tuple]]): (text, box) of the rows on the HUD
        master (Master):

    Returns:
        tuple[str, tuple] | None: ('talk' or 'duel', box) of the row of his quest, None for any other row he has
    """
    for kind, texts in (('duel', master.duel), ('talk', master.talk)):
        for text, box in rows:
            if any(normalize(t) in normalize(text) for t in texts):
                return kind, box
    return None


class DuelMaster(KiboDuelUI, World):
    # Why a visit ended on a page that is left alone: 'choice' (an answer of the player's) or 'unknown'
    master_left = ''

    def master_journal(self):
        """
        Read the names of the side quests in the quest log to the end of the list, nothing is tracked or selected.

        Returns:
            list[str] | None: Every line of the list, None if its end was not reached

        Pages:
            in: Any
            out: page_quest
        """
        self.ui_ensure(page_quest)
        QUEST_TAB.set('side', main=self)
        lines, last = [], None
        for _ in range(JOURNAL_SCREENS):
            # The list comes in, or glides on after a swipe
            texts = before = None
            for _ in self.loop(timeout=8):
                texts = [row.ocr_text for row in OCR_JOURNAL_LIST.detect_and_ocr(self.device.image)]
                if texts == before:
                    break
                before = texts
            else:
                break
            if texts == last or not texts:
                return lines
            lines += texts
            last = texts
            self.device.swipe((220, 520), (220, 200), duration=(0.3, 0.4), name='JOURNAL_LIST')
        logger.warning('Quest log: the end of the list was not reached')
        return None

    def master_row_read(self, master):
        """
        Returns:
            tuple[str, ClickButton] | None: 'talk' or 'duel', and the row of the quest in range

        Pages:
            in: page_main
        """
        rows = [(r.ocr_text, r.box) for r in OCR_MASTER_ROWS.detect_and_ocr(self.device.image)]
        found = master_row(rows, master)
        if found is None:
            return None
        kind, box = found
        return kind, ClickButton(box, name=f'DUEL_MASTER_{kind.upper()}')

    def master_page(self, unknown):
        """
        A look at a page other than the world HUD during a visit: dialogues are skipped, what a quest gives and guide
        cards are closed, the result page of a duel is left. No question is confirmed.

        Args:
            unknown (Timer): Runs while the page is not known

        Returns:
            bool: False if the visit ends here (`master_left`), the page is not to be touched
        """
        dialogue = self.appear(STORY_SKIP) or self.appear(STORY_AUTO) or self.appear(STORY_HIDE)
        if dialogue and self.match_multi(STORY_OPTION, search=None):
            # Before SKIP, which would go past it
            logger.warning('The dialogue asks for an answer of the player')
            self.master_left = 'choice'
            return False
        if self.handle_story_skip() or self.handle_reward() or self.handle_guide_card() \
                or self.appear_then_click(DUEL_VICTORY_EXIT, interval=3) \
                or self.appear_then_click(DUEL_EXIT, interval=3) \
                or dialogue or self.appear(STORY_SKIP_QUESTION) or self.appear(GET_REWARD) \
                or self.appear(GUIDE_CARD_CHECK) or self.device.image.mean() < MASTER_DARK:
            unknown.clear()
            return True
        unknown.start()
        if unknown.reached():
            logger.warning('A page that is not known, the visit ends')
            self.master_left = 'unknown'
            return False
        return True

    def master_row_wait(self, master, seconds=MASTER_SETTLE):
        """
        Args:
            master (Master):
            seconds (int): Seconds on the world HUD to wait for a row, the pages before it are played

        Returns:
            str: 'talk' or 'duel', the row of the quest he shows, '' if none or the visit ends (`master_left`)

        Pages:
            in: page_main next to the master, a dialogue, or the result page of a duel
            out: page_main
        """
        self.master_left = ''
        settle = Timer(seconds, count=2)
        unknown = Timer(MASTER_UNKNOWN, count=5)
        for _ in self.loop(timeout=MASTER_TALK_TIMEOUT):
            if not self.is_in_main():
                settle.clear()
                if not self.master_page(unknown):
                    return ''
                continue
            unknown.clear()
            row = self.master_row_read(master)
            if row is not None:
                return row[0]
            settle.start()
            if settle.reached():
                return ''
        # Pages that came and went for all that time
        self.master_left = 'unknown'
        return ''

    def master_tap(self, master, kind):
        """
        Tap the row of the quest and play the dialogue that follows.

        Args:
            master (Master):
            kind (str): 'talk' or 'duel'

        Returns:
            str: 'prep' if the prep page of a duel opened, 'talk' if a dialogue was played and the world HUD is back,
                '' if not or the visit ends (`master_left`)

        Pages:
            in: page_main, next to the master
            out: page_duel_prep or page_main
        """
        self.master_left = ''
        taps = 0
        talked = False
        settle = Timer(MASTER_SETTLE, count=3)
        unknown = Timer(MASTER_UNKNOWN, count=5)
        for _ in self.loop(timeout=MASTER_TALK_TIMEOUT):
            if self.appear(DUEL_EDIT):
                return 'prep'
            if not self.is_in_main():
                settle.clear()
                talked = talked or taps > 0
                if not self.master_page(unknown):
                    return ''
                continue
            unknown.clear()
            row = self.master_row_read(master)
            if talked and (row is None or row[0] != kind):
                # A next step shows, or none
                return 'talk'
            if row is not None and row[0] == kind:
                settle.clear()
                if self.click_interval(row[1], interval=3):
                    taps += 1
                    if taps > MASTER_TAPS:
                        break
                continue
            settle.start()
            if settle.reached():
                break
        if not self.is_in_main():
            self.master_left = 'unknown'
        logger.warning(f'{master.cn}: the {kind} did not go on')
        return ''
