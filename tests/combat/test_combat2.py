import json

import cv2
import numpy as np
import pytest
from PIL import Image
from alasio.testing.screenshot import image

from tasks.combat.combat import Combat
from tasks.combat.controller import (
    HP_LOCK_SECONDS,
    boss_break_ratio,
    count_elemental_marks,
    detect_boss_broken,
    detect_elemental_mark,
)
from tasks.combat.rotation import (
    BUILTIN_ROTATIONS,
    RotationProfile,
    RotationRunner,
    RotationState,
    RotationValidationError,
    get_builtin_rotation,
    load_rotation_yaml,
    validate_rotation,
)
from tasks.combat.wind_up import WIND_UP_REST
from tests.combat.test_controller import TRIO, FakeGame, Inputs


def _draw_cross(frame, colour=(255, 60, 45)):
    """The cross of an enemy's attack over the arena, red to dodge"""
    img = frame.copy()
    cv2.line(img, (300, 300), (960, 300), colour, 4)
    cv2.line(img, (640, 130), (640, 560), colour, 4)
    return img


class TestDodge:
    @image('combat/hud_xiaoyu.webp')
    def test_one_dodge_a_wind_up(self, main: Combat, clock, monkeypatch):
        game = FakeGame(main, clock, monkeypatch, {1: 101010})
        base = main.device.image.copy()
        main.device.image = _draw_cross(base)
        clock.tick(0.25)
        assert main.control_step([]) == 'evade'
        assert game.taps[-1] == 'FIGHT_EVADE'

        # The same cross 0.25 s later, then the next attack
        clock.tick(0.25)
        assert main.control_step([]) != 'evade'
        clock.tick(WIND_UP_REST)
        assert main.control_step([]) == 'evade'

        # Not while a boss is weakened for its catch, not on the way to a fight
        clock.tick(WIND_UP_REST + 0.1)
        assert main.control_step([], throttle=True) != 'evade'
        monkeypatch.setattr(main, 'joystick_hold', lambda **kwargs: None)
        assert main.control_step([], approach=True) == 'approach'

    @image('combat/hud_xiaoyu.webp')
    def test_no_hit_while_a_plate_is_young(self, main: Combat, clock, monkeypatch):
        game = FakeGame(main, clock, monkeypatch, {1: 101010})
        base = main.device.image.copy()
        clock.tick(5.)
        assert [main.control_guard_step(lock=lock) for lock in (False, True, True)] == ['wait', 'lockon', 'wait']
        main.device.image = _draw_cross(base)
        clock.tick(.25)
        assert main.control_guard_step() == 'evade'
        assert game.taps == ['FIGHT_LOCKON', 'FIGHT_EVADE']
        # One that came up later: single hits, nothing is held
        main.device.image, main.control_attack = base.copy(), 'hold'
        actions = []
        for _ in range(12):
            clock.tick(.5)
            actions.append(main.control_step([], basic=True))
        assert set(actions) <= {'attack', 'wait', 'lockon'} and 'attack' in actions

    @image('combat/hud_xiaoyu.webp')
    def test_no_dodge_of_colour(self, main: Combat, clock, monkeypatch):
        # Red and gold spots of our own skills made her dodge and counter (54 and 9 of 8,385 frames of films, none of
        # them an attack)
        FakeGame(main, clock, monkeypatch, {1: 101010})
        base = main.device.image.copy()
        for colour in ((250, 35, 30), (255, 212, 32)):
            main.device.image = base.copy()
            cv2.circle(main.device.image, (640, 320), 24, colour, -1)
            clock.tick(2)
            assert main.control_step([]) not in ('evade', 'counter')


