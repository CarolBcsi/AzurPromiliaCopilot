"""The walk to a guard of a camp with the eye on his plate (camp_defeat._follow)"""
import math
from types import SimpleNamespace

import pytest

from tasks.explore.minigames import camp_defeat
from tasks.explore.minigames.camp_labels import CONFIRMED, EMPTY, TAG_PX, Reading
from tasks.explore.minigames.data import minigame_spec
from tasks.kibo.plate import KiboPlate
from tasks.kibo.plate_view import PLATE_METRES
from tasks.map.resource.const import CAMERA_BACK
from tasks.map.resource.resource import view_shown

RUN, WALK = 5., 1.7


class Field:
    """
    Her and the kibo around her in metres, she at the start of the axes. Each picture shows the plates of those in view,
    where the camera behind her has them.
    """

    def __init__(self, clock, *kibo, picture=.3):
        """
        Args:
            kibo (tuple): x, z of each and its steps in x and z, metres a second
            picture (float): Seconds between two pictures
        """
        self.clock = clock
        self.kibo = [[x, z, dx, dz] for x, z, dx, dz in kibo]
        self.picture = picture
        self.at = [0., 0.]
        self.view = 0.
        self.step = 0.
        self.push = None
        self.runs = 0
        self.asked = 0
        # Pictures without any plate: a tree in between
        self.hidden = ()
        self.busy_after = None
        self.minimap = SimpleNamespace(position=(0., 0.), update=lambda *a, **k: SimpleNamespace(position=(0., 0.)))
        self.device = SimpleNamespace(image=None)
        self.joystick = self
        self.camera = 200.

    def _pass(self, seconds):
        self.clock.sleep(seconds)
        for kibo in self.kibo:
            kibo[0] += kibo[2] * seconds
            kibo[1] += kibo[3] * seconds
        if self.push is not None:
            angle = math.radians(self.push)
            self.at[0] += self.step * seconds * math.sin(angle)
            self.at[1] += self.step * seconds * math.cos(angle)

    def loop(self, skip_first=True, timeout=None):
        timeout.start()
        while not timeout.reached():
            self._pass(self.picture)
            self.asked += 1
            yield self.asked

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.push = None

    def steer(self, bearing, run=False):
        self.push = self.view + bearing - self.camera
        self.step = RUN if run else WALK
        self.runs += run

    def camera_turn(self, degree):
        self.view += degree
        self.camera += degree
        return True

    def _mg_settle(self, seconds):
        self._pass(seconds)

    def off(self, index=0):
        """Metres from her to a kibo"""
        return math.dist(self.at, self.kibo[index][:2])

    def shown(self, index):
        """
        Returns:
            KiboPlate | None: Its plate on the picture, for a .scale of its true size
        """
        dx, dz = self.kibo[index][0] - self.at[0], self.kibo[index][1] - self.at[1]
        angle = math.radians(self.view)
        spot = dx * math.cos(angle) - dz * math.sin(angle), dx * math.sin(angle) + dz * math.cos(angle)
        shown = view_shown(spot)
        if shown is None or not 150 < shown[0] < 1100:
            return None
        return KiboPlate((int(shown[0]), 200), .8, scale=PLATE_METRES / math.hypot(spot[0], spot[1] + CAMERA_BACK))

    def field_plates_shown(self):
        plates = [self.shown(k) for k in range(len(self.kibo))] if self.asked not in self.hidden else []
        return [plate for plate in plates if plate is not None]

    def tag(self, index=0):
        plate = self.shown(index)
        h = TAG_PX * plate.scale
        return int(plate.icon[0] - 3 * h), int(plate.icon[1] - h / 2), int(h)


@pytest.fixture
def field(clock, monkeypatch):
    fields = []

    def make(*kibo, **kwargs):
        fields.append(Field(clock, *kibo, **kwargs))
        return fields[-1]

    monkeypatch.setattr(camp_defeat.time, 'monotonic', clock.perf_counter)
    monkeypatch.setattr(camp_defeat, 'plate_scale', lambda image, plate: plate.scale)
    monkeypatch.setattr(camp_defeat, '_busy', lambda ui: ui.busy_after is not None and ui.asked > ui.busy_after)
    return make


SPEC = minigame_spec(10307)


