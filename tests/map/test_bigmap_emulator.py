"""Replay the actual emulator frame from issue #6 alongside the cloud captures."""
import pytest
from alasio.base.image.imfile import image_load
from alasio.ext import env
from alasio.testing.screenshot import image

from assets.map.bigmap.asset import (
    BIGMAP_DETAIL_CHECK, BIGMAP_GOTO_WORLD, BIGMAP_MARK_CHECK, BIGMAP_TELEPORT, BIGMAP_TRACK,
)
from module.base.button import Button
from tasks.base.page import page_bigmap_detail
from tasks.map.bigmap.bigmap import BigMap
from tasks.map.keywords import Teleport


@pytest.mark.parametrize('capture', ['detail', 'detail_cross', 'detail_locked', 'detail_emulator'])
def test_detail_panel_on_cloud_and_emulator(capture):
    screen = image_load(env.PROJECT_ROOT / f'collection/map/bigmap/{capture}.webp')
    result = Button(BIGMAP_DETAIL_CHECK).match(screen)
    assert result, (result.similarity, result.colordiff)
    assert result.similarity >= 0.85
    assert not Button(BIGMAP_GOTO_WORLD).match(screen)
    assert not Button(BIGMAP_MARK_CHECK).match(screen)


def test_emulator_teleport_button_is_clickable():
    screen = image_load(env.PROJECT_ROOT / 'collection/map/bigmap/detail_emulator.webp')
    result = Button(BIGMAP_TELEPORT).match(screen)
    assert result
    x1, y1, x2, y2 = result.button
    assert 890 <= x1 < x2 <= 1260 and 625 <= y1 < y2 <= 690
    assert not Button(BIGMAP_TRACK).match(screen)


@pytest.mark.parametrize('capture', ['open', 'mark', 'worldmap'])
def test_new_detail_template_rejects_other_pages(capture):
    screen = image_load(env.PROJECT_ROOT / f'collection/map/bigmap/{capture}.webp')
    assert not Button(BIGMAP_DETAIL_CHECK).match(screen)


class TestTeleportReplay:
    @image('map/bigmap/detail_emulator.webp')
    def test_selected_node_leaves_wait_loop(self, main: BigMap, monkeypatch):
        # Bound the replay so a missed panel fails instead of waiting for GameStuckError.
        monkeypatch.setattr(main, 'loop', lambda **kwargs: range(3))
        assert main.ui_get_current_page() == page_bigmap_detail
        assert main._teleport_select(Teleport.find(1000003)) is True
        assert main.teleport_unlocked() is True
        assert not main.device.clicks
