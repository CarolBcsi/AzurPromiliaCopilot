"""Where the camera drag begins: on the scene, not on a prompt."""
import cv2
import numpy as np
import pytest

from tasks.explore.minigames.runner import OCR_MG_INTERACT
from tasks.map.control.joystick import CAMERA_DRAG_ELSE, CAMERA_DRAG_START, Joystick, camera_drag_start


@pytest.fixture(scope='module')
def rows():
    # 20002, 12-22 18:41:44 (only the list of prompts is kept): four 金沙南瓜 to pick up. The drag from (900, 300)
    # pressed the first one, the next frame had three, the one after the next drag two, and the view had not turned
    image = cv2.cvtColor(cv2.imread('collection/explore/herd/pick_prompts_20002.webp'), cv2.COLOR_BGR2RGB)
    return [row.box for row in OCR_MG_INTERACT.detect_and_ocr(image)]


def on_a_row(point, rows):
    """The plate of a row goes from x=735 to the skill button at 950, a few px above and under its text."""
    return 735 <= point[0] <= 950 and any(top - 6 <= point[1] <= bottom + 6 for _, top, _, bottom in rows)


def test_the_camera_drag_begins_above_the_prompts(rows):
    assert len(rows) == 4
    assert on_a_row((900, 300), rows)
    assert not on_a_row(CAMERA_DRAG_START, rows)
    # Every further row moves the first one up by half of the 49 px between two; seven were seen (10101, 12-18), so
    # room for eight, four more than here
    first = min(top for _, top, _, _ in rows)
    assert not on_a_row(CAMERA_DRAG_START, [(735, first - 4 * 24.5, 950, first - 4 * 24.5 + 26)])
    assert CAMERA_DRAG_START[1] < first - 4 * 24.5 - 6


def scene(*markers, sky=False):
    """A dull scene, or a white sky, with the markers of tracked quests: a blue icon and 「273m」 36 px below it"""
    image = np.full((720, 1280, 3), 250 if sky else 90, np.uint8)
    for x, y in markers:
        cv2.circle(image, (x, y), 16, (90, 170, 230), -1)
        for colour, thick in (((30, 30, 30), 4), ((255, 255, 255), 1)):
            cv2.putText(image, '273m', (x - 21, y + 41), cv2.FONT_HERSHEY_SIMPLEX, .55, colour, thick, cv2.LINE_AA)
    return image


def test_a_drag_does_not_begin_on_the_marker_of_a_quest():
    assert camera_drag_start(scene()) == CAMERA_DRAG_START
    # As it was at the camp of the 火烈鹰, 12-26 16:02: its distance under the finger, the view stood still four times
    assert camera_drag_start(scene((879, 133))) == CAMERA_DRAG_ELSE[0]
    # The icon itself
    assert camera_drag_start(scene((900, 165))) == CAMERA_DRAG_ELSE[0]
    # A second one in the other place
    assert camera_drag_start(scene((879, 133), (810, 133))) == CAMERA_DRAG_ELSE[1]


@pytest.mark.parametrize('marker', [(808, 109), (980, 193), (1000, 471), (344, 160)])
def test_a_marker_beside_it_changes_nothing(marker):
    # The view turned with a marker at these places (12-26 15:59 to 16:02)
    assert camera_drag_start(scene(marker)) == CAMERA_DRAG_START


def test_a_white_sky_has_no_better_place():
    assert camera_drag_start(scene(sky=True)) == CAMERA_DRAG_START


@pytest.mark.parametrize('image', [None, np.zeros((720, 1280), np.uint8)])
def test_without_a_picture_the_place_is_the_usual_one(image):
    assert camera_drag_start(image) == CAMERA_DRAG_START


def test_the_other_places_are_scene_too(rows):
    for point in CAMERA_DRAG_ELSE:
        assert not on_a_row(point, rows)


@pytest.mark.parametrize('degree', [72, -72, 170])
def test_the_whole_turn_is_dragged_from_the_free_place(degree):
    class Builder:
        def __init__(self):
            self.points = []

        def down(self, x, y):
            self.points.append(('down', x, y))
            return self

        def move(self, x, y):
            self.points.append(('move', x, y))
            return self

        def up(self):
            return self

        def commit(self):
            return self

        def wait(self, ms):
            return self

        def send(self):
            pass

    class Device:
        image = scene((879, 133))

        def stuck_record_clear(self):
            pass

    builder = Builder()
    stick = Joystick(Device())
    stick._builder = lambda contact: builder
    assert stick.camera_turn(degree)
    downs = [k for k, point in enumerate(builder.points) if point[0] == 'down']
    assert downs and all(builder.points[k][1:] == CAMERA_DRAG_ELSE[0] for k in downs)
    ends = [builder.points[k - 1] for k in (*downs[1:], len(builder.points))]
    turned = sum(end[1] - CAMERA_DRAG_ELSE[0][0] for end in ends) * stick.camera_drag.per_px
    assert turned == pytest.approx(degree, abs=1)
    assert all(0 < point[1] < 1280 for point in builder.points)
