"""PL10105 spread / fold checks with synthetic silhouettes, independent of the action controller."""
import cv2
import numpy as np
import pytest

from tasks.explore.minigames.chick_airborne import air_state, same_height


def _leaves(state):
    image = np.full((720, 1280, 3), 12, np.uint8)
    y, x = np.mgrid[373:493, 548:732]
    region = image[373:493, 548:732]
    if state == 'airborne':
        # Frame 136: the spread leaves form one 102 x 38 region, with
        # about half the green surface reflectance above 170.
        shape = np.abs((x - 648) / 51.) ** 1.25 + np.abs((y - 426) / 21.) ** 1.25
        split = 428
    else:
        # Frame 143: a more upright, darker 78 x 48 silhouette.
        shape = np.abs((x - 644) / 37.) ** .86 + np.abs((y - 420) / 24.) ** .86
        split = 414
    region[(shape <= 1) & (y < split)] = (126, 184, 69)
    region[(shape <= 1) & (y >= split)] = (112, 155, 65)
    return image


def _seed(image, x, y, upper):
    cv2.ellipse(image, (x, y + 4), (5, 20) if upper else (3, 14), 0, 0, 360, (83, 217, 104), -1)
    cv2.ellipse(image, (x, y - (18 if upper else 12)), (11, 5) if upper else (8, 3),
                0, 0, 360, (245, 255, 242), -1)


def _scene(state, dx=0, dy=0, rx=0, ry=0):
    image = _leaves(state)
    _seed(image, (629 if state == 'airborne' else 643) + dx, 151 + dy, True)
    _seed(image, (844 if state == 'airborne' else 851) + rx, 396 + ry, False)
    return image


@pytest.mark.parametrize('state', ['airborne', 'grounded'])
@pytest.mark.parametrize('bad', [
    None, 'grass', 'edge', 'partial', 'folding', 'flat', 'brown', 'no_leaves', 'duplicate',
    'black', 'bright', 'tiny', 'float', 'grayscale', 'no_frame',
])
def test_leaf_state_needs_positive_shape_and_lighting_evidence(state, bad):
    image = _scene(state)
    if bad == 'grass':
        image[360:580, 540:740] = (120, 173, 69)
    if bad == 'edge':
        image = np.roll(image, 54, axis=1)
    if bad == 'partial':
        image[373:493, 628:732] = 12
    if bad == 'folding':
        image[373:493, 548:660] = 12
    if bad == 'flat':
        image[np.all(image == (126, 184, 69), axis=2)] = (112, 155, 65)
    if bad == 'brown':
        image = image[:, :, [1, 0, 2]]
    if bad == 'no_leaves':
        image[373:493, 548:732] = 12
    if bad == 'duplicate':
        image[379:433, 550:580] = (126, 184, 69)
    if bad == 'black':
        image[:] = 0
    if bad == 'bright':
        image[476:535, 585:695] = 185
    if bad == 'tiny':
        image = image[:320]
    if bad == 'float':
        image = image.astype(np.float32)
    if bad == 'grayscale':
        image = image[:, :, 0]
    if bad == 'no_frame':
        image = None
    assert air_state(image) == (None if bad else state)


@pytest.mark.parametrize('bad', [
    None, 'bob', 'still_air', 'both_down', 'reverse', 'middle', 'missing', 'upper_missing', 'right_missing',
    'no_white', 'no_green', 'noise', 'extra_light', 'lower_ground', 'high_shift', 'right_shift', 'opposite',
    'pan', 'separated', 'boundary',
])
def test_same_height_requires_two_independent_lights_and_a_real_fold(bad):
    old, new = _scene('airborne'), _scene('grounded')
    if bad == 'bob':
        old = _scene('airborne', dy=12, ry=6)
        new = _scene('grounded', dy=-4, ry=-6)
    if bad == 'still_air':
        new = old.copy()
    if bad == 'both_down':
        old = new.copy()
    if bad == 'reverse':
        old, new = new, old
    if bad == 'middle':
        new[373:493, 548:650] = 12
    if bad == 'missing':
        new = None
    if bad == 'upper_missing':
        new[97:208, 583:687] = 12
    if bad == 'right_missing':
        old[350:434, 798:902] = 12
    if bad == 'no_white':
        new[new.min(axis=2) > 200] = (83, 217, 104)
    if bad == 'no_green':
        new[350:434, 798:902] = 12
        cv2.ellipse(new, (851, 396), (6, 14), 0, 0, 360, (251, 251, 251), -1)
    if bad == 'noise':
        new[350:434, 798:902] = 230
    if bad == 'extra_light':
        _seed(new, 810, 396, False)
    if bad == 'lower_ground':
        new = _scene('grounded', dy=-48, ry=-35)
    if bad == 'high_shift':
        old = _scene('airborne', dy=14)
        new = _scene('grounded', dy=-8)
    if bad == 'right_shift':
        old = _scene('airborne', ry=6)
        new = _scene('grounded', ry=-12)
    if bad == 'opposite':
        new = _scene('grounded', dy=8, ry=-7)
    if bad == 'pan':
        new = _scene('grounded', dx=4, rx=4)
    if bad == 'separated':
        new = _scene('grounded', rx=-7)
    if bad == 'boundary':
        new = new[:, :-1]
    assert same_height(old, new) is (bad in (None, 'bob'))
