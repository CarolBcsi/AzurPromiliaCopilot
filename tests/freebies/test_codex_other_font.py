import time
from pathlib import Path

from alasio.base.image.imfile import image_load
from alasio.testing.screenshot import image

from assets.freebies.asset import CODEX_CHECK, CODEX_LEVEL_UP
from tasks.base.popup import CLICK_BLANK_CONTINUE
from tasks.freebies.freebies import Freebies


@image('freebies/codex_level_up.webp')
def test_level_up_other_font_cn(main: Freebies, monkeypatch):
    # The title is not the template on a device that draws it in another weight of the font: 点击继续 closes the screen
    level_up = main.device.image.copy()
    level_up[92:116, 580:702] = level_up[92:116, 458:580]
    closed = image_load(str(Path(__file__).parents[2] / 'collection/freebies/codex.webp')).copy()
    closed[600:680, 1195:1275] = 255
    main.device.image = closed
    assert main.appear(CODEX_CHECK)
    main.device.image = level_up
    assert not main.appear(CODEX_LEVEL_UP) and not main.handle_click_blank()
    monkeypatch.setattr(main, 'ui_ensure', lambda page: None)

    def loop():
        for _ in range(250):
            if main.device.clicks:
                main.device.image = closed
            yield main.device.image
            time.sleep(.02)

    monkeypatch.setattr(main, 'loop', loop)
    main.codex_claim()
    assert main.device.image is closed
    assert [str(button) for button in main.device.clicks] == [str(CLICK_BLANK_CONTINUE)]
