"""Distant moving curls on PL20406's green riverbank."""
import cv2
import numpy as np
import pytest

from module.base.button import get_button
from tasks.explore.minigames import cloud_dusk, count_cloud as cloud
from tasks.explore.minigames.data import minigame_spec
from tests.explore.test_minigame_count_cloud import _rail


@pytest.fixture(autouse=True)
def older_search_alone(monkeypatch):
    # At dusk the horn search now taps beside this one. Its own tests are in test_cloud_dusk_flock.py.
    monkeypatch.setattr(cloud_dusk, 'dusk_field', lambda image: False)


def _pasture(x=355, *, grass=(71, 86, 61), fleece=True, horn=True, star=False, weak=False):
    a = np.empty((720, 1280, 3), np.uint8)
    a[:] = grass
    if fleece:
        cv2.ellipse(a, (x, 325), (21, 15), 0, 0, 360, (204, 196, 185), -1)
    if horn:
        asset = cloud.MG_CLOUD_SIDE_CURL if weak else cloud.MG_CLOUD_DISTANT_SMALL
        tile = get_button(asset).templates[0].image
        width = 26 if weak else 23
        height = round(width * tile.shape[0] / tile.shape[1])
        tile = cv2.resize(tile, (width, height), interpolation=cv2.INTER_AREA).astype(np.float32)
        tile = tile * 1.5 - 50 if weak else tile * 1.4 + 20
        a[312:312+height, x-13:x-13+width] = tile.clip(0, 255).astype(np.uint8)
    if star:
        cv2.circle(a, (x, 293), 8, (248, 179, 120), -1)
    return a


def _targets(frame):
    return cloud.cloud_targets(frame, distant=True, riverbank=True, dusk_curls=True)


def test_20406_dusk_needs_the_small_bright_core_dark_ring_and_wool(monkeypatch):
    monkeypatch.setattr(cloud, 'game_lang', lambda: 'cn')
    frame = _pasture()
    assert not cloud.cloud_targets(frame, distant=True, riverbank=True)
    hit, = _targets(frame)
    assert hit[:2] == pytest.approx((355, 325), abs=2)
    assert not _targets(_pasture(fleece=False))
    assert not _targets(_pasture(horn=False))
    assert not _targets(_pasture(star=True))
    assert not _targets(_pasture(x=42))
    assert not cloud.cloud_targets(frame, dusk_curls=True)
    assert not cloud.cloud_targets(frame, distant=True, dusk_curls=True)
    monkeypatch.setattr(cloud, 'game_lang', lambda: 'jp')
    assert not _targets(frame)


@pytest.mark.parametrize('bad', ['moon', 'straw', 'crowd', 'star', 'ordinary', 'overhead'])
def test_20406_dusk_cannot_replace_a_detection_or_bypass_a_decoy(monkeypatch, bad):
    monkeypatch.setattr(cloud, 'game_lang', lambda: 'cn')
    colors = {'moon': (38, 48, 40), 'straw': (178, 149, 74)}
    frame = _pasture(grass=colors.get(bad, (71, 86, 61)))
    if bad == 'crowd':
        monkeypatch.setattr(cloud, '_crowded', lambda *a: True)
    if bad == 'star':
        monkeypatch.setattr(cloud, '_bank_star', lambda *a: True)
    existing = [cloud.Cloud(358, 326, 16, .79)] if bad == 'ordinary' else []
    monkeypatch.setattr(cloud, '_faces', lambda *a: list(existing))
    monkeypatch.setattr(cloud, '_backs', lambda *a, **k: [])
    original = cloud.cloud_targets(frame, distant=True, riverbank=True, overhead=bad == 'overhead')
    assert len(original) == len(existing)
    assert cloud.cloud_targets(frame, distant=True, riverbank=True, dusk_curls=True,
                               overhead=bad == 'overhead') == original


@pytest.mark.parametrize('case, expected', [
    ('normal', 1), ('weak', 0), ('marked', 0), ('late', 0), ('jp', 0), ('initial', 0), ('final', 0),
])
def test_20406_dusk_only_tracks_fresh_unmarked_pairs_during_the_middle_waves(monkeypatch, case, expected):
    monkeypatch.setattr(cloud, 'game_lang', lambda: 'jp' if case == 'jp' else 'cn')
    wave = {'initial': 1, 'final': 5}.get(case, 2)
    ui = _rail(monkeypatch, [], wave=f'第{wave}/5波')

    def frames(**kw):
        for i, x in enumerate((355, 394, 462)):
            ui.page = 'running'
            ui.now += 1.4 if case == 'late' else .7
            ui.device.image = _pasture(x, weak=case == 'weak', star=case == 'marked' and i == 1)
            yield None
            if not i:
                ui.device.click.assert_not_called()
        ui.page = 'world'
        yield None

    ui.loop = frames
    assert cloud._count(ui, minigame_spec(20406), 5, 21, 32) == (wave, 0, expected)
    assert ui.device.click.call_count == expected
