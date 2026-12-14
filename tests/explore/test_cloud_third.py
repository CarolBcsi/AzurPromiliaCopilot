"""PL20403 at 22:56: one tap in the 6.5 s of the third wave, 10 of 14 with 11 needed."""
import cv2
import numpy as np
import pytest

from tasks.explore.minigames import cloud_third
from tasks.explore.minigames.cloud_sunlit import ROOM
from tasks.explore.minigames.cloud_third import ThirdWave, olive_field, olive_flock

# 22:56, third wave: the middle colour of the lower view and the evening's fleece.
GRASS, FLEECE = (82, 85, 63), (184, 184, 198)
HORN = tuple(round(v * k) for v, k in zip(FLEECE, (.73, .66, .62)))
WHITE = (196, 200, 218)


def _field(colour=GRASS):
    return np.full((720, 1280, 3), colour, np.uint8)


def _body(frame, x, y, r=20, *, horn=True, colour=FLEECE):
    cv2.ellipse(frame, (x, y), (round(1.3 * r), r), 0, 0, 360, colour, -1)
    if horn:
        centre = x + round(.65 * r), y - round(.1 * r)
        cv2.circle(frame, centre, round(.42 * r), HORN, -1)
        cv2.circle(frame, centre, max(2, round(.18 * r)), colour, -1)


@pytest.mark.parametrize('colour,olive', [
    # Third wave at 22:56, 17:36, 11:31 and 19:33, and in shade at 10:33.
    ((82, 85, 63), True), ((85, 90, 65), True), ((73, 78, 51), True), ((72, 77, 51), True), ((46, 54, 44), True),
    # Fading straw of 14:39 to 21:27, sunlit straw, PL20406's dusk and night, the river, the banner, black.
    ((112, 90, 55), False), ((169, 141, 78), False), ((62, 77, 63), False), ((35, 44, 41), False),
    ((30, 45, 75), False), ((253, 249, 205), False), ((0, 0, 0), False),
])
def test_olive_pasture_is_told_from_the_other_lights(colour, olive):
    assert olive_field(_field(colour)) == olive
    assert not olive_field(_field(colour)[:540, :960])


@pytest.mark.parametrize('radius', [12, 20, 34])
def test_coiled_cloud_alone_on_the_olive_pasture_has_free_ground(radius):
    frame = _field()
    _body(frame, 640, 360, radius)
    # Blades and shade of the same grass: tinted like the middle colour, a little off the dusk rule.
    cv2.rectangle(frame, (700, 340), (740, 380), (80, 82, 62), -1)
    cv2.rectangle(frame, (540, 340), (580, 380), (60, 62, 44), -1)
    cloud, = olive_flock(frame)[0]
    assert cloud.coiled and not cloud.counted and cloud.room == ROOM
    assert abs(cloud.x - 640) <= radius and abs(cloud.y - 360) <= .5 * radius


@pytest.mark.parametrize('neighbour', [
    # Horn-coloured fence, a dark pot, the shaded side of a pale kibo, a pale kibo.
    (120, 104, 96), (28, 31, 36), (82, 85, 94), (150, 157, 178),
])
def test_free_ground_still_ends_at_anything_that_is_not_grass(neighbour):
    frame = _field()
    _body(frame, 640, 360, 20)
    cv2.circle(frame, (702, 366), 14, neighbour, -1)
    cloud, = olive_flock(frame)[0]
    assert cloud.coiled and cloud.room < 50


def test_star_hornless_body_lamb_in_the_outline_and_a_small_frame():
    frame = _field()
    _body(frame, 300, 360, 20)
    cv2.circle(frame, (314, 328), 6, (243, 171, 97), -1)
    _body(frame, 640, 360, 20, horn=False)
    cv2.ellipse(frame, (996, 390), (24, 17), 0, 0, 360, WHITE, -1)
    _body(frame, 1000, 360, 20)
    clouds, bodies = olive_flock(frame)
    by_x = sorted(clouds, key=lambda cloud: cloud.x)
    assert [(cloud.coiled, cloud.counted) for cloud in by_x if cloud.x < 500] == [(True, True)]
    # 19:36 on the other board: a white lamb against the cloud. No coiled cloud is reported there.
    assert not any(cloud.coiled for cloud in by_x if cloud.x > 900)
    assert len(bodies) == 1 and abs(bodies[0].x - 640) <= 4
    assert olive_flock(frame[:540, :960].copy()) == ([], [])


