"""Reproduce the head measurements and timestamped release decisions of PL10220."""
import numpy as np
import pytest

from tasks.explore.minigames.totem import carrier, crossing_delay


def _sunlit():
    image = np.full((720, 1280, 3), 135, np.uint8)
    image[99:134, 829:849] = (244, 179, 105)
    # A pale wing connects to the head under the wider hue threshold.
    image[111:117, 849:865] = (226, 190, 160)
    image[144:213, 819:859] = (218, 147, 106)
    image[144:213, 819:830] = (61, 43, 42)
    return image


def test_sunlit_carrier_requires_a_shaded_wooden_figure_under_the_head():
    image = _sunlit()
    assert carrier(image) == pytest.approx((839, 116), abs=1.)
    image[144:213, 819:830] = (218, 147, 106)
    assert carrier(image) is None
    image[144:213, 819:859] = (138, 140, 141)
    assert carrier(image) is None


def test_dim_carrier_has_a_smaller_head_but_two_heads_are_ambiguous():
    image = np.full((720, 1280, 3), 135, np.uint8)
    image[108:137, 830:846] = (195, 160, 115)
    image[108:112, 830:846] = 135
    image[108:112, 836:841] = (195, 160, 115)
    image[151:225, 811:861] = (56, 38, 42)
    assert carrier(image) == pytest.approx((838, 124), abs=1.)
    image[:, 396:486] = image[:, 798:888]
    assert carrier(image) is None


@pytest.mark.parametrize('before, point, interval, expected', [
    ((810, 48), (840, 106), .393, .223),
    ((821, 59), (837, 124), .278, .223),
    ((811, 52), (839, 118), .370, .183),
    ((475, 62), (466, 144), .502, None),
    ((746, 71), (838, 143), .422, .020),
    ((762, 47), (836, 86), .443, .286),
    ((792, 45), (837, 124), .475, .076),
    ((821, 58), (831, 140), .526, None),
    ((737, 75), (837, 144), .460, None),
    ((481, 32), (459, 101), .382, .126),
])
def test_071702_release_windows(before, point, interval, expected):
    # The counter records all ten attempts. The three immediate releases
    # missed, and the final rightward pass overshot. Keep the six scoring arcs.
    lag = min(.40, .75 * interval) + (.63 if point[0] < 645 else .50)
    delay = crossing_delay((0., *before), (interval, *point), lag)
    if expected is None:
        assert delay is None
    else:
        assert delay == pytest.approx(expected, abs=.002)


def test_turn_at_almost_the_same_x_still_needs_consistent_vertical_travel():
    assert crossing_delay((0., 837, 66), (.34, 840, 118), .78) is not None
    assert crossing_delay((0., 837, 119), (.34, 840, 118), .78) is None
    assert crossing_delay((0., 837, 35), (.1, 840, 118), .78) is None
    assert crossing_delay((0., 460, 71), (.34, 840, 118), .78) is None
