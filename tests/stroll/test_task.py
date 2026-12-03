"""
The flow of the Stroll task on 夏露露村 (small, planned in a second), the device faked: big map checks and teleports
answer from a set of activated teleports, the walk moves the character along the way it was given and reports a fix
every few metres (the task's own fix hook uses 集中 on them), the button glows after a tap.
"""
import math

import pytest

import tasks.stroll.stroll as stroll_module
from module.config.config import Config
from module.config.config_file import ConfigFile
from tasks.map.keywords import MapPlane, Teleport
from tasks.stroll.progress import DONE, FIRST, StrollProgress
from tasks.stroll.stroll import Stroll
from tests.sim import SimDevice

VILLAGE = MapPlane.find(200000)
# 夏露露村 of 新芽山谷 and 夏露露村·星脉节点, both landing in the village
ACTIVATED = {1000100, 2000001}


class Interrupted(Exception):
    pass


class FakeResult:
    camera = None


class FakeMinimap:
    def __init__(self):
        self.plane = 0
        self.position = None
        self.result = FakeResult()


class FakeJoystick:
    def __init__(self, main):
        self.main = main
        self.taps = []

    def tap(self, point):
        self.taps.append(point)
        self.main.glow = 1

    def release(self):
        pass


class FakeStroll(Stroll):
    """Stroll with the world faked, see the module docstring"""
    STEP = 5.

    def setup(self, folder, activated=ACTIVATED, locked_at_teleport=(), stuck=(), interrupt_leg=None):
        self.__dict__['stroll_progress'] = StrollProgress(ConfigFile('test', 'stroll', folder=str(folder)))
        self.__dict__['minimap'] = FakeMinimap()
        self.__dict__['joystick'] = FakeJoystick(self)
        self.config.task_switched = lambda: False
        self.activated = set(activated)
        # Teleports the big map shows activated but that do not teleport (the record was wrong)
        self.locked_at_teleport = set(locked_at_teleport)
        # Positions whose walk comes back stuck once
        self.stuck = list(stuck)
        self.interrupt_leg = interrupt_leg
        self.misread = set()
        # (legs walked, teleport id): the teleport is activated after that many legs (by the player, meanwhile)
        self.activate_after = None
        self.legs_walked = 0
        self.glow = 0
        self.checks = []
        self.teleports = []
        self.walks = []
        self.teleport_locked = set()
        return self

    # The world
    def teleport_activated(self, teleport):
        self.checks.append(teleport.id)
        if teleport.id in self.misread:
            # Read wrong once (a name misread on the world map)
            self.misread.discard(teleport.id)
            return False
        return teleport.id in self.activated

    def teleport(self, teleport):
        self.teleports.append(teleport.id)
        if teleport.id not in self.activated or teleport.id in self.locked_at_teleport:
            self.teleport_locked.add(teleport)
            return False
        self.map_init(teleport.arrival_plane, teleport.landing)
        return True

    def teleport_nearest(self, plane, position):
        candidates = [t for t in Teleport.instances.values() if t.id in self.activated and t.landing
                      and t.arrival_plane_id == MapPlane.find(plane).id and t not in self.teleport_locked]
        if not candidates:
            return None
        best = min(candidates, key=lambda t: math.dist(t.landing, position))
        return best if self.teleport(best) else None

    def map_init(self, plane, position=None, radius=None):
        self.minimap.plane = MapPlane.find(plane).id
        self.minimap.position = tuple(position) if position is not None else None

    def world_position(self):
        if not self.minimap.plane or self.minimap.position is None:
            return None
        return MapPlane.find(self.minimap.plane), self.minimap.position

    def world_goto(self, plane, position, threshold=None):
        teleport = self.teleport_nearest(plane, position)
        if teleport is None:
            return False
        return self.route_walk([], stroll_module.RouteStop(position=position, kind='goto')) == 'arrive'

    def world_teleports_load(self):
        return None

    def world_teleports_save(self, record):
        pass

    def ui_goto_main(self):
        return True

    def appear(self, button, interval=0, similarity=None):
        return True

    def stroll_leg(self, plane, leg):
        self.legs_walked += 1
        if self.interrupt_leg is not None and self.legs_walked == self.interrupt_leg:
            raise Interrupted
        if self.activate_after is not None and self.legs_walked == self.activate_after[0]:
            self.activated.add(self.activate_after[1])
        return super().stroll_leg(plane, leg)

    def route_walk(self, via, stop, threshold=None):
        """Walk the way point by point, a fix every STEP metres"""
        points = [tuple(p[:2]) for p in via] + [tuple(stop.position[:2])]
        self.walks.append(points[-1])
        here = self.minimap.position
        for target in points:
            if any(math.dist(target, s) < 1. for s in self.stuck):
                self.stuck = [s for s in self.stuck if math.dist(target, s) >= 1.]
                return 'stuck'
            length = math.dist(here, target) if here is not None else 0.
            steps = max(1, int(length // self.STEP))
            for k in range(1, steps + 1):
                t = k / steps
                position = (here[0] + (target[0] - here[0]) * t, here[1] + (target[1] - here[1]) * t) \
                    if here is not None else target
                self.minimap.position = position
                self.nav_track_add(position)
            here = target
            self.minimap.position = here
        return 'arrive'


@pytest.fixture
def fake(tmp_path, monkeypatch):
    # The glow of the button after a tap, and no images written by the task
    monkeypatch.setattr(stroll_module, 'is_scan_fired', lambda image: _glow())
    monkeypatch.setattr(stroll_module, 'image_save', lambda file, image: None)
    monkeypatch.setattr(stroll_module, 'save_image', lambda image, file: None)
    made = []

    def _glow():
        main = made[-1]
        if main.glow:
            main.glow -= 1
            return True
        return False

    def build(**kwargs):
        config = Config('template', task='Stroll')
        main = FakeStroll(config, device=SimDevice(), task='Stroll')
        main.setup(tmp_path, **kwargs)
        main.stroll_planes = lambda: [VILLAGE]
        main.config.Scheduler.Enable = True
        made.append(main)
        return main

    return build


def test_sweep(fake):
    main = fake()
    main.run()
    progress = main.stroll_progress
    state = progress.plane(VILLAGE.id)
    # Both teleports read once, the sweep is complete and the tool turned itself off
    assert sorted(main.checks) == sorted(ACTIVATED)
    assert state['round'] == DONE and not progress.running
    assert main.config.Scheduler.Enable is False
    # 集中 every 30 m on the way, the village swept whole
    scans = progress.scans(VILLAGE.id)
    assert len(scans) >= 10
    gaps = [math.dist(a, b) for a, b in zip(scans, scans[1:])]
    assert min(gaps) >= 29.
    assert progress.share(VILLAGE.id, 100., True) > 0.999
    assert main.config.StrollVillage.Value > 99.9
    assert state['done'] >= state['planned']['legs'] and state['given_up'] == 0


def test_resume(fake):
    first = fake(interrupt_leg=3)
    with pytest.raises(Interrupted):
        first.run()
    progress = first.stroll_progress
    assert progress.running and progress.next_leg(VILLAGE.id) == 2
    key = progress.plane(VILLAGE.id)['key']
    scans = len(progress.scans(VILLAGE.id))
    # A rerun goes on from the third leg: no big map checks, the same plan, the scans kept
    again = fake()
    again.run()
    assert again.checks == []
    state = again.stroll_progress.plane(VILLAGE.id)
    assert state['round'] == DONE
    assert len(again.stroll_progress.scans(VILLAGE.id)) > scans
    assert again.stroll_progress.share(VILLAGE.id, 100., True) > 0.999
    assert key


def test_point_not_reached(fake):
    # Find the plan's second leg first, then make its first point stuck once
    probe = fake()
    plan = probe.stroll_plan(VILLAGE, [Teleport.instances[k] for k in sorted(ACTIVATED)])
    point = plan.legs[1].stops[0].position
    main = fake(stuck=[point])
    main.stroll_progress.planes = {}
    main.run()
    progress = main.stroll_progress
    # The point is remembered, the leg went on from its next point (done, not given up), the sweep is complete
    assert len(progress.failed(VILLAGE.id)) == 1
    state = progress.plane(VILLAGE.id)
    assert state['given_up'] == 0 and state['done'] >= len(plan.legs)
    assert progress.is_done(VILLAGE.id)
    assert progress.share(VILLAGE.id, 100., True) > 0.99


def test_teleport_locked(fake):
    # The big map said activated, the teleport of the plan's first leg does not go: plan again without it, the sweep
    # is still complete from the other landing
    probe = fake()
    first = probe.stroll_plan(VILLAGE, [Teleport.instances[k] for k in sorted(ACTIVATED)]).legs[0].teleport
    other = (ACTIVATED - {first}).pop()
    main = fake(locked_at_teleport={first})
    main.stroll_progress.planes = {}
    main.run()
    progress = main.stroll_progress
    assert progress.is_done(VILLAGE.id)
    assert progress.teleport_known(Teleport.instances[first]) is False
    assert first in main.teleports and other in main.teleports
    assert progress.share(VILLAGE.id, 100., True) > 0.99
    assert progress.plane(VILLAGE.id)['given_up'] >= 1


def test_no_landing(fake):
    # Nothing activated that lands in the village: nothing to walk, done at once
    main = fake(activated=set())
    main.run()
    progress = main.stroll_progress
    assert progress.is_done(VILLAGE.id)
    assert not progress.scans(VILLAGE.id)
    assert main.teleports == []
    assert progress.plane(VILLAGE.id)['round'] == DONE
    assert FIRST < DONE


def test_misread_read_again(fake):
    # A teleport read locked once is read again, the second read counts
    main = fake()
    main.misread = {2000001}
    main.stroll_progress.planes = {}
    main.run()
    assert main.checks.count(2000001) == 2
    assert main.stroll_progress.teleport_known(Teleport.instances[2000001]) is True


def test_activated_meanwhile(fake):
    # Only 夏露露村 of 新芽山谷 activated at the start; 夏露露村·星脉节点 is activated during the sweep: the end of the
    # round reads the locked one again and the sweep goes on with it
    main = fake(activated={1000100})
    main.activate_after = (2, 2000001)
    main.run()
    progress = main.stroll_progress
    assert progress.is_done(VILLAGE.id)
    assert progress.teleport_known(Teleport.instances[2000001]) is True
    # Read twice at the start (locked, read again), then again after the round
    assert main.checks.count(2000001) >= 3
    assert progress.share(VILLAGE.id, 100., True) > 0.99
