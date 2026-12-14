"""Offline T02 replay checks with numeric observations and synthetic minimaps only."""
import json
import math
import os
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from dev_tools import race_replay as replay
from dev_tools.race_replay import Attempt, Frame
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.race import Course
from tasks.map.minimap import minimap


def _logs():
    messages = [
        'MINIGAME T02 PL=10077 (3★=3)',
        'T02: already mounted at countdown',
        '[OCR_T02_SEEDS 0.1s] (2, 11, 13)',
        '[OCR_T02_SEEDS 0.1s] (3, 10, 13)',
        'T02: predicted flight crossing 3, awaiting HUD',
        'T02: flight HUD 3/13 at (197.47, -259.45), estimated height=217.4m',
        '[OCR_T02_SEEDS 0.1s] (8, 8, 16)',
        '[OCR_T02_SEEDS 0.1s] (7, 1, 13)',
        '[OCR_T02_SEEDS 0.1s] (4, 9, 13)',
        'T02: flight retry seed 4 at (201.54, -269.89)',
        'Race review pl=10077 _fly_race line=600 returned=0 after=8.67 index=3 score=4',
    ]
    return [f'2026-12-14 18:24:{i:02}.000 | INFO | {m}' for i, m in enumerate(messages)]


def test_reading_and_predicted_crossing_are_never_controller_confirmation():
    run, = replay.attempts(_logs(), 10077, 13)
    assert [n for _, n in run.reads] == [2, 3, 4]
    assert [n for _, n, _, _ in run.confirmed] == [3]
    course = Course.from_spec(minigame_spec(10077))
    frames = [Frame(run.launch + t, (197.47, -259.45), 165.) for t in (3.85, 5., 6., 8.)]
    data = replay.report(10077, course, run, frames)
    assert data['controller_count'] == 3 and data['highest_read'] == 4 and data['next_seed'] == 4
    assert data['confirmations'] == [dict(count=3, read_to_confirm_s=2., matched_frame_age_s=.15,
                                           estimated_minus_seed_height_m=-.271)]
    assert data['observed']['frames'] == 3 and data['after_retry']['frames'] == 1
    assert data['simulated_xy_only']['starts'] == 0
    assert '197.47' not in json.dumps(data)


@pytest.mark.parametrize('bad', ['wrong_course', 'mixed_attempt', 'no_launch', 'wrong_review', 'other_board'])
def test_never_merge_different_attempts(bad):
    lines = _logs()
    if bad == 'wrong_course':
        lines[0] = lines[0].replace('10077', '10053')
    if bad == 'mixed_attempt':
        lines.insert(8, '2026-12-14 18:24:07.012 | INFO | Focus: attempt [20116]')
    if bad == 'no_launch':
        del lines[1]
    if bad == 'wrong_review':
        lines[-1] = lines[-1].replace('10077', '12061')
    if bad == 'other_board':
        lines.insert(8, lines[0].replace('10077', '10041'))
    assert not list(replay.attempts(lines, 10077, 13))


@pytest.mark.parametrize('bad', [None, 'copied', 'two', 'one', 'missing'])
def test_alignment_respects_original_capture_clock(tmp_path, bad):
    sessions = [Attempt(1001., end=1002.1)]
    if bad == 'two':
        sessions.append(Attempt(1001.1, end=1002.))
    if bad == 'missing':
        sessions.clear()
    for i in range(1 if bad == 'one' else 8):
        frame = tmp_path / f'watch_{i * 500}.jpg'
        frame.touch()
        timestamp = 1000. if bad == 'copied' else 1000. + i / 2
        os.utime(frame, (timestamp, timestamp))
    if bad:
        with pytest.raises(ValueError):
            replay.align(tmp_path, sessions)
    else:
        run, files = replay.align(tmp_path, sessions)
        assert run == sessions[0]
        assert [stamp for stamp, _ in files] == [1001., 1001.5, 1002.]


