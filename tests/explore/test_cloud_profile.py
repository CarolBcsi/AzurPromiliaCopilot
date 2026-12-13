"""PL20403 close views of the flock before the camera reaches the fence."""

import cv2
import pytest

from tasks.explore.minigames import count_cloud
from tasks.explore.minigames.data import minigame_spec
from tests.explore.test_minigame_count_cloud import _pasture, _rail


def _rear(x, y, *, radius=50, ribbon=(109, 111, 150), star=False):
    frame = _pasture()
    cv2.circle(frame, (x, y), radius, (171, 168, 178), -1)
    if ribbon:
        frame[y+radius-11:y+radius-1, x-2:x+3] = ribbon
    if star:
        cv2.circle(frame, (x, y - radius - 10), 9, (248, 179, 120), -1)
    return frame


def test_close_back_keeps_saturated_ribbon_and_full_fleece_requirements(monkeypatch):
    monkeypatch.setattr(count_cloud, 'game_lang', lambda: 'cn')
    frame = _rear(624, 350)
    assert not count_cloud.cloud_targets(frame)
    hit, = count_cloud.cloud_targets(frame, flock_back=True)
    assert hit.size >= 28 and hit.confidence >= .90
    assert not count_cloud.cloud_targets(_rear(624, 350, ribbon=None), flock_back=True)
    assert not count_cloud.cloud_targets(_rear(624, 350, ribbon=(109, 111, 125)), flock_back=True)
    tail = _rear(624, 350, radius=40)
    assert count_cloud.cloud_targets(tail, distant=True)
    assert not count_cloud.cloud_targets(tail, flock_back=True)
    monkeypatch.setattr(count_cloud, 'game_lang', lambda: 'jp')
    assert not count_cloud.cloud_targets(frame, flock_back=True)


@pytest.mark.parametrize('lang, marked, clicks', [
    ('cn', (), 1), ('cn', (0, 2), 0), ('cn', (1,), 0), ('jp', (), 0),
])
def test_turning_ram_needs_two_unmarked_frames_and_only_one_tap(monkeypatch, lang, marked, clicks):
    monkeypatch.setattr(count_cloud, 'game_lang', lambda: lang)
    ui = _rail(monkeypatch, [], wave='第1/4波')

    def loop(**kwargs):
        for i, (x, y) in enumerate(((624, 350), (540, 340), (488, 342))):
            ui.page = 'running'
            ui.now += .71
            ui.device.image = _rear(x, y, star=i in marked)
            yield None
            if not i:
                ui.device.click.assert_not_called()
        ui.page = 'world'
        yield None

    ui.loop = loop
    assert count_cloud._count(ui, minigame_spec(20403), 4, 11, 32) == (1, 0, clicks)
    assert ui.device.click.call_count == clicks
    if clicks:
        left, top, right, bottom = ui.device.click.call_args.args[0].area
        assert 508 <= (left + right) / 2 < 540
        assert abs((top + bottom) / 2 - 340) < 15
