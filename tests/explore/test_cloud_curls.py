"""Verify interrupted detections with moving textured cores. No game captures."""
import cv2
import numpy as np
import pytest

from tasks.explore.minigames import cloud_dusk, count_cloud as cloud
from tasks.explore.minigames.cloud_curls import CurlHistory
from tasks.explore.minigames.data import minigame_spec
from tests.explore.test_minigame_count_cloud import _rail, _stamp


@pytest.fixture(autouse=True)
def older_search_alone(monkeypatch):
    # At dusk the horn search now taps beside this one. Its own tests are in test_cloud_dusk_flock.py.
    monkeypatch.setattr(cloud_dusk, 'dusk_field', lambda image: False)


def _scene(x, y, *, seed=15, marked=False):
    a = np.full((720, 1280, 3), (55, 74, 62), np.uint8)
    cv2.circle(a, (x, y), 19, (195, 190, 188), -1)
    core = np.random.default_rng(seed).integers(18, 245, (20, 20, 1), dtype=np.uint8)
    a[y-10:y+10, x-10:x+10] = core
    if marked:
        cv2.circle(a, (x, y - 38), 8, (247, 179, 120), -1)
    return a


@pytest.mark.parametrize('bad', ['height', 'width', 'missing', 'dtype', 'grayscale'])
def test_changed_frame_layout_interrupts_curl_and_pair_tracking(bad):
    history = CurlHistory()
    tracker = cloud.CloudTracker(dense=True)
    tracker.distant = True
    image = _scene(621, 335)
    history.observe(tracker, image, [], 1., 32, 4, None, False)
    assert history.frames and history.pair and history.wave == 4
    invalid = {'height': image[:510], 'width': image[:, :748], 'missing': None,
               'dtype': image.astype(np.float32), 'grayscale': image[:, :, 0]}[bad]
    assert history.observe(tracker, invalid, [], 1.4, 32, 4, (605, 334), False) is None
    assert not history.frames and history.pair is None and history.wave is None


@pytest.mark.parametrize('bad', [
    'weak', 'first_star', 'middle_star', 'last_star', 'bank_star', 'decoy', 'wrong_core', 'missing', 'nearby',
    'crowd', 'old_crowd', 'slow', 'cut', 'same', 'earlier_tap', 'last_tap', 'watch_only', 'jump', 'wrong_way',
    'offset', None,
])
def test_20406_two_missed_detections_need_matching_motion_in_both_middle_frames(monkeypatch, bad):
    history = CurlHistory()
    tracker = cloud.CloudTracker()
    tracker.riverbank = True
    positions = [(780, 327), (795, 326), (804, 321), (811, 325)]
    if bad == 'wrong_way':
        positions[2] = (790, 325)
    if bad == 'jump':
        positions[-1] = (925, 318)
    if bad == 'offset':
        positions[1] = (750, 331)
    frames = [_scene(x, y, seed=18 if bad == 'wrong_core' and i == 1 else 15,
                     marked=(bad, i) in [('first_star', 0), ('middle_star', 2), ('last_star', 3)])
              for i, (x, y) in enumerate(positions)]
    if bad == 'bank_star':
        monkeypatch.setattr(cloud, '_bank_star', lambda image, _: np.array_equal(image, frames[2]))
    if bad == 'decoy':
        _stamp(frames[1], cloud.MG_CLOUD_DECOY, (795, 358))
    if bad == 'missing':
        frames[1][:] = 45
    if bad == 'same':
        frames[2] = frames[1]
    taps = []
    for i, (frame, (x, y), t) in enumerate(zip(frames, positions, (0., .63, 1.02, 1.55 if bad == 'slow' else 1.37))):
        hits = [cloud.Cloud(x, y, 13, .70 if bad == 'weak' else .79)] if i in (0, 3) else []
        if bad == 'nearby' and i == 1:
            hits.append(cloud.Cloud(x+44, y-15, 17, .9))
        if bad == 'crowd' and i == 3:
            hits.append(cloud.Cloud(x+45, y+5, 17, .9))
        if bad == 'old_crowd' and i == 0:
            hits.append(cloud.Cloud(x-45, y+5, 17, .9))
        watch = bad == 'watch_only'
        tap = tracker.pick(hits, t, 32, image=frame, observe_only=watch)
        if bad == 'earlier_tap' and i == 1:
            tap = (790, 330)
        if bad == 'last_tap' and i == 3:
            tap = (451, 395)
        point = history.observe(tracker, frame, hits, t, 32, 3 if bad == 'cut' and i == 2 else 2, tap, watch)
        if point and not tap:
            taps.append((i, point))
        if tap:
            assert tap == point
    if bad is None:
        assert taps == [(3, (821, 325))]
        assert tracker.tracks[-1].attempts == 1
        h = cloud.Cloud(831, 327, 13, .91)
        assert tracker.pick([h], 1.83, 32, image=_scene(*h[:2])) is None
    else:
        assert not taps


