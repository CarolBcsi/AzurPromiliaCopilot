"""PL20011: the seeds over the pergola roofs come from a lift on open ground, never a tap under a roof."""
from unittest.mock import MagicMock

from tasks.explore.minigames import chick
from tasks.explore.minigames.chick_pergola import LIFT, MIDDLE, pergola_plan
from tasks.explore.minigames.data import minigame_spec


def _seeds():
    spec = minigame_spec(20011)
    return spec, [spec.object_world_pos(o) for o in spec.objects_by_spawner(6021410)]


def test_low_seeds_first_then_the_middle_seed_from_the_lift_point():
    spec, seeds = _seeds()
    assert len(seeds) == 25
    upper = [p for p in seeds if p[2] > 257]
    low = [p for p in seeds if p[2] < 257]
    assert len(upper) == 12
    # Live 18:01:10: at 8/25 it went for the row from (106.35, 687.65) with low seeds left.
    here = (106.35, 687.65, 253.27)
    row = min(upper, key=lambda p: abs(p[0] - 108.85))
    dest, via, lift = pergola_plan(spec, here, seeds, row, 253.27, False)
    assert dest[2] < 257 and not via and lift is None
    # 13/25, every low seed taken: the first 258.46 m column is the middle one, lifted from open ground.
    here = (84.33, 701.93, 250.5)
    first = next(p for p in upper if p[:2] == (86.43, 706.37))
    dest, via, lift = pergola_plan(spec, here, upper, first, 250.5, False)
    assert dest[:2] == MIDDLE and via == [LIFT] and lift == LIFT
    assert pergola_plan(spec, here, upper, first, 258.46, False) is None
    assert pergola_plan(spec, here, upper, first, 250.5, True) is None
    assert pergola_plan(spec, here, seeds, low[0], 250.5, False) is None
    assert pergola_plan(minigame_spec(20010), here, upper, first, 250.5, False) is None


def test_one_lift_at_the_open_ground_and_only_strides_to_the_seed(monkeypatch, clock):
    # 08:44:17-21: lift at (89.76, 704.25), one 0.51 s stride, 14/25 at (89.74, 705.13).
    from tests.explore.test_minigame_chick import _transformed

    ui = _transformed()
    spec, seeds = _seeds()
    target = next(p for p in seeds if p[:2] == MIDDLE)
    fix = ui.minimap.update.return_value
    fix.plane, fix.position, fix.camera = 101000, (88.04, 703.45), 72.
    clicks, pulses = [], []

    def frames(**kw):
        for _ in range(60):
            clock.tick(.4)
            yield None

    def pulse(device, heading, ms):
        pulses.append(ms)
        clock.tick(ms / 1000)
        fix.position = (89.74, 705.13) if clicks else LIFT

    ui.loop.side_effect = frames
    ui.device.click.side_effect = lambda button: clicks.append(button)
    monkeypatch.setattr(chick, 'walk_pulse', pulse)
    monkeypatch.setattr(chick, '_score', lambda *_: 14 if fix.position == (89.74, 705.13) else 13)
    result = chick._pick_up(ui, spec, target, 25, 13, 250.5, chick.Timer(150).start(), via=[LIFT],
                            remaining=[p for p in seeds if p[2] > 257], lift_at=LIFT)
    assert result == 14
    assert clicks == [chick.CHICK_FLIGHT]
    assert pulses[-1] <= 520


def test_no_tap_under_the_roof_once_up(monkeypatch, clock):
    # 18:01:46: a flight tap at the column under the roof. Up on the 258.46 m level, never tap.
    from tests.explore.test_minigame_chick import _transformed

    ui = _transformed()
    spec, seeds = _seeds()
    target = next(p for p in seeds if p[:2] == (86.43, 706.37))
    fix = ui.minimap.update.return_value
    fix.plane, fix.position, fix.camera = 101000, (86.46, 706.75), 206.
    ui.loop.side_effect = lambda **kw: (clock.tick(.4) for _ in range(40))
    monkeypatch.setattr(chick, 'walk_pulse', MagicMock())
    monkeypatch.setattr(chick, '_score', lambda *_: 14)
    assert chick._pick_up(ui, spec, target, 25, 14, 258.46, chick.Timer(150).start(),
                          remaining=[target]) is None
    ui.device.click.assert_not_called()


