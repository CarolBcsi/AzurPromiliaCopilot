"""PL20406 at dusk: the horn search taps beside the older one. 11:28 ended at 18 of 27 without it."""
import cv2
import numpy as np
import pytest

from tasks.explore.minigames import cloud_dusk, cloud_flock, count_cloud
from tasks.explore.minigames.cloud_dusk import dusk_field, dusk_flock
from tasks.explore.minigames.cloud_flock import SunlitFlock
from tasks.explore.minigames.cloud_sunlit import ROOM, sunlit_field
from tasks.explore.minigames.data import minigame_spec
from tests.explore.test_cloud_flock import _cloud, _watch
from tests.explore.test_minigame_count_cloud import _rail

GRASS, FLEECE, HORN = (88, 95, 65), (190, 197, 208), (140, 130, 128)
# 16:48, the last wave of a round that ended one short of gold.
NIGHT = (35, 44, 41)


def _pasture():
    return np.full((720, 1280, 3), GRASS, np.uint8)


def _body(frame, x, y, r=20, *, horn=True, colour=FLEECE):
    cv2.ellipse(frame, (x, y), (round(1.3 * r), r), 0, 0, 360, colour, -1)
    if horn:
        centre = x + round(.65 * r), y - round(.1 * r)
        cv2.circle(frame, centre, round(.42 * r), HORN, -1)
        cv2.circle(frame, centre, max(2, round(.18 * r)), colour, -1)


def test_dusk_is_told_from_daylight_and_moonlight_by_the_grass():
    assert dusk_field(_pasture()) and not sunlit_field(_pasture())
    smoky = np.full((720, 1280, 3), (52, 63, 53), np.uint8)
    smoky[284:539, 100:860] = (120, 124, 130)
    # 12:16 last wave: night grass, and smoke over all but 28% of the lower view.
    assert dusk_field(smoky)
    assert not dusk_field(np.full((720, 1280, 3), (224, 167, 77), np.uint8))
    assert not dusk_field(np.full((720, 1280, 3), (40, 52, 78), np.uint8))


@pytest.mark.parametrize('radius', [10, 14, 20, 34])
@pytest.mark.parametrize('grass,fleece', [
    # 11:28: bluish fleece on lighter grass. 12:15, an hour on: warm fleece on grass a third darker.
    (GRASS, FLEECE), ((52, 63, 53), (195, 185, 183)),
])
def test_horn_coiled_on_fleece_is_a_cloud_whatever_tint_the_evening_gives_it(radius, grass, fleece):
    frame = np.full((720, 1280, 3), grass, np.uint8)
    horn = tuple(round(v * k) for v, k in zip(fleece, (.73, .66, .62)))
    cv2.ellipse(frame, (640, 360), (round(1.3 * radius), radius), 0, 0, 360, fleece, -1)
    centre = 640 + round(.65 * radius), 360 - round(.1 * radius)
    cv2.circle(frame, centre, round(.42 * radius), horn, -1)
    cv2.circle(frame, centre, max(2, round(.18 * radius)), fleece, -1)
    assert dusk_field(frame)
    cloud, = dusk_flock(frame)[0]
    assert cloud.coiled and not cloud.counted and cloud.room == ROOM
    assert abs(cloud.x - 640) <= radius and abs(cloud.y - 360) <= .5 * radius


def test_star_hornless_body_lit_grass_and_a_small_frame_at_dusk():
    frame = _pasture()
    _body(frame, 400, 360, 20)
    cv2.circle(frame, (414, 328), 6, (243, 171, 97), -1)
    _body(frame, 800, 360, 20, horn=False)
    # Lit blades are as grey as a horn but greener than they are red.
    cv2.circle(frame, (812, 358), 7, (122, 125, 104), -1)
    clouds, bodies = dusk_flock(frame)
    assert [(cloud.coiled, cloud.counted) for cloud in clouds] == [(True, True)]
    assert len(bodies) == 1 and abs(bodies[0].x - 800) <= 4
    assert dusk_flock(frame[:540, :960].copy()) == ([], [])


