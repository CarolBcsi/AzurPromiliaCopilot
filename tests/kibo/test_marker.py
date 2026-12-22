"""
The marker of a special kibo. No frame of our own shows it yet, so the client's texture is put on real frames the way
the game draws it (size and distance text as in the pictures of two players' guides).

Measured offline 12-22 on 2500 recorded frames of all tasks: see MARKER_SIMILARITY.
"""
import cv2
import numpy as np
import pytest

from tasks.kibo import marker as marker_module
from tasks.kibo.marker import SpecialMarker, marker_bearing, marker_template, special_markers

SCENES = ['base/world_day.webp', 'base/world_night.webp', 'chest/indicator.webp', 'chest/above.webp',
          'kibo/plate_world_day.webp', 'kibo/plate_world_night.webp', 'kibo/plate_world_pink.webp',
          'kibo/plate_world_bright.webp']


def load_screenshot(path):
    return cv2.cvtColor(cv2.imread(f'collection/{path}'), cv2.COLOR_BGR2RGB)


def draw(image, point, scale=.43, text='38m', opacity=1.):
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
        cv2.putText(image, text, (point[0] - size[0] // 2, point[1] + 27), cv2.FONT_HERSHEY_SIMPLEX, .42,
                    (255, 255, 255), 1, cv2.LINE_AA)
    return image


@pytest.fixture(autouse=True)
def no_ocr(monkeypatch):
    monkeypatch.setattr(marker_module.Digit, 'ocr_single_line', lambda self, image: 38)


class TestMarker:
    @pytest.mark.parametrize('scene', SCENES)
    def test_no_marker(self, scene):
        assert special_markers(load_screenshot(scene)) == []

    @pytest.mark.parametrize('scale', [.38, .405, .43, .46])
    @pytest.mark.parametrize('scene', SCENES)
    def test_marker(self, scene, scale):
        for point in ((600, 200), (330, 420), (980, 300), (40, 400), (1240, 360)):
            found = special_markers(draw(load_screenshot(scene), point, scale=scale, opacity=.85))
            assert len(found) == 1, (scene, point, found)
            assert abs(found[0].point[0] - point[0]) <= 3 and abs(found[0].point[1] - point[1]) <= 3
            assert found[0].distance == 38

    def test_chest_indicator_beside_it(self):
        found = special_markers(draw(load_screenshot('chest/indicator.webp'), (262, 375)))
        assert len(found) == 1 and abs(found[0].point[0] - 262) <= 3


class TestBearing:
    def test_on_screen(self):
        assert marker_bearing(SpecialMarker((640, 300), 20), 90.) == pytest.approx(90.)
        assert marker_bearing(SpecialMarker((1280, 300), 20), 350., fov=90.) == pytest.approx(35.)

    def test_off_screen(self):
        assert marker_bearing(SpecialMarker((20, 300), 20, 'left'), 10.) == pytest.approx(280.)
        assert marker_bearing(SpecialMarker((1260, 300), 20, 'right'), 300.) == pytest.approx(30.)
