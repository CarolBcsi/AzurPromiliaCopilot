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


def _shade(state):
    """Synthetic 219° view with a short turn and a diagonally folded leaf."""
    image = _leaves('airborne')
    if state == 'turn':
        shape = ((25, 59, 50), (60, 67, 87), (65, 75, 21), (72, 90, 24))
        y, x, height = 404, 589, 65
    elif state == 'fold':
        shape = ((14, 38, 28), (32, 63, 50), (59, 79, 26), (69, 83, 19))
        y, x, height = 397, 599, 54
    if state in ('turn', 'fold'):
        image[373:493, 548:732] = 12
        for rows, (left, right, width) in zip(np.array_split(np.arange(height), 4), shape):
            for row, mid in zip(rows, np.linspace(left, right, len(rows))):
                start = x + round(mid) - width // 2
                colour = (129, 188, 64) if row < (26 if state == 'turn' else 4) else (112, 154, 63)
                image[y + row, start:start + width] = colour
    for (cx, cy), upper in [((638, 159), True), ((834, 389), False)]:
        cv2.ellipse(image, (cx, cy + 4), (4, 20) if upper else (2, 14), 0, 0, 360, (83, 217, 104), -1)
        cv2.ellipse(image, (cx, cy - (18 if upper else 12)), (11, 5) if upper else (8, 3),
                    0, 0, 360, (245, 255, 242), -1)
    return image


@pytest.mark.parametrize('bad', [
    None, 'angle', 'no_angle', 'position', 'late', 'early', 'stamp', 'missing', 'blank', 'no_light',
    'duplicate', 'extra_light', 'first_fold', 'last_fold', 'wrong_size', 'different_light',
])
def test_spread_over_a_single_turn_requires_two_independent_spreads_and_two_lights(bad):
    from types import SimpleNamespace

    from tasks.explore.minigames.chick_ascent import landed_on_ledge, spread_above_ledge

    fix = SimpleNamespace(position=(161.2, -475.31), camera=219.6)
    middle = SimpleNamespace(position=fix.position, camera={'angle': 211., 'no_angle': None}.get(bad, 219.))
    if bad == 'position':
        middle.position = (161., -475.31)
    before = _shade('fold' if bad == 'first_fold' else 'spread')
    before[416:421, 565:583] = 50
    turn = _shade('turn')
    after = _shade('fold' if bad == 'last_fold' else 'spread')
    assert air_state(turn) is None
    assert air_state(turn, include_turn=True) == 'turning'
    if bad == 'blank':
        turn[373:493, 548:732] = 12
    if bad == 'no_light':
        turn[347:417, 790:891] = 12
    if bad == 'extra_light':
        _seed(turn, 858, 387, False)
    if bad == 'different_light':
        turn[97:220, 580:702] = np.roll(turn[97:220, 580:702], 8, axis=1)
    if bad == 'duplicate':
        after = before.copy()
    if bad == 'wrong_size':
        turn = turn[:-1]
    history = [(fix, before, 0.), (middle, turn, -.1 if bad == 'stamp' else .2),
               (fix, after, {'late': 1.8, 'early': .3}.get(bad, 1.04))]
    result = spread_above_ledge(history[1:] if bad == 'missing' else history)
    assert (result is not None) == (bad is None)
    if result:
        folded = _shade('fold')
        landed = folded.copy()
        landed[416:422, 565:583] = 50
        assert landed_on_ledge(result, fix, fix, folded, landed)
        landed[347:417, 790:891] = 12
        assert not landed_on_ledge(result, fix, fix, folded, landed)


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


def _oblique(air, high, side, *, mirrored=False):
    image = _leaves('airborne') if air else np.full((720, 1280, 3), 12, np.uint8)
    if not air:
        # 12:35:15.527 and 12:35:17.190: a narrow fold pointing down to
        # the right. The four horizontal quarters have unequal coverage.
        slopes = ((18, 44, 30), (39, 43, 36), (46, 65, 22), (57, 67, 30))
        for rows, (left, right, width) in zip(np.array_split(np.arange(66), 4), slopes):
            for row, x in zip(rows, np.linspace(left, right, len(rows))):
                x = 605 + round(85 - x if mirrored else x) - width // 2
                image[398 + row, x:x + width] = (126, 184, 69) if row < 17 else (112, 155, 65)
    _seed(image, *high, True)
    _seed(image, *side, False)
    return image


