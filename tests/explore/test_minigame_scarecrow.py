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


@pytest.mark.parametrize('similarity, timer, hp, expected', [
    (.746, '01:27:65', '100%', True),  # PL20351, timer MM:SS:hundredths
    (.746, '00:56:40', '48%', True),
    (.105, '01:28:62', '', False),  # entrance, timer alone before the objectives
    (.746, '01:27:65', '', False),
    (.746, '', '100%', False),
    (.746, '01:55:65', '99%', False),
    (.746, '00:00:00', '80%', False),
    (.746, '01:27:65', '0%', False),
    (.746, '01:27:65', '110%', False),
    (.132, '01:27:65', '100%', False),
])
def test_scarecrow_pl20351_faint_heading_requires_timer_and_hp(monkeypatch, similarity, timer, hp, expected):
    ui = _scene(monkeypatch, minigame_spec(20351), [])
    ui.appear = lambda a, **kw: a == scarecrow.MG_SUBMAP_CHALLENGE_CHECK and similarity >= kw['similarity']
    monkeypatch.setattr(scarecrow.OCR_GUARD_TIMER, 'ocr_single_line', lambda _: timer)
    monkeypatch.setattr(scarecrow.OCR_GUARD_HP, 'ocr_single_line', lambda _: hp)
    assert scarecrow._active(ui) is expected


def test_scarecrow_pl20351_verified_timer_and_visible_plate_still_stop_immediately(monkeypatch):
    ui = _scene(monkeypatch, minigame_spec(20351), ['prompt', 'prompt', 'wheat', 'plate', 'wave', 'wave'])
    ui.appear = lambda a, **kw: (a == scarecrow.MG_SUBMAP_CHALLENGE_CHECK and ui.device.image != 'prompt'
                               and .746 >= kw['similarity'])
    monkeypatch.setattr(scarecrow.OCR_GUARD_TIMER, 'ocr_single_line', lambda _: '01:27:65')
    monkeypatch.setattr(scarecrow.OCR_GUARD_HP, 'ocr_single_line', lambda _: '100%')
    ui.field_kibo_plates = lambda: [(594, 190)] if ui.device.image == 'plate' else []
    assert ui.solve_t23_defense_wave(minigame_spec(20351)) == SKIP
    assert ui.actions == ['repair']
