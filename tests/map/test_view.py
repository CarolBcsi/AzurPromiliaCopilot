"""Where something in the picture stands around her, with the camera behind her, and the turn that shows it"""
import pytest

from tasks.map.resource.resource import view_angle, view_shown, view_spot, view_turn

# Every turn to a kibo less than 5 m from the camera that had one plate in the picture before and after it and no walk
# between, 12-24 to 12-26: (x of the plate, metres from the camera by its size, degrees turned, x on the next look). The
# turn was the angle on the screen, the middle was meant
TURNS = [
    (1124, 4.95, 38, 977), (907, 4.95, 23, 824), (963, 4.95, 27, 865), (1104, 4.95, 39, 1121), (1018, 4.52, 31, 317),
    (394, 4.52, -17, 447), (485, 4.52, -14, 421), (830, 4.52, 17, 1053), (460, 4.0, -16, 326), (966, 3.71, 27, 542),
    (911, 3.71, 23, 1013), (475, 3.47, -15, 340), (1192, 3.47, 42, 1170), (1165, 3.47, 40, 1012), (496, 3.25, -13, 691),
    (1026, 2.97, 33, 969), (1296, 2.97, 46, 1165)]


def test_where_something_is_after_a_turn():
    off = sorted(abs(view_shown(view_spot(x, metres), degree)[0] - after) for x, metres, degree, after in TURNS)
    assert off[len(off) // 2] <= 90 and sum(px <= 100 for px in off) >= 10
    # The turn itself did not do it
    assert sum(abs(after - 640) <= 100 for *_, after in TURNS) == 2
    # Half a turn and not 20 to 40 degrees
    assert all(75 <= abs(view_turn(x, metres)) <= 160 for x, metres, *_ in TURNS)


@pytest.mark.parametrize('to', [640, 580, 400])
@pytest.mark.parametrize('x, metres', [(1100, 12.), (180, 6.5), (1192, 3.5), (1259, 7.), (80, 8.), (1043, 100.)])
def test_a_turn_brings_it_there(x, metres, to):
    degree = view_turn(x, metres, to)
    assert -180 <= degree <= 180 and view_shown(view_spot(x, metres), degree)[0] == pytest.approx(to, abs=.1)


def test_the_two_ways_to_measure():
    # Far off it is the angle on the screen
    assert view_turn(900, 1e6) == pytest.approx(view_angle(900), abs=.01)
    # As a marker says it, from her
    right, ahead = view_spot(900, 12.)
    assert view_turn(900, 12.) == pytest.approx(view_angle(900, (right ** 2 + ahead ** 2) ** .5))


def test_behind_the_camera_nothing_is_shown():
    right, ahead = view_spot(1192, 3.5)
    assert right > 2 and ahead < -2
    # One 5 m beside her is where the camera is after a turn the other way
    assert view_shown(view_spot(1285, 7.), -88) is None
    # Beside her: as near to it as it gets
    assert view_shown((.1, 0.), view_turn(655, 5., 100)) is not None
