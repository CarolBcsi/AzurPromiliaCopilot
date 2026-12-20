from alasio.testing.screenshot import image

from tasks.kibo.catch import KiboCatchUI
from tasks.kibo.plate import kibo_plates


def near(plate, x, y, tolerance=4):
    return abs(plate.icon[0] - x) <= tolerance and abs(plate.icon[1] - y) <= tolerance


class TestPlate:
    @image('kibo/plate_starlink_night.webp')
    def test_starlink_night(self, main: KiboCatchUI):
        # Star-link mode at night, a 嘟噜 Lv.9 just right of the plain ring, its body below the plate
        plates = kibo_plates(main.device.image)
        assert len(plates) == 1 and near(plates[0], 693, 339)
        x, y = plates[0].body
        assert 670 <= x <= 685 and 370 <= y <= 395

    @image('kibo/plate_world_night.webp')
    def test_world_night(self, main: KiboCatchUI):
        # World HUD: the plate shows there too, the same size
        plates = kibo_plates(main.device.image)
        assert len(plates) == 1 and near(plates[0], 517, 340)

    @image('kibo/plate_starlink_day.webp')
    def test_starlink_day(self, main: KiboCatchUI):
        # Day, the kibo walks into the ring, its plate above the ring
        plates = kibo_plates(main.device.image)
        assert len(plates) == 1 and near(plates[0], 662, 290)

    @image('kibo/plate_none.webp')
    def test_none(self, main: KiboCatchUI):
        # No kibo near, the dot of the crosshair is no plate
        assert kibo_plates(main.device.image) == []

    @image('kibo/plate_world_day.webp')
    def test_world_day(self, main: KiboCatchUI):
        # Daylight, the plate of a 嘟噜 over bright wheat (the fourth template)
        plates = kibo_plates(main.device.image)
        assert any(near(p, 422, 326) for p in plates)

    @image('kibo/plate_world_pink.webp')
    def test_world_pink(self, main: KiboCatchUI):
        # A 浮蝶 at a 雾叶密林 camp over a glowing pink canopy: the ring darker than the scene (the fifth template,
        # live 12-20, missed by the four others)
        plates = kibo_plates(main.device.image)
        assert any(near(p, 622, 198) for p in plates)

    @image('kibo/plate_world_bright.webp')
    def test_world_bright(self, main: KiboCatchUI):
        # A 小浮蝶 against pale sky and rock
        plates = kibo_plates(main.device.image)
        assert any(near(p, 847, 82) for p in plates)


def test_a_plate_needs_its_level_box_left_of_the_icon():
    """PL10222 17:02: a firefly over the night sky matched the icon at 0.71 with nothing left of it."""
    import numpy as np

    from tasks.kibo.plate import KiboPlate, has_label

    sky = np.full((720, 1280, 3), 24, np.uint8)
    plate = KiboPlate(icon=(892, 193), similarity=.71)
    assert not has_label(sky, plate)
    # 「Lv.14」: light strokes in a dark box
    sky[189:198, 852:880:3] = 230
    assert has_label(sky, plate)


class TestPlateFast:
    """kibo_plates_fast() finds what kibo_plates() finds, at a fraction of the time (walk frames)"""

    @image('kibo/plate_starlink_night.webp')
    def test_starlink_night(self, main: KiboCatchUI):
        self.same(main.device.image)

    @image('kibo/plate_world_night.webp')
    def test_world_night(self, main: KiboCatchUI):
        self.same(main.device.image)

    @image('kibo/plate_world_day.webp')
    def test_world_day(self, main: KiboCatchUI):
        self.same(main.device.image)

    @image('kibo/plate_none.webp')
    def test_none(self, main: KiboCatchUI):
        from tasks.kibo.plate import kibo_plates_fast
        assert kibo_plates_fast(main.device.image) == []

    @staticmethod
    def same(frame):
        from tasks.kibo.plate import kibo_plates_fast
        fast = kibo_plates_fast(frame)
        for plate in kibo_plates(frame):
            assert any(near(p, *plate.icon, tolerance=2) for p in fast)