@pytest.mark.parametrize('neighbour,near', [
    ('pale', True), ('black', True), ('blue', True), ('shadow', False), ('cloud', False),
])
def test_room_at_dusk_ends_at_any_kibo_that_is_not_a_coiled_cloud(neighbour, near):
    frame = _pasture()
    if neighbour == 'shadow':
        cv2.ellipse(frame, (640, 386), (30, 9), 0, 0, 360, (40, 50, 42), -1)
    _body(frame, 640, 360, 20)
    if neighbour == 'pale':
        _body(frame, 700, 372, 14, horn=False)
    elif neighbour == 'black':
        # 11:29: a black kibo lay beside a counted cloud through three waves.
        cv2.circle(frame, (702, 366), 14, (28, 28, 34), -1)
    elif neighbour == 'blue':
        cv2.circle(frame, (700, 366), 14, (150, 180, 220), -1)
    elif neighbour == 'cloud':
        _body(frame, 712, 368, 16)
    cloud = min(dusk_flock(frame)[0], key=lambda found: abs(found.x - 650))
    assert cloud.coiled and (cloud.room < 50) == near


@pytest.mark.parametrize('step,reached', [(14, True), (70, False)])
def test_fast_body_needs_more_free_ground_than_a_slow_one(step, reached):
    flock = SunlitFlock()
    ready, now = _watch(flock, [[_cloud(300 + step * i, 400, room=27)] for i in range(3)], ground=(float(step), 0., 0.))
    # 20px/s: 23px are enough. 100px/s: 35px are asked for.
    assert (flock.aim(ready[0], now, .5) is not None) == reached


def test_cloud_the_older_search_just_tapped_is_left_alone_until_its_star_can_show():
    flock = SunlitFlock()
    ready, now = _watch(flock, [[_cloud(600 + 30 * i, 350)] for i in range(3)], ground=(30., 0., 0.))
    assert flock.aim(ready[0], now, .5) is not None
    # The older tap was aimed 20px ahead of where the cloud stood a screenshot ago.
    flock.note(now - .6, (650, 352))
    assert flock.aim(ready[0], now, .5) is None
    flock.observe([_cloud(690, 350)], now + .7, (30., 0., 0.))
    assert flock.aim(ready[0], now + .7, .5) is None
    flock.observe([_cloud(720, 350)], now + 1.4, (30., 0., 0.))
    assert flock.aim(ready[0], now + 1.4, .5) is not None
    elsewhere = SunlitFlock()
    ready, now = _watch(elsewhere, [[_cloud(600 + 30 * i, 350)] for i in range(3)], ground=(30., 0., 0.))
    elsewhere.note(now - .6, (300, 352))
    assert elsewhere.aim(ready[0], now, .5) is not None


def _dusk_rail(monkeypatch, scenes, *, speed=60., lang='cn', night=False, **options):
    ui = _rail(monkeypatch, [], **{'wave': '第1/5波', **options})
    monkeypatch.setattr(count_cloud, 'game_lang', lambda: lang)
    rng = np.random.default_rng(5)
    texture = cv2.GaussianBlur(rng.integers(0, 40, (720, 2400), dtype=np.uint8), (0, 0), 4)
    stream = iter(scenes)

    def loop(**kw):
        for scene in stream:
            ui.page = scene
            ui.now += .47
            offset = round(speed * ui.now)
            if night:
                # 16:48: every channel carries the blades, and green stays 3 over blue.
                frame = np.full((720, 1280, 3), NIGHT, np.uint8) + texture[:, 800 - offset:2080 - offset, None] // 6
            else:
                frame = _pasture()
                frame[..., 1] += texture[:, 800 - offset:2080 - offset] // 3
            _body(frame, 300 + offset, 350, 22)
            ui.device.image = frame
            yield None

    ui.loop = loop
    return ui