@pytest.mark.parametrize('bad', [
    None, 'same_air', 'same_ground', 'high_only', 'side_only', 'split', 'overlap',
    'raised', 'mirrored', 'spinning', 'jump', 'wrong_view', 'missing', 'old_air',
])
def test_10105_oblique_ledge_needs_the_fold_and_both_lights_in_each_pair(bad):
    from types import SimpleNamespace

    from tasks.explore.minigames.chick_ascent import landed_on_ledge, ledge_view

    def fix(camera):
        return SimpleNamespace(position=(161.32, -475.31), camera=camera)

    first = _oblique(True, (660, 172), (879, 406))
    spread = _oblique(True, (657, 171), (878, 404))
    folded = _oblique(False, (667, 169), (886, 406), mirrored=bad == 'mirrored')
    landed = _oblique(False, (669, 170), (886, 405))
    first[410:415, 580:600] = 52
    folded[412:417, 580:600] = 52
    if bad == 'same_air':
        first = spread.copy()
    if bad == 'same_ground':
        landed = folded.copy()
    if bad == 'high_only':
        first[356:451, 830:935] = 12
    if bad == 'side_only':
        landed[118:224, 612:720] = 12
    if bad == 'split':
        landed = _oblique(False, (656, 171), (890, 405))
    if bad == 'overlap':
        _seed(landed, 636, 183, True)
    if bad == 'raised':
        landed = _oblique(False, (669, 181), (886, 416))
    if bad == 'missing':
        folded = None
    if bad == 'old_air':
        spread = _scene('airborne')
    takeoff = ledge_view(fix(211.5), fix(201.7 if bad == 'wrong_view' else 211.7), first, spread)
    if bad in ('same_air', 'high_only', 'wrong_view', 'old_air'):
        assert takeoff is None
        return
    assert takeoff is not None
    final = fix(218. if bad == 'spinning' else 216.7)
    if bad == 'jump':
        final.position = (161.71, -475.31)
    assert landed_on_ledge(takeoff, fix(211.6), final, folded, landed) is (bad is None)


def _left_fold(high, side, *, mirrored=False):
    image = np.full((720, 1280, 3), 12, np.uint8)
    # 16:53:19–20. The mass shifts right by 19–22 px from top to
    # bottom. A spinning leaf passed through the centre one second earlier.
    for band, (left, right, width) in enumerate(((15, 41, 30), (23, 41, 42), (31, 57, 25), (39, 57, 24))):
        for offset, mid in enumerate(np.linspace(left, right, 16)):
            row = band*16 + offset
            x = 611 + round(71-mid if mirrored else mid) - width//2
            image[396+row, x:x+width] = (126, 184, 69) if row < 19 else (112, 155, 65)
    _seed(image, *high, True)
    _seed(image, *side, False)
    return image


@pytest.mark.parametrize('bad', [
    None, 'left_air', 'left_fold', 'missing', 'single', 'early', 'spinning', 'jump', 'same', 'drift',
    'other_angle', 'wrong_side', 'moved', 'unrelated', 'mixed', 'wrong_height', 'no_shift',
])
def test_10105_1653_relaunch_only_on_the_stationary_two_light_pair(bad):
    from types import SimpleNamespace

    from tasks.explore.minigames.chick_ascent import landed_on_ledge, ledge_view

    def fix(camera):
        return SimpleNamespace(position=(161.17, -475.27), camera=camera)

    before = _oblique(True, (617, 168), (811, 396))
    spread = _oblique(True, (616, 162), (810, 390))
    first = _left_fold((624, 165), (815, 387), mirrored=bad == 'spinning')
    second = _left_fold((624, 164), (816, 390))
    before[416:431, 570:590] = 50
    first[418:428, 580:600] = 49
    if bad == 'left_air':
        before[108:215, 566:666] = 12
    if bad == 'left_fold':
        first[352:430, 772:855] = 12
    if bad == 'missing':
        first = None
    if bad == 'single':
        first = spread
    if bad == 'early':
        first = _oblique(False, (669, 170), (886, 405))
    if bad == 'same':
        second = first.copy()
    if bad == 'other_angle':
        second = _scene('grounded')
    if bad == 'wrong_side':
        second = _left_fold((624, 164), (809, 390))
    if bad == 'moved':
        second = _left_fold((626, 163), (818, 389))
        second[476:535, 585:695] = 49
        second[483:527, 603:687] = 78
    if bad == 'unrelated':
        _seed(first, 788, 402, False)
    if bad == 'mixed':
        before = _scene('airborne')
    if bad == 'wrong_height':
        second = _left_fold((624, 171), (816, 397))
    if bad == 'no_shift':
        before = _oblique(True, (624, 165), (815, 390))
        before[416:431, 570:590] = 50
        spread = _oblique(True, (624, 165), (815, 390))
    takeoff = ledge_view(fix(225.6), fix(224.6), before, spread)
    if bad in ('left_air', 'mixed'):
        assert takeoff is None
        return
    assert takeoff is not None
    final = fix(227. if bad == 'drift' else 224.8)
    if bad == 'jump':
        final.position = (161.58, -475.28)
    assert landed_on_ledge(takeoff, fix(223.6), final, first, second) is (bad is None)
