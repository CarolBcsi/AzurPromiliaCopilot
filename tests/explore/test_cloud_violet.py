"""PL20403 waves two and three. The two sheep have different speeds and distinct marks."""
import cv2
import numpy as np
import pytest

from tasks.explore.minigames import cloud_open_pair as pair, cloud_storm as storm, cloud_violet as violet
from tasks.explore.minigames import count_cloud as cloud


def _pasture():
    return np.full((720, 1280, 3), (55, 87, 67), np.uint8)


def _scene(x, y, u, v, split):
    a = _pasture()
    wool, blue = (223, 204, 192), (84, 101, 144)
    cv2.ellipse(a, (x, y), (65, 49), 0, 0, 360, wool, -1)
    cv2.rectangle(a, (x-76, y-3), (x+76, y+2), wool, -1)
    cv2.ellipse(a, (u, v), (44, 31), 0, 0, 360, wool, -1)
    if split:
        a[y+38:y+47, x+16:x+24] = blue
        a[y+38:y+47, x-4:x+4] = blue
    else:
        a[y+29:y+51, x+4:x+12] = blue
    a[v+29:v+43, u-9:u+9] = blue
    a[v+52:v+92, u-64:u+10] = blue
    return a


@pytest.mark.parametrize('bad', [None, 'first_wave', 'old_star', 'shadow', 'ribbon'])
def test_violet_sheep_remains_identifiable_across_a_split_in_the_nearer_ribbon(bad):
    a = _scene(378, 334, 662, 316, False)
    b = _scene(327, 324, 621, 309, True)
    if bad == 'old_star':
        cv2.circle(a, (662, 270), 9, (255, 180, 90), -1)
    if bad == 'shadow':
        b[361:402, 557:631] = (55, 87, 67)
    if bad == 'ribbon':
        b[362:371, 343:351] = (55, 87, 67)
    agent = pair.OpeningPair()
    assert agent.observe(a, 0., (343, 343), False, second=True) == (343, 343)
    point = agent.observe(b, .476, None, False, second=bad != 'first_wave')
    assert point == (None if bad else (580, 310))


@pytest.mark.parametrize('bad', [
    None, 'duplicate', 'reset', 'other_wave', 'jp', 'late', 'unconfirmed', 'opposite', 'different',
    'nearby', 'occupied', 'marked', 'bank', 'decoy', 'future', 'weak_cloud',
])
def test_second_wave_only_adds_one_clear_target_on_an_unused_frame(monkeypatch, bad):
    a, b = _pasture(), _pasture()
    before = ((378, 334), (662, 316))
    after = ((327, 324), (621, 309))
    if bad == 'duplicate':
        after = before
    elif bad == 'opposite':
        after = (327, 324), (696, 309)
    elif bad == 'different':
        after = (313, 324), (638, 309)
    if bad == 'marked':
        cv2.circle(b, (621, 276), 8, (255, 180, 90), -1)
    if bad == 'bank':
        monkeypatch.setattr(cloud, '_bank_star', lambda *args: True)
    if bad == 'decoy':
        monkeypatch.setattr(cloud, '_crowded', lambda _, hit, pos: pos[0] < hit.x)
    if bad == 'future':
        monkeypatch.setattr(cloud, '_already_counted', lambda _, hit: hit.x < 600)
    if bad == 'jp':
        monkeypatch.setattr(pair, 'game_lang', lambda: 'jp')

    def observe(image, **kwargs):
        rolling = kwargs['rolling']
        if rolling is not None and not (bad == 'weak_cloud' and image is b):
            rolling.append(before if image is a else after)

    monkeypatch.setattr(pair, '_bodies', observe)
    agent = pair.OpeningPair()
    tap = (633, 318) if bad == 'nearby' else (343, 343)
    assert agent.observe(a, 2., tap, False, second=True) == tap
    if bad == 'reset':
        agent.reset()
    occupied = (871, 301) if bad == 'occupied' else None
    point = agent.observe(b, 3.2 if bad == 'late' else 2.476, occupied, bad == 'unconfirmed',
                          second=bad != 'other_wave')
    assert point == (occupied if bad else (579, 309))
    if not bad:
        agent.reset()
        assert not agent.observe(a, 4., None, False, second=True)
        assert not agent.observe(b, 4.476, None, False, second=True)


