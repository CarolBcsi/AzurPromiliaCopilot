"""Stop to verify each footstep on PL20401's upper bank."""
import math
import time

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from module.base.lang import game_lang
from tasks.combat.enemy import enemy_bars
from tasks.explore.minigames.cage_pursuit import engaged_after_walk
from tasks.explore.minigames.cage_route import WATERFALL_BANK, WATERFALL_STEPS, _bank_leg, _floor
from tasks.explore.minigames.camps import _close_plate, _protected
from tasks.map.control.joystick import walk_pulse
from tasks.map.control.waypoint import GotoController, MotionModel
from tasks.map.resource.resource import angle_diff, bearing


class _BankWalk:
    def __init__(self, ui, target, walk):
        self.ui = ui
        self.target = target
        self.walk = walk
        self.peak_hp = 0.
        self.last_view = None
        self.deadline = time.monotonic() + 50.

    def _frame(self):
        ui = self.ui
        image = ui.device.image
        if getattr(image, 'shape', None) != (720, 1280, 3):
            return 'stuck'
        for check, _ in ui.world_interrupts():
            if check():
                if check == ui.is_world_dead:
                    ui.handle_world_dead()
                if check == ui.is_world_combat:
                    logger.info(f'T28 pl={self.target.ref}: bank interrupted by world combat')
                return 'combat' if check == ui.is_world_combat else 'stuck'
        if (not ui.is_in_main() or ui.appear(POPUP_CONFIRM) or ui.is_flying() or ui.is_mounted()
                or ui.NAV_FLY or ui.nav_flying or ui.joystick.is_down):
            return 'stuck'
        interrupted = ui.nav_interrupted()
        if interrupted:
            logger.info(f'T28 pl={self.target.ref}: bank navigation interrupted ({interrupted})')
            return interrupted if interrupted in ('lost', 'timeout', 'combat') else 'stuck'
        fix = ui.minimap.update(image, rotation=False)
        here = fix.position
        if (not fix.local or fix.plane != self.target.plane or here is None or not all(map(math.isfinite, here))
                or not (fix.similarity >= .68 and fix.inlier >= .42) or fix.camera is None
                or not math.isfinite(fix.camera) or here[1] >= self.target.position[1]
                or ui.nav_gate_at(self.target.plane, here) or _protected(ui) or _close_plate(image)):
            return 'stuck'
        # No fight handler or attack here. The first sight of contact
        # or loss of health ends this approach, even between pulses.
        if not ui.is_hp_bar():
            return 'stuck'
        hp = ui.hp_ratio()
        if not ui.FLEE_HP <= hp <= 1. or hp < self.peak_hp:
            logger.info(f'T28 pl={self.target.ref}: bank health at {here} changed from {self.peak_hp:.3f} to {hp:.3f}')
            return 'combat'
        if engaged_after_walk(ui):
            # 21:50:23: lossy captures reduced a thin bar to one row.
            # Record the live evidence before the route releases the frame.
            bars = [(bar.x, bar.y, bar.w, bar.h) for bar in enemy_bars(image)[:4]]
            logger.info(f'T28 pl={self.target.ref}: bank contact at {here}, hp={hp:.3f}, '
                        f'combo={ui.is_combo()}, field={ui.is_field_combat()}, '
                        f'auto={ui.is_auto_fighting()}, bars={bars}')
            return 'combat'
        self.peak_hp = hp
        y, tracked = _floor(self.walk.mesh, here), ui.nav_height_here(here)
        if (y is None or tracked is None or not math.isfinite(y) or not math.isfinite(tracked)
                or abs(y - tracked) > 1.25 or abs(y - self.target.height) > 3.):
            return 'stuck'
        return fix

    def pair(self, start, radius, deadline, end=None):
        """Check every frame, including delayed frames from before the step."""
        deadline = min(self.deadline, deadline, time.monotonic() + 4.)
        previous = None
        coast = None
        for _ in self.ui.loop(skip_first=False, timeout=Timer(4., count=3)):
            if time.monotonic() >= deadline:
                return 'timeout'
            fix = self._frame()
            if isinstance(fix, str):
                return fix
            here = fix.position
            if math.dist(start, here) > radius:
                # 16:14:22 the controller stopped at (-124.92,145.4), then
                # coasted to (-125,147.9) on the same dry strip. Recheck
                # before the very first pulse only. Never chase a drift.
                if (end is not None or self.last_view is not None or start != WATERFALL_BANK
                        or self.target.ref != 20401 or self.target.plane != 101000 or game_lang() != 'cn'
                        or math.dist(here, (-125., 147.9)) > .6 or not .86 <= fix.similarity <= 1.
                        or fix.inlier < .55 or _bank_leg(self.ui, self.target, self.walk, start, here) is None
                        or _bank_leg(self.ui, self.target, self.walk, here, WATERFALL_STEPS[0]) is None):
                    logger.info(f'T28 pl={self.target.ref}: left the checked bank at {here}, '
                                f'{math.dist(here, start):.2f}m from {start} (limit {radius:.2f}m)')
                    return 'stuck'
                if coast is None:
                    coast, previous = here, None
                elif math.dist(coast, here) > .25:
                    return 'stuck'
            elif coast is not None:
                return 'stuck'
            view = self.ui.device.image[120:540:8, 240:1060:8].tobytes()
            if view == self.last_view:
                continue
            if end is not None:
                gap = math.dist(start, end)
                dx, dz = end[0] - start[0], end[1] - start[1]
                lateral = abs(dx * (here[1] - start[1]) - dz * (here[0] - start[0])) / gap
                if lateral > .8 or math.dist(here, end) > gap + .15:
                    return 'stuck'
                if math.dist(here, end) > gap - .12:
                    previous = None
                    continue
            if (previous and previous[1] != view and math.dist(previous[0].position, here) <= .35
                    and abs(angle_diff(previous[0].camera, fix.camera)) < 8.
                    and (end is None or math.dist(here, end) > .8 or math.dist(previous[0].position, end) <= 1.1)):
                if end is not None and _bank_leg(self.ui, self.target, self.walk, start, here) is None:
                    return 'stuck'
                if time.monotonic() >= deadline:
                    return 'timeout'
                self.last_view = view
                self.ui.nav_height_track(here)
                return fix
            previous = fix, view
        return 'stuck'

    def leg(self, fix, end):
        # 06:31:14: even with run=False, two more frames after a
        # release at (-124.2,151.1) preceded a fix at (-117.5,148.7).
        # Queue release with the touch and never steer a moving correction.
        # A 640 ms step at 1.3 m/s covers .832 m before coasting.
        # The longest legs (5.9 + 2.25 m, 3.29 + .8 m) need 9 and
        # 4 steps to reach the .8 m circle. Allow one extra on each.
        remaining = 10 if end == WATERFALL_STEPS[0] else 5
        deadline = min(self.deadline, time.monotonic() + 10.)
        while math.dist(fix.position, end) > .8:
            if remaining == 0:
                return 'timeout'
            remaining -= 1
            start = fix.position
            gap = math.dist(start, end)
            radius = min(1.8, gap + .45, self.target.position[1] - start[1] - .1)
            if radius < .8 or _bank_leg(self.ui, self.target, self.walk, start, end) is None:
                return 'stuck'
            if radius > gap:
                beyond = tuple(a + (b - a) * radius / gap for a, b in zip(start, end))
                if _bank_leg(self.ui, self.target, self.walk, start, beyond) is None:
                    return 'stuck'
            # Limit the command for a walk at nearly twice the measured
            # speed. Only the next fixes tell how far the player moved.
            duration = min(round((gap - .5) * 1000 / MotionModel.WALK_SPEED), round((radius - .2) * 1000 / 2.5))
            if time.monotonic() + duration / 1000 + .15 >= deadline:
                return 'timeout'
            heading = bearing(start, end) - fix.camera - GotoController.CONE_OFFSET
            logger.info(f'T28 pl=20401: bank step {start} towards {end}, {duration}ms')
            walk_pulse(self.ui.device, heading, duration)
            # At .8 s/frame the two fresh fixes plus one delayed frame
            # take 2.4 s. Credit only time spent reading after release.
            released = time.monotonic()
            if released >= deadline:
                return 'timeout'
            fix = self.pair(start, radius, deadline + 2.4, end)
            if isinstance(fix, str):
                return fix
            deadline = min(self.deadline, deadline + min(2.4, time.monotonic() - released))
            if time.monotonic() >= deadline:
                return 'timeout'
        return fix


def walk_bank_steps(ui, target, walk):
    """Only the two checked, on-foot legs after dismounting at the inland bank."""
    bank = _BankWalk(ui, target, walk)
    with ui.joystick:
        fix = bank.pair(WATERFALL_BANK, 2.25, time.monotonic() + 4.)
        if isinstance(fix, str):
            logger.info(f'T28 pl={target.ref}: bank not verified after dismount ({fix})')
            return fix
        for end in WATERFALL_STEPS:
            fix = bank.leg(fix, end)
            if isinstance(fix, str):
                return fix
        return fix.position
