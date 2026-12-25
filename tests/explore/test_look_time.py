"""Times counted from the picture, not from the look at it."""
from types import SimpleNamespace

import pytest

from tasks.explore.minigames import look_time
from tasks.explore.minigames.look_time import SinceTouch


@pytest.mark.parametrize('stream', ['plays', 'stands', 'has no time'])
def test_a_page_is_touched_again_once_the_picture_is_from_after_the_touch(clock, monkeypatch, stream):
    monkeypatch.setattr(look_time.time, 'time', lambda: 1000. + clock.now)
    device = SimpleNamespace()
    again = SinceTouch(device, 2.)
    # The first touch waits for nothing
    assert again.reached()
    again.reset()
    touched, reached = clock.now, None
    while reached is None:
        clock.tick(.25)
        gone = clock.now - touched
        if stream != 'has no time':
            # JP 12-24: the picture stood still for 5 s
            device.frame_time = 1000. + (clock.now if stream == 'plays' or gone > 5. else touched)
        if again.reached():
            reached = gone
    assert reached == pytest.approx(5.25 if stream == 'stands' else 2.)