def test_upper_ribbon_and_detached_ends_are_measured_independently():
    assert violet.tassel([(84, 80, 16, 24, 135), (115, 83, 11, 9, 60)], 155, 101)
    assert violet.tassel([(91, 89, 19, 7, 87), (71, 96, 8, 8, 40)], 155, 102)
    assert not violet.tassel([(91, 89, 19, 7, 87)], 155, 102)
    assert not violet.tassel([(91, 89, 19, 7, 87), (96, 96, 8, 8, 40)], 155, 102)
    assert not violet.tassel([(84, 80, 16, 24, 135), (99, 81, 8, 19, 73)], 155, 101)


@pytest.mark.parametrize('bad', [None, 'low', 'high', 'too_large', 'thin', 'weak', 'wrong_colour'])
def test_a_large_lower_cloud_is_not_a_substitute_for_the_blue_fringe(bad):
    a = _pasture()
    color = (84, 101, 144) if bad != 'wrong_colour' else (135, 101, 85)
    if bad != 'low':
        width = 145 if bad == 'too_large' else 74
        h = 12 if bad == 'thin' else 40
        a[360:360+h, 540:540+width] = color
    fringe = [(37, 64, 21, 13, 75 if bad == 'weak' else 156)]
    assert violet.lower_shadow(a, (621, 309), [] if bad == 'high' else fringe, 87, 65) == (bad is None)


def _edge(i, bad=None):
    a = _pasture()
    if bad != 'own':
        cv2.ellipse(a, (291-81*i, 318-3*i), (12, 12), 0, 0, 360, (247, 179, 112), -1)
    if bad != 'right':
        cv2.ellipse(a, (495-40*i, 270+13*i), (7, 7), 0, 0, 360, (247, 179, 112), -1)
    # The pickup effect is still on the adjacent third ram.
    cv2.ellipse(a, (563-22*i, 267+11*i), (6, 6), 0, 0, 360, (247, 179, 112), -1)
    hits = [cloud.Cloud(237-80*i, 395-4*i, 17, .71 if bad == 'weak' else .74)]
    if bad != 'companion':
        hits.append(cloud.Cloud(472-47*i, 316+12*i, 24, .87))
    if bad == 'duplicate':
        hits.append(cloud.Cloud(179, 393, 17, .83))
    return a, hits


@pytest.mark.parametrize('bad', [
    None, 'own', 'right', 'companion', 'weak', 'duplicate', 'earlier', 'reset', 'stale', 'freeze',
    'other', 'shape', 'jp', 'gap', 'unrelated',
])
def test_only_the_two_marked_motion_tracks_can_veto_the_repeated_tap(monkeypatch, bad):
    agent = storm.BetweenStars()
    first, a = _edge(0, 'own' if bad == 'earlier' else None)
    second, b = _edge(1, bad)
    if bad == 'jp':
        monkeypatch.setattr(storm, 'game_lang', lambda: 'jp')
    if bad == 'shape':
        second = second[:500]
    if bad == 'freeze':
        first, a = second, b
    if bad == 'unrelated':
        b[-1] = cloud.Cloud(434, 316, 24, .87)
        a[-1] = cloud.Cloud(457, 316, 24, .87)
    assert agent.observe(first, a, 1., None, False) is None
    if bad == 'reset':
        agent.reset()
    if bad == 'gap':
        assert agent.observe(_pasture(), [], 1.16, None, False) is None
    tap = (647, 321) if bad == 'other' else (124, 388)
    assert agent.observe(second, b, 2. if bad == 'stale' else 1.382, tap, False) == (tap if bad else None)
