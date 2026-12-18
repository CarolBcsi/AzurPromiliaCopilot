"""
Combat techniques a fight by hand can call by name, each one input pattern of the game: switch a member in (入场型 /
留场型 星携技), the skill (星鸣技), the ultimate (星决技), the kibo, an attack chain, a heavy attack after attack N, a
charged heavy attack (蓄力三段), a dodge or a parry at the enemy's telegraph and the counter after it.

They are the moves 入门训练 asks for one at a time (tasks/combat/objective.py reads which), and what a fight of the
field or of a commission does better with: a parry instead of a hit taken, a charge on a stunned enemy.

    self.tech_heavy(after=2)      # attack, attack, then hold for the heavy attack of type 2
    self.tech_charge()            # hold the attack until the third charge stage, release
    self.tech_react('parry')      # at a telegraph: the counter button, else nothing

Inputs are one MaaTouch batch each (the waits run on the device, no sleep here), on the attack's own contact.
"""
import time

import cv2
from alasio.logger import logger

from assets.combat.objective.asset import FIGHT_JOINT
from module.base.button import get_button

from tasks.combat.controller import CONTACT_ATTACK, TAP_DOWN_MS
from tasks.combat.field import FIGHT_ATTACK, FIGHT_COUNTER, FIGHT_EVADE, FIGHT_KIBO, FIGHT_SKILL, FIGHT_ULTIMATE
from module.device.control import TouchBuilder

# Between two taps of an attack chain: the next hit is taken once the swing before it lands
CHAIN_GAP_MS = 300
# Hold of a heavy attack (重击): longer than a tap, shorter than a charge stage
HEAVY_HOLD_MS = 900
# Hold to the third charge stage (蓄力段数达到三段, ~1 s a stage)
CHARGE_HOLD_MS = 3300
# The middle of the view where an enemy's lunge blurs the scene (radial blur of a dash, live 12-17: 闪避反制's wolf,
# sharpness 370 against 800-1050 around it)
LUNGE_AREA = (300, 150, 980, 600)
# A frame this much less sharp than the frames before it is a lunge on its way
LUNGE_SHARPNESS = 0.55
# The wind-up of an enemy's lunge (live 12-17, 闪避反制's wolf, every ~7 s): an orange ring round it shrinks onto it
# (box 600 -> 340 -> 220 px wide over ~0.5 s), then an orange cross flashes over it (lines across the arena, box
# ~700 x 450), then it lunges 0.2 s later. The cross is the moment to dodge; a small ring is ~0.25 s before it
RING_AREA = (150, 100, 1000, 620)
RING_PIXELS = 1500
RING_SMALL = 330
CROSS_WIDTH = 600
CROSS_HEIGHT = 350
# Share of the box a column / row of a ring's sides or a cross's lines covers; how many such columns / rows a cross's
# lines and a ring's sides make at most; the most of a ring's middle (a third of its box) that may be coloured
LINE_SHARE = 0.45
CROSS_LINES = 15
RING_SIDES = 40
RING_MIDDLE = 0.05
# A small ring: the dodge at once (live 12-17: sent at once it was a 完美闪避, 220 ms later it was late; the frame is
# already behind the game by the time it is read)
RING_LEAD_MS = 0
# One wind-up, one dodge
RING_REST = 2.
# Seconds a dodge / parry step watches the enemy and nothing else, between two looks of the fight
REACT_WINDOW = 8.


def sharpness(image, area=LUNGE_AREA):
    """
    Returns:
        float: Variance of the Laplacian of the area, low on a blurred frame
    """
    x1, y1, x2, y2 = area
    gray = cv2.cvtColor(image[y1:y2, x1:x2], cv2.COLOR_RGB2GRAY)
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


# Hues (OpenCV, 0-180) of a wind-up: the red flash of an attack to dodge (闪避, an orange-red ring and cross), the gold
# one of an attack to parry (招架); the gold is pale (saturation 100-140) and the grass reads as it at that saturation
# (1300-2400 px a frame), only its cross stands out (70000 px, live 12-18), the parry goes at the cross
WIND_UP_HUES = {'red': (3, 18), 'gold': (19, 35)}
WIND_UP_SATURATION = {'red': 140, 'gold': 100}
GOLD_CROSS_PIXELS = 15000


