"""How old the picture is, for what is done at a time instead of at a look."""
import time

# Seconds until an exit that is still on the screen is touched again: the page takes no touch while it comes in
EXIT_AGAIN = 2.
# Seconds from the picture to the answer in the rounds the releases were measured in (12-13 to 12-21)
PICTURE_AGE = .2


def older_by(device):
    """
    Returns:
        float: Seconds until the picture on the device is PICTURE_AGE old, below 0 when it is older. 0 for a device that
            does not know the time of its picture
    """
    taken = getattr(device, 'frame_time', None)
    if not isinstance(taken, float):
        return 0.
    return PICTURE_AGE - max(0., time.time() - taken)
