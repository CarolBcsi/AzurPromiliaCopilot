import json
import time

import cv2
import numpy as np
import pytest
from PIL import Image
from alasio.testing.screenshot import image

from tasks.combat.combat import Combat
from tasks.combat.controller import (
    HP_LOCK_SECONDS,
    TELEGRAPH_COUNTER_COOLDOWN,
    TELEGRAPH_EVADE_COOLDOWN,
    boss_break_ratio,
    count_elemental_marks,
    detect_attack_telegraph,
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
from tests.combat.test_controller import TRIO, FakeGame, Inputs


def _blank_arena():
    """Create a neutral dark 1280x720 RGB synthetic combat arena frame."""
    frame = np.full((720, 1280, 3), 48, dtype=np.uint8)
    # Subtle arena floor variation
    frame[360:, :, 0] = 58
    frame[360:, :, 1] = 62
    frame[360:, :, 2] = 74
    return frame


def _draw_red_telegraph(frame, center=(640, 320), radius=24, white_core=True):
    img = frame.copy()
    cv2.circle(img, center, radius, (250, 35, 30), -1)
    if white_core:
        cv2.circle(img, center, max(5, radius // 3), (255, 240, 240), -1)
    return img


def _draw_gold_telegraph(frame, center=(640, 320), radius=24, white_core=True):
    img = frame.copy()
    cv2.circle(img, center, radius, (255, 212, 32), -1)
    if white_core:
        cv2.circle(img, center, max(5, radius // 3), (255, 250, 225), -1)
    return img


class TestTelegraphDetector:
    def test_synthetic_none_red_gold(self):
        base = _blank_arena()
        assert detect_attack_telegraph(base) == 'none'
        assert detect_attack_telegraph(_draw_red_telegraph(base)) == 'red'
        assert detect_attack_telegraph(_draw_red_telegraph(base, white_core=False)) == 'red'
        assert detect_attack_telegraph(_draw_gold_telegraph(base)) == 'gold'
        assert detect_attack_telegraph(_draw_gold_telegraph(base, white_core=False)) == 'gold'
        assert detect_attack_telegraph(None) == 'none'
        assert detect_attack_telegraph(np.zeros((100, 100, 3), dtype=np.uint8)) == 'none'

    def test_ignores_hud_edges_bars_and_sparks(self):
        base = _blank_arena()
        # Flashes outside central ROI (top HUD, left objectives, side portraits, bottom-right skills)
        hud = base.copy()
        cv2.circle(hud, (640, 60), 28, (255, 30, 30), -1)      # top boss/timer area
        cv2.circle(hud, (120, 300), 28, (255, 210, 30), -1)    # left quest/objective area
        cv2.circle(hud, (1120, 250), 28, (255, 30, 30), -1)    # right side portraits
        cv2.circle(hud, (1050, 600), 28, (255, 210, 30), -1)   # bottom-right skill cluster
        assert detect_attack_telegraph(hud) == 'none'

        # Thin horizontal enemy HP bar inside central ROI must NOT trigger red telegraph
        hp_bar = base.copy()
        cv2.rectangle(hp_bar, (500, 260), (680, 267), (250, 40, 40), -1)
        assert detect_attack_telegraph(hp_bar) == 'none'

        # Tiny spark / lock-on reticle below minimum cluster area must NOT trigger
        spark = base.copy()
        cv2.circle(spark, (640, 320), 6, (255, 40, 35), -1)
        cv2.circle(spark, (540, 300), 6, (255, 210, 30), -1)
        assert detect_attack_telegraph(spark) == 'none'

    @pytest.mark.parametrize('filename', [
        'abyss_v_ready.webp',
        'abyss_v_cooling.webp',
        'abyss_v_wave2.webp',
        'field_elite.webp',
        'hp_blue.webp',
        'manual_wave.webp',
        'manual_weapon_combo.webp',
    ])
    def test_zero_false_positives_on_real_frames(self, filename):
        img = np.array(Image.open(f'collection/combat/{filename}').convert('RGB'))
        assert detect_attack_telegraph(img) == 'none'

    def test_fast_latency_under_5ms(self):
        frame = _draw_gold_telegraph(_blank_arena())
        # Warm-up
        assert detect_attack_telegraph(frame) == 'gold'
        # CPU time of this thread, the median: a busy host does not change it
        spent = []
        for _ in range(40):
            t0 = time.thread_time()
            detect_attack_telegraph(frame)
            spent.append((time.thread_time() - t0) * 1000.0)
        cpu_ms = sorted(spent)[len(spent) // 2]
        assert cpu_ms < 5.0, f'detect_attack_telegraph took {cpu_ms:.2f} ms of CPU (budget < 5 ms)'

    @image('combat/hud_xiaoyu.webp')
    def test_controller_red_evade_and_gold_counter_with_cooldown(self, main: Combat, clock, monkeypatch):
        game = FakeGame(main, clock, monkeypatch, {1: 101010})
        base = main.device.image.copy()

        # Red flash -> triggers 'evade' once, then respects TELEGRAPH_EVADE_COOLDOWN
        main.device.image = _draw_red_telegraph(base)
        clock.tick(0.25)
        assert main.control_step([]) == 'evade'
        assert game.taps[-1] == 'FIGHT_EVADE'

        # Still flashing 0.25 s later -> cooldown blocks duplicate dodge spam
        clock.tick(0.25)
        assert main.control_step([]) != 'evade'

        # After cooldown expires -> red flash triggers evade again
        clock.tick(TELEGRAPH_EVADE_COOLDOWN)
        assert main.control_step([]) == 'evade'

        # Gold flash -> triggers 'counter' tapping FIGHT_COUNTER, with cooldown
        main.device.image = _draw_gold_telegraph(base)
        clock.tick(0.25)
        assert main.control_step([]) == 'counter'
        assert game.taps[-1] == 'FIGHT_COUNTER'

        clock.tick(0.25)
        assert main.control_step([]) != 'counter'

        # During throttle (WorldBoss Stage 2 catch weakening), gold counter must be suppressed
        clock.tick(TELEGRAPH_COUNTER_COOLDOWN + 0.1)
        assert main.control_step([], throttle=True) != 'counter'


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

        # Gold telegraph -> counter via rotation
        base = main.device.image.copy()
        main.device.image = _draw_gold_telegraph(base)
        clock.tick(0.25)
        assert main.control_step([]) == 'counter'

        # Clear telegraph -> ultimate via rotation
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
