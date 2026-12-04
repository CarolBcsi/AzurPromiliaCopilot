from alasio.testing.screenshot import image

from tasks.combat.controller import parse_clock, parse_wave
from tasks.combat.combat import Combat


class TestReaders:
    def test_clock(self):
        assert parse_clock('剩余 02:40') == 160
        assert parse_clock('剩余00:02') == 2
        assert parse_clock('剩余') is None

    def test_wave(self):
        assert parse_wave('击败敌人波次1/2') == (1, 2)
        assert parse_wave('击败敌人波次0/2') == (0, 2)
        assert parse_wave('挑战目标') is None

    @image('combat/abyss_v_ready.webp')
    def test_ready(self, main: Combat):
        # 塑流圜影V: the ultimate and the kibo special both full
        assert main.is_ultimate_ready()
        assert main.is_kibo_ready()

    @image('combat/abyss_v_cooling.webp')
    def test_cooling(self, main: Combat):
        # A moment later: both spent, the skill on cooldown (16)
        assert not main.is_ultimate_ready()
        assert not main.is_kibo_ready()

    @image('combat/abyss_v_wave2.webp')
    def test_hud_texts(self, main: Combat):
        # The second wave of V: 剩余 02:40, 击败敌人波次1/2, COMBO 4 / DAMAGE 159207
        main.control_reset_reads()
        assert main.control_clock() == 160
        assert main.control_wave() == (1, 2)
        assert main.control_damage() == 159207



class Inputs:
    """Inputs of the controller, recorded instead of sent"""

    def __init__(self, main):
        self.taps = []
        self.holds = []
        main.control_tap = lambda button: self.taps.append(button if isinstance(button, tuple) else str(button))
        main.control_hold = lambda: self.holds.append('hold')
        main.control_release = lambda: None
        main.joystick_hold = lambda dx, dy, duration=2.0: self.holds.append((dx, dy))
        main.device.screenshot_interval_set = lambda interval=None: None
        main.device.stuck_record_clear = lambda: None
        main._control_grab = lambda: None
        main.device.click_record_remove = lambda button: None
        main.field_switch = lambda hp: False


class TestControlStep:
    @image('combat/manual_approach.webp')
    def test_approach(self, main: Combat):
        # 银光闪闪 III, never won: 前往调查, nothing to fight yet, a walk of a second towards it
        inputs = Inputs(main)
        main.combat_manual_reset()
        main.combat_control_step()
        assert inputs.holds and inputs.holds[0][0] == 0 and inputs.holds[0][1] < 0

    @image('combat/manual_wave.webp')
    def test_wave(self, main: Combat):
        # The wave of Lv.45 wolves: one input a look, the first ones the skill, the lock, then attacks
        inputs = Inputs(main)
        main.combat_manual_reset()
        from tasks.combat.enemy import enemy_bars
        actions = [main.control_step(enemy_bars(main.device.image)) for _ in range(4)]
        assert actions[0] in ('ultimate', 'kibo', 'skill')
        assert 'lockon' in actions
        assert actions[-1] in ('attack', 'skill', 'ultimate', 'kibo')
        assert ('1023', '530') not in inputs.taps

    @image('combat/abyss_v_ready.webp')
    def test_ultimate_ack(self, main: Combat):
        # Ultimate and kibo full: the ultimate first, then the kibo; the ultimate is not sent again while its ring
        # still looks full (waiting for the game to take it)
        inputs = Inputs(main)
        main.combat_manual_reset()
        assert main.control_step([]) == 'ultimate'
        assert main.control_step([]) == 'kibo'
        assert main.control_step([]) not in ('ultimate', 'kibo')
        assert [str(tap) for tap in inputs.taps[:2]] == ['FIGHT_ULTIMATE', 'FIGHT_KIBO']


class TestFrameGrabber:
    def test_frames(self):
        # Frames come in order, each one once, the capture runs while the last one is used
        import itertools
        import time as _time
        from tasks.combat.controller import FrameGrabber
        counter = itertools.count()

        def capture():
            _time.sleep(0.01)
            return next(counter)

        grabber = FrameGrabber(capture)
        grabber.start()
        try:
            frames = [grabber.next(timeout=2) for _ in range(5)]
        finally:
            grabber.stop()
        assert frames == sorted(frames) and len(set(frames)) == 5

    def test_error(self):
        from tasks.combat.controller import FrameGrabber

        def capture():
            raise ConnectionError('adb gone')

        grabber = FrameGrabber(capture)
        grabber.start()
        try:
            import pytest
            with pytest.raises(ConnectionError):
                grabber.next(timeout=2)
        finally:
            grabber.stop()
