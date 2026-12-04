"""
A fight by hand at the speed of the screen (astra's combat design 2026-12-04, rank 1): one look every ~0.2 s instead of
one a second, one input at a time instead of blind bursts of three attacks (660 ms), the ultimate and the kibo special
as soon as their rings are full, each one acknowledged by its ring draining (a tap that the game did not take is tried
again), and a record of the fight for measuring it: the game clock, the wave, the bar of the boss, the COMBO DAMAGE of
the HUD.

    in the manual branch of Combat.combat_execute:
        self.control_reset()        # when the fight by hand starts
        self.control_step(bars)     # each look
        self.control_release()      # when it ends, whatever the end (a held finger is lifted)

What a character does with its kit (empowered holds, follow-ups, charges) comes next, on top of this loop.
"""
import csv
import os
import re
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime

from alasio.base.timer import Timer
from alasio.logger import logger

from module.device.control import TouchBuilder
from module.ocr.ocr import Digit, Ocr

# Seconds between two looks, the screenshot of this device takes ~0.2 s
CONTROL_INTERVAL = 0.2
# The attack: 'tap' one tap a look, 'hold' a finger kept on the button (a held attack: heavy attacks, an empowered
# character chains its normal and special heavy attacks by itself)
CONTROL_ATTACK = 'tap'
# MaaTouch contact of a held attack: 0 is taps, 1 the joystick, 2 the camera (tasks/map/control/joystick.py)
CONTACT_ATTACK = 3
# A tap: finger down this long
TAP_DOWN_MS = 40
# The ultimate: its ring is full when the energy is (measured on 塑流 V, r 36: 1.00 full, 0.15-0.81 charging)
ULTIMATE_RING = ((970, 401), 36)
# An action waits this long for the game to take it (its ring drains), then is tried once more
ACK_TIMEOUT = 1.2
# After a second failed try, the action rests this long
ACK_REST = 3.
# The HUD of a dungeon stage (日渡尘影 and commissions): game clock, wave objective, the COMBO DAMAGE aggregate
OCR_TIMER = (582, 110, 700, 144)
OCR_WAVE = (20, 244, 200, 275)
OCR_DAMAGE = (470, 316, 600, 348)
# Seconds between two reads of the texts, they change slowly and OCR takes 60-100 ms
READ_TIMER = 1.
READ_WAVE = 2.
READ_DAMAGE = 1.
# A record of each fight by hand
CONTROL_LOG = './log/combat'


def parse_clock(text):
    """
    Args:
        text (str): '剩余 02:40'

    Returns:
        int | None: Seconds left
    """
    res = re.search(r'(\d{1,2})[:：.](\d{2})', text.replace(' ', ''))
    if not res:
        return None
    minute, second = int(res.group(1)), int(res.group(2))
    if minute > 15 or second > 59:
        return None
    return minute * 60 + second


def parse_wave(text):
    """
    Args:
        text (str): '击败敌人波次1/2'

    Returns:
        tuple[int, int] | None:
    """
    res = re.search(r'(\d)\s*/\s*(\d)', text)
    if not res:
        return None
    return int(res.group(1)), int(res.group(2))