def wind_up(image, color='red', area=RING_AREA):
    """
    Args:
        image (np.ndarray): Screenshot, RGB
        color (str): 'red' for an attack to dodge, 'gold' for one to parry

    Returns:
        str: 'cross' when the cross of the attack flashes (move now), 'ring' when its ring is small (the cross is
            ~0.25 s away), 'far' for a large ring, '' for none
    """
    x1, y1, x2, y2 = area
    low, high = WIND_UP_HUES[color]
    hsv = cv2.cvtColor(image[y1:y2, x1:x2], cv2.COLOR_RGB2HSV)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    mask = ((h >= low) & (h <= high) & (s >= WIND_UP_SATURATION[color]) & (v >= 200)).astype('uint8')
    count = int(mask.sum())
    if color == 'gold':
        return 'cross' if count >= GOLD_CROSS_PIXELS else ''
    if count < RING_PIXELS:
        return ''
    x, y, width, height = cv2.boundingRect(mask)
    if width >= CROSS_WIDTH and height >= CROSS_HEIGHT:
        stage = 'cross'
    elif width <= RING_SMALL:
        stage = 'ring'
    else:
        return 'far'
    # A ring is hollow with thin sides, a cross is two thin lines: the columns / rows of the colour that cross most of
    # the box are few, and a ring has nothing in its middle. An orange enemy or a fire effect is a blob or wide
    # streaks (恒溯 VI's 炎鬃霸主 and fire skills read as 96 wind-ups in 7 min, live 12-18: middles 0.4-0.7 full,
    # 40-280 such columns; the ring 0.0 and 29 / 24, the cross 6 / 8)
    columns = int((mask.sum(axis=0) >= height * LINE_SHARE).sum())
    rows = int((mask.sum(axis=1) >= width * LINE_SHARE).sum())
    if stage == 'cross':
        if not (1 <= columns <= CROSS_LINES and 1 <= rows <= CROSS_LINES):
            return ''
    else:
        cx, cy, dx, dy = x + width // 2, y + height // 2, width // 6, height // 6
        middle = float(mask[cy - dy:cy + dy + 1, cx - dx:cx + dx + 1].mean())
        if middle > RING_MIDDLE or not (1 <= columns <= RING_SIDES and 1 <= rows <= RING_SIDES):
            return ''
    return stage