class TestBossHpLock:
    @image('combat/hud_xiaoyu.webp')
    def test_hp_lock_holds_ultimate_and_burst_until_hp_drops(self, main: Combat, clock, monkeypatch):
        game = FakeGame(main, clock, monkeypatch, {1: 101010}, ultimate=False)
        boss_hp_state = {'hp': 0.50}
        main.control_boss_hp = lambda: boss_hp_state['hp']
        main.control_boss_broken = lambda boss_hp=None: False
        main.control_elemental_mark = lambda: False

        # Warm up for 1.5 s with flat HP: still below HP_LOCK_SECONDS (2.5 s)
        game.run(1.5, step=0.25)
        assert not main.hp_locked

        # Continue hitting while boss HP stays strictly flat past 2.5 s -> enters HP-lock
        game.run(HP_LOCK_SECONDS, step=0.25)
        assert main.hp_locked

        # Now charge Ultimate + Skill + Kibo to full while boss is HP-locked: ALL bursts must be held back!
        game.energy[1] = 1.0
        game.charges[1] = game.most[1]
        main.is_kibo_ready = lambda: True
        locked_actions = game.run(1.5, step=0.25)
        assert main.hp_locked
        assert 'ultimate' not in locked_actions
        assert 'kibo' not in locked_actions
        assert 'skill' not in locked_actions
        assert 'attack' in locked_actions

        # Boss HP resumes dropping -> immediately exits HP-lock and unleashes held Ultimate!
        boss_hp_state['hp'] = 0.48
        clock.tick(0.25)
        action = main.control_step([])
        assert not main.hp_locked
        assert action == 'ultimate'
        assert game.taps[-1] == 'FIGHT_ULTIMATE'

    @image('combat/hud_xiaoyu.webp')
    def test_hp_lock_clears_when_boss_disappears_or_dies(self, main: Combat, clock, monkeypatch):
        game = FakeGame(main, clock, monkeypatch, {1: 101010})
        boss_hp_state = {'hp': 0.75}
        main.control_boss_hp = lambda: boss_hp_state['hp']
        game.run(3.0, step=0.25)
        assert main.hp_locked

        boss_hp_state['hp'] = None
        clock.tick(0.25)
        main.control_step([])
        assert not main.hp_locked

    @image('combat/hud_xiaoyu.webp')
    def test_hp_lock_auto_releases_at_max_cap_to_prevent_out_of_range_deadlock(
        self, main: Combat, clock, monkeypatch
    ):
        from tasks.combat.controller import HP_LOCK_MAX_SECONDS
        game = FakeGame(main, clock, monkeypatch, {1: 101010})
        boss_hp_state = {'hp': 0.60}
        main.control_boss_hp = lambda: boss_hp_state['hp']
        game.run(3.0, step=0.25)
        assert main.hp_locked
        # Reaching HP_LOCK_MAX_SECONDS releases hp_locked and resets _manual_locked so gap-closing skills fire
        game.run(HP_LOCK_MAX_SECONDS - 2.75, step=0.25)
        assert not main.hp_locked


