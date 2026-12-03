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
