"""Reproduce the two unmarked sheep crossing the line between straw and grass on PL20403."""
import cv2
import numpy as np
import pytest

from tasks.explore.minigames import cloud_open_pair as pair


def _pasture(x, other, bad=None):
    a = np.full((720, 1280, 3), (53, 65, 36), np.uint8)
    if bad == 'straw':
        a[300:590] = (195, 146, 77)
    cv2.ellipse(a, (x, 346), (71, 51), 0, 0, 360, (221, 202, 189), -1)
    if bad != 'ribbon':
        a[372:396, x+8:x+16] = (82, 91, 135)
    if bad != 'shadow':
        a[344:366, other-48:other+48] = (86, 87, 124)
    cv2.ellipse(a, (other, 318 if bad != 'level' else 346), (51, 32), 0, 0, 360, (211, 192, 178), -1)
    if bad == 'star':
        for u in (x, other):
            cv2.circle(a, (u, 272), 10, (252, 182, 91), -1)
    if bad == 'ambiguous':
        cv2.ellipse(a, (350, 346), (71, 51), 0, 0, 360, (221, 202, 189), -1)
        a[372:396, 358:366] = (82, 91, 135)
    return a


@pytest.mark.parametrize('bad', [
    None, 'shape', 'ribbon', 'shadow', 'level', 'ambiguous', 'star', 'unconfirmed', 'opposite', 'stationary',
    'late', 'jp', 'turn', 'near_tap', 'away_tap',
])
def test_only_the_two_different_profiles_with_parallel_motion_get_a_second_chance(monkeypatch, bad):
    monkeypatch.setattr(pair, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    search = pair.OpeningPair()
    initial = _pasture(735, 925, bad)
    if bad == 'shape':
        initial = initial[:510]
    original = (708, 346) if bad == 'near_tap' else (212, 333) if bad == 'away_tap' else None
    assert search.observe(initial, 10., original, True) == original
    x = {'opposite': 768, 'stationary': 735}.get(bad, 675)
    y = 925 if bad == 'turn' else 885
    tap = search.observe(_pasture(x, y, 'straw'), 11.6 if bad == 'late' else 10.5, None, bad == 'unconfirmed')
    if bad not in (None, 'near_tap', 'away_tap'):
        assert tap is None
        return
    if bad == 'near_tap':
        assert tap == pytest.approx((846, 318), abs=4.)
    else:
        assert tap == pytest.approx((616, 346), abs=4.)
        assert search.observe(_pasture(615, 845), 11., None, False) == pytest.approx((806, 318), abs=4.)
    assert search.observe(_pasture(555, 805), 11.5, None, False) is None


@pytest.mark.parametrize('bad', [
    None, 'jp', 'other', 'pause', 'popup', 'unknown', 'slow', 'score', 'star', 'countdown', 'unconfirmed',
])
def test_opening_reacquires_the_pair_across_a_change_of_light(monkeypatch, bad):
    from tasks.explore.minigames import count_cloud as cloud
    from tasks.explore.minigames.data import minigame_spec
    from tests.explore.test_minigame_count_cloud import _rail

    ui = _rail(monkeypatch, [], score='11' if bad == 'score' else '00',
               wave='?' if bad == 'unknown' else '第1/4波')
    monkeypatch.setattr(cloud, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    monkeypatch.setattr(cloud, 'cloud_targets', lambda *args, **kw: [])

    def observe(*args, **kw):
        if bad == 'slow':
            ui.now += .35
        return 0

    def frames(**kw):
        for i in range(2):
            ui.now += .5
            ui.page = 'running'
            if i == 1 and bad in ('popup', 'pause', 'countdown'):
                ui.page = bad
            if bad == 'unconfirmed' and i:
                break
            ui.device.image = _pasture(735 - 60*i, 925 - 40*i,
                                       'straw' if i else 'star' if bad == 'star' else None)
            yield
        ui.page = 'world'
        yield

    ui.loop = frames
    monkeypatch.setattr(cloud, '_sunlit_taps', observe)
    spec = minigame_spec(20405 if bad == 'other' else 20403)
    result = cloud._count(ui, spec, 4, 11, 32)
    if bad:
        ui.device.click.assert_not_called()
    else:
        assert result == (1, 0, 1)
        ui.device.click.assert_called_once()


def _rainbow(x, bad=None):
    a = np.full((720, 1280, 3), (57, 57, 34), np.uint8)
    if bad != 'green':
        cv2.ellipse(a, (x, 293), (29, 13), 0, 0, 360, (83, 169, 97), -1)
    if bad != 'blue':
        cv2.ellipse(a, (x, 268), (45, 22), 0, 0, 360, (65, 123, 194), -1)
    if bad == 'double':
        cv2.ellipse(a, (x + 163, 268), (45, 22), 0, 0, 360, (65, 123, 194), -1)
        cv2.ellipse(a, (x + 163, 293), (29, 13), 0, 0, 360, (83, 169, 97), -1)
    if bad != 'missing':
        cx = x + {'right': 90, 'outside': 170}.get(bad, 0)
        cv2.ellipse(a, (cx, 546), (41, 32), 0, 0, 360, (219, 219, 205), -1)
    if bad == 'star':
        cv2.circle(a, (x, 492), 10, (255, 170, 80), -1)
    if bad == 'neighbour':
        cv2.ellipse(a, (x - 116, 546), (41, 32), 0, 0, 360, (219, 219, 205), -1)
    return a


@pytest.mark.parametrize('bad', [
    None, 'shape', 'green', 'blue', 'double', 'missing', 'outside', 'right', 'star', 'neighbour', 'age', 'jp',
    'stationary', 'reset', 'blocked', 'late', 'tap', 'first_star', 'decoy',
])
def test_lead_the_landed_ram_only_under_a_moving_rainbow(monkeypatch, bad):
    from tasks.explore.minigames import count_cloud as cloud

    monkeypatch.setattr(pair, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    search = pair.OpeningPair()
    initial = _rainbow(690, 'star' if bad == 'first_star' else None)
    assert search.observe(initial, 10., None, True, first=True) is None
    if bad == 'reset':
        search.reset()
    if bad == 'decoy':
        monkeypatch.setattr(cloud, '_crowded', lambda _, target, point: point[0] < target.x - 20)
    after = _rainbow(690 if bad == 'stationary' else 630, bad)
    if bad == 'shape':
        after = after[:500]
    original = (280, 318) if bad == 'tap' else None
    point = search.observe(after, 11.4 if bad == 'age' else 10.5, original, bad == 'blocked', first=bad != 'late')
    if bad is None:
        assert point == pytest.approx((571, 546), abs=3.)
    else:
        assert point == original


@pytest.mark.parametrize('case', [None, 'second', 'point', 'slow', 'pause', 'unread', 'jp', 'other'])
def test_lone_ram_only_before_the_first_point_with_live_wave_confirmation(monkeypatch, case):
    from tasks.explore.minigames import count_cloud as cloud
    from tasks.explore.minigames.data import minigame_spec
    from tests.explore.test_minigame_count_cloud import _rail

    wave = {'second': '第2/4波', 'unread': '?'}.get(case, '第1/4波')
    ui = _rail(monkeypatch, [], score='01' if case == 'point' else '00', wave=wave)
    monkeypatch.setattr(cloud, 'game_lang', lambda: 'jp' if case == 'jp' else 'cn')

    def find(*a, **kw):
        if case == 'slow':
            ui.now += .35
        return []

    def frames(**kw):
        for i in range(2):
            ui.now += .5
            ui.page = 'pause' if case == 'pause' and i else 'running'
            ui.device.image = _rainbow(690 - 60*i)
            yield
        ui.page = 'world'
        yield

    ui.loop = frames
    monkeypatch.setattr(cloud, 'cloud_targets', find)
    spec = minigame_spec(20405 if case == 'other' else 20403)
    cloud._count(ui, spec, 4, 11, 32)
    assert ui.device.click.call_count == int(case is None)


@pytest.mark.parametrize('bad', [
    None, 'band', 'strip', 'far', 'bright', 'one', 'opposite', 'ambiguous', 'star', 'unconfirmed', 'stale',
])
def test_split_lightning_shadow_needs_an_independent_lower_cloud_and_two_moving_views(bad):
    def sunset(x, y):
        image = _pasture(x, y, 'shadow')
        image[346:361, y-50:y-24] = (85, 89, 134)
        if bad != 'one':
            image[346:361, y+5:y+46] = (85, 89, 134)
        if bad != 'strip':
            width = 32 if bad == 'far' else 79
            image[366:410, y-width:y+width] = (157, 145, 182) if bad == 'bright' else (85, 89, 134)
        if bad == 'band':
            image[372:396, x+8:x+16] = (221, 202, 189)
        if bad == 'ambiguous':
            image[:, 215:395] = image[:, x-90:x+90]
        if bad == 'star':
            cv2.circle(image, (y, 272), 10, (252, 182, 91), -1)
        return image

    pair_seen = pair.OpeningPair()
    initial = sunset(595, 834)
    assert pair_seen.observe(initial, 10., (541, 333), False) == (541, 333)
    frame = sunset(536, 874 if bad == 'opposite' else 776)
    result = pair_seen.observe(frame, 11.6 if bad == 'stale' else 10.77, None, bad == 'unconfirmed')
    if bad:
        assert result is None
    else:
        assert result == pytest.approx((739, 318), abs=4.)
        assert pair_seen.observe(sunset(476, 722), 11.48, None, False) is None
