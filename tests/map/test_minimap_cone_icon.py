"""
The view cone next to a bright HUD icon on the minimap (嘟噜回巢, 弗利斯城邦, plane 101000).

Ground truth: the camera implied by the distance marker of a Dulu still standing on its spawn, 56 m and 67 m away.
"""
from alasio.testing.screenshot import image

from tasks.base.ui import UI
from tasks.map.minimap.minimap import MinimapTracker
from tasks.map.resource.resource import angle_diff

PLANE = 101000


def track(image, prior):
    tracker = MinimapTracker(PLANE)
    tracker.set_plane(PLANE, position=prior, radius=20.)
    return tracker.update(image, now=10.)


@image('map/minimap/cone_crystal_icon.webp')
def test_cone_beside_a_crystal_icon(main: UI):
    # PL20115 at rest: the old read gave 327 on five frames, the 67 m marker 259.8
    result = track(main.device.image, (763.9, -111.6))
    assert result.camera is not None and abs(angle_diff(result.camera, 259.8)) <= 8


@image('map/minimap/cone_glow_icon.webp')
def test_cone_beside_a_glowing_icon(main: UI):
    # PL20111 at rest: the old read gave 241-248, the 56 m marker 282.7
    result = track(main.device.image, (880.8, 1295.))
    assert result.camera is not None and abs(angle_diff(result.camera, 282.7)) <= 8


@image('map/minimap/cone_icons_by_arrow.webp')
def test_cone_with_icons_by_the_arrow_still_reads(main: UI):
    # PL10104 15:04:55 (新芽山谷): with the 「?」 and lantern icons left out, the rest of the cone fell
    # under the contrast floor and the reader gave nothing; the whole ring reads 144
    tracker = MinimapTracker(100000)
    tracker.set_plane(100000, position=(551.24, -274.13), radius=20.)
    result = tracker.update(main.device.image, now=10.)
    assert result.camera is not None and abs(angle_diff(result.camera, 144.2)) <= 8


def _collection(name):
    import os

    import cv2

    path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                        'collection', 'map', 'minimap', name)
    return cv2.cvtColor(cv2.imread(path), cv2.COLOR_BGR2RGB)


@image('map/minimap/cone_flip_12054_before.webp')
def test_cone_holds_through_a_backwards_read_at_rest(main: UI):
    # 嘟噜回巢 12054 12-19 09:24:12-13: the player stood still and the view did not change (the Dulu marker
    # 4-5 m ahead), the cone read 20 then 186 with the icons left out
    tracker = MinimapTracker(100000)
    tracker.set_plane(100000, position=(-4.7, -515.11), radius=20.)
    before = tracker.update(main.device.image, now=10., rotation=False)
    assert before.camera is not None and abs(angle_diff(before.camera, 20.2)) <= 5
    after = tracker.update(_collection('cone_flip_12054_after.webp'), now=10.55, rotation=False)
    assert after.camera is not None and abs(angle_diff(after.camera, 20.2)) <= 8
    # Without the previous read there is nothing to hold: the frame alone still reads backwards
    alone = MinimapTracker(100000)
    alone.set_plane(100000, position=(-4.47, -513.6), radius=20.)
    assert abs(angle_diff(alone.update(_collection('cone_flip_12054_after.webp'), now=10.,
                                       rotation=False).camera, 186.)) <= 10


@image('map/minimap/cone_flip_20115.webp')
def test_whole_ring_never_takes_the_icon_glow_against_the_masked_cone(main: UI):
    # 嘟噜回巢 20115 12-19 09:29:52: the masked ring read 210 just under the floor, the whole ring took the
    # crystal glow at 25 (the view was the same as at 211 the frame before)
    result = track(main.device.image, (726.45, -84.22))
    assert result.camera is not None and abs(angle_diff(result.camera, 210.)) <= 8


def test_a_real_turn_is_never_held(monkeypatch):
    # A turn leaves no cone behind: the old direction does not stand out, the new read is taken
    import numpy as np

    tracker = MinimapTracker(PLANE)
    contrast = np.full(90, -1., np.float32)
    contrast[50] = 6.
    tracker._cone_last = (22., 10.)
    assert abs(angle_diff(tracker._cone_continuity(202., contrast, 10.4), 202.)) < 1
    # The cone still standing out at the old direction keeps it, for CONE_HOLD_FRAMES frames at most
    contrast[5] = 3.
    tracker._cone_last = (22., 10.)
    held = [tracker._cone_continuity(202., contrast, 10.4 + i * .4) for i in range(MinimapTracker.CONE_HOLD_FRAMES + 1)]
    assert all(abs(angle_diff(h, 22.)) < 3 for h in held[:-1]) and abs(angle_diff(held[-1], 202.)) < 1
    # A stale read is no reference
    tracker._cone_holds, tracker._cone_last = 0, (22., 10.)
    assert abs(angle_diff(tracker._cone_continuity(202., contrast, 12.), 202.)) < 1
