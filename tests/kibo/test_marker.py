"""
The marker of a special kibo: on frames of our own recordings of 12-20, where one flew above a boss for over an
hour, and the client's texture put on other real frames the way the game draws it.

Measured offline 12-22 on 326 recorded markers and 2500 frames of all tasks: see MARKER_SIMILARITY.
"""
import math

import cv2
import numpy as np
import pytest

from tasks.kibo import marker as marker_module
from tasks.kibo.marker import (SpecialMarker, marker_bearing, marker_side, marker_template, marker_turn,
                               minimap_special, special_markers)

SCENES = ['base/world_day.webp', 'base/world_night.webp', 'chest/indicator.webp', 'chest/above.webp',
          'kibo/plate_world_day.webp', 'kibo/plate_world_night.webp', 'kibo/plate_world_pink.webp',
          'kibo/plate_world_bright.webp']


def load_screenshot(path):
    return cv2.cvtColor(cv2.imread(f'collection/{path}'), cv2.COLOR_BGR2RGB)


def draw(image, point, scale=.505, text='38m', opacity=1.):
    """The figure centred at `point`, the distance below it"""
    image = image.copy()
    colour, _ = marker_template(scale)
    alpha = cv2.imread(marker_module.MARKER_ICON, cv2.IMREAD_UNCHANGED)[..., 3].astype(np.float32) / 255
    h, w = colour.shape[:2]
    alpha = cv2.resize(alpha, (w, h), interpolation=cv2.INTER_AREA)[..., None] * opacity
    x, y = point[0] - w // 2, point[1] - h // 2
    image[y:y + h, x:x + w] = (image[y:y + h, x:x + w] * (1 - alpha) + colour * alpha).astype(np.uint8)
    if text:
        size = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, .42, 1)[0]
        cv2.putText(image, text, (point[0] - size[0] // 2, point[1] + 30), cv2.FONT_HERSHEY_SIMPLEX, .42,
                    (255, 255, 255), 1, cv2.LINE_AA)
    return image


@pytest.fixture(autouse=True)
def no_ocr(monkeypatch):
    monkeypatch.setattr(marker_module.Digit, 'ocr_single_line', lambda self, image: 38)


class TestDrawn:
    """Drawn, not recorded: near ones and the left, right and lower edge, until the live runs meet a real one"""

    @pytest.mark.parametrize('scene', SCENES)
    def test_no_marker(self, scene):
        assert special_markers(load_screenshot(scene)) == []

    @pytest.mark.parametrize('scale', [.495, .505, .515])
    @pytest.mark.parametrize('scene', SCENES)
    def test_drawn_marker(self, scene, scale):
        for point in ((600, 200), (330, 420), (980, 300), (230, 380), (1050, 360), (640, 590)):
            found = special_markers(draw(load_screenshot(scene), point, scale=scale, opacity=.85))
            assert len(found) == 1, (scene, point, found)
            assert abs(found[0].point[0] - point[0]) <= 3 and abs(found[0].point[1] - point[1]) <= 3
            assert found[0].distance == 38

    def test_chest_indicator_beside_it(self):
        found = special_markers(draw(load_screenshot('chest/indicator.webp'), (262, 375)))
        assert len(found) == 1 and abs(found[0].point[0] - 262) <= 3


class TestRecorded:
    """Real ones: 36 m up, so always at the top of the ellipse"""

    @pytest.mark.parametrize('scene, point, distance', [
        ('kibo/marker_up_left.webp', (502, 141), 44),
        ('kibo/marker_up_centre.webp', (542, 134), 47),
        ('kibo/marker_up_bright.webp', (659, 128), 40),
    ])
    def test_marker(self, monkeypatch, scene, point, distance):
        monkeypatch.undo()
        found = special_markers(load_screenshot(scene))
        assert len(found) == 1, found
        assert abs(found[0].point[0] - point[0]) <= 3 and abs(found[0].point[1] - point[1]) <= 3
        assert (found[0].distance, found[0].side) == (distance, 'up')
        assert found[0].similarity > .85

    def test_hidden_in_fight(self):
        # The same kibo a moment later, in the fight with the boss
        assert special_markers(load_screenshot('kibo/marker_hidden_in_fight.webp')) == []

    def test_not_on_minimap(self):
        assert minimap_special(load_screenshot('kibo/marker_up_left.webp')) is None


class TestRiding:
    """From the mount one shows up to 100 m, at 0.80 of its size: not one was recognised until 12-24"""
    FAR = [('kibo/marker_ride_far.webp', (933, 307), 81), ('kibo/marker_ride_85m.webp', (786, 448), 85)]

    @pytest.mark.parametrize('scene, point, distance', FAR)
    def test_recorded(self, monkeypatch, scene, point, distance):
        monkeypatch.undo()
        image = load_screenshot(scene)
        found = special_markers(image)
        assert len(found) == 1, found
        assert abs(found[0].point[0] - point[0]) <= 3 and abs(found[0].point[1] - point[1]) <= 3
        assert (found[0].distance, found[0].side) == (distance, '') and found[0].similarity > .85
        assert minimap_special(image) is not None

    @pytest.mark.parametrize('scale', [.385, .405])
    @pytest.mark.parametrize('scene', SCENES)
    def test_drawn_small_marker(self, monkeypatch, scene, scale):
        image = draw(load_screenshot(scene), (840, 400), scale=scale, text='81m', opacity=.9)
        # On foot none is that small: not looked for
        assert special_markers(image) == []
        monkeypatch.setattr(marker_module, 'is_riding', lambda image: True)
        assert special_markers(load_screenshot(scene)) == []
        found = special_markers(image)
        assert len(found) == 1 and math.dist(found[0].point, (840, 400)) <= 3

    def test_a_full_one_counts_once(self, monkeypatch):
        monkeypatch.setattr(marker_module, 'is_riding', lambda image: True)
        assert len(special_markers(draw(load_screenshot('base/world_day.webp'), (600, 300)))) == 1

    @pytest.mark.parametrize('similarity, metres, seen', [
        (.74, 81, True), (.74, 0, True), (.74, 8, True), (.92, 81, True), (.92, 0, False), (.95, 81, False),
        # Another thing at the edge of the similarity: a small one is never that near
        (.85, 8, False), (.85, 0, True)])
    def test_a_doubtful_one_is_not_dropped(self, monkeypatch, similarity, metres, seen):
        """0.88 here. Less similar than it should be, the metres below it have to tell the same"""
        monkeypatch.setattr(marker_module, 'MARKER_SIMILARITY', similarity)
        monkeypatch.setattr(marker_module.Digit, 'ocr_single_line', lambda self, image: metres)
        assert bool(special_markers(load_screenshot('kibo/marker_ride_far.webp'))) == seen


class TestPaleOnMinimap:
    """At night and near the rim it is less like itself, 0.71 to 0.79 on 11 pictures of 12-25: its violet tells"""

    @pytest.mark.parametrize('scene', ['base/world_day.webp', 'base/world_night.webp', 'chest/above.webp'])
    def test_figure(self, scene):
        image = draw(load_screenshot(scene), (112, 160), scale=.29, text='', opacity=.85)
        # The edge of another icon over its foot, 0.76 to 0.77 are left
        cv2.circle(image, (112, 172), 9, (240, 200, 90), -1, cv2.LINE_AA)
        found = minimap_special(image)
        assert found is not None and found.weak and found.similarity >= marker_module.MINIMAP_VIOLET_SIMILARITY
        assert math.dist(found.point, (112, 160)) <= 3

    def test_only_on_the_disc_of_a_minimap(self):
        def pale(image, x, y):
            image = draw(image, (x, y), scale=.29, text='', opacity=.85)
            cv2.circle(image, (x, y + 12), 9, (240, 200, 90), -1, cv2.LINE_AA)
            return minimap_special(image)
        scene = load_screenshot('base/world_night.webp')
        assert pale(scene, 112, 160) is not None
        # In the corner beside the disc, 80 px from its middle (12-21 07:04)
        assert pale(scene, 189, 171) is None
        # A page without the minimap
        assert pale(np.full_like(scene, 60), 112, 160) is None

    @pytest.mark.parametrize('scene', ['base/world_day.webp', 'base/world_night.webp', 'chest/above.webp'])
    def test_without_its_violet(self, scene):
        image = draw(load_screenshot(scene), (112, 160), scale=.29, text='')
        grey = image[140:180, 92:132]
        grey[:] = grey.mean(axis=2, keepdims=True).astype(np.uint8)
        assert minimap_special(image) is None


class TestNextToHer:
    """Live 12-25 13:34: 8 m from her on the minimap, on top of her arrow, nine seconds long. It was told gone"""

    @pytest.fixture(autouse=True)
    def on_the_mount(self, monkeypatch):
        monkeypatch.setattr(marker_module, 'is_riding', lambda image: True)

    @pytest.mark.parametrize('dx, dy', [(12, -2), (-9, 5), (-5, 3), (2, -14)])
    @pytest.mark.parametrize('scene', ['base/world_day.webp', 'base/world_night.webp', 'chest/above.webp'])
    def test_on_her_arrow(self, monkeypatch, scene, dx, dy):
        (cx, cy), (ox, oy) = marker_module.MINIMAP_CENTER, marker_module.MINIMAP_CENTER_OFFSET
        x, y = round(cx + ox), round(cy + oy)
        image = draw(load_screenshot(scene), (x + dx, y + dy), scale=.29, text='')
        # The tip of the arrow lies over it
        cv2.fillPoly(image, [np.array([(x - 6, y - 4), (x + 6, y), (x - 6, y + 4)])], (250, 205, 105), cv2.LINE_AA)
        found = minimap_special(image, near=True)
        assert found is not None and math.dist(found.offset, (dx, dy)) <= 3
        # The watch on the way sees it as well, five rides of 12-23 started right over one without a word
        assert minimap_special(image) is not None
        # On foot the minimap never shows it
        monkeypatch.setattr(marker_module, 'is_riding', lambda image: False)
        assert found.similarity >= marker_module.MINIMAP_SIMILARITY or minimap_special(image, near=True) is None

    @pytest.mark.parametrize('scene', SCENES)
    def test_nothing_there(self, scene):
        assert minimap_special(load_screenshot(scene), near=True) is None


class TestWeak:
    """Another icon of the map beside her arrow (12-29 20:34, the tip of a teleport statue)"""
    HER = (133, 113)

    @pytest.fixture(autouse=True)
    def on_the_mount(self, monkeypatch):
        monkeypatch.setattr(marker_module, 'is_riding', lambda image: True)

    @pytest.mark.parametrize('icon', ['086b04a0a8a8fc67', 'b7cc3c06d691aedf'])
    def test_something_of_the_map_is_plain(self, monkeypatch, icon):
        scene = load_screenshot('base/world_day.webp')
        with monkeypatch.context() as m:
            m.setattr(marker_module, 'MARKER_ICON', f'assets/map/icons/{icon}.webp')
            colour = marker_template(.29, marker_module.MARKER_ICON)[0]
            m.setattr('tests.kibo.test_marker.marker_template', lambda scale: (colour, None))
            image = draw(scene, (self.HER[0] - 10, self.HER[1] - 10), scale=.29, text='')
        found = minimap_special(image, near=True)
        assert found is not None and found.weak and found.plain
        # Not even a sign without `near`
        assert minimap_special(image) is None

    @pytest.mark.parametrize('scene', ['base/world_day.webp', 'base/world_night.webp', 'chest/above.webp'])
    @pytest.mark.parametrize('dx, dy', [(12, -2), (-9, 5), (2, -14), (-15, -15)])
    def test_the_figure_never_is(self, scene, dx, dy):
        point = self.HER[0] + dx, self.HER[1] + dy
        for opacity in (.7, .85, 1.):
            image = draw(load_screenshot(scene), point, scale=.29, text='', opacity=opacity)
            assert marker_module.is_minimap_violet(image)
            found = minimap_special(image, near=True)
            assert found is None or not found.plain
        assert not marker_module.is_minimap_violet(load_screenshot(scene))
        # Below the ring nothing is violet, the ring tells that something is there
        cv2.circle(image, point, 15, (255, 215, 90), -1, cv2.LINE_AA)
        assert not marker_module._is_near_plain(image, point)


class TestSide:
    @pytest.mark.parametrize('point, side', [
        ((640, 360), ''), ((800, 200), ''), ((502, 141), 'up'), ((227, 360), 'left'), ((1053, 340), 'right'),
        ((640, 592), 'down'), ((457, 152), 'up'),
    ])
    def test_side(self, point, side):
        assert marker_side(point) == side

    def test_turn(self):
        # Always to the side it is on, and not at all once it is ahead and high up
        assert marker_turn(SpecialMarker((640, 128), 40, 'up')) == 0
        assert -50 < marker_turn(SpecialMarker((502, 141), 44, 'up')) < -20
        assert marker_turn(SpecialMarker((1053, 360), 30, 'right')) == 70
        assert marker_turn(SpecialMarker((227, 360), 30, 'left')) == -70
        assert marker_turn(SpecialMarker((640, 592), 30, 'down')) == 120


class TestBearing:
    def test_on_screen(self):
        assert marker_bearing(SpecialMarker((640, 300), 20), 90.) == pytest.approx(90.)
        # 21 degrees for the camera, 26 for her, 5 m before it
        assert marker_bearing(SpecialMarker((880, 300), 20), 350.) == pytest.approx(16.2, abs=.2)
        assert marker_bearing(SpecialMarker((880, 300), 0), 350.) == pytest.approx(11.1, abs=.2)

    def test_off_screen(self):
        assert marker_bearing(SpecialMarker((227, 360), 20, 'left'), 10.) == pytest.approx(300.)
        assert marker_bearing(SpecialMarker((1053, 360), 20, 'right'), 300.) == pytest.approx(10.)