def test_dusk_rail_adds_a_horn_tap_where_the_older_search_sees_nothing(monkeypatch):
    ui = _dusk_rail(monkeypatch, ['running'] * 4 + ['world'])
    monkeypatch.setattr(count_cloud, 'cloud_targets', lambda *a, **k: [])
    assert count_cloud._count(ui, minigame_spec(20406), 5, 21, 32) == (1, 0, 1)
    left, top, right, bottom = ui.device.click.call_args.args[0].area
    # Second frame at .94s: head near 371. The tap lands half a second later, 30px on.
    assert (left + right) / 2 == pytest.approx(371 + 60 * .5, abs=10) and abs((top + bottom) / 2 - 350) <= 6


@pytest.mark.parametrize('board,lang', [(20403, 'cn'), (20406, 'jp'), (20405, 'cn')])
def test_other_boards_and_clients_keep_dusk_to_the_older_search(monkeypatch, board, lang):
    wave = '第1/4波' if board == 20403 else '第1/5波'
    ui = _dusk_rail(monkeypatch, ['running'] * 5 + ['world'], lang=lang, wave=wave)
    monkeypatch.setattr(count_cloud, 'cloud_targets', lambda *a, **k: [])
    monkeypatch.setattr(count_cloud, '_sunlit_taps', lambda *a, **k: pytest.fail('horn search'))
    total = 4 if board == 20403 else 5
    count_cloud._count(ui, minigame_spec(board), total, 11, 32)
    ui.device.click.assert_not_called()


def test_older_tap_takes_one_of_the_two_touches_and_marks_its_cloud(monkeypatch):
    seen = []
    real = count_cloud._sunlit_taps

    def taps(ui, flock, image, now, confirmed, find, sent=0):
        seen.append((sent, len(flock[0].others)))
        return real(ui, flock, image, now, confirmed, find, sent)

    ui = _dusk_rail(monkeypatch, ['running'] * 4 + ['world'])
    monkeypatch.setattr(count_cloud, '_sunlit_taps', taps)
    monkeypatch.setattr(count_cloud, 'cloud_targets', lambda *a, **k: [])
    monkeypatch.setattr(count_cloud.CloudTracker, 'pick',
                        lambda self, hits, now, tolerance, **kw: None if kw.get('observe_only') else (400, 350))
    wave, score, sent = count_cloud._count(ui, minigame_spec(20406), 5, 21, 32)
    # Frames 2–4 each carry one older tap on the cloud. The horn search adds none on top of it.
    assert seen == [(0, 0), (1, 1), (1, 2), (1, 3)] and sent == ui.device.click.call_count == 3


def test_two_lost_points_end_the_added_search_and_three_end_both(monkeypatch):
    from tasks.explore.minigames import solvers_extra

    allowed = []
    real = count_cloud._sunlit_taps

    def taps(ui, flock, image, now, confirmed, find, sent=0):
        allowed.append((flock[0].strikes, confirmed))
        return real(ui, flock, image, now, confirmed, find, sent)

    ui = _dusk_rail(monkeypatch, ['running'] * 26 + ['world'], speed=20.)
    monkeypatch.setattr(count_cloud, '_sunlit_taps', taps)
    monkeypatch.setattr(count_cloud, 'cloud_targets', lambda *a, **k: [])
    older = []
    monkeypatch.setattr(count_cloud.CloudTracker, 'pick',
                        lambda self, hits, now, tolerance, **kw: older.append(not kw.get('observe_only')))
    reads = iter(['05', '05', '03', '03', '02', '02'] + ['02'] * 20)
    monkeypatch.setattr(solvers_extra.OCR_T41_SCORE, 'ocr_single_line', lambda _: next(reads))
    count_cloud._count(ui, minigame_spec(20406), 5, 21, 32)
    by_strikes = {}
    for (strikes, horn), tapping in zip(allowed, older):
        by_strikes.setdefault(strikes, set()).add((horn, tapping))
    # No strike: both may tap, or both wait for a reading. Two: only the older one. Three: neither.
    assert (True, True) in by_strikes[0]
    assert by_strikes[2] <= {(False, True), (False, False)} and (False, True) in by_strikes[2]
    assert by_strikes[3] == {(False, False)}
    assert cloud_flock.GIVE_UP == 3 and cloud_dusk.dusk_field(ui.device.image)


