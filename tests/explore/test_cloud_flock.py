"""A tap lands well after the newest screenshot, and one on any other kibo costs a point."""
import cv2
import numpy as np
import pytest

from tasks.explore.minigames import cloud_flock, count_cloud
from tasks.explore.minigames.cloud_flock import Ground, Landing, SunlitFlock, tap_area
from tasks.explore.minigames.cloud_sunlit import Fleece
from tasks.explore.minigames.data import minigame_spec
from tests.explore.test_cloud_sunlit import _body, _star, _straw
from tests.explore.test_minigame_count_cloud import _rail


def _cloud(x, y, size=14, counted=False, coiled=True, room=110):
    return Fleece(x, y, size, .95, (x - size, y - size, 2 * size, 2 * size), counted, coiled, room)


def _watch(flock, rows, *, step=.7, ground=None):
    """Feed one list of sightings per screenshot. Return the last answer and its time."""
    now, ready = 0., []
    for clouds in rows:
        now += step
        ready = flock.observe(clouds, now, ground)
    return ready, now


def test_tap_lands_ahead_of_a_moving_body_by_the_whole_delay():
    # 07:01 PL20403: both taps were sent onto the animal's position in the
    # picture. It moved about 110px/s and neither tap scored.
    flock = SunlitFlock()
    ready, now = _watch(flock, [[_cloud(900 - 77 * i, 350)] for i in range(3)])
    assert len(ready) == 1
    x, y = flock.aim(ready[0], now + .15, .75)
    assert x == pytest.approx(746 - 110 * .9, abs=6) and abs(y - 350) <= 2


def test_first_sighting_starred_recent_tap_and_exhausted_attempts_cannot_be_tapped():
    flock = SunlitFlock()
    assert flock.observe([_cloud(600, 350)], .7) == []
    ready = flock.observe([_cloud(630, 350)], 1.4)
    assert len(ready) == 1
    flock.tapped(ready[0], 1.5)
    # The star needs up to 1.6s to appear. Do not spend a second tap before then.
    assert flock.observe([_cloud(660, 350)], 2.1) == []
    assert flock.observe([_cloud(690, 350)], 2.8) == []
    assert len(flock.observe([_cloud(720, 350)], 3.5)) == 1
    assert flock.observe([_cloud(750, 350, counted=True)], 4.2) == []
    # One frame without the star, e.g. behind a rainbow, does not reopen it.
    assert flock.observe([_cloud(780, 350)], 4.9) == []
    track = flock.tracks[0]
    track.starred = None
    track.taps[:] = [-9., -6.]
    assert flock.observe([_cloud(810, 350)], 5.6) == []


def test_only_a_coiled_horn_seen_twice_with_free_ground_around_it_is_tapped():
    # 09:03: 36 of 130 taps cost a point. 31 of them landed on a pale body that showed no coiled horn.
    flock = SunlitFlock()
    flock.observe([_cloud(600, 350, coiled=False), _cloud(300, 400), _cloud(900, 400, room=20)], .7)
    ready = flock.observe([_cloud(630, 350), _cloud(330, 400, coiled=False), _cloud(930, 400, room=20)], 1.4)
    # First: the horn has shown its coil once. Second: not in this picture.
    assert [track.cloud.x for track in ready] == [930]
    # Third: a lamb stands 20px from it.
    assert flock.aim(ready[0], 1.45, .5) is None
    ready = flock.observe([_cloud(660, 350), _cloud(360, 400), _cloud(960, 400, room=45)], 2.1)
    assert sorted(track.cloud.x for track in ready) == [360, 660, 960]
    assert all(flock.aim(track, 2.15, .5) for track in ready)


def test_walking_cloud_needs_room_where_it_is_going_and_every_lost_point_asks_for_more():
    flock = SunlitFlock()
    rows = [[_cloud(300 + 30 * i, 400, room=40), _cloud(900 - 44 * i, 300, 40, room=40)] for i in range(3)]
    ready, now = _watch(flock, rows, ground=(30., 0., 0.))
    still, walker = sorted(ready, key=lambda track: track.cloud.size)
    assert flock.aim(still, now, .5) is not None
    # 106px/s against the ground: in half a second it is 53px from where its surroundings were checked.
    assert flock.aim(walker, now, .5) is None
    flock.strikes = 2
    assert flock.aim(still, now, .5) is None