@pytest.mark.parametrize('kibo', [
    # Right ahead, aside, walking across, away from her, and towards her
    (0., 9., 0., 0.), (4., 7., 0., 0.), (-3., 8., 1., 0.), (0., 6., 0., 1.), (1., 11., 0., -1.5)])
@pytest.mark.parametrize('picture', [.2, .5, .8])
def test_she_reaches_him_wherever_he_walks(field, kibo, picture):
    ui = field(kibo, picture=picture)
    assert camp_defeat._follow(ui, SPEC, ui.tag())
    # The lock-on takes him there, and she did not run past him
    assert ui.off() < 2.5 and ui.push is None
    # Pictures that far apart are walked by
    assert ui.runs == 0 or picture < camp_defeat.RUN_PICTURE


def test_one_at_the_edge_is_turned_to_first(field):
    # PL10307 JP 12-26 18:25: at the edge of the picture, beside her
    ui = field((5., 3.5, 0., .5))
    assert camp_defeat._follow(ui, SPEC, ui.tag()) and 40. < ui.view < 70. and ui.off() < 2.5


def test_a_picture_without_his_plate_is_passed_by_one_second_is_not(field):
    ui = field((0., 9., 0., 0.))
    ui.hidden = 2, 3
    assert camp_defeat._follow(ui, SPEC, ui.tag())
    ui = field((0., 9., 0., 0.))
    ui.hidden = range(3, 40)
    assert not camp_defeat._follow(ui, SPEC, ui.tag())
    assert ui.push is None and ui.asked < 9
    # Not there from the start
    ui = field((0., 9., 0., 0.))
    ui.hidden = range(40)
    assert not camp_defeat._follow(ui, SPEC, ui.tag()) and ui.at == [0., 0.]


def test_the_plate_of_another_one_is_not_followed(field):
    ui = field((0., 9., 0., 0.), (6., 9., 0., 0.))
    assert camp_defeat._follow(ui, SPEC, ui.tag()) and ui.off(0) < 2.5
    # His plate goes and the other one stands far from where it was
    ui = field((0., 9., 0., 0.), (8., 9., 0., 0.))
    tag = ui.tag()
    ui.kibo[0][:2] = 0., -30.
    assert not camp_defeat._follow(ui, SPEC, tag)


def test_a_fight_on_the_way_stops_her(field):
    ui = field((0., 14., 0., 0.))
    ui.busy_after = 2
    assert not camp_defeat._follow(ui, SPEC, ui.tag()) and ui.push is None and ui.asked == 3


def _readings(monkeypatch, *readings):
    """Reads what is given, one after the other; the list tells which guards each look knew"""
    queue, asked = list(readings), []

    def read(ui, reader, timeout=None, corridor=None, known=()):
        asked.append(known)
        return queue.pop(0)

    monkeypatch.setattr(camp_defeat, 'read_guards', read)
    return asked


def test_close_in_confirms_with_one_look_after_he_was_in_view_all_the_way(field, monkeypatch):
    ui = field((0., 9., 0., 0.))
    far = Reading(CONFIRMED, ((500084, 48, *ui.tag()),))
    near = Reading(CONFIRMED, ((500084, 48, 600, 300, 25),))
    known = _readings(monkeypatch, near)
    assert camp_defeat._close_in(ui, SPEC, None, None, far) is near and known == [far.guards]
    # In reach at once
    assert camp_defeat._close_in(ui, SPEC, None, None, near) is near and len(known) == 1


def test_close_in_reads_everything_again_where_he_was_lost(field, monkeypatch):
    ui = field((0., 9., 0., 0.))
    ui.hidden = range(3, 7)
    far = Reading(CONFIRMED, ((500084, 48, *ui.tag()),))
    near = Reading(CONFIRMED, ((500084, 48, 600, 300, 25),))
    known = _readings(monkeypatch, far, near)
    assert camp_defeat._close_in(ui, SPEC, None, None, far) is near and known == [(), far.guards]
    # Gone: no bout
    ui = field((0., 9., 0., 0.))
    ui.hidden = range(40)
    known = _readings(monkeypatch, Reading(EMPTY))
    assert camp_defeat._close_in(ui, SPEC, None, None, far).status == EMPTY and known == [()]
