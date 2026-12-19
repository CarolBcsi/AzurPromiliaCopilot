"""PL11020 must cross the one uphill link and verify the reward on the original nest."""
import math
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tasks.explore.minigames import runner, stronghold as sh, stronghold_return as ret
from tasks.explore.minigames.data import minigame_spec
from tasks.map.route.navmesh import LinkPoint
from tasks.map.route.walk import load_walk
from tasks.map.world.world import DONE, FAILED, SKIP
from tests.explore.test_stronghold import _scene

LIP = (121.56, -361.55)
BANK = (120.35, -359.75)
GAP = (121.56, -360.50)


def _setup(monkeypatch):
    ui, spec, fix, row = _scene(monkeypatch, 11020)
    monkeypatch.setattr(sh, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(ret, 'game_lang', lambda: 'cn')
    target = spec.object_world_pos(spec.objects_by_spawner(6040909)[0])
    obstacles = sh._other_interactions(spec, target)
    point = sh.approach_point(target, obstacles)
    ui.nav_walk.side_effect = load_walk
    ui.nav_gate_at.return_value = ui.nav_riding = ui.nav_flying = False
    ui.is_flying.return_value = ui.is_mounted.return_value = ui.is_auto_fighting.return_value = False
    ui.is_field_locked_on.return_value = False
    ui.is_hp_bar.return_value = ui.nav_flight_clear_of_gates.return_value = ui._has_nav_context.return_value = True
    ui.hp_ratio.return_value = 1.
    ui.nav_height_here.return_value = 173.237
    ui.minimap.observer = Mock()
    fix.position = ret.START
    fix.camera = 4.4
    return ui, spec, fix, row, target, point, obstacles


def test_11020_five_metres_to_the_goal_but_no_ground_for_a_straight_nudge(monkeypatch):
    ui, spec, fix, _, target, point, obstacles = _setup(monkeypatch)
    walk = ui.nav_walk(spec.plane)
    assert obstacles == [((118.8, -357.6), 1.3)] and math.dist(GAP, target[:2]) > 2.8
    assert 5.35 < math.dist(ret.START, point[:2]) < 5.45
    assert ret._surface(walk.mesh, GAP, False) is None and ret._surface(walk.mesh, GAP, True) is None
    assert not ret._leg(ui, walk, ret.START, point[:2], False)
    assert sh._dry_height(walk.mesh, LIP) is None
    assert ret._surface(walk.mesh, LIP, False) == pytest.approx(173.29, abs=.02)
    assert ret._surface(walk.mesh, BANK, True) == pytest.approx(174.42, abs=.02)
    for start in [fix.position, (122.84, -363.66), (122.82, -363.68)]:
        lip, bank = ret._linked_walk(ui, spec, walk, 173.3, point, obstacles, start=start)
        assert lip == LIP and lip.kind == 'jump' and lip.height == pytest.approx(1.35)
        assert bank == BANK and ret._leg(ui, walk, start, lip, False)
        assert ret._leg(ui, walk, bank, point[:2], True)
        assert not ret._leg(ui, walk, lip, bank, False)
    assert not ret._leg(ui, walk, BANK, (118.8, -357.6), True)


@pytest.mark.parametrize('bad', [
    None, 'slide', 'transition', 'other', 'old', 'jp', 'groups', 'target', 'obstacle', 'nav', 'missing', 'lower',
    'gate', 'wall', 'drop', 'weak', 'lost', 'global', 'camera', 'stale', 'one', 'popup', 'flight', 'lock', 'hurt',
    'bar', 'busy', 'moved', 'bad_step', 'active', 'unknown', 'alignment', 'exception', 'protected', 'wild', 'plate',
    'during', 'during_egg', 'during_gate', 'gap', 'egg', 'outside', 'wrong_height', 'changed', 'frozen', 'gate_after',
    'late_lock', 'nearby', 'duplicated', 'single', 'mixed', 'no_row', 'no_reward', 'once', 'unreadable',
])
def test_11020_short_bounded_steps_once_over_the_gap_then_the_real_claim(monkeypatch, bad):
    ui, spec, fix, row, target, point, obstacles = _setup(monkeypatch)
    old = ui.minimap.observer
    if bad == 'old':
        fix.position = GAP
    if bad == 'other':
        spec = minigame_spec(11015)
    if bad == 'jp':
        monkeypatch.setattr(ret, 'game_lang', lambda: 'jp')
    if bad == 'target':
        target = (*target[:2], 154.)
    if bad == 'obstacle':
        obstacles.clear()
    if bad == 'nav':
        ui._has_nav_context.return_value = False
    if bad == 'missing':
        ui.nav_walk.side_effect = lambda _: None
    if bad == 'lower':
        ui.nav_height_here.return_value = 153.31
    if bad == 'gate':
        ui.nav_gate_at.side_effect = lambda plane, p: math.dist(p, BANK) < .1
    if bad == 'wall':
        ui.nav_flight_clear_of_gates.return_value = False
    if bad == 'drop':
        mesh = load_walk(100000).mesh
        original = mesh.route

        def drop(a, b, **kwargs):
            path = original(a, b, **kwargs)
            path.points[0] = LinkPoint(*LIP, 'drop', -1.35)
            return path

        monkeypatch.setattr(mesh, 'route', drop)
    if bad == 'weak':
        fix.inlier = .3
    if bad == 'lost':
        fix.plane = 101000
    if bad == 'global':
        fix.local = False
    if bad == 'camera':
        fix.camera = None
    if bad in ('old', 'other', 'jp', 'target', 'obstacle', 'groups'):
        result = ret.nest_jump_return(ui, spec, fix, target, point, obstacles, 2 if bad == 'groups' else 1)
        assert result == (None if bad in ('old', 'other', 'jp') else FAILED)
        ui.nav_link.assert_not_called()
        return
    if bad == 'popup':
        ui.appear.side_effect = lambda *a, **k: True
    if bad == 'flight':
        ui.is_flying.return_value = True
    if bad == 'lock':
        ui.is_field_locked_on.return_value = True
    if bad == 'hurt':
        ui.hp_ratio.return_value = .95
    if bad == 'bar':
        monkeypatch.setattr(sh, 'enemy_bars', lambda _: [1])
    if bad == 'busy':
        ui.is_combo.return_value = True
    if bad == 'active':
        monkeypatch.setattr(sh, '_objectives', lambda *a: (0, 0))

    def frames(**kw):
        for i in range(1 if bad == 'one' else 2):
            after = ui.nav_link.called
            claim = kw.get('timeout') == 8.
            if claim and not ui.device.click.called:
                if bad == 'late_lock':
                    ui.is_field_locked_on.return_value = True
                if bad == 'nearby':
                    monkeypatch.setattr(ret, '_close_plate', lambda _: True)
                if bad == 'single' and i:
                    return
            if after and bad == 'changed':
                monkeypatch.setattr(sh, '_objectives', lambda *a: (1, 1))
            if bad == 'moved' and i:
                fix.position = LIP
            if bad != 'stale' and (not after or bad != 'frozen'):
                ui.device.image[120:240, 240:420] = 50 + 140 * i
            if ui.device.click.called and bad != 'no_reward':
                if i and bad in ('transition', 'once'):
                    ui.appear.side_effect = lambda *a, **kw: False
                    ui.match_white.return_value = False
                    ui._mg_is_challenge_hud.return_value = bad == 'once'
                elif bad == 'unreadable':
                    monkeypatch.setattr(sh, '_objectives', lambda *a: None)
                else:
                    ui.device.image[282:301, 35:53] = (12, 168, 96)
            yield None

    def step(device, heading, duration):
        assert device is ui.device and 100 < duration <= 680
        if bad == 'bad_step':
            return
        angle = math.radians(heading + fix.camera + ret.GotoController.CONE_OFFSET)
        x, z = fix.position
        stride = ret.MotionModel.WALK_SPEED * duration / 1000
        fix.position = x + stride * math.sin(angle), z + stride * math.cos(angle)

    def jump(kind, lip, bank):
        assert lip == LIP and bank == BANK and kind == lip.kind == 'jump' and math.dist(fix.position, lip) <= .8
        assert ui.minimap.observer is not old and ret.walk_pulse.call_count == 2
        ui.minimap.observer(ui.device.image, fix)
        if bad == 'exception':
            raise RuntimeError('interrupted')
        if bad in ('unknown', 'alignment'):
            return bad
        if bad == 'protected':
            ui.field_special_kibo.return_value = 'special'
        if bad == 'wild':
            ui.field_kibo_plates.return_value = [1]
        if bad == 'plate':
            monkeypatch.setattr(ret, '_close_plate', lambda _: True)
        if bad == 'during':
            ui.is_auto_fighting.return_value = True
        if bad == 'during_gate':
            ui.nav_gate_at.return_value = True
        fix.position = (118.8, -357.6) if bad == 'during_egg' else (121., -360.75)
        ui.minimap.observer(ui.device.image, fix)
        if bad == 'gate_after':
            ui.nav_gate_at.return_value = True
        ui.nav_height_here.return_value = 153.3 if bad == 'wrong_height' else 174.587
        fix.position = {'slide': (120.11, -359.39), 'gap': GAP, 'egg': (119.38, -358.31),
                        'outside': ret.START}.get(bad, BANK)
        return 'over'

    ui.nav_link.side_effect = jump
    if bad == 'bad_step':
        # 12-16 09:26: the fallback walks to the lip, takes the link, walks on to the standing point
        def fallback_link(kind, lip, bank):
            assert kind == 'jump' and lip == LIP and bank == BANK
            fix.position = BANK
            return 'over'

        ui.nav_link.side_effect = fallback_link
        ui._mg_move_to.side_effect = lambda plane, target, **kw: setattr(fix, 'position', tuple(target[:2]))
    ui.loop.side_effect = frames
    monkeypatch.setattr(ret, 'walk_pulse', Mock(side_effect=step))
    if bad == 'duplicated':
        monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', lambda _: [row, row])
    if bad == 'mixed':
        second = SimpleNamespace(center=(811, 364), ocr_text=sh.WorldInteraction_120.cn, button='alt')
        rows = iter([[row], [second]])
        monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', lambda _: next(rows))
    if bad == 'no_row':
        row.ocr_text = '神秘的蛋？？'
    if bad == 'exception':
        with pytest.raises(RuntimeError, match='interrupted'):
            sh._claim(ui, spec, target, 1)
    else:
        result = sh._claim(ui, spec, target, 1)
        if bad == 'bad_step':
            # The link taken by the fallback lands on the nest and the ordinary claim opens the treasure
            assert result == DONE
        elif bad in (None, 'slide', 'transition', 'late_lock'):
            # 12-19 09:44:08: a lock-on without a fight after the landing does not stop the claim
            assert result == DONE and ret.walk_pulse.call_count == (2 if bad == 'slide' else 3)
        else:
            assert result == (SKIP if bad in ('protected', 'wild', 'plate', 'nearby') else FAILED)
    assert ui.minimap.observer is old
    if ui.nav_link.called and bad != 'bad_step':
        assert old.called
        ui.nav_link.assert_called_once()
        ui.joystick.release.assert_called_once()
    if bad in (None, 'slide', 'transition', 'no_reward', 'unreadable', 'once', 'bad_step', 'late_lock'):
        ui.device.click.assert_called_once_with('treasure')
    else:
        ui.device.click.assert_not_called()
    if bad in ('lower', 'gate', 'wall', 'drop', 'weak', 'stale', 'one', 'hurt', 'bar', 'active'):
        ret.walk_pulse.assert_not_called()
        ui.nav_link.assert_not_called()
    moves = [(c.kwargs['threshold'], c.kwargs['speed']) for c in ui._mg_move_to.call_args_list]
    if bad == 'bad_step':
        # 12-15 19:04 / 12-16 18:21: steps that never reach the lip: the route to the nest at running pace, which
        # plans the route's own link jump, lands on the nest
        # 12-19 11:10:22: the run ends at the link's landing, the short walk on the nest follows
        assert moves == [(ret.LANDING_M, 'run'), (.5, 'walk')]
        assert tuple(ui._mg_move_to.call_args_list[0].args[1][:2]) == sh.NEST_LANDING
    elif bad == 'egg':
        # 12-15 21:53:19: a landing beside the egg is a landing; short walks on the nest to the standing point only
        assert moves == [(.5, 'walk'), (.5, 'walk')]
    elif moves:
        # 12-16 18:22:12: any other refusal of the verified jump outside a fight takes that route from off the nest,
        # 12-19 06:44:15 on the nest only the short step; nothing else moves
        assert moves in ([(ret.LANDING_M, 'run'), (.5, 'walk')], [(.5, 'walk')])
    ui._goto_fly.assert_not_called()
    ui.field_fight.assert_not_called()
