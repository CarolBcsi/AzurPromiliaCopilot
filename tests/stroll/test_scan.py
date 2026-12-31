from alasio.testing.screenshot import image

from assets.stroll.asset import STROLL_SCAN
from tasks.base.ui import UI
from tasks.stroll.scan import SCAN_BUTTON, SCAN_DISC, SCAN_GLOW, is_scan_fired, scan_glow


class TestScanButton:
    @image('stroll/scan_idle.webp')
    def test_idle(self, main: UI):
        # The eye button over the bright sky of 狼嚎平原, not glowing
        assert main.appear(STROLL_SCAN)
        assert not is_scan_fired(main.device.image)

    @image('stroll/scan_glow_ride.webp')
    def test_glow_riding(self, main: UI):
        # 0.27 s after a tap with the second finger while riding: the button is a glowing cyan disc
        assert is_scan_fired(main.device.image)

    @image('stroll/scan_glow_run.webp')
    def test_glow_running(self, main: UI):
        assert is_scan_fired(main.device.image)

    @image('stroll/scan_glow_standing.webp')
    def test_glow_standing(self, main: UI):
        # 0.8 s after a tap, the glow fading: still well over the threshold
        assert scan_glow(main.device.image) >= SCAN_GLOW * 1.5

    @image('stroll/scan_after.webp')
    def test_after(self, main: UI):
        # 0.6 s after a tap: the scene is dark (the scan wave), the glow is gone, the next frames do not count again
        assert not is_scan_fired(main.device.image)

    @image('stroll/bigmap_no_button.webp')
    def test_bigmap(self, main: UI):
        assert not main.appear(STROLL_SCAN)
        assert not is_scan_fired(main.device.image)

    @image('stroll/scan_idle.webp')
    def test_no_glow_on_water(self, main: UI):
        # Water and sky behind the button are as cyan as the glow, 20-425 px on 90 pictures. The icon stays white
        image = main.device.image.copy()
        x, y = SCAN_BUTTON
        disc = image[y - SCAN_DISC:y + SCAN_DISC + 1, x - SCAN_DISC:x + SCAN_DISC + 1]
        disc[disc.min(axis=2) < 190] = 120, 190, 230
        assert scan_glow(image) == 0
        # The glow takes the white
        disc[:] = 120, 190, 230
        assert is_scan_fired(image)