class FrameGrabber:
    """
    The screenshots of the fight by hand, taken in a thread: the next one is taken while the last one is looked at and
    answered, a look costs the longer of the two instead of their sum (adb screencap ~0.2 s on this device).

        grabber = FrameGrabber(device.screenshot_method)
        grabber.start()
        device.screenshot_method = grabber.next     # device.screenshot() gets the newest frame not handed out yet
        ...
        grabber.stop()
    """

    def __init__(self, capture):
        """
        Args:
            capture (callable): The real capture, returns an RGB image
        """
        self.capture = capture
        self.lock = threading.Condition()
        self.frame = None
        self.seq = 0
        self.taken = 0
        self.error = None
        self.running = False
        self.thread = None

    def start(self):
        self.running = True
        self.thread = threading.Thread(target=self._run, name='FrameGrabber', daemon=True)
        self.thread.start()

    def _run(self):
        while self.running:
            try:
                image = self.capture()
            except Exception as e:
                with self.lock:
                    self.error = e
                    self.lock.notify_all()
                return
            with self.lock:
                self.frame = image
                self.seq += 1
                self.lock.notify_all()

    def next(self, timeout=5.):
        """
        Returns:
            np.ndarray: The newest frame not handed out yet, waiting for it

        Raises:
            The error of the capture, TimeoutError if none comes
        """
        end = time.time() + timeout
        with self.lock:
            while self.seq == self.taken and self.error is None:
                left = end - time.time()
                if left <= 0:
                    raise TimeoutError('No frame from the grabber')
                self.lock.wait(left)
            if self.error is not None:
                raise self.error
            self.taken = self.seq
            return self.frame

    def stop(self):
        self.running = False
        if self.thread is not None:
            self.thread.join(timeout=2.)
            self.thread = None


@dataclass
class Pending:
    """An action sent, waiting for the game to show that it took it"""
    name: str
    issued: float
    tries: int = 1


@dataclass
class ControlRecord:
    """What a fight by hand saw and did, for the record and its summary"""
    start: float = 0.
    looks: int = 0
    gaps: list = field(default_factory=list)
    actions: dict = field(default_factory=dict)
    acks: dict = field(default_factory=dict)
    fails: dict = field(default_factory=dict)
    clock_first: int = None
    clock_last: int = None

    def count(self, table, name):
        table[name] = table.get(name, 0) + 1


