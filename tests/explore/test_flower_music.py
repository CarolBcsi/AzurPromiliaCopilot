from types import SimpleNamespace
from unittest.mock import MagicMock

import cv2
import numpy as np
import pytest

from tasks.explore.minigames import flower_music as music
from tasks.explore.minigames.data import load_minigames, minigame_spec, minigame_specs
from tasks.explore.minigames.solvers_extra import ExtraMinigameSolversMixin, group_music_chords, resolve_music_chart
from tasks.map.world.world import FAILED


def test_t18_chart_lookup_is_named_and_does_not_invent_a_fallback():
    db = load_minigames()['music']
    assert db['beatgame_06']['notes'] == db['jenga']['notes']
    for spec in minigame_specs(types=[18]):
        track = spec.parsed_params()['noteTrackName']
        notes = resolve_music_chart(db, track)
        assert len(notes) == {'P3_BeatGame_T_115': 75, 'Jenga_BPM102': 66}[track]
        assert all(t + hold < nxt for (t, _, hold), (nxt, _, _) in zip(notes, notes[1:]))
    assert not resolve_music_chart(db, 'unknown')
    assert not resolve_music_chart(db, '')
    assert not resolve_music_chart({'wrong': {'notes': [[0, 0, 0]]}}, 'wrong')


def test_t18_motion_fit_and_colour_controls():
    # PL20357: the opening beat traverses most of the staff in just two frames.
    samples = []
    for t, x in [(8.523, 1012), (8.875, 771)]:
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        cv2.circle(frame, (x, 337), 28, (87, 190, 245), -1)
        cv2.circle(frame, (1230, 386), 14, (87, 190, 245), -1)  # small legend
        [(colour, observed)] = music.note_heads(frame)
        assert colour == 1
        samples.append((t, observed))
    assert music.predict_crossing(samples) == pytest.approx(9.27, abs=.02)
    assert music.predict_crossing(samples[:1]) is None
    assert music.predict_crossing([(1, 700), (1.3, 700)]) is None
    assert music.predict_crossing([(1, 500), (1.3, 700)]) is None
    ui = SimpleNamespace(appear=lambda btn: btn == music.MG_MUSIC_BLUE)
    assert not music.controls_visible(ui)
    ui.appear = lambda btn: btn in (music.MG_MUSIC_BLUE, music.MG_MUSIC_PINK)
    assert music.controls_visible(ui)


def test_t18_sustained_note_uses_the_leading_circle_and_drift_is_bounded():
    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    cv2.circle(frame, (790, 340), 28, (244, 98, 144), -1)
    frame[321:361, 790:1110] = (244, 98, 144)
    [(colour, observed)] = music.note_heads(frame)
    assert colour == 2 and observed == pytest.approx(790, abs=1)
    assert music.adjust_origin(1, 1.7, [(2, 779)], [(1, 2, 0)]) == pytest.approx(1.035)
    assert music.adjust_origin(1, 1.7, [(1, 779)], [(1, 2, 0)]) == 1
    assert music.adjust_origin(1, 1.7, [(2, 779)], [(1, 2, 0), (1.1, 2, 0)]) == 1


def test_t18_actual_audio_event_resolves_the_observed_chart():
    db = load_minigames()['music']
    for spec in minigame_specs(types=[18]):
        params = spec.parsed_params()
        notes = resolve_music_chart(db, params['noteTrackName'], params['musicName'])
        if params['musicName'] == 'Play_Music_GamePlay_BeatGame_01':
            assert len(notes) == 40
            assert notes[:3] == [(2.6087, 1, 0), (3.3913, 1, 0), (4.6957, 1, 0)]
            assert notes[-1] == (52.6956, 3, 3.6522)
        else:
            assert len(notes) == 66


def test_t18_touch_clock_dense_chords_and_final_hold():
    sent = []
    device = SimpleNamespace(stuck_record_clear=lambda: None,
                             touch_send=lambda builder: sent.append(list(builder.commands)))
    chords = group_music_chords([(1, 1, 0), (1.1875, 1, 0), (1.50, 2, 0), (3, 3, 1.0294)])
    assert music.play_due(device, chords, 0, 0) == 0
    assert not sent
    assert music.play_due(device, chords, 0, 0.75) == 3
    assert len(sent) == 1
    assert [int(cmd.split()[1]) for cmd in sent[0] if cmd.startswith('w ')] == [250, 50, 138, 50, 262, 50]
    assert music.play_due(device, chords, 3, 3) == 4
    assert sent[1] == [
        'd 0 198 622 100\n', 'd 1 1076 622 100\n', 'c\n',
        'w 1029\n', 'u 0\n', 'u 1\n', 'c\n',
    ]
    assert music.play_due(device, chords, 0, 4) == 4
    assert len(sent) == 2


@pytest.mark.parametrize('prompt, permitted', [(None, False), ('overlay', False), ('触摸花瓣', True)])
def test_t18_only_enters_after_touching_the_petal_and_never_blind_plays(prompt, permitted):
    wm = ExtraMinigameSolversMixin()
    spec = minigame_spec(20357)
    wm._mg_move_to = lambda *a, **k: True
    wm._mg_dismount = lambda: None
    wm._mg_trigger_prompt = MagicMock(return_value=prompt)
    wm._mg_claim_all_rewards = MagicMock()
    wm.device = MagicMock(image=np.full((720, 1280, 3), 100, dtype=np.uint8))
    wm.appear = wm.is_in_main = lambda *a: False
    wm.loop = lambda **kwargs: range(5)
    assert wm.solve_t18_flower_music(spec) == FAILED
    assert wm._mg_trigger_prompt.call_args.kwargs['keywords'] == ('触摸花瓣',)
    assert wm.device.screenshot_interval_set.call_count == (2 if permitted else 0)
    wm.device.touch_send.assert_not_called()
    wm.device.click.assert_not_called()
    wm._mg_claim_all_rewards.assert_not_called()
