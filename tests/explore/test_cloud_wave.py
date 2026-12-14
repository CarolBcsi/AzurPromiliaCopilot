"""Verify curl recovery after a normal wave change without requiring a HUD interruption."""
import pytest

from tasks.explore.minigames import cloud_dusk, count_cloud as cloud
from tasks.explore.minigames.cloud_curls import CurlHistory
from tasks.explore.minigames.data import minigame_spec
from tests.explore.test_cloud_curls import _scene
from tests.explore.test_minigame_count_cloud import _rail


@pytest.fixture(autouse=True)
def older_search_alone(monkeypatch):
    # At dusk the horn search now taps beside this one. Its own tests are in test_cloud_dusk_flock.py.
    monkeypatch.setattr(cloud_dusk, 'dusk_field', lambda image: False)


@pytest.mark.parametrize('pl,total,eligible', [(20406, 5, (2, 4)), (20403, 4, (4,)), (20404, 5, ())])
def test_history_starts_on_each_eligible_wave_and_expires_on_departure(monkeypatch, pl, total, eligible):
    ui = _rail(monkeypatch, [])
    monkeypatch.setattr(cloud, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(cloud, '_read_wave', lambda *a: ui.wave)
    monkeypatch.setattr(cloud, 'cloud_targets', lambda *a, **k: [])
    observed = {}
    observe = CurlHistory.observe

    def trace(self, tracker, image, hits, now, tolerance, wave, tap, observe_only):
        observed.setdefault(wave, []).append((self, len(self.frames), observe_only))
        return observe(self, tracker, image, hits, now, tolerance, wave, tap, observe_only)

    def frames(**kw):
        for ui.wave in range(1, total + 1):
            # The next wave begins immediately after the 2.5s OCR interval.
            for i in range(8):
                ui.page = 'running'
                ui.now += .4
                ui.device.image = _scene(450 + 12 * i, 320)
                yield
        ui.page = 'world'
        yield

    ui.loop = frames
    monkeypatch.setattr(CurlHistory, 'observe', trace)
    assert cloud._count(ui, minigame_spec(pl), total, 21, 32) == (total, 0, 0)
    assert tuple(observed) == eligible
    for history in observed.values():
        assert len(history) == 8
        assert [n for _, n, _ in history] == [0, 1, 2, 3, 3, 3, 3, 3]
        assert all(obj is history[0][0] for obj, _, _ in history)
        assert [watch for _, _, watch in history] == [True] + [False] * 7
    if pl == 20406:
        assert observed[2][0][0] is not observed[4][0][0]
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('pl,wave,total,points', [
    (20406, 2, 5, [(780, 327), (795, 326), (804, 321), (811, 325)]),
    (20406, 4, 5, [(106, 299), (130, 311), (192, 317)]),
    (20403, 4, 4, [(539, 382), (457, 381), (401, 383)]),
])
@pytest.mark.parametrize('case', ['jp', 'star', 'late', 'late_recovery', 'interrupted', 'frozen', None])
def test_verified_curl_survives_missed_detections_on_entry_only(monkeypatch, pl, wave, total, points, case):
    ui = _rail(monkeypatch, [])
    monkeypatch.setattr(cloud, 'game_lang', lambda: 'jp' if case == 'jp' else 'cn')
    monkeypatch.setattr(cloud, '_read_wave', lambda *a: ui.wave)
    monkeypatch.setattr(cloud, '_result_panel', lambda _: None)
    original = CurlHistory.observe

    def observe(*args, **kwargs):
        result = original(*args, **kwargs)
        if case == 'late_recovery' and result:
            ui.now += .31
        return result

    def detect(*args, **kwargs):
        if ui.wave != wave:
            return []
        if case == 'late' and ui.index == len(points) - 1:
            ui.now += .31
        if ui.index in (0, len(points) - 1):
            return [cloud.Cloud(*points[ui.index], 15, .81)]
        # A separate visible row leaves a gap in just this animal's track.
        return [cloud.Cloud(1030, 266, 15, .66)] if ui.index == 1 else []

    def frames(**kw):
        ui.page = 'running'
        ui.wave = wave - 1
        for i in range(8):
            ui.now += .4
            ui.device.image = _scene(450 + 12 * i, 320)
            yield
        ui.wave = wave
        for ui.index, (x, y) in enumerate(points):
            ui.now += 1.38 / (len(points) - 1)
            ui.page = 'running'
            if case != 'frozen' or ui.index == 0:
                ui.device.image = _scene(x, y, marked=case == 'star' and ui.index == 1)
            ui.device.click.assert_not_called()
            yield
            if case == 'interrupted' and ui.index == 1:
                ui.page = 'other'
                yield
        ui.page = 'world'
        yield

    ui.loop = frames
    monkeypatch.setattr(cloud, 'cloud_targets', detect)
    monkeypatch.setattr(CurlHistory, 'observe', observe)
    expected = int(case is None)
    assert cloud._count(ui, minigame_spec(pl), total, 21 if pl == 20406 else 11, 32) == (wave, 0, expected)
    assert ui.device.click.call_count == expected