class TestBurstWindowScheduling:
    def test_real_frame_break_and_elemental_mark_calibration(self):
        elite = np.array(Image.open('collection/combat/field_elite.webp').convert('RGB'))
        broken = np.array(Image.open('collection/combat/hp_blue.webp').convert('RGB'))
        ready = np.array(Image.open('collection/combat/abyss_v_ready.webp').convert('RGB'))
        wave2 = np.array(Image.open('collection/combat/abyss_v_wave2.webp').convert('RGB'))

        assert boss_break_ratio(elite) > 0.9
        assert not detect_boss_broken(elite)
        assert boss_break_ratio(broken) < 0.08
        assert detect_boss_broken(broken)

        assert count_elemental_marks(ready) == 0
        assert not detect_elemental_mark(ready)
        assert count_elemental_marks(wave2) >= 3
        assert detect_elemental_mark(wave2)
        assert count_elemental_marks(broken) >= 3
        assert detect_elemental_mark(broken)

    @image('combat/hud_xiaoyu.webp')
    def test_burst_window_priority_ult_skill_kibo_swap_main(self, main: Combat, clock, monkeypatch):
        # Learn full trio {1: 涂山小玉 (main DPS), 2: 末音, 3: 星临者 (support)}
        game = FakeGame(main, clock, monkeypatch, TRIO)
        game.run(16.0, step=0.25)
        assert main._control_resolved

        # Put support (slot 3) on field after FIELD_STAY, with Ult + Skill + Kibo all ready
        game.active = 3
        main._control_slot = 3
        main._control_arrived = clock.perf_counter() - 3.0
        main._control_stay = 0.0
        main._control_followup = 0.0
        main._control_pending.clear()
        main._control_rest.clear()
        main._control_members[3].tapped = -100.0
        game.charges[3] = game.most[3]
        game.energy[3] = 1.0
        kibo_ready = {'v': True}
        main.is_kibo_ready = lambda: kibo_ready['v']
        main.control_boss_broken = lambda boss_hp=None: True
        main.control_elemental_mark = lambda: False

        # 1) Ultimate first
        clock.tick(0.25)
        assert main.control_step([]) == 'ultimate'
        # 2) Resonance Skill second (ahead of Kibo during burst window!)
        clock.tick(0.25)
        assert main.control_step([]) == 'skill'
        # 3) Kibo Skill third
        clock.tick(0.25)
        assert main.control_step([]) == 'kibo'
        kibo_ready['v'] = False
        # 4) Swap to main DPS (slot 1) once Ult/Skill/Kibo are spent
        main._control_stay = 0.0
        main._control_followup = 0.0
        clock.tick(0.25)
        assert main.control_step([]) == 'switch'
        assert game.active == 1

    @image('combat/hud_xiaoyu.webp')
    def test_elemental_mark_primed_triggers_same_burst_priority(self, main: Combat, clock, monkeypatch):
        game = FakeGame(main, clock, monkeypatch, {1: 101010}, ultimate=False)
        main.control_boss_broken = lambda boss_hp=None: False
        main.control_elemental_mark = lambda: False
        # Let slot 1 identify and settle
        game.run(2.0, step=0.25)
        assert 1 in main._control_members

        # Prime elemental mark with Ult + Skill + Kibo all ready
        game.energy[1] = 1.0
        game.charges[1] = game.most[1]
        main._control_members[1].tapped = -100.0
        main._control_pending.clear()
        main._control_rest.clear()
        main._control_followup = 0.0
        main.is_kibo_ready = lambda: True
        main.control_elemental_mark = lambda: True

        clock.tick(0.25)
        assert main.control_step([]) == 'ultimate'
        clock.tick(0.25)
        assert main.control_step([]) == 'skill'
        clock.tick(0.25)
        assert main.control_step([]) == 'kibo'


