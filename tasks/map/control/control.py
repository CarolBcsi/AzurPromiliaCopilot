"""
Walk on the world HUD with the minimap and the joystick, in world metres. SRC MapControl, for 2 to 5 frames
per second: every frame the minimap gives the position, GotoController (waypoint.py) decides, the joystick acts.

    self.map_init(100000, position=teleport.landing)
    self.goto(Waypoint((-220.0, -596.6)), Waypoint((-208.4, -598.7)).walk())
"""
import time

from alasio.ext.cache import cached_property
from alasio.logger import logger

from tasks.base.ui import UI
from tasks.map.control.joystick import Joystick
from tasks.map.control.waypoint import GotoController, Waypoint, ensure_waypoints
from tasks.map.minimap.minimap import MinimapTracker
from tasks.map.resource.resource import angle_diff


class MapControl(UI):
    # Seconds between two screenshots while walking, the loop is about 0.3 s with ADB screenshots
    GOTO_SCREENSHOT_INTERVAL = 0.1

    @cached_property
    def minimap(self) -> MinimapTracker:
        return MinimapTracker()

    @cached_property
    def joystick(self) -> Joystick:
        return Joystick(self.device)

    # Camera bearing learnt by the last walk, None if unknown
    map_camera = None

    def map_init(self, plane, position=None, radius=None):
        """
        Args:
            plane: MapPlane keyword or plane id
            position: (x, z) where the character is, e.g. Teleport.landing, None to search the whole plane
            radius: Metres around `position` to search
        """
        self.minimap.set_plane(plane, position=position, radius=radius)
        self.map_camera = None

    def map_screenshot(self):
        """
        Returns:
            float: Time of the frame
        """
        start = time.time()
        self.device.screenshot()
        return (start + time.time()) / 2

    def _goto(self, waypoint: Waypoint, end=True):
        """
        Point to point walk.

        Returns:
            list[str]: 'arrive', or why it stopped: 'stuck', 'lost', 'timeout', or the name of an expected end
        """
        logger.hr('Goto', level=2)
        logger.info(f'Goto {waypoint}, end={end}')
        controller = GotoController(waypoint, end=end, camera=self.map_camera)
        joystick = self.joystick
        self.device.stuck_record_clear()
        self.device.click_record_clear()
        while 1:
            now = self.map_screenshot()

            # End
            for expected in waypoint.expected_end:
                if callable(expected) and expected():
                    logger.info(f'Walk result: {expected.__name__}')
                    joystick.release()
                    return [expected.__name__]

            # The minimap only shows on the world HUD
            if not self.is_in_main():
                joystick.release()
                if self.ui_additional():
                    continue
                continue

            result = self.minimap.update(self.device.image, now=now, rotation=False)
            if result.position is not None:
                # Walking is progress, the stuck detection of the device is for screens that never change
                self.device.stuck_record_clear()
            controller.camera_hint(result.camera)
            command = controller.step(result.position, now, age=time.time() - now, local=result.local)
            logger.info(f'{result} -> {command.action} {command.bearing:.0f} run={command.run} '
                        f'camera={command.camera:.0f}')
            if command.action == 'steer':
                joystick.camera = command.camera
                joystick.steer(command.bearing, run=command.run)
            elif command.action == 'jump':
                joystick.camera = command.camera
                joystick.steer(command.bearing, run=command.run)
                joystick.jump()
            elif command.action == 'release':
                joystick.release()
            if command.is_end:
                if controller.camera is not None:
                    self.map_camera = controller.camera
                if end or command.action != 'arrive':
                    joystick.release()
                logger.info(f'Goto {waypoint}: {command.action}, at {result.position}')
                return [command.action]

    def camera_set(self, target, threshold=15, trials=5):
        """
        Turn the camera to a world bearing, closed loop on the view cone of the minimap.

        Args:
            target (float): World bearing, degrees
            threshold (float):
            trials (int): Drags at most

        Returns:
            bool: If the camera is within the threshold
        """
        for _ in range(trials + 1):
            now = self.map_screenshot()
            result = self.minimap.update(self.device.image, now=now)
            if result.camera is None:
                logger.warning('Camera set: the view cone is not readable')
                return False
            diff = angle_diff(target, result.camera)
            if abs(diff) <= threshold:
                self.map_camera = result.camera
                return True
            # Ask for a bit less than the difference, the drag tends to turn more than asked
            self.joystick.camera_turn(diff * 0.7)
        return False

    def goto(self, *waypoints):
        """
        Go along a list of positions.

        Args:
            waypoints: (x, z) positions or Waypoint objects

        Returns:
            list[str]: Results of the waypoints, 'arrive' for each one reached
        """
        logger.hr('Goto', level=1)
        waypoints = ensure_waypoints(waypoints)
        logger.info(f'Go along {len(waypoints)} waypoints')
        self.device.screenshot_interval_set(self.GOTO_SCREENSHOT_INTERVAL)
        results = []
        try:
            with self.joystick:
                for index, waypoint in enumerate(waypoints):
                    end = index == len(waypoints) - 1
                    result = self._goto(waypoint, end=end)
                    results += result
                    if result != ['arrive']:
                        logger.warning(f'Goto stopped at {waypoint}: {result}')
                        break
        finally:
            self.device.screenshot_interval_set()
        return results