@pytest.mark.parametrize('pid,wave,total,coordinates', [
    (20406, 2, 5, [(780, 327), (795, 326), (804, 321), (811, 325)]),
    (20406, 4, 5, [(106, 299), (130, 311), (192, 317)]),
    (20403, 4, 4, [(539, 382), (457, 381), (401, 383)]),
])
@pytest.mark.parametrize('bad', ['jp', 'different_wave', 'interrupted', 'late', 'star', None])
def test_rail_recovery_follows_the_board_and_never_awards_a_score(monkeypatch, pid, wave, total, coordinates, bad):
    monkeypatch.setattr(cloud, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    if bad == 'different_wave':
        wave = 1
    ui = _rail(monkeypatch, [], wave=f'第{wave}/{total}波')
    hits = []
    for i, p in enumerate(coordinates):
        if i in (0, len(coordinates)-1):
            hits.append([cloud.Cloud(*p, 15, .81)])
        else:
            # A different row of the flock must not invalidate a visible
            # intermediate curl halfway across the screen.
            hits.append([cloud.Cloud(1030, 211 + i*55, 15, .66)] if i == 1 else [])

    def detect(*a, **k):
        if bad == 'late' and ui.index == len(coordinates)-1:
            ui.now += .35
        return hits[ui.index]

    def frames(**kw):
        for i, (x, y) in enumerate(coordinates):
            ui.page, ui.index = 'running', i
            ui.now += 1.38 / (len(coordinates) - 1)
            ui.device.image = _scene(x, y, marked=bad == 'star' and i == 1)
            yield None
            if i < len(coordinates)-1:
                ui.device.click.assert_not_called()
            if bad == 'interrupted' and i == 1:
                ui.page = 'other'
                yield None
        ui.page = 'world'
        yield None

    ui.loop = frames
    monkeypatch.setattr(cloud, 'cloud_targets', detect)
    monkeypatch.setattr(cloud, '_result_panel', lambda _: None)
    expected = int(bad is None)
    assert cloud._count(ui, minigame_spec(pid), total, 21 if pid == 20406 else 11, 32) == (wave, 0, expected)
    assert ui.device.click.call_count == expected


@pytest.mark.parametrize('blocked', ['star', 'bank', 'decoy'])
def test_20406_single_hidden_star_or_decoy_cannot_reopen_a_track(monkeypatch, blocked):
    tracker = cloud.CloudTracker()
    tracker.riverbank = True
    old = cloud.Cloud(184, 354, 22, .96)
    new = cloud.Cloud(221, 363, 17, .90)
    a = _scene(*old[:2], marked=blocked == 'star')
    b = _scene(*new[:2])
    if blocked == 'bank':
        monkeypatch.setattr(cloud, '_bank_star', lambda image, _: image is a)
    if blocked == 'decoy':
        _stamp(a, cloud.MG_CLOUD_DECOY, (184, 386))
    assert tracker.pick([old], 0., 32, image=a) is None
    assert tracker.pick([new], .53, 32, image=b) is None