def test_an_overshoot_under_the_seed_never_taps_before_the_lift(monkeypatch, clock):
    # Live 20:06:01-12: a 1.15 s stride to the lift point ended 0.17 m from the middle seed and
    # tapped flight there; the tap at the lift point then folded the chick instead of lifting it.
    from tests.explore.test_minigame_chick import _transformed

    ui = _transformed()
    spec, seeds = _seeds()
    target = next(p for p in seeds if p[:2] == MIDDLE)
    fix = ui.minimap.update.return_value
    fix.plane, fix.position, fix.camera = 101000, (84.79, 701.85), 57.
    clicks, steps = [], iter([(89.69, 705.98), LIFT])

    def frames(**kw):
        for _ in range(60):
            clock.tick(.4)
            yield None

    def pulse(device, heading, ms):
        clock.tick(ms / 1000)
        fix.position = (89.74, 705.13) if clicks else next(steps, LIFT)

    ui.loop.side_effect = frames
    ui.device.click.side_effect = lambda button: clicks.append(fix.position)
    monkeypatch.setattr(chick, 'walk_pulse', pulse)
    monkeypatch.setattr(chick, '_score', lambda *_: 14 if fix.position == (89.74, 705.13) else 13)
    result = chick._pick_up(ui, spec, target, 25, 13, 250.5, chick.Timer(150).start(), via=[LIFT],
                            remaining=[p for p in seeds if p[2] > 257], lift_at=LIFT)
    assert clicks == [LIFT] and result == 14


def test_an_odd_tap_count_folds_before_the_lift(monkeypatch, clock):
    # Live 20:06:03-12: one earlier tap left the chick flying under the canopy, the lift tap folded it.
    from tests.explore.test_minigame_chick import _transformed

    ui = _transformed()
    ui._mg_chick_taps = 1
    spec, seeds = _seeds()
    target = next(p for p in seeds if p[:2] == MIDDLE)
    fix = ui.minimap.update.return_value
    fix.plane, fix.position, fix.camera = 101000, LIFT, 57.
    clicks = []

    def frames(**kw):
        for _ in range(60):
            clock.tick(.4)
            yield None

    def pulse(device, heading, ms):
        clock.tick(ms / 1000)
        if len(clicks) >= 2:
            fix.position = (89.74, 705.13)

    ui.loop.side_effect = frames
    ui.device.click.side_effect = lambda button: clicks.append(button)
    monkeypatch.setattr(chick, 'walk_pulse', pulse)
    monkeypatch.setattr(chick, '_score', lambda *_: 14 if fix.position == (89.74, 705.13) else 13)
    result = chick._pick_up(ui, spec, target, 25, 13, 250.5, chick.Timer(150).start(), via=[LIFT],
                            remaining=[p for p in seeds if p[2] > 257], lift_at=LIFT)
    assert clicks == [chick.CHICK_FLIGHT] * 2 and ui._mg_chick_taps == 3 and result == 14


def test_a_near_perfect_match_steers_with_a_lower_inlier_share():
    # Live 22:02:20-44: similarity .95-.96, inliers .418-.473 while hovering over the wall.
    from types import SimpleNamespace as F
    assert chick._steady(F(similarity=.957, inlier=.418))
    assert chick._steady(F(similarity=.80, inlier=.45))
    assert not chick._steady(F(similarity=.80, inlier=.40))
    assert not chick._steady(F(similarity=.957, inlier=.35))
    assert not chick._steady(F(similarity=.60, inlier=.60))