def test_neighbours_keep_their_identity_when_the_camera_moves_about_their_spacing():
    # 07:01 final wave: six animals 70px apart moved 57px between screenshots.
    # Matching each to the nearest sighting followed the wrong neighbour.
    flock = SunlitFlock()
    row = [_cloud(300 + 70 * i, 350, 12) for i in range(6)]
    flock.observe(row, .7, None)
    ready = flock.observe([_cloud(c.x - 57, c.y, 12) for c in row[1:]], 1.4, (-57., 0., 0.))
    assert len(ready) == 5 and len(flock.tracks) == 6
    for track in flock.tracks[1:]:
        assert flock.velocity(track) == pytest.approx((-57 / .7, 0.), abs=1.)
    assert not flock.tracks[0].fresh


def test_walking_animal_adds_its_own_pace_to_the_camera_motion():
    flock = SunlitFlock()
    static = [_cloud(300, 400), _cloud(500, 420), _cloud(700, 380)]
    rows = [[*(_cloud(c.x + 30 * i, c.y) for c in static), _cloud(1000 - 60 * i, 300, 40)] for i in range(4)]
    _watch(flock, rows, ground=(30., 0., 0.))
    walker = max(flock.tracks, key=lambda track: track.cloud.size)
    assert flock.velocity(walker)[0] == pytest.approx(-60 / .7, abs=3.)
    assert flock.velocity(flock.tracks[0])[0] == pytest.approx(30 / .7, abs=3.)


def test_animal_that_turns_its_back_is_followed_but_not_tapped_until_its_horn_shows_again():
    flock = SunlitFlock()
    body = Fleece(650, 350, 14, 0., (636, 336, 28, 28), False)
    # A body never starts a track.
    assert flock.observe([_cloud(600, 350)], .7, bodies=[body]) == []
    assert len(flock.tracks) == 1
    ready = flock.observe([], 1.4, (30., 0., 0.), [Fleece(632, 351, 14, 0., (618, 337, 28, 28), False), body])
    track, = flock.tracks
    # 09:03: several penalised taps went to a hornless body that had taken over a track.
    assert ready == [] and track.fresh and track.cloud.x == 632
    # The centre of a body and that of a head differ. Its speed is only trusted between two heads.
    assert flock.observe([_cloud(664, 350)], 2.1, (30., 0., 0.)) == []
    assert [found.cloud.x for found in flock.observe([_cloud(694, 350)], 2.8, (30., 0., 0.))] == [694]
    assert flock.tracks == [track]
    # A pale kibo beside the expected place is no continuation.
    assert flock.observe([], 3.5, (30., 0., 0.), [Fleece(790, 351, 14, 0., (776, 337, 28, 28), False)]) == []
    assert not track.fresh


def test_merged_outline_and_a_small_body_outrunning_the_ground_wait_for_another_sighting():
    flock = SunlitFlock()
    flock.observe([_cloud(600, 350, 14), _cloud(300, 400, 12)], .7)
    # The first joined its neighbour: its centre jumped with its size.
    ready = flock.observe([_cloud(640, 352, 22), _cloud(379, 400, 12)], 1.4, (30., 0., 0.))
    assert ready == []
    # 70px/s over the ground on one interval may be a neighbour. A third sighting confirms it.
    ready = flock.observe([_cloud(672, 352, 22), _cloud(458, 400, 12)], 2.1, (30., 0., 0.))
    assert sorted(track.cloud.x for track in ready) == [458, 672]


@pytest.mark.parametrize('gap', [0., 2.7])
def test_repeated_or_late_screenshot_starts_over(gap):
    flock = SunlitFlock()
    _watch(flock, [[_cloud(600 + 30 * i, 350)] for i in range(3)])
    assert flock.observe([_cloud(700, 350)], 2.1 + gap) == []
    assert all(track.drift is None for track in flock.tracks)


def test_most_urgent_first_and_never_two_taps_on_one_spot_or_outside_the_pasture():
    flock = SunlitFlock()
    rows = [[_cloud(200 + 80 * i, 300), _cloud(1100 + 60 * i, 400), _cloud(600 + 80 * i, 350),
             _cloud(628 + 80 * i, 356, 13)] for i in range(2)]
    ready, now = _watch(flock, rows, ground=(80., 0., 0.))
    assert [track.cloud.x for track in ready] == [1160, 280, 680, 708]
    # At 86px/s the first will have left the pasture before a slow tap can land.
    assert flock.aim(ready[0], now, .95) is None
    one = flock.aim(ready[2], now, .75)
    assert one == (680 + round(80 / .7 * .75), 350)
    assert flock.aim(ready[3], now, .75, [one]) is None
    assert flock.aim(ready[1], now, .75, [one]) is not None