class _Rail:
    """Screenshots .4 s apart of a textured pasture that the camera carries sideways with everything on it."""

    def __init__(self, monkeypatch, *, speed=60., grass=GRASS, lang='cn'):
        self.now = 100.
        self.speed = speed
        self.grass = grass
        rng = np.random.default_rng(7)
        self.texture = cv2.GaussianBlur(rng.integers(0, 40, (720, 2400), dtype=np.uint8), (0, 0), 4)
        monkeypatch.setattr(cloud_third, 'game_lang', lambda: lang)
        monkeypatch.setattr(cloud_third.time, 'monotonic', lambda: self.now + .05)

    def frame(self, draw):
        self.now += .4
        offset = round(self.speed * (self.now - 100.))
        frame = _field(self.grass) + self.texture[:, 800 - offset:2080 - offset, None] // 6
        draw(frame, offset)
        return frame


def _one_cloud(frame, offset):
    _body(frame, 300 + offset, 350, 22)


def test_third_sighting_of_a_coiled_cloud_is_tapped_where_it_will_be(monkeypatch):
    rail = _Rail(monkeypatch)
    third = ThirdWave()
    taps = [third.observe(rail.frame(_one_cloud), [], rail.now, None, False) for _ in range(4)]
    # One sighting is no evidence. The coil on a second gives the pace: one tap, none again within the retry time.
    assert taps[0] is None
    sent = [(index, tap) for index, tap in enumerate(taps) if tap]
    assert len(sent) == 1 and sent[0][0] in (1, 2)
    index, (x, y) = sent[0]
    head = 300 + round(60 * .4 * (index + 1)) + 14
    # Half a second of landing at 60px/s: 30px on from a point a little behind the horn.
    assert x == pytest.approx(head + 24, abs=14) and abs(y - 350) <= 8


@pytest.mark.parametrize('case', ['observe_only', 'starred', 'lamb', 'fading', 'jp'])
def test_nothing_is_tapped_without_leave_evidence_or_the_olive_pasture(monkeypatch, case):
    rail = _Rail(monkeypatch, grass=(112, 90, 55) if case == 'fading' else GRASS, lang='jp' if case == 'jp' else 'cn')

    def draw(frame, offset):
        if case == 'lamb':
            cv2.ellipse(frame, (296 + offset, 380), (24, 17), 0, 0, 360, WHITE, -1)
        _body(frame, 300 + offset, 350, 22)
        if case == 'starred':
            cv2.circle(frame, (314 + offset, 316), 6, (243, 171, 97), -1)

    third = ThirdWave()
    taps = [third.observe(rail.frame(draw), [], rail.now, None, case == 'observe_only') for _ in range(6)]
    assert taps == [None] * 6
    if case in ('fading', 'jp'):
        assert not third.flock.tracks


def test_older_tap_is_passed_on_and_its_cloud_left_alone_until_a_star_can_show(monkeypatch):
    rail = _Rail(monkeypatch)
    third = ThirdWave()
    assert third.observe(rail.frame(_one_cloud), [], rail.now, None, False) is None
    frame = rail.frame(_one_cloud)
    offset = round(60 * (rail.now - 100.))
    older = (300 + offset + 30, 352)
    assert third.observe(frame, [], rail.now, older, False) == older
    # Coiled, twice seen and with free ground, yet the older search tapped it a moment ago.
    assert [third.observe(rail.frame(_one_cloud), [], rail.now, None, False) for _ in range(3)] == [None] * 3


def test_lost_points_ask_for_more_free_ground_and_a_reset_forgets_the_tracks(monkeypatch):
    def draw(frame, offset):
        _body(frame, 300 + offset, 350, 22)
        cv2.circle(frame, (300 + offset + 64, 356), 12, (28, 31, 36), -1)

    rail = _Rail(monkeypatch)
    third = ThirdWave()
    calm = [third.observe(rail.frame(draw), [], rail.now, None, False) for _ in range(4)]
    assert any(calm)
    rail = _Rail(monkeypatch)
    third = ThirdWave()
    wary = [third.observe(rail.frame(draw), [], rail.now, None, False, strikes=2) for _ in range(4)]
    assert not any(wary) and third.flock.tracks
    third.reset()
    assert not third.flock.tracks and third.ground.previous is None
