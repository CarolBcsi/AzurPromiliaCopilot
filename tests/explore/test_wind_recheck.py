"""PL10114. A last-moment glimpse buys a fresh check, never a walk or completion by itself."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tasks.explore.minigames import wind_melody as melody
from tasks.explore.minigames.data import minigame_spec
from tests.explore.test_wind_melody import _image, _session

ANCHOR = (5.09, 717.27)


@pytest.mark.parametrize('bad', [
    None, 'early', 'bare', 'off_ray', 'off_plant', 'shift', 'stale', 'timeout', 'deadline', 'missing',
    'frozen', 'background', 'lost_heading', 'heading', 'drift', 'dup', 'wild', 'plate', 'lock', 'combat',
    'popup', 'old_marker', 'row', 'late_read', 'gate', 'lost', 'weak', 'hp', 'wrong_site', 'jp', 'other_light',
])
def test_last_beam_only_buys_a_brief_stationary_recheck(monkeypatch, bad):
    ui, spec = _session(monkeypatch)
    if bad == 'wrong_site':
        spec = minigame_spec(20219)
    ui.camera = 338.4
    ui.minimap.position = (5.73, 716.56) if bad == 'off_plant' else ANCHOR
    ui.following = True
    ui.now = 0.
    clock = SimpleNamespace(monotonic=lambda: ui.now)
    monkeypatch.setattr(melody, 'time', clock)
    monkeypatch.setattr(melody, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    obs = melody.Melody(ui, spec, ui.walk, ui.path)
    obs.deadline = 10.1 if bad == 'deadline' else 300.

    def rows(_):
        if ui.now > 10. and bad == 'late_read':
            ui.now += 2.
        return [ui.row] if ui.now > 10. and bad == 'row' else []

    def frames(skip_first, timeout):
        assert not skip_first
        if ui.loop.call_count == 1:
            assert timeout.limit == 10.
            ui.now = 1.
            ui.device.image = _image(0)
            yield None
            ui.now = 6. if bad == 'early' else 9.85
            ui.device.image = _image(1, 825 if bad == 'off_ray' else 769, sprite=bad != 'bare')
            yield None
            if bad == 'other_light':
                ui.device.image = _image(2, 442)
                yield None
            ui.now = 12.1 if bad == 'stale' else 10.05
            return
        assert ui.loop.call_count == 2 and 0. < timeout.limit <= 2.
        ui.now = 12. if bad == 'timeout' else 10.55
        if bad != 'frozen':
            x = None if bad == 'missing' else 798 if bad == 'shift' else 769
            ui.device.image = _image(2, x, sprite=bad == 'background', badge=bad == 'old_marker')
        if bad == 'lost_heading':
            ui.camera = None
        if bad == 'heading':
            ui.camera = 345.
        if bad == 'drift':
            ui.minimap.position = (5.33, 717.27)
        if bad == 'dup':
            monkeypatch.setattr(melody, '_columns', lambda _: [(769, 234, True), (798, 234, True)])
        if bad == 'wild':
            ui.field_special_kibo.return_value = 'rare'
        if bad == 'plate':
            ui.field_kibo_plates.return_value = ['wild']
        if bad == 'lock':
            ui.is_field_locked_on.return_value = True
        if bad == 'combat':
            ui.is_field_combat.return_value = True
        if bad == 'popup':
            ui.appear.return_value = True
        if bad == 'gate':
            ui.nav_gate_at.return_value = True
        if bad in ('lost', 'weak'):
            ui.minimap.update.side_effect = lambda *a, **k: SimpleNamespace(
                position=ANCHOR, local=bad != 'lost', plane=spec.plane, similarity=.94, inlier=.33)
        if bad == 'hp':
            ui.hp_ratio.return_value = .7
        yield None

    ui.loop.side_effect = frames
    monkeypatch.setattr(melody, '_rows', rows)
    result = obs._lit(ui.minimap.position, 1)
    if bad is None:
        assert result.position == ANCHOR
        assert ui.loop.call_count == 2
    else:
        assert result is None
    if bad in ('early', 'bare', 'off_ray', 'off_plant', 'other_light', 'stale', 'wrong_site', 'jp'):
        assert ui.loop.call_count == 1
    ui.joystick.camera_turn.assert_not_called()
    ui.device.click.assert_not_called()
    ui._mg_move_to.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()
    melody.walk_pulse.assert_not_called()


def test_recheck_does_not_replace_the_wild_spawn_survey(monkeypatch):
    ui, spec = _session(monkeypatch)
    ui.camera = 338.4
    ui.following = True
    obs = melody.Melody(ui, spec, ui.walk, ui.path)
    obs.origin = ui.minimap.position = ANCHOR
    obs.clicked = ui.now = 0.
    monkeypatch.setattr(melody, 'time', SimpleNamespace(monotonic=lambda: ui.now))
    entry = obs._lit
    first = ui.minimap.update()
    monkeypatch.setattr(obs, '_settled', lambda *a, **k: first)
    monkeypatch.setattr(obs, '_lit', lambda p, i: first if i == 0 else entry(p, i))
    approach = Mock(return_value=first)
    monkeypatch.setattr(obs, '_approach', approach)
    survey = Mock(side_effect=[[], [SimpleNamespace(position=ui.path[1][:2])]])
    monkeypatch.setattr(melody, 'select_targets', survey)

    def frames(**kw):
        if ui.loop.call_count == 1:
            ui.now = 9.9
            ui.device.image = _image(1, 769)
            yield None
            ui.now = 10.1
        else:
            ui.now = 10.7
            ui.device.image = _image(2, 769, sprite=False)
            yield None

    ui.loop.side_effect = frames
    assert obs.follow() is False
    assert survey.call_count == 2
    approach.assert_called_once_with(first, ui.path[0])
    ui.device.click.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()
