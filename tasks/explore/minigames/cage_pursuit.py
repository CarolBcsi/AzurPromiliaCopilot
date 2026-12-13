"""Refresh the first rescue encounter before a manual field action can carry the rider out of it."""
import math
from contextlib import contextmanager

from assets.base.popup.asset import POPUP_CONFIRM
from tasks.combat.boss_catch import boss_active_layer_ratio, boss_hp_ratio
from tasks.combat.enemy import enemy_bars
from tasks.combat.field import ENEMY_TOP_BAR_Y, FAR_BAR_HEIGHT
from tasks.explore.minigames.camps import _close_plate, _protected
from tasks.map.control.waypoint import GotoController


def engaged_after_walk(ui):
    """A live combo or a bar may suppress a new provocation, never authorize one."""
    image = ui.device.image
    if getattr(image, 'shape', None) != (720, 1280, 3) or not hasattr(ui, 'is_combo'):
        return False
    # PL20398 and PL20401 both gained a combo during the approach.
    # PL20399 showed bars before the combo counter became visible.
    return bool(ui.is_combo() or ui.is_field_combat() or ui.is_auto_fighting() or enemy_bars(image))


class _CagePursuit:
    def __init__(self, spec, cage, deadline, now):
        self.spec = spec
        self.cage = cage[:2]
        self.deadline = deadline
        self.now = now
        self.since = None

    def _outward(self, fix, bars):
        here = fix.position
        if not bars:
            # PL20399: at 11.21 m the combo remained without any visible
            # bar, followed by a lunge to 14.33 m on the next sample.
            if self.spec.id == 20401:
                return here[1] >= self.cage[1] - 4.25 and abs(here[0] - self.cage[0]) <= 3.
            return math.dist(here, self.cage) >= 8.5
        if any(b.y <= ENEMY_TOP_BAR_Y or b.h > FAR_BAR_HEIGHT or b.y >= 300 for b in bars):
            return False
        if fix.camera is None or not math.isfinite(fix.camera):
            return True
        # Match the field controller's next .6 s joystick hold plus coast.
        dx = max(-1., min(1., (bars[0].center[0] - 640) / 320.))
        angle = math.radians(fix.camera + GotoController.CONE_OFFSET) + math.atan(dx)
        end = here[0] + 5. * math.sin(angle), here[1] + 5. * math.cos(angle)
        if self.spec.id == 20401:
            guard = self.spec.object_world_pos(self.spec.objects_by_tag('group01')[0])
            return math.dist(end, guard[:2]) > 14. or end[1] > self.cage[1] + 7.5
        return math.dist(end, self.cage) > 12.

    def hold(self, ui, bars):
        """Only veto actions. The original observer still owns every hard boundary and drift recheck."""
        from tasks.explore.minigames.escort import _CageBoundary, _rescue_frame

        stamp = self.now()
        image = ui.device.image
        if (stamp >= self.deadline or (self.since is not None and stamp - self.since >= 2.5)
                or not ui.is_in_main() or ui.appear(POPUP_CONFIRM) or ui.is_mounted() or ui.is_flying()
                or not _rescue_frame(image) or boss_hp_ratio(image) is not None
                or boss_active_layer_ratio(image) is not None):
            ui.control_release()
            raise _CageBoundary
        # The world census normally refreshes only every 1.5 s. On PL20398
        # 5.33 -> 6.93 -> 9.16 m took 1.42 s, then the next fix exceeded 12 m.
        try:
            fix = ui.minimap.update(image, rotation=False)
        except _CageBoundary:
            ui.control_release()
            raise
        if (not fix.local or fix.plane != self.spec.plane or fix.position is None
                or not all(map(math.isfinite, fix.position)) or not (fix.similarity >= .68 and fix.inlier >= .42)
                or _protected(ui) or _close_plate(image) or self.now() >= self.deadline):
            ui.control_release()
            raise _CageBoundary
        if self._outward(fix, bars):
            ui.control_release()
            if self.since is None:
                self.since = stamp
            return True
        self.since = None
        return False


@contextmanager
def watch_cage(ui, spec, cage, deadline, now):
    previous = getattr(ui, '_mg_camp_pursuit', None)
    ui._mg_camp_pursuit = _CagePursuit(spec, cage, deadline, now)
    try:
        yield
    finally:
        ui._mg_camp_pursuit = previous
