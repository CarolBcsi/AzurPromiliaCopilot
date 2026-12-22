"""
强者对决: the side quests that open a region level (DuelArea.quest): talk to a master, win a duel against him, talk to
him again. All of it happens at one place with rows of the quest's own, so the row the master shows tells the step;
nothing is chosen, spent or claimed.

    master = master_of(gate)            # Master or None: a quest of another shape is the player's (弗利斯 Ⅸ)
    self.duel_master(master, record)    # DuelMaster
"""
from dataclasses import dataclass
from typing import Tuple

from alasio.base.timer import Timer
from alasio.ext.cache import cached_property
from alasio.logger import logger

from assets.kiboduel.asset import DUEL_EDIT
from module.base.button import ClickButton
from module.base.words import variants
from module.ocr.keyword import normalize
from module.ocr.ocr import Ocr
from tasks.kiboduel.duel import KiboDuelUI
from tasks.map.interact import INTERACT_AREA
from tasks.map.world.world import World

OCR_MASTER_ROWS = Ocr(INTERACT_AREA, name='OCR_MASTER_ROWS')
# Condition of an objective that a won duel meets: '50002|<kibo_duel id>'
DUEL_CONDITION = '50002|'
# Seconds without a row of the quest until the master has nothing (more) to say
MASTER_SETTLE = 5
# Seconds a talk may take
MASTER_TALK_TIMEOUT = 90
# Rows played at most in one visit: a talk, the duel, a talk. Taps on one of them until it is given up
MASTER_ROWS = 4
MASTER_TAPS = 4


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


def master_of(gate):
    """
    Args:
        gate (DuelArea): A region level whose next level waits for its quest

    Returns:
        Master | None: None if the quest is not a talk, one duel and a talk at one place outdoors
    """
    from tasks.map.route.walk import load_walk
    from tasks.story.keywords import Quest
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
    return Master(quest=quest.id, cn=quest.cn, stage=stages.pop(), plane=plane, position=(x, z), height=y,
                  talk=tuple(dict.fromkeys(talk)), duel=tuple(dict.fromkeys(duel)))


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
    @cached_property
    def master_story(self):
        # The dialogues are played as StoryQuest plays them, by one instance: it counts its taps on SKIP
        from tasks.story.story import StoryQuest
        return StoryQuest(config=self.config, device=self.device)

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

    def master_row_wait(self, master):
        """
        Returns:
            str: 'talk' or 'duel', the row of the quest he shows, '' if none

        Pages:
            in: page_main, next to the master
        """
        for _ in self.loop(timeout=MASTER_SETTLE):
            if not self.is_in_main():
                continue
            row = self.master_row_read(master)
            if row is not None:
                return row[0]
        return ''

    def master_tap(self, master, kind):
        """
        Tap the row of the quest and play the dialogue that follows.

        Args:
            master (Master):
            kind (str): 'talk' or 'duel'

        Returns:
            str: 'prep' if the prep page of a duel opened, 'talk' if back on the HUD without the row, '' on a timeout

        Pages:
            in: page_main, next to the master
            out: page_duel_prep or page_main
        """
        from tasks.story.story import StoryScene
        taps = 0
        settle = Timer(MASTER_SETTLE, count=3)
        for _ in self.loop(timeout=MASTER_TALK_TIMEOUT):
            if self.appear(DUEL_EDIT):
                return 'prep'
            if not self.is_in_main():
                settle.clear()
                try:
                    self.master_story.handle_story_skip()
                except StoryScene as e:
                    # An answer that names something of value is the player's
                    logger.warning(f'{master.cn}: the dialogue wants a decision of the player ({e})')
                    return ''
                continue
            row = self.master_row_read(master)
            if row is not None and row[0] == kind:
                settle.clear()
                if self.click_interval(row[1], interval=3):
                    taps += 1
                    if taps > MASTER_TAPS:
                        break
                continue
            if row is not None and taps:
                # The next step shows
                return 'talk'
            settle.start()
            if settle.reached():
                return 'talk' if taps else ''
        logger.warning(f'{master.cn}: the {kind} did not go on')
        return ''