def test_banner_or_empty_pasture_gives_no_tint_and_therefore_no_cloud():
    assert dusk_flock(_pasture()) == ([], [])
    frame = _pasture()
    _body(frame, 640, 360, 20)
    # 22:30 FINISH: a bright yellow-white banner is not this evening's fleece.
    frame[150:330, 200:1100] = (253, 249, 205)
    assert dusk_flock(frame) == ([], [])


def _nightfall():
    return np.full((720, 1280, 3), NIGHT, np.uint8)


def test_night_is_told_by_the_middle_colour_once_the_grass_is_no_greener_than_blue():
    grass = _nightfall()
    r, g, b = (grass[284:539:4, 100:1180:4, i].astype(int) for i in range(3))
    # The share that tells dusk is nil here. 16:48: it swung between 16% and 21% around the 22% asked for.
    assert not ((g - r >= 5) & (g - b >= 5)).any()
    assert dusk_field(grass) and not sunlit_field(grass) and cloud_dusk._night(grass) == NIGHT
    # 11:28, 12:15 and 22:28 are dusk and stay what they were. 16:47, the first wave, is night already.
    for dusk in ((62, 77, 63), (54, 65, 50), (51, 62, 48), GRASS):
        assert cloud_dusk._night(np.full((720, 1280, 3), dusk, np.uint8)) is None
    assert cloud_dusk._night(np.full((720, 1280, 3), (39, 59, 51), np.uint8))
    # 14:38, late daylight under smoke. The river alone. The lit banner after the last wave.
    for other in ((100, 86, 52), (30, 45, 75), (39, 52, 53), (253, 249, 205)):
        frame = np.full((720, 1280, 3), other, np.uint8)
        assert cloud_dusk._night(frame) is None and not dusk_field(frame)


def test_night_rail_keeps_the_horn_search_through_every_screenshot(monkeypatch):
    ui = _dusk_rail(monkeypatch, ['running'] * 4 + ['world'], night=True)
    monkeypatch.setattr(count_cloud, 'cloud_targets', lambda *a, **k: [])
    lights = []
    real = cloud_dusk.dusk_field
    monkeypatch.setattr(cloud_dusk, 'dusk_field', lambda image: lights.append(real(image)) or lights[-1])
    assert count_cloud._count(ui, minigame_spec(20406), 5, 21, 32) == (1, 0, 1)
    assert lights and all(lights)
    left, top, right, bottom = ui.device.click.call_args.args[0].area
    assert (left + right) / 2 == pytest.approx(371 + 60 * .5, abs=10) and abs((top + bottom) / 2 - 350) <= 6


@pytest.mark.parametrize('patch', [
    # Grass in shade, dull blades, the river, its bank and a moonlit ripple, as measured at 16:47.
    (31, 41, 40), (37, 46, 43), (49, 51, 38), (52, 53, 39), (50, 50, 38), (30, 45, 75), (34, 55, 60), (121, 159, 182),
])
def test_night_grass_river_and_bank_leave_a_cloud_its_free_ground(patch):
    frame = _nightfall()
    _body(frame, 640, 360, 20)
    cv2.rectangle(frame, (688, 350), (734, 382), patch, -1)
    cloud, = dusk_flock(frame)[0]
    assert cloud.coiled and not cloud.counted and cloud.room == ROOM


def test_dull_patch_is_still_an_object_at_dusk_where_nothing_was_measured_against_it():
    frame = _pasture()
    _body(frame, 640, 360, 20)
    cv2.rectangle(frame, (688, 350), (734, 382), (50, 50, 38), -1)
    cloud, = dusk_flock(frame)[0]
    assert cloud.coiled and cloud.room < 50