class CombatTechnique:
    """Mixin of a fight by hand (tasks/combat/controller.py: control_tap, control_release, control_detect_telegraph)"""

    def _tech_attack_taps(self, builder, taps, gap_ms=None):
        x, y = FIGHT_ATTACK
        for _ in range(taps):
            builder.down(x, y).commit().wait(TAP_DOWN_MS)
            builder.up().commit().wait(gap_ms or CHAIN_GAP_MS)
        return builder

    def tech_chain(self, taps=6, gap_ms=None):
        """
        Attack taps in a row: the whole attack chain (连按攻击键，直至施放完普攻最后一段), or a follow-up's taps in its
        own timing (`gap_ms`)
        """
        self.control_release()
        builder = TouchBuilder(self.device, contact=CONTACT_ATTACK)
        self._tech_attack_taps(builder, taps, gap_ms=gap_ms).send()

    def tech_heavy(self, after=0, hold_ms=HEAVY_HOLD_MS):
        """
        A heavy attack (重击), after `after` attacks of the chain (重击第二型 after attack 2, 第三型 after attack 4)

        Args:
            after (int): Attacks first
            hold_ms (int): Hold of the attack button
        """
        self.control_release()
        x, y = FIGHT_ATTACK
        builder = TouchBuilder(self.device, contact=CONTACT_ATTACK)
        self._tech_attack_taps(builder, after)
        builder.down(x, y).commit().wait(hold_ms)
        builder.up().commit()
        builder.send()

    def tech_charge(self, after=0, hold_ms=CHARGE_HOLD_MS):
        """A heavy attack held to its third charge stage (蓄力段数达到三段后施放)"""
        self.tech_heavy(after=after, hold_ms=hold_ms)

    def tech_skill(self):
        self.control_release()
        self.control_tap(FIGHT_SKILL)

    def tech_ultimate(self):
        self.control_release()
        self.control_tap(FIGHT_ULTIMATE)

    def tech_kibo(self):
        """The kibo button: its special"""
        self.control_release()
        self.control_tap(FIGHT_KIBO)

    def tech_joint(self):
        """
        星结合击: the joint attack button the kibo shows above the skills once the enemy's stance gauge reaches a joint
        point (攻击角斗蜥，将架势槽削弱至第1个合击点，与奇波一起触发星结合击, live 12-17)

        Returns:
            bool: If it was there and tapped
        """
        if not self.appear(FIGHT_JOINT):
            return False
        self.control_release()
        self.control_tap(get_button(FIGHT_JOINT))
        logger.info('星结合击')
        return True

    _tech_switch_tries = 0

    def tech_switch(self, index=None):
        """
        Put a side member on the field (its entry 星携技 fires, the one leaving fires its exit one)

        Args:
            index (int): 0 the upper side portrait, 1 the lower; None for a portrait that is there (a team of two
                has its one side member in the lower place, live 12-17), the two in turn if none is read
        """
        from tasks.combat.team import SIDE_PORTRAITS
        if index is None:
            sides = [i for i, slot in enumerate(self.team_side_slots()) if slot is not None]
            if sides:
                index = sides[self._tech_switch_tries % len(sides)]
            else:
                index = self._tech_switch_tries % len(SIDE_PORTRAITS)
            self._tech_switch_tries += 1
        self.control_release()
        self.control_tap(SIDE_PORTRAITS[index])

    def tech_react(self, mode='any'):
        """
        At an attack telegraph of the enemy: the dodge (red flash, or `mode` 'dodge'), the counter / parry (gold flash,
        or `mode` 'parry'). Nothing without a telegraph on this frame.

        Args:
            mode (str): 'any' the button of the flash's colour, 'dodge' always the dodge, 'parry' always the counter

        Returns:
            str: 'evade', 'counter' or '' if nothing was done
        """
        telegraph = self.control_detect_telegraph()
        if telegraph not in ('red', 'gold'):
            # A wind-up ring / cross: the move is sent at its own time (tech_ring_due)
            return self.tech_ring_due(mode)
        self.control_release()
        if mode == 'dodge' or (mode == 'any' and telegraph == 'red'):
            self.control_tap(FIGHT_EVADE)
            logger.info(f'Telegraph {telegraph}: dodge')
            return 'evade'
        self.control_tap(FIGHT_COUNTER)
        logger.info(f'Telegraph {telegraph}: parry')
        return 'counter'

    def tech_react_now(self, mode):
        """
        The dodge or the counter now, without a telegraph read: a lesson's enemy swings in a rhythm, a move every
        second lands one in its window

        Args:
            mode (str): 'dodge' / 'parry'
        """
        self.control_release()
        self.control_tap(FIGHT_EVADE if mode == 'dodge' else FIGHT_COUNTER)
        return 'evade' if mode == 'dodge' else 'counter'

    _tech_sharpness = None

    def tech_lunge(self):
        """
        An enemy lunging at her: the view blurs at once (a dash's radial blur, no flash of colour), a frame much less
        sharp than the ones before it

        Returns:
            bool:
        """
        now = sharpness(self.device.image)
        before = self._tech_sharpness
        if before is None:
            self._tech_sharpness = now
            return False
        if now < before * LUNGE_SHARPNESS:
            # The blur is not the measure of the frames to come
            return True
        self._tech_sharpness = before * 0.7 + now * 0.3
        return False

    _tech_ring_at = None

    def tech_ring_due(self, mode='dodge'):
        """
        Dodge (or parry) an enemy's attack by its wind-up (wind_up): at its cross, at its small ring (live 12-17: a
        dodge sent at once on a small ring was a 完美闪避, one 220 ms later was late)

        Args:
            mode (str): 'dodge' at a red wind-up, 'parry' at a gold one, 'any' either

        Returns:
            str: 'evade' / 'counter' if sent, '' if not
        """
        now = time.time()
        if self._tech_ring_at is not None and now - self._tech_ring_at < RING_REST:
            return ''
        for color, button, done in (('red', FIGHT_EVADE, 'evade'), ('gold', FIGHT_COUNTER, 'counter')):
            if (mode == 'dodge' and color == 'gold') or (mode == 'parry' and color == 'red'):
                continue
            stage = wind_up(self.device.image, color=color)
            if stage not in ('cross', 'ring'):
                continue
            self._tech_ring_at = now
            lead = 0 if stage == 'cross' else RING_LEAD_MS
            logger.info(f'Wind-up {color} {stage}: {done} in {lead} ms')
            self.control_release()
            x1, y1, x2, y2 = button.button
            x, y = (x1 + x2) // 2, (y1 + y2) // 2
            builder = TouchBuilder(self.device, contact=CONTACT_ATTACK)
            if lead:
                builder.wait(lead)
            builder.down(x, y).commit().wait(TAP_DOWN_MS)
            builder.up().commit()
            builder.send()
            return done
        return ''

    def tech_move_chain(self, taps=6, bearing=90.):
        """
        Attack taps while walking: the joystick held to a side the whole chain long (按住任意方向键并连按攻击键，施放
        普攻连段中的移动射击, 西芙莉雅's moving shots)
        """
        joystick = self.joystick
        joystick.camera = 0.
        joystick.steer(bearing, run=False)
        try:
            self.tech_chain(taps=taps)
        finally:
            joystick.release()

    def tech_react_window(self, mode='dodge', seconds=REACT_WINDOW):
        """
        Watch the enemy for its wind-up for a while and nothing else: a screenshot and a colour count a look (~0.25 s,
        against 0.5-1 s of a look of the fight, that missed the ring or came late: a 完美闪避 in ~1 of 15 lunges)

        Returns:
            str: 'evade' / 'counter' if sent, '' if the time ran out
        """
        from alasio.base.timer import Timer
        timer = Timer(seconds).start()
        while not timer.reached():
            self.device.screenshot()
            self.device.stuck_record_clear()
            done = self.tech_react(mode)
            if done:
                return done
        return ''
