"""
FieldCombat.field_leave_combat after a menu entry that stayed shut (交战状态下无法进行该操作). Every retreat-only try in
production failed: 12-20 04:04 (a camp challenge, back/right/forward/left led back to it), 12-22 00:01 (three quiet
frames after one run, the enemies came back off screen) and 12-22 01:34 (40 s of runs, the enemies chased).
"""
from types import SimpleNamespace

import pytest
from alasio.testing.screenshot import image

from module.config.config import Config
from tasks.combat import enemy as enemy_module
from tasks.combat.field import FIELD_AWAY_METRES, FIELD_LEAVE_CLEAR, FIELD_LOOK_TURNS, FieldCombat
from tasks.combat.leave import FieldLeave
from tasks.map.keywords import MapPlane
from tests.sim import SimDevice


class Leave(FieldCombat):
    """The world HUD, a fight shown by `signs` frame after frame (True: an enemy bar), then nothing"""

    def __init__(self, clock, signs, challenge=(), fight_result='win', fight_ends=True):
        super().__init__(Config('template'), device=SimDevice(clock))
        self.signs = list(signs)
        self.challenge = list(challenge)
        self.fights = []
        self.runs = []
        self.fight_result = fight_result
        self.fight_ends = fight_ends

    def is_in_main(self, interval=0):
        return True

    def sign(self):
        return self.signs.pop(0) if self.signs else False

    def is_auto_fighting(self):
        return False

    def is_combo(self):
        return False

    def appear(self, button, interval=0, similarity=None, **kwargs):
        if 'MG_SUBMAP_CHALLENGE_CHECK' in str(button):
            return self.challenge.pop(0) if self.challenge else False
        return False

    def control_release(self):
        pass

    def field_fight(self, **kwargs):
        self.fights.append(kwargs)
        if self.fight_ends:
            self.signs = []
        return self.fight_result

    def field_retreat(self):
        self.runs.append('back')

    def joystick_hold(self, dx, dy, duration=2.0):
        self.runs.append((round(dx), round(dy)))


@pytest.fixture
def signs(monkeypatch):
    def make(main):
        monkeypatch.setattr(enemy_module, 'enemy_bars', lambda image: [1] if main.sign() else [])
        return main
    return make


class TestFieldLeave:
    def test_fights_back_first(self, clock, signs):
        main = signs(Leave(clock, [True] * 50))
        start = clock.now
        assert main.field_leave_combat(check_challenge=True, fight=True) is True
        assert len(main.fights) == 1 and main.fights[0]['provoke'] is False
        assert main.fights[0]['shiny_action'] == 'abort'
        assert main.runs == []
        # over only once it stayed quiet a while, enemies that chase come back on screen
        assert clock.now - start >= FIELD_LEAVE_CLEAR

    def test_quiet_frames_are_not_enough(self, clock, signs):
        # 12-22 00:01: one run, three quiet frames, the enemy back: it is still a fight
        main = signs(Leave(clock, [True, False, False, False, True, False]))
        assert main.field_leave_combat(check_challenge=True) is True
        assert main.runs == ['back', 'back']

    def test_runs_never_lead_back(self, clock, signs):
        # the fight goes on after fighting back (a special kibo near, say): runs away, never forward again
        main = signs(Leave(clock, [True] * 400, fight_result='avoid', fight_ends=False))
        assert main.field_leave_combat(check_challenge=True, fight=True) is False
        assert len(main.fights) == 1
        assert main.runs[:2] == ['back', 'back']
        assert all(run == 'back' or run[1] > 0 for run in main.runs)

    def test_challenge_runs_forward(self, clock, signs, monkeypatch):
        # a challenge whose enemies are behind the camera: away from them is forward, and stays forward
        import module.base.button as button_module

        class Restart:
            def match_template(self, image, search=None, similarity=None):
                return True

        monkeypatch.setattr(button_module, 'get_button', lambda button: Restart())
        main = signs(Leave(clock, [], challenge=[True] * 12))
        assert main.field_leave_combat(check_challenge=True, fight=True) is True
        assert main.fights == []
        assert main.runs and all(run[1] < 0 for run in main.runs)

    def test_retreat_only_callers(self, clock, signs):
        # Abyss, Affinity, ParticleFarm: no fight started, three quiet frames are enough
        main = signs(Leave(clock, [True, False, False, False]))
        assert main.field_leave_combat() is True
        assert main.fights == []
        assert main.runs == ['back']


