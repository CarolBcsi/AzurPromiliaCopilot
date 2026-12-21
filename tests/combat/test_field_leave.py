"""
FieldCombat.field_leave_combat after a menu entry that stayed shut (交战状态下无法进行该操作). Every retreat-only try in
production failed: 12-20 04:04 (a camp challenge, back/right/forward/left led back to it), 12-22 00:01 (three quiet
frames after one run, the enemies came back off screen) and 12-22 01:34 (40 s of runs, the enemies chased).
"""
import pytest
from alasio.testing.screenshot import image

from module.config.config import Config
from tasks.combat import enemy as enemy_module
from tasks.combat.field import FIELD_LEAVE_CLEAR, FieldCombat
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


@image('combat/field_fight_off_screen.webp')
def test_fight_off_screen(main: FieldCombat):
    # 12-22 01:34 stuck frame, 40 s of runs after 家园 stayed shut: nothing of the fight is on screen (no bar, no auto
    # battle, no COMBO), the enemies are behind the camera. Signs on screen alone never told the fight was over
    assert main.is_in_main()
    assert enemy_module.enemy_bars(main.device.image) == []
    assert not main.is_auto_fighting()
    assert not main.is_combo()
