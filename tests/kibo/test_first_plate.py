"""
Nothing is locked when the finger goes down, and the plate of the kibo is in that picture: it is aimed at first. Live
12-27 19:37 蔓音花: 12 small moves came before the first look for a plate, 5 s after the finger went down, and it was
gone.
"""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.kibo import catch
from tasks.kibo.catch import AIM_GAIN, AIM_GAIN_Y, CROSSHAIR, KiboCatchUI
from tasks.kibo.keywords import KiboSpecies
from tasks.kibo.plate import PLATE_BODY, KiboPlate
from tests.kibo.test_catch import _StubCatchUI, _StubTimer

RAY, BEAST = KiboSpecies.find('星鳐'), KiboSpecies.find('磐甲兽')
# ms of a screenshot, and px the aim assist reaches while the finger moves
LOOK, REACH = 90, 127


class Scene(KiboCatchUI):
    """
    Kibo around her as (name, px right of the crosshair, px below it, ms from which on it is gone), the view turns with
    the finger. One is locked if the crosshair is within REACH of it and the finger moved since the last look
    """
    def __init__(self, *kibo, enemy=False):
        self.kibo, self.enemy, self.ms, self.locks = kibo, enemy, 0, 0
        self.device = SimpleNamespace(image=np.zeros((720, 1280, 3), np.uint8))
        self.hold = SimpleNamespace(offset=(0, 0), move=self.move, jitter=Mock(), cancel_x=Mock(), release=Mock(),
                                    release_moving=Mock())
        self.moves, self.moved, self.locked = [], False, None

    def move(self, offset, wait=0):
        self.moved = offset != self.hold.offset
        self.hold.offset = offset
        self.moves.append(offset)
        self.ms += wait + 15

    def around(self):
        x, y = self.hold.offset
        for name, right, below, until in self.kibo:
            if until is None or self.ms < until:
                yield name, right - x * AIM_GAIN, below - y * AIM_GAIN_Y

    def plates(self, *args, **kwargs):
        left, top = CROSSHAIR[0] - PLATE_BODY[0], CROSSHAIR[1] - PLATE_BODY[1]
        return [KiboPlate((round(left + x), round(top + y)), .9, name=name)
                for name, x, y in self.around() if abs(x) < 600 and abs(y) < 330]

    def aim_hold(self):
        return self.hold

    def aim_screenshot(self):
        self.ms += LOOK
        near = [(np.hypot(x, y), name) for name, x, y in self.around() if np.hypot(x, y) <= REACH]
        if not near:
            self.locked = None
        elif self.moved or self.locked:
            self.locked = min(near)[1]
        self.moved = False

    def is_target_locked(self):
        return self.locked is not None

    is_target_aimed = is_target_locked

    def aim_rate_read(self):
        return 100.

    def appear(self, button, **kwargs):
        return False

    def starlink_progress(self):
        return None

    def aim_cancel(self, hold):
        """The finger goes up"""


@pytest.fixture(autouse=True)
def plates(monkeypatch):
    scene = SimpleNamespace(now=None)
    monkeypatch.setattr(catch, 'guard_plates', lambda image, **kwargs: scene.now.plates())
    monkeypatch.setattr(catch, 'enemy_bars', lambda image: ['bar'] if scene.now.enemy else [])
    monkeypatch.setattr('tasks.kibo.shiny.catch_plates', lambda image, **kwargs: scene.now.plates())
    monkeypatch.setattr('tasks.kibo.shiny.plate_name', lambda image, plate: plate.name)
    return scene


@pytest.fixture
def aim(plates):
    def run(*kibo, enemy=False, **kwargs):
        plates.now = scene = Scene(*kibo, enemy=enemy)
        scene.thrown = scene.starlink_aim(**{'adsorb': True, **kwargs})
        return scene
    return run


class TestPlateFirst:
    def test_the_wanted_one_walks_on(self, aim):
        # 蔓音花 12-27 19:37: its plate in the first picture, gone 5 s later
        scene = aim(('星鳐', 336, -218, 3500), wanted=RAY)
        assert scene.thrown and scene.locked == '星鳐' and scene.aim_how == 'plate' and scene.ms < 2500

    def test_not_the_one_beside_it(self, aim):
        # 蔓音花 beside 木灵朵, 12-27 19:36: the finished one is nearer
        scene = aim(('磐甲兽', -180, 0, None), ('星鳐', 330, 0, None), wanted=RAY)
        assert scene.thrown and scene.locked == '星鳐'

    def test_nobody_was_named(self, aim, monkeypatch):
        # Any kibo will do, the one ahead comes before a neighbour with a plate
        first = Mock()
        monkeypatch.setattr(Scene, 'aim_plate_first', first, raising=False)
        scene = aim(('磐甲兽', 300, 0, None))
        assert not first.called and set(catch.AIM_NUDGE) <= set(scene.moves)

    @pytest.mark.parametrize('name', ['异色星鳐', '星彩星鳐'])
    @pytest.mark.parametrize('wanted', [None, RAY, (RAY, BEAST)])
    def test_no_special_one(self, aim, monkeypatch, name, wanted):
        # Its cards are up to its own settings
        tried = Mock(return_value=False)
        monkeypatch.setattr(Scene, 'aim_plate', tried)
        monkeypatch.setattr(Scene, 'aim_find', Mock(return_value=False))
        aim((name, 300, 0, None), wanted=wanted)
        assert all('start' not in call.kwargs for call in tried.call_args_list)

    def test_a_lock_at_once_comes_before_it(self, aim, monkeypatch):
        named = Mock()
        monkeypatch.setattr(Scene, 'aim_plate_named', named)
        monkeypatch.setattr(Scene, 'aim_lock_held', lambda self, hold: True)
        assert aim(('星鳐', 0, 0, None), wanted=RAY).aim_how == 'ahead' and not named.called


