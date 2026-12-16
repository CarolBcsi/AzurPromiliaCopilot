"""Wave 7b: Dulu markers drawn over each other, and a Dulu on a ledge above the player."""
import math

from alasio.testing.screenshot import image

from tasks.base.ui import UI
from tasks.explore.minigames import dulu


def _read(main):
    return [(m.point, m.distance, m.side) for m in dulu._markers(main.device.image, include_distant=True)]


@image('explore/herd/merged_labels.webp')
def test_label_merged_with_the_marker_below_keeps_its_own_range(main: UI):
    # 20111 11:05:51: the 9 m label ran into the 47 m one and read 947
    assert ((663, 258), 9, '') in _read(main)


@image('explore/herd/covered_label.webp')
def test_half_covered_label_still_gives_the_turn_hint(main: UI):
    # 20112 11:07:27: the 8 m label under the 24 m disc read 0 ('Bm'), the Dulu is at the left edge
    assert [m for m in _read(main) if m[2]] == [((232, 310), 8, 'left')]


@image('explore/herd/ledge_marker.webp')
def test_marker_high_on_screen_is_a_dulu_above_not_a_clamped_hint(main: UI):
    # 20113 10:59:34: the 11 m Dulu on the ledge above the gully at (561,132)
    assert ((561, 132), 11, '') in _read(main)


def _marker(x, distance):
    return dulu.ChestIndicator((x, 300), distance)


def test_marker_beyond_the_last_fix_keeps_it_when_seen():
    here, last = (21.66, 1231.62), (17.06, 1226.38)
    # 20112 11:07:37.67: only the 29 m and the 18 m marker on the herded Dulu's bearing remained
    markers = [_marker(587, 29), _marker(333, 18)]
    assert dulu._track(markers, here, 261.8, last, seen=True) == (last, None)
    assert dulu._track(markers, here, 261.8, last) == (None, None)


def test_nearest_dulu_is_taken_when_the_target_left_its_spawn():
    here, spawn = (84.88, 593.94), (77.53, 587.52)
    # 20003 11:03:19: the second Dulu ran 11.6 m off its spawn and stood 18 m away
    point, turn = dulu._track([_marker(289, 50), _marker(659, 18)], here, 267., spawn, seen=False)
    assert turn is None and math.dist(point, (66.9, 592.5)) < 1.5
    assert dulu._track([_marker(289, 50), _marker(659, 18)], here, 267., spawn) == (None, None)


def test_rear_variants_stay_round_the_animal():
    animal, rear = (-5.65, -484.2), (-13.12, -479.18)
    variants = list(dulu._rear_variants(animal, rear))
    assert len(variants) == 14 and rear not in variants
    assert all(7.5 < math.dist(animal, p) < 10.5 for p in variants)


def test_ambiguous_pair_takes_the_dulu_nearest_the_pen():
    here, last, pen = (403.14, 1109.79), (409.5, 1114.5), (412.609, 1124.34)
    # 20004 13:09:19 (wave 9): 9 m and 13 m markers both within 9 m of the last fix
    markers = [dulu.ChestIndicator((834, 226), 9), dulu.ChestIndicator((400, 239), 13)]
    point, _ = dulu._track(markers, here, 61.4, last, seen=True, pen=pen)
    assert math.dist(point, (409.0, 1121.4)) < 1.
    assert dulu._track(markers, here, 61.4, last) == (None, None)


def test_gold_ring_under_the_lock_button_is_no_lock(monkeypatch):
    # 20002 14:48:00-04 (wave 11): the start ring lit the lock button with no enemy in view
    from types import SimpleNamespace

    ui = SimpleNamespace(device=SimpleNamespace(image=None), is_field_locked_on=lambda: True)
    monkeypatch.setattr('tasks.combat.enemy.enemy_bars', lambda _: [])
    assert not dulu.herd_locked(ui)
    monkeypatch.setattr('tasks.combat.enemy.enemy_bars', lambda _: [(1, 2)])
    assert dulu.herd_locked(ui)


def test_two_dulu_side_by_side_keep_the_one_nearest_the_last_fix():
    here, last, pen = (413.21, 1108.14), (413.55, 1111.29), (412.609, 1124.34)
    # 20004 09:00:02-08: two 8 m Dulu 2 m apart, 8.5 / 9.6 m from the pen
    markers = [dulu.ChestIndicator((635, 315), 8), dulu.ChestIndicator((728, 321), 8)]
    point, _ = dulu._track(markers, here, 14.6, last, seen=True, pen=pen)
    assert math.dist(point, (414.57, 1116.02)) < .5
