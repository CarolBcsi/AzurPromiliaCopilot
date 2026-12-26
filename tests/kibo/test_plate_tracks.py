"""The same plate from one look to the next, by its place"""
import pytest

from tasks.kibo.plate_tracks import ALONE_SPEED, ALONE_TIMES, LINK_PX, LINK_SCALE, LINK_SECONDS, PlateTracks


def _same(before, now, seconds=1.):
    """
    Args:
        before, now (list[tuple]): (x, y, scale) of the plates on two looks

    Returns:
        list[int | None]: Which plate of the first look each of the second one is, None for a new one
    """
    tracks = PlateTracks()
    first = tracks.look(100., [((x, y), scale) for x, y, scale in before])
    second = tracks.look(100. + seconds, [((x, y), scale) for x, y, scale in now])
    return [next((n for n, track in enumerate(first) if track is other), None) for other in second]


@pytest.mark.parametrize('now, seconds, same', [
    ([(640, 300, 1.)], 1., [0]),
    ([(640 + LINK_PX, 300, 1.)], 1., [0]),
    ([(641 + LINK_PX, 300, 1.)], 1., [None]),
    ([(640, 300, 1.)], LINK_SECONDS + .1, [None]),
    # Nearer to her
    ([(640, 300, LINK_SCALE)], 1., [0]),
    ([(640, 300, LINK_SCALE + .1)], 1., [None]),
    # A second one that may be it
    ([(660, 300, 1.), (710, 300, 1.)], 1., [None, None]),
    ([(645, 300, 1.), (645 + ALONE_SPEED + 6, 300, 1.)], 1., [0, None]),
    ([(645, 300, 1.), (645 + ALONE_SPEED + 6, 300, 1.)], 2., [None, None]),
    # Not one of another size
    ([(660, 300, 1.), (710, 300, 2.)], 1., [0, None]),
    ([], 1., []),
])
def test_one_plate(now, seconds, same):
    assert _same([(640, 300, 1.)], now, seconds) == same


def test_two_plates():
    apart = max(ALONE_TIMES * 30, ALONE_SPEED) + 40
    before = [(300, 300, 1.), (300 + apart, 300, 1.)]
    assert _same(before, [(330, 300, 1.), (310 + apart, 300, 1.)]) == [0, 1]
    # In another order
    assert _same(before, [(310 + apart, 300, 1.), (330, 300, 1.)]) == [1, 0]
    # They crossed, or one of them is gone: which one is left is not known
    close = [(300, 300, 1.), (360, 300, 1.)]
    assert _same(close, [(300, 300, 1.), (360, 300, 1.)]) == [None, None]
    assert _same(close, [(330, 300, 1.)]) == [None]


def test_a_look_that_misses_it():
    tracks = PlateTracks()
    first, = tracks.look(100., [((640, 300), 1.)])
    assert not tracks.look(101., []) and tracks.look(101.9, [((640, 300), 1.)]) == [first]
    assert first.first == 100. and first.last == 101.9
    assert tracks.look(104., [((640, 300), 1.)]) != [first]


def test_the_most_plates_from_here():
    tracks = PlateTracks()
    tracks.look(100., [((640, 300), 1.), ((200, 300), 1.)])
    track, = tracks.look(101., [((640, 300), 1.)])
    assert tracks.most == 2
    tracks.moved()
    assert tracks.most == 0 and tracks.look(101.5, [((640, 300), 1.)])[0] is not track
