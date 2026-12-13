"""Colour and row boundaries for the moving flock, independent of the tracking logic."""
import cv2
import numpy as np
import pytest

from tasks.explore.minigames.count_cloud import Cloud, CloudTracker, _already_counted, _wool_mask


@pytest.mark.parametrize('overhead, daylight, first', [(True, False, 93), (False, False, 150), (False, True, 223)])
def test_fleece_mask_preserves_pixel_coordinates_and_exact_colour_thresholds(overhead, daylight, first):
    rng = np.random.default_rng(42)
    frame = rng.integers(0, 256, (720, 1280, 3), dtype=np.uint8)
    frame[:, :6] = [
        (176, 172, 182), (209, 190, 181), (178, 150, 119),
        (126, 126, 140), (111, 121, 119), (255, 0, 0),
    ]
    mask = _wool_mask(*cv2.split(frame), overhead=overhead, daylight=daylight)
    assert mask.dtype == np.uint8 and mask.shape == (720, 1280)
    assert not mask[:first].any() and not mask[573:].any()
    assert mask[first, 0] == mask[572, 1] == 1
    assert bool(mask[300, 2]) == daylight
    assert mask[350, 3] == 1 and not mask[350, 4:6].any()

    r, g, b = np.moveaxis(frame[first:573].astype(np.int16), 2, 0)
    warm = ((b >= 130) & (g >= 140) & (r - g >= 11) & (r - g <= 38) & (g - b <= 20)
            & (b - g < 10) & (r - g + 1 >= g - b))
    cool = ((b >= 140) & (g >= 126) & (r >= 126) & (r - g <= 22) & (g - r <= 6)
            & (g - b <= 8) & (b - g <= 22) & (b - r <= 22))
    bright = ((r >= 178) & (g >= 150) & (b >= 115) & (r - g >= 6) & (r - g <= 36)
              & (g - b >= 8) & (g - b <= 39) & (r - b <= 59))
    assert np.array_equal(mask[first:573], warm | cool | (daylight & bright))


@pytest.mark.parametrize('bad', [
    None, 'star', 'overlap', 'bright', 'partial', 'no_background', 'not_sunlit', 'clipped',
])
@pytest.mark.parametrize('texture', ['straw', 'fleece'])
def test_sunlit_only_excludes_verified_local_textures_and_preserves_a_second_star(bad, texture):
    frame = np.zeros((720, 1280, 3), np.uint8)
    target = Cloud(600, 351, 22, .89)
    backdrop, centre = ((186, 139, 76), (214, 166, 86)) if texture == 'straw' else (
        (238, 224, 207), (227, 199, 160))
    x, y = 546 if bad == 'clipped' else 575, 313
    if bad != 'no_background':
        frame[y-4:y+16, x-4:x+16] = backdrop
    frame[y:y+12, x:x+12] = centre
    if bad == 'star':
        frame[y:y+12, x:x+12] = (245, 196, 139)
    if bad == 'bright':
        frame[y:y+5, x:x+12] = (245, 196, 139)
    if bad == 'partial':
        frame[y+6:y+12, x:x+12] = backdrop
        frame[y:y+6, x+6:x+12] = backdrop
    if bad == 'overlap':
        frame[320:338, 611:628] = (248, 179, 120)
    assert _already_counted(frame, target)
    assert _already_counted(frame, target, sunlit=bad != 'not_sunlit') == (bad is not None)


@pytest.mark.parametrize('case', ['clear', 'star_now', 'star_before', 'bank_star', 'decoy', 'dusk', 'jp', 'other'])
def test_sunlit_riverbank_retains_both_frames_and_all_independent_vetoes(monkeypatch, case):
    from tasks.explore.minigames import count_cloud as cloud

    tr = CloudTracker()
    tr.riverbank = case != 'other'
    monkeypatch.setattr(cloud, 'game_lang', lambda: 'jp' if case == 'jp' else 'cn')
    monkeypatch.setattr(cloud, '_bank_star', lambda *_: case == 'bank_star')
    monkeypatch.setattr(cloud, '_crowded', lambda *_: case == 'decoy')
    for i, blocked in enumerate(('star_before', 'star_now')):
        frame = np.full((720, 1280, 3), (112, 90, 75) if case == 'dusk' else (186, 139, 76), np.uint8)
        frame[311:323, 580:592] = (246, 194, 136) if case == blocked else (214, 166, 86)
        point = tr.pick([Cloud(600 + i, 351, 22, .89)], 1 + .4 * i, 32, image=frame)
        assert bool(point) == (i == 1 and case == 'clear')