class TestWithoutAPlate:
    def moves_before_the_sweep(self, aim, monkeypatch, *kibo, **kwargs):
        found = []
        monkeypatch.setattr(Scene, 'aim_find', lambda self, hold, *args, **kw: found.append((self.ms, set(self.moves))))
        scene = aim(*kibo, **kwargs)
        assert not scene.thrown
        return found[0] if found else (scene.ms, set(scene.moves))

    def test_the_sweep_begins_soon(self, aim, monkeypatch):
        ms, moves = self.moves_before_the_sweep(aim, monkeypatch, wanted=RAY)
        assert ms < 1700 and moves == {(8, 0), (-8, 0), (0, 8), (0, 0)}

    @pytest.mark.parametrize('kwargs', [
        {'use_plates': False, 'wanted': RAY}, {'quick': True, 'wanted': RAY}, {'up': 40., 'wanted': RAY}, {}])
    def test_the_others_are_as_before(self, aim, monkeypatch, kwargs):
        # Kibo without a plate, the aim after a hit, one above the picture: all 12 moves
        monkeypatch.setattr(Scene, 'aim_up', 0., raising=False)
        first = Mock()
        monkeypatch.setattr(Scene, 'aim_plate_first', first, raising=False)
        rise = self.moves_before_the_sweep(aim, monkeypatch, **kwargs)[1]
        assert len({(x, y) for x, y in rise if (x, y) != (0, 0)}) >= 6 and not first.called

    @pytest.mark.parametrize('right, below', [(120, 0), (-120, 0), (0, 120), (20, 0), (-90, -60)])
    def test_the_assist_still_gets_one_near(self, aim, monkeypatch, right, below):
        # Its plate is not read, 41 of 194 aims had their lock this way
        monkeypatch.setattr(Scene, 'plates', lambda self, *args, **kwargs: [])
        scene = aim(('星鳐', right, below, None), wanted=RAY)
        assert scene.thrown and scene.aim_how == 'assist'

    def test_a_plate_nobody_can_read(self, aim, monkeypatch):
        monkeypatch.setattr('tasks.kibo.shiny.plate_name', lambda image, plate: '')
        assert aim(('星鳐', 300, 0, None), wanted=RAY).aim_how == 'plate'


class TestAfterAHit:
    """The card hit and did not catch: what is in sight then is kept, and nothing else is done"""
    @pytest.fixture
    def run(self, monkeypatch):
        def catch_one(panel_after=None, frames=True):
            monkeypatch.setattr(catch, 'Timer', _StubTimer)
            saved, lines = [], []
            monkeypatch.setattr(catch, 'save_frame', lambda image, folder, name, **kwargs: saved.append(
                (folder, name.split('_')[1], kwargs['keep'])) or name)
            monkeypatch.setattr(catch.logger, 'info', lambda text, *args: lines.append(str(text)))
            ui = _StubCatchUI(aim_rate=60., card_counts=(25, 24, 24))
            ui.CATCH_PACK = True
            aims, aim = [], ui.starlink_aim

            def second(**kwargs):
                aims.append(kwargs)
                for what in ('open', 'plate', 'end') if len(aims) > 1 else ('open', 'throw', 'end'):
                    ui.aim_frame(what)
                if len(aims) == 1:
                    return aim(**kwargs)
                ui.aim_progress, ui.aim_full = panel_after, panel_after is not None
                return False
            ui.starlink_aim = second
            if not frames:
                monkeypatch.setattr(type(ui), 'aim_frame', lambda self, what: None)
            result = ui.catch(card='blue', reserve=5, throws=2, goal=1)
            return result, saved, [line for line in lines if 'after the hit' in line], aims
        return catch_one

    def test_kept(self, run, plates):
        plates.now = Scene(('星鳐', 200, -30, None))
        result, saved, lines, aims = run()
        assert result == 'missed' and len(aims) == 2 and aims[1]['quick']
        assert [what for _, what, _ in saved] == ['flight'] * 3 + ['open', 'plate', 'end']
        assert {(folder, keep) for folder, _, keep in saved} == {(catch.HIT_FRAMES_FOLDER, catch.AIM_FRAMES_KEEP)}
        assert len(lines) == 1 and '星鳐 +200,-30' in lines[0] and '60.0%' in lines[0]

    def test_no_plate(self, run, plates):
        plates.now = Scene()
        assert 'plates in sight: none' in run()[2][0]

    def test_not_after_another_lock(self, run, plates):
        # Its number tells what became of the card
        plates.now = Scene()
        assert not run(panel_after=1)[2]