class LeaveWorld(Leave):
    """The same with a map: what fights is in the view after turn `behind` (None: nowhere)"""
    FIELD_CAN_LEAVE = True

    def __init__(self, clock, signs=(), behind=None, **kwargs):
        super().__init__(clock, signs, **kwargs)
        self.behind = behind
        self.turns = self.teleports = 0

    def field_look_behind(self):
        self.turns += 1
        if self.turns == self.behind:
            self.signs = [True] * 50

    def field_go_away(self):
        self.teleports += 1
        return True


class TestNowhereToBeSeen:
    """12-24 18:25: 编队 and 家园 refused, no sign of a fight on screen, three times 'out of it' until the restart"""

    def test_teleports_away(self, clock, signs):
        main = signs(LeaveWorld(clock))
        start = clock.now
        assert main.field_leave_combat(check_challenge=True, fight=True) is True
        assert (main.turns, main.teleports) == (FIELD_LOOK_TURNS, 1)
        assert main.fights == main.runs == []
        assert clock.now - start < 15

    @pytest.mark.parametrize('behind', [1, 2])
    def test_fights_what_is_behind_her(self, clock, signs, behind):
        main = signs(LeaveWorld(clock, behind=behind))
        assert main.field_leave_combat(check_challenge=True, fight=True) is True
        assert (len(main.fights), main.turns, main.teleports) == (1, behind, 0)

    def test_a_fight_that_was_seen_ends_as_before(self, clock, signs):
        main = signs(LeaveWorld(clock, [True] * 50))
        assert main.field_leave_combat(check_challenge=True, fight=True) is True
        assert (len(main.fights), main.turns, main.teleports) == (1, 0, 0)

    def test_enemies_that_chase(self, clock, signs):
        # 12-22 01:34: 40 s of runs, then a restart
        main = signs(LeaveWorld(clock, [True] * 400, fight_result='avoid', fight_ends=False))
        assert main.field_leave_combat(check_challenge=True, fight=True) is True
        assert main.runs and main.teleports == 1

    def test_strict_hits_nothing_back(self, clock, signs):
        # The fight hides the marker of a special kibo: a scan that sees none proves nothing here
        main = signs(LeaveWorld(clock, [True] * 50))
        main.field_strict = lambda boss=None: True
        main.field_clear = lambda: pytest.fail('scanned')
        assert main.field_leave_combat(check_challenge=True, fight=True) is True
        assert (main.fights, main.turns, main.teleports) == ([], 0, 1)

    def test_no_refusal_no_teleport(self, clock, signs):
        main = signs(LeaveWorld(clock))
        assert main.field_leave_combat() is True
        assert main.turns == main.teleports == 0
        main = signs(LeaveWorld(clock, [True] * 400, fight_ends=False))
        assert main.field_leave_combat() is False
        assert main.teleports == 0


class TestGoAway:
    @pytest.fixture
    def main(self, clock):
        main = FieldLeave(Config('template'), device=SimDevice(clock))
        plane = MapPlane.find(100000)
        landings = {'here': 5., 'near': FIELD_AWAY_METRES - 1., 'far': 300., 'next': 80.}
        main.went, main.locked, main.placed = [], set(), []
        main.world_teleports_load = lambda: None
        main.world_position = lambda toward=None: (plane, (-409., -123.))
        main.world_teleports = lambda plane=None: [
            SimpleNamespace(cn=cn, landing=(-409. + metres, -123.), arrival_plane=plane)
            for cn, metres in landings.items()]
        main.teleport = lambda teleport: main.went.append(teleport.cn) or teleport.cn not in main.locked
        main.map_init = lambda plane, position: main.placed.append(position)
        main.ui_goto_main = lambda: main.went.append('main')
        return main

    def test_the_nearest_one_out_of_reach(self, main):
        assert main.field_go_away() is True
        assert main.went == ['next'] and main.placed == [(-329., -123.)]

    def test_one_that_is_locked(self, main):
        main.locked = {'next'}
        assert main.field_go_away() is True
        assert main.went == ['next', 'far']

    def test_refused(self, main):
        main.locked = {'next', 'far'}
        assert main.field_go_away() is False
        assert main.went == ['next', 'far', 'main'] and not main.placed

    def test_unknown_position(self, main):
        main.world_position = lambda toward=None: None
        assert main.field_go_away() is False
        assert main.went == []


@image('combat/field_fight_off_screen.webp')
def test_fight_off_screen(main: FieldCombat):
    # 12-22 01:34 stuck frame, 40 s of runs after 家园 stayed shut: nothing of the fight is on screen (no bar, no auto
    # battle, no COMBO), the enemies are behind the camera. Signs on screen alone never told the fight was over
    assert main.is_in_main()
    assert enemy_module.enemy_bars(main.device.image) == []
    assert not main.is_auto_fighting()
    assert not main.is_combo()
