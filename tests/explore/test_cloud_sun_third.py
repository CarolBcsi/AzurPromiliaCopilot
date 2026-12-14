"""PL20403 at 23:35 in daylight: 6 of 14 with 11 needed, and no tap in the fifteen screenshots of the third wave."""
import cv2
import numpy as np
import pytest

from tasks.explore.minigames import cloud_sun_third
from tasks.explore.minigames.cloud_sun_third import SunThird, _hosts
from tasks.explore.minigames.cloud_sunlit import sunlit_clouds
from tests.explore.test_cloud_sunlit import STRAW, _body, _star


class _Rail:
    """Screenshots .4 s apart of textured straw that the camera carries sideways with everything on it."""

    def __init__(self, monkeypatch, *, speed=60., ground=STRAW, lang='cn'):
        self.now = 100.
        self.speed = speed
        self.ground = ground
        rng = np.random.default_rng(7)
        self.texture = cv2.GaussianBlur(rng.integers(0, 40, (720, 2400), dtype=np.uint8), (0, 0), 4)
        monkeypatch.setattr(cloud_sun_third, 'game_lang', lambda: lang)
        monkeypatch.setattr(cloud_sun_third.time, 'monotonic', lambda: self.now + .05)

    def frame(self, draw):
        self.now += .4
        offset = round(self.speed * (self.now - 100.))
        frame = np.full((720, 1280, 3), self.ground, np.uint8) + self.texture[:, 800 - offset:2080 - offset, None] // 8
        draw(frame, offset)
        return frame

    def run(self, observer, draw, count, **options):
        return [observer.observe(self.frame(draw), self.now, options.pop('observe_only', False), **options)
                for _ in range(count)]


def _one(frame, offset):
    _body(frame, 300 + offset, 350, 22)


def test_star_is_a_clouds_own_only_above_its_head_and_close_beside_it():
    frame = np.full((720, 1280, 3), STRAW, np.uint8)
    _body(frame, 640, 360, 24)
    cloud, = sunlit_clouds(frame)
    # 23:35: 32–56px above the head point and 20–71px beside it on the cloud that had earned it.
    assert _hosts((cloud.x + 30, cloud.y - 40, 18, 18), cloud)
    # The top of a hay bale below the head, and a neighbour's star two and a half half-heights away.
    assert not _hosts((cloud.x - 40, cloud.y + 20, 12, 17), cloud)
    assert not _hosts((cloud.x - 2.5 * cloud.size, cloud.y - 30, 18, 18), cloud)


def test_cloud_is_tapped_on_its_third_sighting_at_the_pace_of_its_own_head(monkeypatch):
    rail = _Rail(monkeypatch)
    taps = rail.run(SunThird(), _one, 5)
    # Two sightings give one step of the head, and single steps scatter. Three, .6 s apart, give a pace.
    assert taps[0] == taps[1] == []
    sent = [(index, points) for index, points in enumerate(taps) if points]
    assert len(sent) == 1 and sent[0][0] == 2 and len(sent[0][1]) == 1
    x, y = sent[0][1][0]
    head = 300 + round(60 * 1.2) + 14
    # .05 s to send and half a second to land at 60px/s.
    assert x == pytest.approx(head + 33, abs=12) and abs(y - 350) <= 8


def test_neighbour_walking_beside_a_counted_cloud_is_tapped_and_the_counted_one_is_not(monkeypatch):
    # Third wave: two clouds beside a counted one for six seconds, each taken for counted while that
    # star was within the old range of its outline, and remembered as such for 2.6 s.
    def draw(frame, offset):
        _body(frame, 300 + offset, 350, 22)
        _star(frame, 330 + offset, 310)
        _body(frame, 372 + offset, 356, 20)

    rail = _Rail(monkeypatch)
    taps = [point for points in rail.run(SunThird(), draw, 6) for point in points]
    offset = round(60 * 1.2)
    assert len(taps) == 1 and taps[0][0] == pytest.approx(372 + offset + 13 + 33, abs=14)
    plain = sorted(sunlit_clouds(np.ascontiguousarray(rail.frame(draw))))
    assert [cloud.counted for cloud in plain] == [True, True]


def test_mark_that_stood_alone_twice_is_scenery_when_a_cloud_walks_under_it(monkeypatch):
    rail = _Rail(monkeypatch)
    observer = SunThird()

    def bale(frame, offset):
        _star(frame, 700, 312)

    def under(frame, offset):
        _star(frame, 700, 312)
        _body(frame, 686 - 60 + round(60 * (rail.now - 100.8)), 350, 22)

    assert rail.run(observer, bale, 2) == [[], []]
    rail.speed = 0.
    taps = [point for points in rail.run(observer, under, 5) for point in points]
    assert len(taps) == 1


@pytest.mark.parametrize('case', ['observe_only', 'starred', 'lost', 'sent', 'dim', 'jp'])
def test_nothing_is_tapped_without_leave_evidence_or_sunlit_straw(monkeypatch, case):
    rail = _Rail(monkeypatch, ground=(110, 92, 62) if case == 'dim' else STRAW, lang='jp' if case == 'jp' else 'cn')

    def draw(frame, offset):
        _body(frame, 300 + offset, 350, 22)
        if case == 'starred':
            _star(frame, 314 + offset, 310)

    observer = SunThird()
    options = {'observe_only': {'observe_only': True}, 'lost': {'strikes': 3}, 'sent': {'sent': 2}}.get(case, {})
    assert [observer.observe(rail.frame(draw), rail.now, options.get('observe_only', False),
                             strikes=options.get('strikes', 0), sent=options.get('sent', 0))
            for _ in range(6)] == [[]] * 6
    if case in ('dim', 'jp'):
        assert not observer.flock.tracks and not observer.marks and not observer.paths


def test_cloud_another_search_just_tapped_is_left_until_its_star_can_show(monkeypatch):
    rail = _Rail(monkeypatch)
    observer = SunThird()
    assert rail.run(observer, _one, 2) == [[], []]
    observer.note(rail.now + .05, (300 + round(60 * .8) + 30, 352))
    assert rail.run(observer, _one, 3) == [[], [], []]
    observer.reset()
    assert not observer.flock.tracks and observer.ground.previous is None
