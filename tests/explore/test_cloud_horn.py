"""PL20403 starts in bright grass. A dark horn may be visible before any star has been earned."""
import numpy as np
import pytest

from tasks.explore.minigames import cloud_horn, cloud_sunlit, count_cloud as cloud
from tasks.explore.minigames.data import minigame_spec
from tests.explore.test_minigame_count_cloud import _rail


@pytest.fixture(autouse=True)
def cn(monkeypatch):
    monkeypatch.setattr(cloud, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(cloud_horn, 'game_lang', lambda: 'cn')


def _pasture(hit, bad=None):
    x, y = hit[:2]
    ground = (64, 87, 48) if bad == 'dusk' else (196, 143, 69)
    image = np.full((720, 1280, 3), ground, np.uint8)
    if bad != 'no_wool':
        image[y-48:y+48, x-48:x+48] = (220, 202, 185)
    if bad != 'no_ribbon':
        image[y+24:y+44, x+8:x+14] = (90, 95, 155)
    if bad == 'crowded':
        image[y+6:y+22, x+5:x+19] = (33, 54, 72)
    left = x - 53 if bad != 'wrong_side' else x + 24
    top = y - 45
    if bad == 'clipped':
        left = x - 58
    colour = (223, 195, 154)
    image[top:top+20, left+4:left+12] = colour
    image[top+8:top+10, left:left+16] = colour
    if bad == 'bright_component':
        image[top+12:top+20, left+4:left+12] = (242, 205, 159)
    if bad == 'rim':
        image[top-2:top, left:left+12] = (251, 222, 164)
    if bad in ('star', 'tiny', 'fragment'):
        width = {'star': 16, 'tiny': 5, 'fragment': 1}[bad]
        image[y-54:y-54+width, x+10:x+10+width] = (248, 179, 120)
    if bad == 'other_block':
        image[y-48:y-30, x+18:x+36] = colour
    return image


@pytest.mark.parametrize('bad', [
    'dusk', 'no_wool', 'no_ribbon', 'wrong_side', 'clipped', 'bright_component', 'rim', 'star', 'tiny',
    'fragment', 'other_block', 'nearby', 'bank_star', 'crowded', 'small', 'absent', 'jp', None,
])
def test_20403_horn_cannot_remove_a_partial_star_or_reclassify_another_hit(monkeypatch, bad):
    hit = cloud.Cloud(683, 357, 22 if bad == 'small' else 29, .88)
    frame = _pasture(hit, bad)
    reference = frame.copy()
    if bad == 'jp':
        monkeypatch.setattr(cloud_horn, 'game_lang', lambda: 'jp')
    if bad == 'crowded':
        monkeypatch.setattr(cloud, '_crowded', lambda *a: True)
    if bad == 'bank_star':
        monkeypatch.setattr(cloud, '_bank_star', lambda *a: True)
    hits = [] if bad == 'absent' else [hit]
    if bad == 'nearby':
        hits.append(cloud.Cloud(615, 340, 23, .95))
    assert cloud._already_counted(frame, hit)
    assert cloud._already_counted(frame, hit, horn_hits=hits) == bool(bad)
    assert np.array_equal(frame, reference)


@pytest.mark.parametrize('bad', ['first_star', 'second_star', 'late', 'fresh_gap', 'adjacent', 'no_first', None])
def test_20403_horn_still_needs_two_fresh_matches_and_the_normal_motion_limit(monkeypatch, bad):
    tracker = cloud.CloudTracker(dense=True)
    tracker.horn_check = True
    left = cloud.Cloud(683, 357, 29, .88)
    right = cloud.Cloud(600, 351, 39, .70)
    first = _pasture(left, 'tiny' if bad == 'first_star' else None)
    second = _pasture(right, 'fragment' if bad == 'second_star' else None)
    if bad != 'no_first':
        assert tracker.pick([left], 1., 32, image=first) is None
    hits = [right]
    if bad == 'adjacent':
        hits.append(cloud.Cloud(568, 330, 17, .75))
    point = tracker.pick(hits, 2.4 if bad == 'fresh_gap' else 1.847, 32, image=second, observe_only=bad == 'late')
    if bad is None:
        assert point == (568, 350)
    else:
        assert point is None


@pytest.mark.parametrize('case', [
    'later', 'jp', 'score', 'first_tap', 'wrong_total', 'unconfirmed', 'interrupted', 'other', None,
])
def test_20403_only_before_the_first_tap_and_score_on_a_confirmed_opening(monkeypatch, case):
    total = 5 if case in ('wrong_total', 'other') else 4
    spec = minigame_spec(20404 if case == 'other' else 20403)
    # Daylight on this board now belongs to the horn-and-fleece search. Keep
    # the older tracker reachable here so its opening flag stays covered.
    monkeypatch.setattr(cloud_sunlit, 'sunlit_field', lambda _: False)
    ui = _rail(monkeypatch, [], score='01' if case == 'score' else '00',
               wave=f'第{2 if case == "later" else 1}/{total}波')
    if case == 'jp':
        monkeypatch.setattr(cloud, 'game_lang', lambda: 'jp')
    seen = []
    real = cloud.CloudTracker.pick

    def pick(self, hits, now, tolerance, **kwargs):
        seen.append(self.horn_check)
        if case == 'first_tap' and ui.index == 1:
            return (400, 325)
        return real(self, hits, now, tolerance, **kwargs)

    def frames(**kw):
        for i, x in enumerate((790, 716, 683, 600)):
            ui.now += .847
            ui.page, ui.index = 'running', i
            ui.hit = cloud.Cloud(x, 355, 29, .87)
            ui.device.image = _pasture(ui.hit)
            yield
            if case == 'unconfirmed':
                break
            if case == 'interrupted':
                ui.page = 'other'
                yield
        ui.page = 'world'
        yield

    ui.loop = frames
    monkeypatch.setattr(cloud.CloudTracker, 'pick', pick)
    monkeypatch.setattr(cloud, 'cloud_targets', lambda *a, **k: [ui.hit] if ui.index >= 2 else [])
    monkeypatch.setattr(cloud, '_result_panel', lambda _: None)
    result = cloud._count(ui, spec, total, 11, 32)
    assert result[2] == ui.device.click.call_count == int(case in (None, 'first_tap'))
    assert seen == {
        None: [False, True, True, True], 'first_tap': [False, True, False, False],
        'interrupted': [False, True, True, True], 'unconfirmed': [False],
    }.get(case, [False] * 4)
