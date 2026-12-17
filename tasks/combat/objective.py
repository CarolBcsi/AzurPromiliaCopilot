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
from dataclasses import dataclass

from alasio.logger import logger

from assets.combat.objective.asset import OBJECTIVE_CHECK
from module.ocr.keyword import normalize
from module.ocr.ocr import Ocr
from tasks.combat.keywords import DungeonObjective
from tasks.combat.marker_walk import MarkerWalk
from tasks.combat.technique import CombatTechnique

# The first goal line under 挑战目标 (live 12-17: y 114-129, up to x ~600 for the longest texts)
OCR_OBJECTIVE = Ocr((24, 108, 640, 134), name='OCR_OBJECTIVE')
# A look reads the line at most this often, the steps last seconds
OBJECTIVE_READ_EVERY = 1.0
# ... and while a dodge / parry step waits for the enemy's wind-up
OBJECTIVE_READ_REACT = 6.0
# The first characters of a line that name its step
STEP_CHARS = 10
PROGRESS = re.compile(r'(\d+)\s*[/／]\s*(\d+)')
# Seconds between two tries of a move that the game may not take at once (a switch has a cooldown, 切换角色冷却中)
MOVE_EVERY = {
    'switch': 3.5,
    'skill': 2.5,
    'ultimate': 2.5,
    'heavy': 2.5,
    'charge': 4.5,
    'chain': 3.0,
    'kibo': 2.0,
    # A dodge / parry without a flash read: every second, the enemy swings every 2-3 s
    'react_dodge': 1.0,
    'react_parry': 1.0,
    # A hit to draw an enemy that does not come at her, while she waits for its swing to dodge
    'engage': 8.0,
}


@dataclass
class Objective:
    # The line as read, without its progress
    text: str
    done: int = 0
    total: int = 0
    keyword: DungeonObjective = None

    @property
    def step(self):
        """
        Returns:
            str: What tells one step from another: its words row, else its first words (a long line is read with the
                label of an enemy behind it now and then, 闪避,触Lv.20, live 12-17)
        """
        if self.keyword is not None:
            return self.keyword.key
        return normalize(self.text)[:STEP_CHARS]

    def same(self, other):
        return other is not None and self.step == other.step and (self.done, self.total) == (other.done, other.total)

    def __str__(self):
        key = self.keyword.key if self.keyword is not None else '-'
        return f'Objective({self.text!r}, {self.done}/{self.total}, {key})'


@dataclass
class ObjectiveAction:
    # walk, switch, skill, ultimate, heavy, charge, chain, react, kibo
    move: str
    # heavy / charge: attacks first; switch: the member's name; react: 'dodge' / 'parry'
    arg: object = None


def match_objective(text):
    """
    Returns:
        DungeonObjective | None: The words row of a line, None for a text the table does not have
    """
    flat = normalize(text)
    for keyword in DungeonObjective.instances.values():
        if not keyword.cn:
            continue
        if keyword.pattern('cn').search(text) or keyword.pattern('cn').search(flat):
            return keyword
    return None


def read_objective(image):
    """
    Returns:
        Objective | None: The goal line, None if the HUD shows no 挑战目标
    """
    text = OCR_OBJECTIVE.ocr_single_line(image).strip()
    if not text:
        return None
    progress = PROGRESS.search(text)
    done, total = (int(progress.group(1)), int(progress.group(2))) if progress else (0, 0)
    bare = PROGRESS.sub('', text).strip()
    return Objective(text=bare, done=done, total=total, keyword=match_objective(text))


CN_DIGITS = {'一': 1, '二': 2, '三': 3, '四': 4, '五': 5, '六': 6}


def _after(text):
    """
    Returns:
        int: The attack of the chain a heavy attack comes after: 普攻第二段 -> 2, 普攻第四/五段 -> 4, 0 if none
    """
    found = re.search(r'普攻第([一二三四五六])', text)
    if found:
        return CN_DIGITS[found.group(1)]
    if '普攻最后一段' in text:
        return 5
    return 0


