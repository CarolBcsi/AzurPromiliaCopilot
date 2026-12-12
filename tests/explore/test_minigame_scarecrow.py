from types import SimpleNamespace

import pytest

from tasks.explore.minigames import runner, scarecrow
from tasks.explore.minigames.data import minigame_spec, minigame_specs
from tasks.map.world.world import DONE, FAILED, SKIP


def _scene(monkeypatch, spec, frames):
    ui = runner.WorldMinigames.__new__(runner.WorldMinigames)
    ui._mg_dismount = lambda: None
    ui._mg_move_to = lambda *a, **k: True
    ui._mg_face_nearby = lambda *a: None
    ui.is_in_main = lambda: True
    ui.actions = []
    ui.device = SimpleNamespace(click=ui.actions.append, image=None)
    ui.field_special_kibo = lambda: 'special' if ui.device.image == 'special' else None
    ui.field_kibo_plates = lambda: []
    ui.appear = lambda a, **kw: a == scarecrow.MG_SUBMAP_CHALLENGE_CHECK and ui.device.image in ('quiet', 'wave')
    ui.is_field_combat = ui.is_auto_fighting = ui.is_combo = lambda: ui.device.image == 'wave'
    ui.minimap = SimpleNamespace(update=lambda *a, **k: SimpleNamespace(
        position=spec.pos[:2], similarity=.95, inlier=.8))
    monkeypatch.setattr(scarecrow, 'enemy_bars', lambda img: [])
    monkeypatch.setattr(runner, 'find_safe_interact_row',
                        lambda img, **kw: ('修复稻草人', 'repair') if img == 'prompt' else None)

    def combat(*, provoke, timeout, shiny_action):
        assert not provoke and timeout <= 20 and shiny_action == 'abort'
        ui.actions.append('wave')
        return 'win'

    ui.field_fight = combat
    stream = iter(frames)

    def loop(**kw):
        for frame in stream:
            ui.device.image = frame
            yield frame

    ui.loop = loop
    monkeypatch.setattr(scarecrow, 'open_reward', lambda ui, spec, tag: ui.actions.append(tag) or True)
    return ui


def test_scarecrow_requires_prompt_and_waits_for_later_waves(monkeypatch):
    for spec in minigame_specs(types=[23]):
        ui = _scene(monkeypatch, spec, ['prompt'] * 2 + ['wave'] * 3 + ['quiet'] * 5 + ['wave'] * 2 + ['end'] * 3)
        assert ui.solve_t23_defense_wave(spec) == DONE
        assert ui.actions == ['repair', 'wave', 'wave', 'chest']


@pytest.mark.parametrize('frames, actions, expected', [
    (['empty'] * 5, [], FAILED),
    (['prompt', 'empty', 'prompt'], [], FAILED),
    (['prompt'] * 2 + ['other'] * 6, ['repair'], FAILED),
    (['prompt'] * 2 + ['quiet', 'quiet', 'special'], ['repair'], SKIP),
    (['prompt'] * 2 + ['wave', 'wave', 'special'], ['repair'], SKIP),
    (['special'], [], SKIP),
])
def test_scarecrow_never_provokes_or_claims_without_verified_guard(monkeypatch, frames, actions, expected):
    spec = minigame_spec(20351)
    ui = _scene(monkeypatch, spec, frames)
    assert ui.solve_t23_defense_wave(spec) == expected
    assert ui.actions == actions