class TestYamlRotationEngine:
    def test_load_yaml_json_and_file(self, tmp_path):
        yaml_text = """
name: custom_wind_burst
version: 1
description: Test wind team burst rotation
mode: priority
steps:
  - action: evade
    when: telegraph_red
    cooldown: 1.0
  - action: ultimate
    when: [ult_ready, not_hp_locked]
    cooldown: 1.5
  - action: hold_attack
    when: burst_window
    duration: 1.0
  - action: swap
    target: main
    when: skill_ready
    cooldown: 4.0
  - action: attack
    when: always
"""
        profile = load_rotation_yaml(yaml_text)
        assert isinstance(profile, RotationProfile)
        assert profile.name == 'custom_wind_burst'
        assert len(profile.steps) == 5
        assert profile.steps[1].when == ('ult_ready', 'not_hp_locked')

        # File path loading
        fpath = tmp_path / 'rot.yaml'
        fpath.write_text(yaml_text, encoding='utf-8')
        from_file = load_rotation_yaml(fpath)
        assert from_file == profile

        # JSON string loading
        json_text = json.dumps({
            'name': 'json_seq',
            'mode': 'sequence',
            'steps': [
                {'action': 'skill', 'when': 'skill_ready'},
                {'action': 'attack', 'when': 'always'},
                {'action': 'wait', 'duration': 0.5},
            ],
        })
        from_json = load_rotation_yaml(json_text)
        assert from_json.mode == 'sequence'
        assert [s.action for s in from_json.steps] == ['skill', 'attack', 'wait']

    def test_builtin_profiles_exist_and_validate(self):
        assert {'balanced_burst', 'fast_swap_dps', 'safe_counter'} <= set(BUILTIN_ROTATIONS)
        for name in ('balanced_burst', 'fast_swap_dps', 'safe_counter'):
            p = get_builtin_rotation(name)
            assert p.name == name
            assert len(p.steps) >= 5
        with pytest.raises(RotationValidationError):
            get_builtin_rotation('does_not_exist')

    @pytest.mark.parametrize('bad_payload', [
        # Unsafe YAML Python object construction must be blocked by safe_load
        "!!python/object/apply:os.system ['echo pwned']",
        # Non-mapping root
        "- attack\n- skill",
        # Missing name
        "steps:\n  - action: attack",
        # Empty steps
        "name: empty\nsteps: []",
        # Unknown action / code injection attempt
        "name: evil\nsteps:\n  - action: '__import__(\"os\").system(\"id\")'",
        # Unknown condition / expression eval attempt
        "name: evil_cond\nsteps:\n  - action: attack\n    when: '1 == 1'",
        # Unknown extra field
        "name: extra\nfoo: bar\nsteps:\n  - action: attack",
        # Negative cooldown
        "name: neg\nsteps:\n  - action: skill\n    cooldown: -1",
        # Invalid swap target
        "name: bad_swap\nsteps:\n  - action: swap\n    target: 99",
        # target on non-swap action
        "name: bad_target\nsteps:\n  - action: attack\n    target: 1",
        # Unsupported schema version
        "name: v2\nversion: 2\nsteps:\n  - action: attack",
    ])
    def test_rejects_unsafe_and_malformed_rotations(self, bad_payload):
        with pytest.raises(RotationValidationError):
            load_rotation_yaml(bad_payload)

    def test_validate_rotation_direct_rejects_non_mapping(self):
        with pytest.raises(RotationValidationError):
            validate_rotation(['not', 'a', 'dict'])

    def test_runner_priority_duration_cooldown_and_telegraph_preemption(self):
        profile = load_rotation_yaml("""
name: preempt_test
steps:
  - action: evade
    when: telegraph_red
    cooldown: 1.0
  - action: counter
    when: telegraph_gold
    cooldown: 1.5
  - action: ultimate
    when: [ult_ready, not_hp_locked]
    cooldown: 2.0
  - action: hold_attack
    when: burst_window
    duration: 1.5
  - action: attack
    when: always
""")
        runner = RotationRunner(profile)

        # Start sustained hold_attack during burst window
        step = runner.next_action({'now': 1.0, 'boss_broken': True})
        assert step.action == 'hold_attack'
        # Still inside 1.5 s hold window at t=1.5 -> stays on hold_attack
        step = runner.next_action({'now': 1.5, 'boss_broken': False})
        assert step.action == 'hold_attack'
        # Red telegraph at t=1.8 PREEMPTS sustained hold_attack immediately!
        step = runner.next_action({'now': 1.8, 'telegraph': 'red'})
        assert step.action == 'evade'
        # HP-locked blocks ultimate
        step = runner.next_action({'now': 2.0, 'ult_ready': True, 'hp_locked': True})
        assert step.action == 'attack'
        # HP-lock released -> ultimate fires
        step = runner.next_action({'now': 2.2, 'ult_ready': True, 'hp_locked': False})
        assert step.action == 'ultimate'
        # Ultimate cooldown (2.0 s) prevents immediate re-fire at t=2.5
        step = runner.next_action({'now': 2.5, 'ult_ready': True, 'hp_locked': False})
        assert step.action == 'attack'

    def test_runner_sequence_mode(self):
        profile = validate_rotation({
            'name': 'seq_test',
            'mode': 'sequence',
            'steps': [
                {'action': 'skill', 'when': 'always'},
                {'action': 'attack', 'when': 'always'},
                {'action': 'wait', 'when': 'always'},
            ],
        })
        runner = RotationRunner(profile)
        seq = [runner.next_action(RotationState(now=float(i))).action for i in range(6)]
        assert seq == ['skill', 'attack', 'wait', 'skill', 'attack', 'wait']

    @image('combat/hud_xiaoyu.webp')
    def test_controller_integration_with_rotation_and_backward_compat(self, main: Combat, clock, monkeypatch):
        game = FakeGame(main, clock, monkeypatch, TRIO, ultimate=True)
        # Attach built-in rotation profile
        main.set_rotation('safe_counter')
        assert main.control_summary()['rotation'] == 'safe_counter'

        # Wind-up of an attack -> dodge via rotation
        base = main.device.image.copy()
        main.device.image = _draw_cross(base)
        clock.tick(0.25)
        assert main.control_step([]) == 'evade'

        # No attack -> ultimate via rotation
        main.device.image = base
        clock.tick(0.25)
        assert main.control_step([]) == 'ultimate'

        # Detach rotation -> restores default CombatController cleanly
        main.set_rotation(None)
        main.control_reset()
        assert main.control_rotation is None
        assert main._control_rotation_runner is None
        assert main.control_summary()['rotation'] is None
        actions = game.run(2.0, step=0.25)
        assert actions
        assert Inputs is not None

    @image('combat/hud_xiaoyu.webp')
    def test_refused_switch_slot_exponential_backoff_stops_ko_spam(self, main: Combat):
        from tasks.combat.controller import REFUSED_REST, SWITCH_ACK, Pending
        main._control_grab = lambda: None
        main.control_reset()
        main._control_sides = [2, 3]
        main.team_side_hp = lambda: (None, 1.0)
        t = 100.0
        # 1st consecutive double-refusal -> REFUSED_REST (10 s)
        main._control_pending['switch'] = Pending(name='switch', issued=t - SWITCH_ACK - 0.1, slot=2, tries=2)
        assert main._control_switch_pending(t) is None
        assert not main._control_can_come(2, {}, t + REFUSED_REST - 0.5)
        assert main._control_can_come(2, {}, t + REFUSED_REST + 0.5)
        # 2nd consecutive double-refusal -> 3x REFUSED_REST (30 s)
        t2 = t + REFUSED_REST + 1.0
        main._control_pending['switch'] = Pending(name='switch', issued=t2 - SWITCH_ACK - 0.1, slot=2, tries=2)
        assert main._control_switch_pending(t2) is None
        assert not main._control_can_come(2, {}, t2 + REFUSED_REST * 2.5)
        assert main._control_can_come(2, {}, t2 + REFUSED_REST * 3.1)
        # 3rd consecutive double-refusal (KO'd slot) -> 300 s rest for remainder of fight
        t3 = t2 + REFUSED_REST * 3.5
        main._control_pending['switch'] = Pending(name='switch', issued=t3 - SWITCH_ACK - 0.1, slot=2, tries=2)
        assert main._control_switch_pending(t3) is None
        assert not main._control_can_come(2, {}, t3 + 200.0)
        assert main._control_can_come(2, {}, t3 + 305.0)

    @image('combat/hud_xiaoyu.webp')
    def test_low_hp_swap_avoids_support_ping_pong_and_lava_false_side_hp(self, main: Combat):
        import numpy as np
        from tasks.combat.controller import Member
        from tasks.combat.profile import character_profile

        # 1. Unframed 7px bright lava/explosion background behind a KO'd portrait must NOT read as a white HP bar.
        lava = np.full((720, 1280, 3), 235, dtype=np.uint8)
        orig = main.device.image
        main.device.image = lava
        assert main.team_side_hp() == [None, None]
        main.device.image = orig
        assert all(v is not None and v > 0.8 for v in main.team_side_hp())

        # 2. When both dealers are in [0.24, 0.45) HP (e.g. 41% & 33%) and support is 60%,
        #    `_control_low_hp_swap_slot` stays on the dealer instead of ping-ponging into support every 3s.
        main._control_grab = lambda: None
        main.control_reset()
        main._control_members = {
            slot: Member(slot=slot, hero=cid, profile=character_profile(cid))
            for slot, cid in TRIO.items()
        }
        main._control_slot = 1
        main._control_sides = [2, 3]
        main._control_arrived = 90.0
        main.team_side_hp = lambda: [0.33, 0.60]
        assert main._control_low_hp_swap_slot(0.41, 100.0) is None
        # Critical <24% HP prefers the healthier living dealer (33% >= 28%) over support!
        assert main._control_low_hp_swap_slot(0.18, 100.0) == 2
        # If the other dealer is KO'd/refused, dealers in [0.12, 0.45) keep DPS; critical <12% evacuates to support.
        main._control_refused[2] = 250.0
        assert main._control_low_hp_swap_slot(0.18, 100.0) is None
        assert main._control_low_hp_swap_slot(0.10, 100.0) == 3
        # When another side portrait has a visible HP bar (HUD visible), an empty `None` side bar is KO'd -> False.
        main._control_refused.clear()
        assert not main._control_can_come(2, {2: None, 3: 0.60}, 100.0)
        # Even when BOTH off-field portraits are KO'd (`[None, None]`), if the player's bottom HP bar is visible on
        # HUD (`is_hp_bar() == True`), neither KO'd slot may be queued (eliminating 18s of dead switch retries).
        assert main.is_hp_bar()
        assert not main._control_can_come(2, {2: None, 3: None}, 100.0)
        assert not main._control_can_come(3, {2: None, 3: None}, 100.0)
        # Urgent `field_switch` releases any held multi-touch attack finger before tapping `SIDE_PORTRAITS`.
        from types import SimpleNamespace
        from tasks.combat.field import FieldCombat
        released = []
        tapped = []
        fc = FieldCombat.__new__(FieldCombat)
        fc._field_switch = SimpleNamespace(current_time=lambda: 5.0, reset=lambda: None)
        fc.team_side_hp = lambda: [None, 0.55]
        fc._control_sides = (2, 3)
        fc._control_refused = {}
        fc._urgent_side_tries = {}
        fc.control_release = lambda: released.append('release')
        fc.field_tap = lambda btn: tapped.append(str(btn))
        assert fc.field_switch(0.05, urgent=True) is True
        assert released == ['release']
        assert tapped == ['TEAM_SIDE_BOTTOM']