def objective_action(text):
    """
    The move a step asks for, from its words.

    Args:
        text (str): The goal line

    Returns:
        ObjectiveAction | None: None for a step fought as any fight (defeat the enemies, marks, bursts)
    """
    if not text:
        return None
    if any(word in text for word in ('传送阵', '继续前进', '前往', '到达', '进入指定位置')):
        return ObjectiveAction('walk')
    if '切换' in text and ('星携技' in text or '入场' in text or '留场' in text or '切换至' in text):
        found = re.search(r'切换(?:至)?([一-龥]{2,4}?)[，,并]', text)
        name = found.group(1) if found and found.group(1) not in ('角色',) else None
        return ObjectiveAction('switch', name)
    if '闪避' in text:
        return ObjectiveAction('react', 'dodge')
    if '招架' in text or '精准防御' in text or '防御姿态' in text:
        return ObjectiveAction('react', 'parry')
    if '星结合击' in text or '合击' in text or '架势槽' in text:
        return ObjectiveAction('kibo')
    if '蓄力' in text:
        return ObjectiveAction('charge', 3 if '普攻第三段' in text else 0)
    if '重击' in text or text.endswith('长按') or '长按攻击键施放' in text:
        # A line wrapped after 长按 (普攻最后一段、星鸣技、星决技后，长按 / 攻击键，施放特殊重击, live 12-18)
        return ObjectiveAction('heavy', _after(text))
    if '星决技' in text and '星鸣技' not in text:
        return ObjectiveAction('ultimate')
    if '星鸣技' in text and '星决技' not in text:
        return ObjectiveAction('skill')
    if '连按' in text or '普攻连段' in text or '普攻最后一段' in text:
        return ObjectiveAction('chain')
    return None


class ObjectiveFight(CombatTechnique, MarkerWalk):
    """
    Mixin of Combat: a fight by hand whose 挑战目标 asks for moves. combat_manual_step does the move of the step on
    screen, the fight of Combat when the step asks for none.
    """
    objective = None
    _objective_read_at = 0.
    _objective_moves = None
    _objective_walking = False

    def objective_reset(self):
        self.objective = None
        self._objective_read_at = 0.
        self._objective_moves = {}
        self._objective_walking = False
        self.marker_walk_reset()

    def objective_update(self):
        """
        Read the goal line on this frame if it is time

        Returns:
            Objective | None: The step now
        """
        now = time.time()
        every = OBJECTIVE_READ_EVERY
        if self.objective is not None:
            action = objective_action(self.objective.text)
            if action is not None and action.move == 'react':
                # Waiting for a wind-up: a read of the line takes 0.3-1 s, the ring shows for ~0.5 s
                every = OBJECTIVE_READ_REACT
        if now - self._objective_read_at < every:
            return self.objective
        self._objective_read_at = now
        if not self.match_white(OBJECTIVE_CHECK):
            return self.objective
        objective = read_objective(self.device.image)
        if objective is not None and not objective.same(self.objective):
            logger.attr('Objective', objective)
            self._objective_moves = {}
        if objective is not None:
            self.objective = objective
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

    def objective_step(self):
        """
        One look of a fight by hand driven by the goal line.

        Returns:
            str: The move done, '' if the step asks for none (the caller fights)
        """
        objective = self.objective_update()
        action = objective_action(objective.text) if objective is not None else None
        if action is None or action.move != 'walk':
            if self._objective_walking:
                self.marker_walk_release()
                self._objective_walking = False
        if action is None:
            return ''
        move = action.move
        if move == 'walk':
            self._objective_walking = True
            return f'walk:{self.marker_walk_step()}'
        if move == 'react':
            done = self.tech_react(action.arg)
            if done and '反击' in objective.text:
                # 触发完美闪避后，按攻击键进行极限反击 / 触发完美招架后，按攻击键进行反击: the attack right after
                self.tech_chain(taps=2)
            if action.arg in ('dodge', 'parry'):
                # Wait for the enemy's swing without keeping on hitting it: an enemy that is hit does not wind up
                # (live 12-17, 闪避反制's wolf lunged every 7 s at a character standing still, once in 4 min at one
                # attacking), one that was never hit does not come (once in 3 min): a hit now and then to keep it
                # coming
                if not done and self._objective_due('engage'):
                    self.tech_chain(taps=1)
                    return 'engage'
                return done or 'wait'
        if move == 'kibo':
            # Attacks fill the stance gauge to the joint point, then the joint button shows
            if self._objective_due('kibo') and self.tech_joint():
                return 'joint'
            return ''
        if move == 'ultimate' and not self.is_ultimate_ready():
            return ''
        if not self._objective_due(move):
            return ''
        if move == 'switch':
            self.tech_switch()
        elif move == 'skill':
            self.tech_skill()
        elif move == 'ultimate':
            self.tech_ultimate()
        elif move == 'heavy':
            self.tech_heavy(after=action.arg or 0)
        elif move == 'charge':
            self.tech_charge(after=action.arg or 0)
        elif move == 'chain':
            self.tech_chain()
        logger.info(f'Objective move: {move}{"" if action.arg is None else f" {action.arg}"}')
        return move

    def combat_manual_step(self):
        if self.objective_step():
            self.device.stuck_record_clear()
            return
        super().combat_manual_step()
