"""How old the picture is, for what is done at a time instead of at a look."""
import time

from alasio.base.timer import Timer

# Seconds until an exit that is still on the screen is touched again: the page takes no touch while it comes in
EXIT_AGAIN = 2.
# Seconds from the picture to the answer in the rounds the releases were measured in (12-13 to 12-21)
PICTURE_AGE = .2


def picture_age(device):
    """
    Returns:
        float: Seconds since the picture on the device came from the game, None for a device that does not know it
    """
    taken = getattr(device, 'frame_time', None)
    return max(0., time.time() - taken) if isinstance(taken, float) else None


def older_by(device):
    """
    Returns:
        float: Seconds until the picture on the device is PICTURE_AGE old, below 0 when it is older. 0 for a device that
            does not know the time of its picture
    """
    age = picture_age(device)
    return 0. if age is None else PICTURE_AGE - age


class SinceTouch(Timer):
    """
    Time from a touch to the picture on the device. On a stream that stands still a page is on the screen for seconds
    after it took the touch, and says nothing.
    """

    def __init__(self, device, limit):
        super().__init__(limit)
        self.device = device

    def reached(self):
        return not self.started() or self.current_time() - (picture_age(self.device) or 0.) >= self.limit