def test_only_the_minimap_reaches_tracking_and_duplicate_frames_break_the_track(tmp_path, monkeypatch):
    spec = minigame_spec(12061)
    course = Course.from_spec(spec)
    seen = []

    def update(self, image, now, rotation):
        assert rotation and image.shape == (720, 1280, 3)
        assert not image[235:].any() and not image[:, 245:].any()
        seen.append(now)
        return SimpleNamespace(position=course.start[:2], local=True, plane=spec.plane,
                               similarity=.95, inlier=.33 if len(seen) == 3 else .79, camera=320., rotation=325.)

    monkeypatch.setattr(minimap.MinimapTracker, 'update', update)
    monkeypatch.setattr(minimap, 'load_map', lambda _: object())
    frame = tmp_path / 'synthetic.jpg'
    other = tmp_path / 'other.jpg'
    empty = tmp_path / 'bad.jpg'
    empty.touch()
    for path, value in ((frame, 255), (other, 120)):
        cv2.imwrite(str(path), np.full((720, 1280, 3), value, np.uint8))
    rows = list(replay.track([(1., frame), (1.5, frame), (2., other), (2.5, empty)], spec, course))
    assert [f.point for f in rows] == [course.start[:2], None, None, None]
    assert seen[-1] - seen[0] == pytest.approx(1.)
    assert replay.measure(rows, course.seeds[0])['discarded_segments'] == 3


def test_cone_reversal_is_separate_from_a_straight_crossing():
    frames = [Frame(i * .5, (0., z), cam, 0.) for i, (z, cam) in enumerate([(-9, 216), (-3, 60), (3, 217)])]
    stats = replay.measure(frames, (0., 0., 9.))
    assert stats['cone_reversals'] == 1 and stats['arrow_vs_motion_deg'] == 0.
    assert stats['closest_fix_m'] == 3. and stats['closest_chord_m'] == 0.
    assert stats['steps_over_diameter'] == 2 and stats['tangent_steps'] == stats['net_turns_outside'] == 0


@pytest.mark.parametrize('elapsed,span', [(2.6, 8.), (.3, 8.), (1., 19.), (0., 1.)])
def test_large_gaps_do_not_fill_in_a_missing_contact(elapsed, span):
    frames = [Frame(0., (0., -span/2)), Frame(elapsed, (0., span/2))]
    stats = replay.measure(frames, (0., 0., 123.))
    assert stats['discarded_segments'] == 1
    assert stats['moving_mps'] is stats['closest_chord_m'] is None


def test_turn_radius_and_lag_are_not_a_pickup():
    frames = [Frame(i * .5, (5. * math.sin(i*math.pi/4), 5. * math.cos(i*math.pi/4)), 165.) for i in range(9)]
    stats = replay.measure(frames, (0., 0., 100.))
    assert stats['net_turns_outside'] == 1 and stats['tangent_steps'] == 8
    assert stats['bend_radius_m'] == 5. and stats['turn_deg_s'] == 90.
    assert stats['cone_reversals'] == 0
    result = replay.compare(frames, (0., 0., 100.))
    assert result['starts'] == 8
    assert len(result['cases']) == 8
    assert all(0 <= row['baseline']['outside_2_4m'] <= 8 for row in result['cases'])
    assert 'score' not in json.dumps(result)


def test_10077_oblique_turn_model_replays_the_same_initial_poses():
    # 18:24:07.918 to 18:24:10.388 after the fifth-seed retry.
    frames = [
        Frame(10.418, (200.22, -270.57), 164.5), Frame(10.845, (198.90, -273.33), 164.4),
        Frame(11.581, (202.92, -277.48), 168.5), Frame(11.974, (206.41, -277.41), 166.6),
        Frame(12.449, (208.73, -275.39), 165.5), Frame(12.889, (210.08, -271.88), 164.),
    ]
    goal = Course.from_spec(minigame_spec(10077)).seeds[4]
    data = replay.compare(frames, goal)
    assert data['starts'] >= 3
    assert data == replay.compare(frames, (*goal[:2], 0.))
    assert any(r['early_slow']['median_min_m'] < r['baseline']['median_min_m'] for r in data['cases'])
    with pytest.raises(ValueError):
        replay.turn_distance(*frames[:2], goal[:2], .4, .5, False, 3.5)
