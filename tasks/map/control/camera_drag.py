"""
How far a drag turns the view, measured on the player's own drags.

The camera speed is a setting of the game and the drag reaches it by different ways (a cloud stream, MaaTouch on an
emulator), so one constant is right for nobody in particular. Joystick asks CameraDrag for the pixels of a turn and
tells it of every drag, the view cone of the minimap tells it where the view ended. Only clean turns count: a cone read
shortly before the drag, two alike after the view stopped, and nothing else that moves the view in between.

Measured 12-22/23: 39 drags in cloud frames .35 degrees per pixel (sd 4.5 degrees, the same to both sides and for 20 to
250 px), 91 turns in the logs of 12-05..22 .35. The looks round of the kibo farm, 60 degrees each, give the JP phone
(MaaTouch) the same value as the cloud: 176 and 244 turns.
"""
import time

from alasio.logger import logger

from module.config.config_file import ConfigFile
from tasks.map.resource.resource import angle_diff

# Degrees the view turns per pixel of drag, until the player's own turns are measured
TURN_PER_PX = .35
# Seconds from the end of a drag until the view stands: it starts .2 s later and turns for about a second
TURN_SECONDS = 1.2


class CameraDrag:
    # What a measured turn can be, degrees per pixel: a drag that did not turn the view (a target locked on holds it) or
    # a misread cone says nothing about the speed
    RANGE = (.15, .625)
    # Pixels of a drag worth measuring: the cone is read to 2-4 degrees, and a turn near 180 has no side
    PX = (60, 330)
    # The last turns that count, and how many it takes to outvote TURN_PER_PX
    KEEP = 9
    ENOUGH = 5
    # Seconds a cone read before the drag stays good, and after its end until a turn is given up
    BEFORE = 2.
    GIVE_UP = 6.
    # Degrees between two reads of a view that stands
    ALIKE = 4.

    def __init__(self, config=None, way='touch'):
        """
        Args:
            config: Config, or its name, the turns are kept with it. None to learn for this object only
            way (str): How the drags reach the game, every way has its own turns
        """
        name = config if isinstance(config, str) else getattr(config, 'config_name', None)
        # Configs named __*__ are templates and tests
        keep = isinstance(name, str) and name and not name.startswith('__')
        self.file = ConfigFile(name, 'camera_drag') if keep else None
        self.way = way
        self.turns = []
        if self.file is not None and self.file.exists():
            turns = self.file.load().get(way, [])
            self.turns = [t for t in turns if self.RANGE[0] <= t <= self.RANGE[1]][-self.KEEP:]
        self.told = self.per_px
        self.seen = None
        self.drag = None
        # When the last drag ended
        self.ended = 0.

    @property
    def per_px(self):
        """
        Returns:
            float: Degrees the view turns per pixel
        """
        turns = sorted(self.turns + [TURN_PER_PX] * (self.ENOUGH - len(self.turns)))
        middle = len(turns) // 2
        return turns[middle] if len(turns) % 2 else (turns[middle - 1] + turns[middle]) / 2

    @property
    def sure(self):
        """
        Returns:
            bool: Whether enough turns were measured, before that a turn is worth the wait for its end
        """
        return len(self.turns) >= self.ENOUGH

    def moved(self):
        """Something else than a drag moves the view: she walks, flies, a target is locked on"""
        self.seen = self.drag = None

    def dragged(self, px, now=None):
        """
        Args:
            px (float): Pixels of a drag that just ended, positive to the right
            now (float):
        """
        now = self.ended = time.time() if now is None else now
        if self.drag is not None:
            # On top of a turn that has not ended: measured as one
            self.drag = self.drag[0], self.drag[1] + px, now
        elif self.seen is not None and now - self.seen[1] <= self.BEFORE:
            self.drag = self.seen[0], px, now
        self.seen = None

    def cone(self, camera, now=None):
        """
        Args:
            camera (float): Bearing of the view cone
            now (float):

        Returns:
            float: Degrees turned by the last drag if this read completes a measurement, else None
        """
        now = time.time() if now is None else now
        last, self.seen = self.seen, (camera, now)
        if self.drag is None:
            return None
        before, px, end = self.drag
        if now - end > self.GIVE_UP:
            self.drag = None
            return None
        if now - end < TURN_SECONDS:
            self.seen = None
            return None
        if last is None or abs(angle_diff(camera, last[0])) > self.ALIKE:
            return None
        self.drag = None
        turned = angle_diff(camera, before)
        if px * turned < 0 and abs(px * self.per_px) > 90:
            # Past the half circle
            turned += 360 if px > 0 else -360
        logger.info(f'Camera turned {turned:.0f} of {px * self.per_px:.0f}')
        self.learn(px, turned)
        return turned

    def learn(self, px, turned):
        if not self.PX[0] <= abs(px) <= self.PX[1] or not self.RANGE[0] <= turned / px <= self.RANGE[1]:
            return
        before = self.per_px
        self.turns = (self.turns + [round(turned / px, 3)])[-self.KEEP:]
        now = self.per_px
        if abs(now / self.told - 1) > .1:
            logger.info(f'Camera drag: {1 / now:.2f} px per degree here, not {1 / self.told:.2f}')
            self.told = now
        if self.file is not None and (len(self.turns) <= self.ENOUGH or abs(now / before - 1) > .02):
            data = self.file.load() if self.file.exists() else {}
            data[self.way] = self.turns
            self.file.save(data)
