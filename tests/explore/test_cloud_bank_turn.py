"""Reproduce the two red crosses on the 14:38 PL20406 camera turn."""
import cv2
import numpy as np
import pytest

from tasks.explore.minigames import cloud_bank_turn as bank, count_cloud as cloud
from tasks.explore.minigames.data import minigame_spec
from tests.explore.test_minigame_count_cloud import _rail


def _pasture():
    return np.full((720, 1280, 3), (68, 87, 52), np.uint8)


def _edge(left=0, width=193):
    image = _pasture()
    if width == 193:
        # The near profile has a separate tail to the left of the
        # larger body. Its centre of mass was x104 in the recording.
        cv2.ellipse(image, (116, 445), (76, 48), 0, 0, 360, (204, 183, 178), -1)
        cv2.ellipse(image, (36, 459), (36, 24), 0, 0, 360, (204, 183, 178), -1)
    else:
        cv2.ellipse(image, (left + width//2, 447), (width//2, 48), 0, 0, 360, (204, 183, 178), -1)
    cv2.circle(image, (left + width - 32, 427), 16, (52, 48, 47), -1)
    return image


def _bend(left=386):
    image = _pasture()
    cv2.ellipse(image, (left + 27, 426), (27, 30), 0, 0, 360, (194, 177, 175), -1)
    return image


@pytest.mark.parametrize('point', [(77, 459), (376, 435)])
@pytest.mark.parametrize('dx,dy', [(0, 0), (-3, -3), (-3, 3), (3, -3), (3, 3)])
def test_left_lead_from_the_swapped_body_or_off_the_small_curl(point, dx, dy):
    image = _edge() if point[0] == 77 else _bend()
    before = image.copy()
    hit = cloud.Cloud(101, 456, 29, .839) if point[0] == 77 else cloud.Cloud(408, 435, 16, .78)
    assert bank.unsafe_bank_turn(image, hit, (-104., 24.), (point[0]+dx, point[1]+dy))
    assert np.array_equal(image, before)


@pytest.mark.parametrize('width,point', [
    (120, (105, 449)), (133, (87, 426)), (91, (65, 426)), (112, (104, 448)),
])
def test_shorter_profiles_from_earlier_visits_to_the_same_course_remain_available(width, point):
    # The 11:28 and 12:14 passes both scored during this last turn.
    hit = cloud.Cloud(point[0]+18, point[1], 24, .81)
    assert not bank.unsafe_bank_turn(_edge(width=width), hit, (-48., 0.), point)


@pytest.mark.parametrize('case', [
    'jp', 'forward', 'slow', 'inside', 'separate', 'short', 'bare', 'copy', 'upper', 'invalid', 'noise',
])
def test_an_unrelated_fleece_or_a_short_correction_is_not_the_turn(monkeypatch, case):
    image = _bend()
    point = (376, 435)
    hit = cloud.Cloud(408, 435, 16, .8)
    speed = (-145., 0.)
    if case == 'jp':
        monkeypatch.setattr(bank, 'game_lang', lambda: 'jp')
    if case == 'forward':
        speed = 42., 0.
    if case == 'slow':
        point = 403, 435
    if case == 'inside':
        image = _bend(367)
    if case == 'separate':
        hit = hit._replace(y=392)
    if case == 'short':
        image = image[:-3]
    if case == 'bare':
        image = _pasture()
    if case == 'copy':
        image = image.astype(float)
    if case == 'upper':
        image = np.roll(image, -100, axis=0)
        hit, point = hit._replace(y=335), (376, 335)
    if case == 'invalid':
        image = None
    if case == 'noise':
        image[360:520, 325:501] = 170
    assert not bank.unsafe_bank_turn(image, hit, speed, point)


@pytest.mark.parametrize('edge', [False, True])
@pytest.mark.parametrize('case', [None, 'other', 'independent', 'late', 'star'])
def test_veto_does_not_consume_a_tap_or_bypass_an_existing_guard(monkeypatch, edge, case):
    tracker = cloud.CloudTracker()
    tracker.riverbank = tracker.distant = True
    tracker.bank_turn = case != 'other'
    source = cloud.Cloud(143, 433, 22, .78) if edge else cloud.Cloud(482, 435, 16, .78)
    hit = cloud.Cloud(101, 456, 29, .84) if edge else cloud.Cloud(408, 435, 16, .84)
    intact = cloud.Cloud(706, 345, 21, .76)
    first, second = [source], [hit]
    if case in ('independent', 'late', 'star'):
        first.append(intact)
        second.append(intact)
    image = _edge() if edge else _bend()
    monkeypatch.setattr(cloud, '_crowded', lambda *_: False)
    monkeypatch.setattr(cloud, '_bank_star', lambda _, h: case == 'star' and h is intact)
    assert tracker.pick(first, 1., 32, image=image) is None
    point = tracker.pick(second, 1.5, 32, image=image, observe_only=case == 'late')
    if case == 'other':
        assert point is not None
        assert tracker.tracks[0].attempts == 1
    else:
        assert point == ((706, 345) if case == 'independent' else None)
        assert tracker.tracks[0].attempts == 0 and tracker.tracks[0].tapped_at is None


@pytest.mark.parametrize('case', [
    'earlier', 'fourth', 'other', '20403', 'dusk', 'sunny', 'jp', 'tolerance', 'total', None,
])
def test_only_the_cn_20406_final_wave_uses_the_turn_veto(monkeypatch, case):
    from tasks.explore.minigames import cloud_dusk, cloud_sunlit

    pid = {'other': 20404, '20403': 20403}.get(case, 20406)
    total = 4 if case in ('total', '20403') else 5
    wave = {'earlier': 2, 'fourth': 4}.get(case, total)
    ui = _rail(monkeypatch, ['running'] * 3 + ['world'], wave=f'第{wave}/{total}波')
    monkeypatch.setattr(cloud, 'game_lang', lambda: 'jp' if case == 'jp' else 'cn')
    monkeypatch.setattr(cloud_sunlit, 'sunlit_field', lambda _: case == 'sunny')
    monkeypatch.setattr(cloud_dusk, 'dusk_field', lambda _: case == 'dusk')
    monkeypatch.setattr(cloud, '_sunlit_taps', lambda *args: 0)
    monkeypatch.setattr(cloud, 'cloud_targets', lambda *a, **k: [])
    seen = []

    def pick(self, *args, **kw):
        seen.append(self.bank_turn)

    monkeypatch.setattr(cloud.CloudTracker, 'pick', pick)
    cloud._count(ui, minigame_spec(pid), total, 21, 31 if case == 'tolerance' else 32)
    assert seen == ([] if case == 'sunny' else [case is None] * 3)
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('case', ['edge', 'bend', 'earlier_score', 'short_profile'])
def test_final_wave_counter_preserves_the_two_historical_opportunities(monkeypatch, case):
    from tasks.explore.minigames import cloud_dusk, cloud_sunlit

    ui = _rail(monkeypatch, [], score='16', wave='第5/5波')
    monkeypatch.setattr(cloud_sunlit, 'sunlit_field', lambda _: False)
    monkeypatch.setattr(cloud_dusk, 'dusk_field', lambda _: False)
    monkeypatch.setattr(cloud, '_crowded', lambda *_: False)
    monkeypatch.setattr(cloud, '_bank_star', lambda *_: False)
    monkeypatch.setattr(cloud, 'cloud_targets', lambda *a, **kw: [ui.hit])
    old, new, width = {
        'edge': ((143, 433), (101, 456), 193),
        'bend': ((482, 435), (408, 435), 55),
        'earlier_score': ((87, 449), (96, 449), 120),
        'short_profile': ((68, 426), (78, 426), 133),
    }[case]

    def frames(**kw):
        for i, (x, y) in enumerate((old, new)):
            ui.now += .5
            ui.page = 'running'
            ui.hit = cloud.Cloud(x, y, 22, .84)
            ui.device.image = _bend() if case == 'bend' else _edge(width=width)
            ui.device.image[160:200, 300:340] = 50 + 25*i
            yield
        ui.page = 'world'
        yield

    ui.loop = frames
    wave, score, taps = cloud._count(ui, minigame_spec(20406), 5, 21, 32)
    assert (wave, score) == (5, 16)
    assert taps == ui.device.click.call_count == int(case in ('earlier_score', 'short_profile'))