class TestSetupPageJP:
    @image('combat/jp_setup_page.webp')
    def test_single_challenge_setup(self, main: Combat):
        from assets.combat.prepare.asset import SETUP_CHECK, SETUP_START
        from module.base.lang import set_game_lang
        set_game_lang('jp')
        try:
            assert main.appear(SETUP_CHECK) is True
            assert main.appear(SETUP_START) is True
        finally:
            set_game_lang('cn')


class TestMainQuestResultJP:
    @image('combat/jp_main_result.webp')
    def test_result_page_buttons(self, main: Combat):
        from assets.combat.finish.asset import MAIN_RESULT_AGAIN, MAIN_RESULT_BACK, RESULT_AGAIN, RESULT_BACK
        from module.base.lang import set_game_lang
        set_game_lang('jp')
        try:
            assert main.appear(MAIN_RESULT_AGAIN) is True
            assert main.appear(MAIN_RESULT_BACK) is True
            # the daily result page has other buttons: never mistaken for this one
            assert main.appear(RESULT_AGAIN) is False
            assert main.appear(RESULT_BACK) is False
        finally:
            set_game_lang('cn')


class TestOpenWorldDefeatJP:
    @image('combat/jp_defeat_world.webp')
    def test_revive_page(self, main: Combat):
        # CHALLENGE FAILED with only 復活 (no 退出 / 再挑戦): the open-world defeat
        from assets.combat.finish.asset import DEFEAT_CHECK, DEFEAT_EXIT, DEFEAT_REVIVE
        from module.base.lang import set_game_lang
        set_game_lang('jp')
        try:
            assert main.appear(DEFEAT_CHECK) is True
            assert main.appear(DEFEAT_REVIVE) is True
            assert main.appear(DEFEAT_EXIT) is False
        finally:
            set_game_lang('cn')


class TestCrisisResultJP:
    @image('combat/jp_crisis_result.webp')
    def test_result_page(self, main: Combat):
        # the SS / MVP page of a won crisis stage: 戻る at the bottom right, 戦闘統計 at the top right
        from assets.combat.finish.asset import CRISIS_RESULT_BACK, CRISIS_STATISTICS, MAIN_RESULT_BACK
        from module.base.lang import set_game_lang
        set_game_lang('jp')
        try:
            assert main.appear(CRISIS_RESULT_BACK) is True
            assert main.appear(CRISIS_STATISTICS) is True
            assert main.appear(MAIN_RESULT_BACK) is False
        finally:
            set_game_lang('cn')
