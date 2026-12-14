"""PL10114. The demonstration has already moved on when the first flower starts playing."""
import math
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import wind_melody as melody, wind_notes
from tasks.explore.minigames.data import minigame_spec
from tests.explore.test_wind_melody import _session

FIRST_STOP = (5.16, 716.99)


def _view(i, *, bad=None):
    a = np.full((720, 1280, 3), (145, 165, 72), np.uint8)
    if bad != 'no_bloom':
        a[403:455, 556:604] = (43, 154, 90)
        if bad != 'no_glow':
            a[375:398, 568:595] = (118, 166, 242)
        if bad != 'no_petals':
            a[383:396, 558:581] = (197, 197, 226)
    if bad != 'no_notes':
        for x, y in ((571, 322), (585, 340)):
            if x == 585 and bad == 'single':
                continue
            if bad != 'frozen_notes':
                y -= i * 11
            a[y:y+9, x:x+8] = (190, 185, 241)
    if bad != 'no_plant':
        for x in ([603, 649] if bad == 'two_plants' else [603]):
            x += 108 if bad == 'off_ray' else (20 * i if bad == 'drift' else 0)
            a[279:312, x-12:x+12] = (43, 154, 90)
            if bad != 'no_buds':
                a[268:274, x-18:x-8] = (194, 194, 219)
    if bad == 'two_blooms':
        a[403:455, 669:714] = (43, 154, 90)
        a[375:398, 671:699] = (118, 166, 242)
        a[383:396, 667:689] = (197, 197, 226)
        a[310:319, 696:706] = (190, 185, 241)
    a[160:190, 282:310] = 155 if i else 24
    return a


@pytest.mark.parametrize('bad', [
    'no_bloom', 'no_notes', 'no_petals', 'no_glow', 'single', 'no_plant', 'no_buds',
    'two_plants', 'two_blooms', 'off_ray', 'frozen_notes', 'drift', None,
])
def test_rising_notes_and_distinct_target_plant_are_jointly_required(bad):
    first, second = [wind_notes.played_and_next(_view(i, bad=bad), 614.) for i in range(2)]
    if bad in ('frozen_notes', 'drift'):
        assert first and second and not second.follows(first)
    elif bad:
        assert first is second is None
    else:
        assert second.follows(first)
        assert math.dist(second.bloom, (580, 428)) < 3.
        assert math.dist(second.next_plant, (603, 296)) < 3.


@pytest.mark.parametrize('bad', [
    'wrong_site', 'first', 'off_flower', 'unrelated_row', 'frozen', 'stale_notes', 'plate', 'enemy', 'drift',
    'heading', 'single', 'other_column', None,
])
def test_two_fresh_views_authorise_only_the_second_flower(monkeypatch, bad):
    ui, spec = _session(monkeypatch)
    if bad == 'wrong_site':
        spec = minigame_spec(20219)
    ui.minimap.position = (5.8, 716.32) if bad == 'off_flower' else FIRST_STOP
    ui.camera = 357.7
    ui.following = True
    obs = melody.Melody(ui, spec, ui.walk, ui.path)

    def frames(**kw):
        for i in range(1 if bad == 'single' else 2):
            ui.device.image = _view(0 if bad == 'frozen' else i, bad='frozen_notes' if bad == 'stale_notes' else None)
            if i:
                if bad == 'heading':
                    ui.camera = 329.
                if bad == 'drift':
                    ui.minimap.position = (5.88, 716.91)
                if bad == 'plate':
                    ui.field_kibo_plates.return_value = ['wild']
                if bad == 'enemy':
                    ui.is_field_combat.return_value = True
            yield None

    ui.loop.side_effect = frames
    if bad == 'unrelated_row':
        monkeypatch.setattr(melody, '_rows', lambda _: [SimpleNamespace(ocr_text='调查')])
    if bad == 'other_column':
        monkeypatch.setattr(melody, '_columns', lambda _: [(904, 245, False)])
    result = obs._lit(ui.minimap.position, 0 if bad == 'first' else 1)
    if bad:
        assert result is None
    else:
        assert result.position == FIRST_STOP
        assert melody._screen_x(result, ui.path[1]) == pytest.approx(614., abs=2.)
    melody.walk_pulse.assert_not_called()
    ui.device.click.assert_not_called()


def test_no_third_leg_when_the_second_flower_never_plays(monkeypatch):
    ui, spec = _session(monkeypatch)
    obs = melody.Melody(ui, spec, ui.walk, ui.path)
    ui.minimap.position = obs.origin = FIRST_STOP
    ui.camera = 357.7
    ui.following = True
    obs.clicked = melody.time.monotonic()
    original = obs._lit
    attempts = []

    def lit(p, i):
        attempts.append(i)
        if i == 0:
            return ui.minimap.update()
        if i == 1:
            def frames(**kw):
                for n in range(2):
                    ui.device.image = _view(n)
                    yield None

            old = ui.loop.side_effect
            ui.loop.side_effect = frames
            try:
                return original(p, i)
            finally:
                ui.loop.side_effect = old
        return None

    monkeypatch.setattr(obs, '_lit', lit)
    monkeypatch.setattr(obs, '_chest', Mock())
    ui.steps.append(FIRST_STOP)
    assert obs.follow() is False
    assert attempts == [0, 1, 2]
    assert math.dist(ui.minimap.position, ui.path[1][:2]) <= .95
    assert math.dist(ui.minimap.position, ui.path[2][:2]) > 6.
    obs._chest.assert_not_called()
    ui.device.click.assert_not_called()