def test_rail_sends_at_most_two_taps_for_one_screenshot(monkeypatch):
    ui = _sunlit_rail(monkeypatch, ['running'] * 3 + ['world'], wave='第1/4波',
                      extra=((0, -120), (160, 90), (420, 150)))
    assert count_cloud._count(ui, minigame_spec(20403), 4, 11, 32) == (1, 0, 4)
    areas = [call.args[0].area for call in ui.device.click.call_args_list]
    # Four bodies, two in the second frame and the other two in the third.
    assert len({(left // 40, top // 40) for left, top, _, _ in areas}) == 4


@pytest.mark.parametrize('point,inside', [
    ((640, 360), True), ((40, 360), False), ((1240, 360), False), ((640, 120), False),
    ((640, 580), False), ((1000, 150), False), ((900, 150), True),
])
def test_taps_stay_inside_the_pasture(point, inside):
    assert tap_area(*point) == inside


def _flash(frame, x, y):
    cv2.circle(frame, (x, y), 12, (120, 235, 255), -1)


def test_landing_delay_is_read_from_the_flash_each_tap_leaves():
    # 06:57: no flash within .64s of eight taps. 09:03: there after .33–.48s.
    landing = Landing()
    assert landing.seconds == cloud_flock.LANDING
    for n, age in enumerate((.36, .41, .44, .39)):
        when = 10. * n
        landing.sent(when, (600, 350))
        clear = _straw()
        landing.observe(clear, when + age - .3)
        frame = _straw()
        _flash(frame, 606, 346)
        landing.observe(frame, when + age)
        # The same flash seen again in the next screenshot is not a second measurement.
        landing.observe(frame, when + age + .4)
    assert len(landing.ages) == 4 and landing.seconds == pytest.approx(.39, abs=.011)


def test_without_a_flash_the_landing_follows_the_screenshot_pace_and_is_less_certain():
    landing = Landing()
    assert landing.seconds == cloud_flock.LANDING and landing.spread == pytest.approx(.25 * cloud_flock.LANDING)
    now = 0.
    for shot in (1.0, 1.2, 1.6, 1.1, .9):
        landing.rest(now)
        now += shot
        landing.observe(_straw(), now)
        now += .2
    # 13:14: screenshots took 1.0–1.6s and none of 13 taps showed its flash.
    assert landing.seconds == pytest.approx(1.2) and landing.spread == pytest.approx(.3)
    quick = Landing()
    for n in range(4):
        quick.rest(n * .5)
        quick.observe(_straw(), n * .5 + .33)
    assert quick.seconds == pytest.approx(.43)
    # A pause of several seconds between screenshots is not a screenshot.
    quick.rest(10.)
    quick.observe(_straw(), 19.)
    assert len(quick.shots) == 4
    for n, age in enumerate((.36, .41, .44)):
        quick.sent(30. + n, (600, 350))
        frame = _straw()
        _flash(frame, 600, 350)
        quick.observe(frame, 30. + n + age)
    assert quick.seconds == pytest.approx(.36) and quick.spread == .15


def test_one_sighting_is_never_enough_however_slow_the_host():
    # 13:11 PL20403: 29 screenshots in four waves. Tapping on sight added no cloud on any recording.
    flock = SunlitFlock()
    flock.observe([_cloud(600, 350)], 1.2)
    ready = flock.observe([_cloud(660, 350), _cloud(300, 400)], 2.4, (60., 0., 0.))
    assert [track.cloud.x for track in ready] == [660]


def test_track_survives_a_two_second_gap_when_the_ground_explains_it():
    flock = SunlitFlock()
    flock.observe([_cloud(400, 350), _cloud(470, 352)], 1.)
    ready = flock.observe([_cloud(520, 350), _cloud(590, 352)], 3.1, (120., 0., 0.))
    assert len(flock.tracks) == 2 and all(track.sightings == 2 for track in flock.tracks) and len(ready) == 2


def test_river_pale_kibo_and_a_flash_elsewhere_are_not_this_taps_landing():
    landing = Landing()
    for n in range(4):
        landing.sent(float(n), (600, 350))
        frame = _straw()
        cv2.circle(frame, (600, 350), 30, (60, 150, 160), -1)
        cv2.circle(frame, (610, 340), 12, (212, 226, 245), -1)
        _flash(frame, 700, 350)
        landing.observe(frame, n + .4)
    assert not landing.ages and landing.seconds == cloud_flock.LANDING
    slow = Landing()
    for n, age in enumerate((.8, 1.3, .9, 1.2, 2.)):
        slow.sent(10. * n, (600, 350))
        frame = _straw()
        _flash(frame, 600, 350)
        slow.observe(frame, 10. * n + age)
    # A flash first seen after 1.4s belongs to something else. The estimate stays within its bounds.
    assert len(slow.ages) == 4 and slow.seconds == pytest.approx(.9)


def test_ground_shift_is_measured_from_the_pasture_not_from_the_animals():
    rng = np.random.default_rng(7)
    field = cv2.GaussianBlur(rng.integers(90, 230, (720, 1600, 3), dtype=np.uint8), (0, 0), 5)
    ground = Ground()
    first = field[:, 200:1480].copy()
    _body(first, 400, 400, 40)
    assert ground.shift(first) is None
    second = field[:, 148:1428].copy()
    # The animal walks against the camera. The ground still moved 52px.
    _body(second, 330, 400, 40)
    base, slope, dy = ground.shift(second)
    assert base + slope * 300 == pytest.approx(52., abs=3.) and base + slope * 550 == pytest.approx(52., abs=3.)
    assert abs(dy) <= 2.


def test_nearer_rows_of_the_pasture_move_faster_and_carry_their_animals_further():
    # 07:02 final wave: rows at y=285, 375, 465 moved -16, -29 and -50px together.
    rng = np.random.default_rng(11)
    field = cv2.GaussianBlur(rng.integers(90, 230, (720, 1700, 3), dtype=np.uint8), (0, 0), 4)

    def view(far):
        frame = np.zeros((720, 1280, 3), np.uint8)
        for y in range(720):
            offset = 200 + round(far * (1 + max(0, y - 240) / 100))
            frame[y] = field[y, offset:offset + 1280]
        return frame

    ground = Ground()
    ground.shift(view(0))
    base, slope, _ = ground.shift(view(16))
    assert base + slope * 285 == pytest.approx(-16 * 1.45, abs=5.)
    assert base + slope * 465 == pytest.approx(-16 * 3.25, abs=7.)
    flock = SunlitFlock()
    flock.observe([_cloud(700, 300, 12), _cloud(700, 470, 20)], .7)
    flock.observe([_cloud(700 - 24, 300, 12), _cloud(700 - 53, 470, 20)], 1.4, (base, slope, 0.))
    far, near = flock.tracks
    assert abs(far.drift[0]) <= 8 and abs(near.drift[0]) <= 8
    assert flock.velocity(near)[0] < flock.velocity(far)[0] - 25


def _sunlit_rail(monkeypatch, scenes, speed=100., extra=(), **options):
    ui = _rail(monkeypatch, [], **{'wave': '第1/5波', **options})
    monkeypatch.setattr(count_cloud, 'game_lang', lambda: 'cn')
    rng = np.random.default_rng(3)
    texture = cv2.GaussianBlur(rng.integers(0, 40, (720, 2400), dtype=np.uint8), (0, 0), 4)
    stream = iter(scenes)

    def loop(**kw):
        for scene in stream:
            ui.page = scene
            # Each screenshot took .47s when the landing delay was measured.
            ui.now += .47
            offset = round(speed * ui.now)
            frame = _straw()
            frame[..., 1] -= texture[:, 800 - offset:2080 - offset] // 2
            _body(frame, 300 + offset, 350, 22)
            for dx, dy in extra:
                _body(frame, 300 + offset + dx, 350 + dy, 22)
            if scene == 'starred':
                _star(frame, 314 + offset, 316)
                ui.page = 'running'
            ui.device.image = frame
            yield None

    ui.loop = loop
    return ui


def test_sunlit_rail_taps_the_predicted_body_once_and_counts_no_point(monkeypatch):
    ui = _sunlit_rail(monkeypatch, ['countdown'] * 2 + ['running'] * 4 + ['world'])
    assert count_cloud._count(ui, minigame_spec(20406), 5, 21, 32) == (1, 0, 1)
    ui.device.click.assert_called_once()
    left, top, right, bottom = ui.device.click.call_args.args[0].area
    # Second running frame at 1.88s: head at about 495. The tap lands .5s later, 50px further along.
    assert (left + right) / 2 == pytest.approx(495 + 100 * .5, abs=9) and abs((top + bottom) / 2 - 350) <= 6


@pytest.mark.parametrize('scenes,options,board', [
    (['running'] * 5, {'score': '?'}, 20406),
    (['running'] * 5, {'wave': '第3/4波'}, 20406),
    (['running', 'pause', 'running', 'pause', 'running'], {}, 20406),
    (['running', 'popup', 'running', 'running'], {}, 20406),
    (['starred'] * 6, {}, 20406),
    (['running'] * 6, {'score': '21'}, 20406),
])
def test_sunlit_rail_never_taps_unconfirmed_interrupted_marked_or_finished(monkeypatch, scenes, options, board):
    ui = _sunlit_rail(monkeypatch, scenes, **options)
    count_cloud._count(ui, minigame_spec(board), 5, 21, 32)
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('lang,board', [('jp', 20406), ('cn', 20404), ('cn', 20405)])
def test_other_clients_and_finished_boards_keep_the_previous_search(monkeypatch, lang, board):
    ui = _sunlit_rail(monkeypatch, ['running'] * 5 + ['world'])
    monkeypatch.setattr(count_cloud, 'game_lang', lambda: lang)
    seen = []
    monkeypatch.setattr(count_cloud, 'cloud_targets', lambda *a, **k: seen.append(1) or [])
    monkeypatch.setattr(count_cloud, '_sunlit_taps', lambda *a, **k: pytest.fail('daylight search'))
    count_cloud._count(ui, minigame_spec(board), 5, 12, 32)
    assert seen


def test_counter_going_down_holds_the_taps_and_three_lost_points_end_them(monkeypatch):
    from tasks.explore.minigames import solvers_extra

    made = []

    class Watched(SunlitFlock):
        def __init__(self):
            super().__init__()
            made.append(self)

    monkeypatch.setattr(cloud_flock, 'SunlitFlock', Watched)
    ui = _sunlit_rail(monkeypatch, ['running'] * 16 + ['world'], speed=30.)
    reads = iter(['05', '05', '03', '03', '02', '02'] + ['02'] * 20)
    monkeypatch.setattr(solvers_extra.OCR_T41_SCORE, 'ocr_single_line', lambda _: next(reads))
    wave, score, taps = count_cloud._count(ui, minigame_spec(20406), 5, 21, 32)
    # 09:03: the counter fell from 11 to 0 while 87 more taps were sent.
    assert made[0].strikes == 3 and score == 2
    # One tap before the first fall. The retry due 1.9s later waits for the
    # second reading, and nothing is sent once three points are gone.
    assert taps == ui.device.click.call_count <= 2


def test_misread_counter_costs_one_held_screenshot_and_no_strike(monkeypatch):
    from tasks.explore.minigames import solvers_extra

    made = []

    class Watched(SunlitFlock):
        def __init__(self):
            super().__init__()
            made.append(self)

    monkeypatch.setattr(cloud_flock, 'SunlitFlock', Watched)
    ui = _sunlit_rail(monkeypatch, ['running'] * 12 + ['world'], speed=30.)
    reads = iter(['05', '05', '03', '05', '05'] + ['05'] * 20)
    monkeypatch.setattr(solvers_extra.OCR_T41_SCORE, 'ocr_single_line', lambda _: next(reads))
    assert count_cloud._count(ui, minigame_spec(20406), 5, 21, 32) == (1, 5, 2)
    assert made[0].strikes == 0


@pytest.mark.parametrize('reads,clicks,strikes', [
    (['05'] * 30, 21, 0),
    # Frames 2–9 tap. The reading at frame 10 holds them and the one a second later ends them.
    (['05', '05', '02', '02'] + ['02'] * 30, 8, 3),
    # A misread costs the three frames until the next reading and nothing else.
    (['05', '05', '02', '05'] + ['05'] * 30, 18, 0),
])
def test_falling_counter_also_stops_the_older_search_on_these_boards(monkeypatch, reads, clicks, strikes):
    from tasks.explore.minigames import solvers_extra

    made = []

    class Watched(SunlitFlock):
        def __init__(self):
            super().__init__()
            made.append(self)

    # Dusk, or daylight that was not recognised for a moment: the older tracker is tapping.
    ui = _rail(monkeypatch, ['running'] * 22 + ['world'], wave='第1/5波')
    monkeypatch.setattr(count_cloud, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(cloud_flock, 'SunlitFlock', Watched)
    # The horn search finds nothing on this bare pasture. Only the older tracker taps.
    monkeypatch.setattr(count_cloud.CloudTracker, 'pick',
                        lambda self, hits, now, tolerance, **kw: None if kw.get('observe_only') else (400, 300))
    stream = iter(reads)
    monkeypatch.setattr(solvers_extra.OCR_T41_SCORE, 'ocr_single_line', lambda _: next(stream))
    count_cloud._count(ui, minigame_spec(20406), 5, 21, 32)
    assert (ui.device.click.call_count, made[0].strikes) == (clicks, strikes)