@pytest.mark.parametrize('neighbour', [
    # Pale blue kibo and its shaded side, a ball in a teal glow, a pale kibo lying down, a barrel, a black kibo.
    (149, 157, 178), (82, 85, 94), (158, 176, 195), (116, 120, 123), (28, 31, 36), (28, 28, 34),
])
def test_room_at_night_still_ends_at_a_kibo_or_a_barrel(neighbour):
    frame = _nightfall()
    _body(frame, 640, 360, 20)
    cv2.circle(frame, (702, 366), 14, neighbour, -1)
    cloud, = dusk_flock(frame)[0]
    assert cloud.coiled and cloud.room < 50


def test_bluish_speckled_coat_is_no_cloud_at_dusk_or_at_night():
    # 12:15 and 19:37, last wave: marks on a pale kibo closed like a coil on five to seven
    # screenshots. Scaled to the evening's fleece its coat read 4–11 bluer than red.
    for grass in (NIGHT, GRASS, (52, 63, 53)):
        frame = np.full((720, 1280, 3), grass, np.uint8)
        _body(frame, 400, 360, 30)
        _body(frame, 800, 360, 20, colour=(180, 190, 208))
        clouds, bodies = dusk_flock(frame)
        assert [round(cloud.x, -2) for cloud in clouds] == [400] and clouds[0].coiled
        assert all(abs(body.x - 800) > 60 for body in bodies)


WHITE = (203, 196, 195)


@pytest.mark.parametrize('companion,tappable', [
    # 19:36: a white lamb against the cloud cost a point twice in the first wave, as at 11:28, 12:15 and 22:28.
    ('lamb_below', False), ('lamb_behind', False),
    # 19:37: a lamb alone, its cream horn closed like a coil.
    ('lamb_alone', False),
    # Scattered highlights, a white tail ball and a second cream body leave the cloud what it was.
    ('highlights', True), ('tail', True), ('cream', True), (None, True),
])
def test_white_patch_in_the_outline_withholds_the_tap_at_dusk(companion, tappable):
    warm = (193, 183, 177)
    horn = tuple(round(v * k) for v, k in zip(warm, (.73, .66, .62)))
    frame = np.full((720, 1280, 3), (52, 63, 53), np.uint8)
    # The evening's tint is read from the brightest pale bodies: two clouds stand elsewhere.
    for x in (200, 1000):
        cv2.ellipse(frame, (x, 250), (40, 30), 0, 0, 360, warm, -1)
    if companion == 'lamb_below':
        cv2.ellipse(frame, (636, 390), (24, 17), 0, 0, 360, WHITE, -1)
    elif companion == 'lamb_behind':
        cv2.ellipse(frame, (610, 364), (19, 14), 0, 0, 360, WHITE, -1)
    elif companion == 'cream':
        cv2.ellipse(frame, (636, 390), (24, 17), 0, 0, 360, warm, -1)
    fleece = WHITE if companion == 'lamb_alone' else warm
    cv2.ellipse(frame, (640, 360), (26, 20), 0, 0, 360, fleece, -1)
    cv2.circle(frame, (653, 358), 8, horn, -1)
    cv2.circle(frame, (653, 358), 4, fleece, -1)
    if companion == 'highlights':
        for x, y in ((624, 352), (636, 346), (630, 368), (644, 372), (622, 362)):
            cv2.circle(frame, (x, y), 3, WHITE, -1)
    elif companion == 'tail':
        cv2.circle(frame, (612, 352), 5, WHITE, -1)
    here = [cloud for cloud in dusk_flock(frame)[0] if abs(cloud.x - 650) <= 14 and abs(cloud.y - 362) <= 14]
    # Whiter still, the whole outline is dropped for its coat. Either way nothing there may be tapped.
    assert [cloud.coiled for cloud in here] == [True] if tappable else not any(cloud.coiled for cloud in here)
    assert all(cloud.room == (ROOM if tappable else 0) for cloud in here)