class CombatController:
    """
    Mixin of Combat (FieldCombat): the fight by hand at the speed of the screen.
    """
    control_attack = CONTROL_ATTACK
    _control_pending = None
    _control_rest = None
    _control_held = False
    _control_last = 0.
    _control_reads = None
    _control_record = None
    _control_file = None
    _control_writer = None
    _control_clock = None
    _control_wave = None
    _control_damage = None

    _control_grabber = None
    _control_capture = None

    def control_reset(self):
        """
        A fight by hand starts: the screenshots come from a thread from now on
        """
        self.field_timers_reset()
        self._control_pending = {}
        self._control_rest = {}
        self._control_held = False
        self._control_last = 0.
        self.control_reset_reads()
        self._control_grab()
        self._control_open_log()
        logger.info(f'Fight by hand: frames from a thread, attack by {self.control_attack}')

    def _control_grab(self):
        """
        The screenshots of the fight from a FrameGrabber, no wait between two of them
        """
        if self._control_grabber is not None:
            return
        capture = self.device.screenshot_method
        grabber = FrameGrabber(capture)
        grabber.start()
        self._control_capture = capture
        self._control_grabber = grabber
        self.device.screenshot_method = grabber.next
        self.device.screenshot_interval_set(0)

    def _control_ungrab(self):
        grabber = self._control_grabber
        if grabber is None:
            return
        grabber.stop()
        self.device.screenshot_method = self._control_capture
        self._control_grabber = None
        self._control_capture = None

    def control_reset_reads(self):
        self._control_reads = {'timer': Timer(READ_TIMER), 'wave': Timer(READ_WAVE), 'damage': Timer(READ_DAMAGE)}
        self._control_record = ControlRecord(start=time.time())
        self._control_clock = None
        self._control_wave = None
        self._control_damage = None

    """
    Record
    """

    def _control_open_log(self):
        self._control_close_log()
        try:
            os.makedirs(CONTROL_LOG, exist_ok=True)
            path = os.path.join(CONTROL_LOG, f'{datetime.now():%Y%m%d_%H%M%S}_{self.control_attack}.csv')
            self._control_file = open(path, 'w', newline='', encoding='utf-8')
            self._control_writer = csv.writer(self._control_file)
            self._control_writer.writerow(['t', 'gap', 'clock', 'wave', 'damage', 'bars', 'top', 'hp', 'combo',
                                           'ult', 'kibo', 'action'])
        except OSError as e:
            logger.warning(f'No record of the fight: {e}')
            self._control_file = self._control_writer = None

    def _control_close_log(self):
        if self._control_file is not None:
            try:
                self._control_file.close()
            except OSError:
                pass
        self._control_file = self._control_writer = None

    def _control_write(self, row):
        if self._control_writer is not None:
            try:
                self._control_writer.writerow(row)
            except (OSError, ValueError):
                self._control_close_log()

    def control_summary(self):
        """
        Returns:
            dict: Looks, their gaps (p50 / p95), actions sent and taken, the game clock seen first and last
        """
        record = self._control_record
        if record is None:
            return {}
        gaps = sorted(record.gaps)

        def pick(q):
            return round(gaps[min(int(q * len(gaps)), len(gaps) - 1)], 3) if gaps else None

        return {
            'looks': record.looks, 'gap_p50': pick(0.5), 'gap_p95': pick(0.95),
            'seconds': round(time.time() - record.start, 1), 'actions': dict(record.actions),
            'acks': dict(record.acks), 'fails': dict(record.fails),
            'clock_first': record.clock_first, 'clock_last': record.clock_last,
        }

    """
    HUD readers
    """

    def control_clock(self):
        """
        Returns:
            int | None: Seconds left on the game clock of the stage (剩余 02:40), read once a second
        """
        if self._control_reads['timer'].reached():
            self._control_reads['timer'].reset()
            seconds = parse_clock(Ocr(OCR_TIMER, name='CombatClock').ocr_single_line(self.device.image))
            if seconds is not None:
                self._control_clock = seconds
                record = self._control_record
                if record.clock_first is None:
                    record.clock_first = seconds
                record.clock_last = seconds
        return self._control_clock

    def control_wave(self):
        if self._control_reads['wave'].reached():
            self._control_reads['wave'].reset()
            wave = parse_wave(Ocr(OCR_WAVE, name='CombatWave').ocr_single_line(self.device.image))
            if wave is not None:
                self._control_wave = wave
        return self._control_wave

    def control_damage(self):
        """
        Returns:
            int | None: DAMAGE under COMBO, the damage of the current chain of hits (it restarts with the chain)
        """
        if self._control_reads['damage'].reached():
            self._control_reads['damage'].reset()
            if self.is_combo():
                self._control_damage = Digit(OCR_DAMAGE, name='CombatDamage').ocr_single_line(self.device.image)
            else:
                self._control_damage = None
        return self._control_damage

    def is_ultimate_ready(self):
        from tasks.combat.field import ring_fill
        center, radius = ULTIMATE_RING
        return ring_fill(self.device.image, center, radius) > 0.9

    """
    Inputs
    """

    def control_tap(self, button):
        """
        One short tap in the middle of a button, the finger of taps: 40 ms down, no wait after it

        Args:
            button (ClickButton | tuple[int, int]): A button, or a point
        """
        if isinstance(button, tuple):
            x, y = button
        else:
            x1, y1, x2, y2 = button.button
            x, y = (x1 + x2) // 2, (y1 + y2) // 2
        builder = TouchBuilder(self.device, contact=0)
        builder.down(x, y).commit().wait(TAP_DOWN_MS)
        builder.up().commit()
        builder.send()

    def control_hold(self):
        """
        Keep a finger on the attack button
        """
        if self._control_held:
            return
        from tasks.combat.field import FIGHT_ATTACK
        x, y = FIGHT_ATTACK
        builder = TouchBuilder(self.device, contact=CONTACT_ATTACK)
        builder.down(x, y).commit()
        builder.send()
        self._control_held = True

    def control_release(self):
        """
        Lift a held attack. Called on every way out of the fight by hand
        """
        if not self._control_held:
            return
        builder = TouchBuilder(self.device, contact=CONTACT_ATTACK)
        builder.up().commit()
        builder.send()
        self._control_held = False

    def control_end(self):
        """
        The fight by hand is over: the finger lifted, the screenshots taken as before, the record closed and summed up
        """
        try:
            self.control_release()
        finally:
            self._control_ungrab()
            self._control_close_log()
            if self._control_record is not None:
                logger.attr('FightByHand', self.control_summary())

    """
    Acknowledgment
    """

    def _control_ready(self, name, ready):
        """
        Args:
            name (str): 'ultimate' or 'kibo'
            ready (bool): Its ring is full on this look

        Returns:
            bool: If it may be sent now
        """
        now = time.time()
        record = self._control_record
        pending = self._control_pending.get(name)
        if pending is not None:
            if not ready:
                # Its ring drained: the game took it
                record.count(record.acks, name)
                del self._control_pending[name]
                return False
            if now - pending.issued < ACK_TIMEOUT:
                return False
            if pending.tries >= 2:
                logger.warning(f'{name} not taken twice, rest {ACK_REST}s')
                record.count(record.fails, name)
                del self._control_pending[name]
                self._control_rest[name] = now + ACK_REST
                return False
            pending.tries += 1
            pending.issued = now
            return True
        if not ready:
            return False
        if now < self._control_rest.get(name, 0.):
            return False
        self._control_pending[name] = Pending(name=name, issued=now)
        return True

    """
    One look, one input
    """

    def control_step(self, bars, approach=False):
        """
        One look of the fight by hand and the one input it calls for.

        Args:
            bars (list[EnemyBar]): Enemies on this look
            approach (bool): 前往调查 shows and nothing to fight: walk to it

        Returns:
            str: The input made
        """
        from tasks.combat.field import (
            FIGHT_KIBO, FIGHT_LOCKON, FIGHT_SKILL, FIGHT_ULTIMATE, JOYSTICK_RADIUS,
        )
        now = time.time()
        record = self._control_record
        if self._control_last:
            record.gaps.append(now - self._control_last)
        self._control_last = now
        record.looks += 1
        clock = self.control_clock()
        wave = self.control_wave()
        damage = self.control_damage()
        hp = self.hp_ratio() if self.is_hp_bar() else None
        combo = self.is_combo()
        ultimate = self.is_ultimate_ready()
        kibo = self.is_kibo_ready()
        top = max((bar.w for bar in bars if bar.y < 80), default=0)

        action = 'attack'
        if approach and not bars:
            self.control_release()
            self.joystick_hold(dx=0, dy=-JOYSTICK_RADIUS, duration=1.)
            action = 'approach'
        elif self.field_switch(hp):
            self.control_release()
            self._manual_locked = False
            action = 'switch'
        elif self._control_ready('ultimate', ultimate):
            self.control_tap(FIGHT_ULTIMATE)
            action = 'ultimate'
        elif self._control_ready('kibo', kibo):
            self.control_tap(FIGHT_KIBO)
            action = 'kibo'
        elif self._field_skill.reached():
            self.control_tap(FIGHT_SKILL)
            self._field_skill.reset()
            action = 'skill'
        elif not self._manual_locked and bars:
            self.control_tap(FIGHT_LOCKON)
            self._manual_locked = True
            action = 'lockon'
        else:
            if self.control_attack == 'hold':
                self.control_hold()
                action = 'hold'
            else:
                from tasks.combat.field import FIGHT_ATTACK
                self.control_tap(FIGHT_ATTACK)
        record.count(record.actions, action)
        self.device.stuck_record_clear()
        self._control_write([round(now - record.start, 3), round(record.gaps[-1], 3) if record.gaps else '',
                             clock, f'{wave[0]}/{wave[1]}' if wave else '', damage, len(bars), top,
                             None if hp is None else round(hp, 2), int(combo), int(ultimate), int(kibo), action])
        return action
