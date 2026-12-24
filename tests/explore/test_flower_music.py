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


def test_t18_20212_matches_the_full_05_chart_despite_the_declared_track():
    # PL20212 05:02: the first purple head appeared twice. The blue and pink
    # heads in the following frame were 486 pixels apart.
    observations = [(3.788, 3), (3.833, 3), (4.381, 1), (5.118, 2)]
    charts = {k: v['notes'] for k, v in load_minigames()['music'].items() if k.startswith('beatgame_')}
    track, _ = music.identify_chart(charts, -3.4, observations)
    assert track == 'beatgame_05'
    assert len(charts[track]) == 83
    # Additional recorded frames through note 54 still agree with this song.
    for at, x, kind, index in [(10.157, 929, 3, 1), (11.466, 577, 1, 2), (11.466, 1063, 2, 3),
                               (24.384, 845, 1, 12), (47.110, 1013, 1, 27), (80.012, 1059, 1, 54)]:
        hit, colour, _ = charts[track][index - 1]
        assert colour == kind
        assert at + (x - music.HIT_X) / music.SCROLL_SPEED - hit == pytest.approx(6.83, abs=.06)


def test_t18_terrace_selection_uses_the_actual_terrain():
    from tasks.explore.minigames.runner import WorldMinigames
    from tasks.map.route.planner import RouteStop
    from tasks.map.route.walk import load_walk

    ui = WorldMinigames.__new__(WorldMinigames)
    ui.nav_walk = load_walk
    ui.minimap = SimpleNamespace(position=None)
    ui.device = SimpleNamespace(image=None)
    ui.is_in_main = lambda: True
    ui.is_field_combat = lambda: False
    selected = []
    for spec in minigame_specs(types=[18]):
        if not spec.counts_for_exploration:
            continue
        target = spec.to_route_target()
        stop = RouteStop(position=target.position, kind=target.kind, target=target)
        base = spec.object_world_pos(spec.objects_by_tag('base')[0])
        step = music.step_off_flower(ui, spec, base, base[:2])
        assert step is not None, spec.id
        assert np.linalg.norm(np.subtract(step[:2], base[:2])) == pytest.approx(1.3)
        pad = music.inland_landing(ui, stop)
        if pad is None:
            continue
        selected.append(spec.id)
        position, height = pad
        assert abs(height - target.height) < 1.
        assert load_walk(target.plane).mesh.reaches(position, stop.position, radius=1.5,
                                                   heights=(height, target.height))
        fix = SimpleNamespace(position=position, local=True, similarity=.95, inlier=.7)
        ui.minimap.update = MagicMock(return_value=fix)
        assert music.on_flower_terrace(ui, stop)
        if spec.id == 62068:
            # The old run landed inland, then ran through the flower to the cliff.
            for point, expected in [((416.86, -186.25), True), ((424.6, -176.5), False),
                                    ((427.48, -175.54), False)]:
                fix.position = point
                assert music.on_flower_terrace(ui, stop) == expected
    assert sorted(selected) == [12038, 62068]


def test_t18_centre_step_refuses_a_gap_or_other_layer():
    spec = minigame_spec(12038)
    mesh = SimpleNamespace(tags=[0], contains=lambda *a: True, candidates=lambda *a, **k: [0])
    ui = SimpleNamespace(nav_walk=lambda _: SimpleNamespace(mesh=mesh))
    base = spec.object_world_pos(spec.objects_by_tag('base')[0])
    mesh.height = lambda t, p: base[2] - 25 if p[0] < base[0] - 1. else base[2]
    assert music.step_off_flower(ui, spec, base, base[:2]) is None
    mesh.height = lambda t, p: base[2]
    mesh.contains = lambda t, p: p[0] > base[0] - 1.6
    assert music.step_off_flower(ui, spec, base, base[:2]) is None


@pytest.mark.parametrize('landing, valid, finish, expected', [
    ('lost', True, [], 'lost'), ('arrive', False, [], 'stuck'),
    ('arrive', True, ['arrive', 'timeout'], 'timeout'), ('arrive', True, ['arrive'], 'arrive'),
])
def test_t18_inland_approach_checks_arrival_before_the_last_walk(monkeypatch, landing, valid, finish, expected):
    from tasks.explore.collectibles import WorldCollectibles
    from tasks.explore.minigames.runner import WorldMinigames
    from tasks.map.route.planner import RouteStop

    ui = WorldMinigames.__new__(WorldMinigames)
    target = minigame_spec(62068).to_route_target()
    stop = RouteStop(position=target.position, kind=target.kind, target=target)
    route = MagicMock(side_effect=['stuck', landing])
    monkeypatch.setattr(WorldCollectibles, 'route_walk', route)
    pad = (418.73, -183.30)
    monkeypatch.setattr(music, 'inland_landing', lambda *args: (pad, 151.99))
    monkeypatch.setattr(music, 'on_flower_terrace', lambda *args: valid)
    ui._mg_dismount = MagicMock()
    ui._walk_upper_plateau = MagicMock(return_value=finish)
    ui.is_in_main = lambda: True
    ui.is_field_combat = lambda: False
    ui.appear = lambda *a, **k: False
    via = [(412., -162.)]
    assert ui.route_walk(via, stop) == expected
    assert route.call_args_list[0].args == (via, stop)
    assert route.call_args.args[0] == []
    assert route.call_args.args[1].position == pad
    assert route.call_args.kwargs['height'] == 151.99
    assert ui._walk_upper_plateau.called == (landing == 'arrive' and valid)


@pytest.mark.parametrize('first, threshold, combat, overlay', [
    ('arrive', None, False, False), ('lost', None, False, False), ('combat', None, False, False),
    ('timeout', 1., False, False), ('timeout', None, True, False), ('stuck', None, False, True),
])
def test_t18_preserves_a_successful_or_interrupted_route(monkeypatch, first, threshold, combat, overlay):
    from tasks.explore.collectibles import WorldCollectibles
    from tasks.explore.minigames.runner import WorldMinigames
    from tasks.map.route.planner import RouteStop

    ui = WorldMinigames.__new__(WorldMinigames)
    ui.is_in_main = lambda: True
    ui.is_field_combat = lambda: combat
    ui.appear = lambda *a, **k: overlay
    target = minigame_spec(62068).to_route_target()
    stop = RouteStop(position=target.position, kind=target.kind, target=target)
    route = MagicMock(return_value=first)
    monkeypatch.setattr(WorldCollectibles, 'route_walk', route)
    monkeypatch.setattr(music, 'inland_landing', MagicMock())
    assert ui.route_walk([], stop, threshold=threshold) == first
    route.assert_called_once_with([], stop, threshold=threshold, height=None)
    music.inland_landing.assert_not_called()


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
    charts = {k: v['notes'] for k, v in load_minigames()['music'].items() if k.startswith('beatgame_')}
    raw = [(t + (x - 515) / 660, 1) for t, x in samples]
    assert music.identify_chart(charts, 3.079, raw) is None  # the same note twice is not enough
    raw.append((9.233 + (933 - 515) / 660, 1))
    track, origin = music.identify_chart(charts, 3.079, raw)
    assert track == 'beatgame_01' and origin == pytest.approx(6.54, abs=0.03)
    ui = SimpleNamespace(appear=lambda btn, **kw: btn == music.MG_MUSIC_BLUE)
    assert not music.controls_visible(ui)
    ui.appear = lambda btn, **kw: btn in (music.MG_MUSIC_BLUE, music.MG_MUSIC_PINK)
    assert music.controls_visible(ui)
    ui.appear = lambda btn, **kw: btn in (music.MG_MUSIC_BLUE_HELD, music.MG_MUSIC_PINK_HELD)
    assert music.controls_visible(ui)


def test_t18_sustained_note_uses_the_leading_circle_and_drift_is_bounded():
    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    cv2.circle(frame, (790, 340), 28, (244, 98, 144), -1)
    frame[321:361, 790:1110] = (244, 98, 144)
    [(colour, observed)] = music.note_heads(frame)
    assert colour == 2 and observed == pytest.approx(790, abs=1)
    assert music._observed_shift(1, 1.7, [(2, 779)], [(1, 2, 0)]) == pytest.approx(.1)
    assert music._observed_shift(1, 1.7, [(1, 779)], [(1, 2, 0)]) is None
    assert music._observed_shift(1, 1.7, [(2, 779)], [(1, 2, 0), (1.1, 2, 0)]) is None


def test_t18_legacy_audio_aliases_do_not_overwrite_the_beatgame_charts():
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
    wm.appear = wm.is_in_main = lambda *a, **k: False
    wm.loop = lambda **kwargs: range(5)
    assert wm.solve_t18_flower_music(spec) == FAILED
    assert wm._mg_trigger_prompt.call_args.kwargs['keywords'] == ('触摸花瓣',)
    assert wm.device.screenshot_interval_set.call_count == (2 if permitted else 0)
    wm.device.touch_send.assert_not_called()
    wm.device.click.assert_not_called()
    wm._mg_claim_all_rewards.assert_not_called()


def test_t18_slow_capture_never_treats_the_sixth_note_as_the_first():
    # 02:22 at PL20357: each of the opening five notes appeared in just one frame.
    # The pair from the sixth note was incorrectly used to start the whole chart.
    charts = {k: v['notes'] for k, v in load_minigames()['music'].items() if k.startswith('beatgame_')}
    samples = [(8.708, 868, 1), (9.656, 856, 1), (10.741, 966, 1), (11.853, 714, 2),
               (12.758, 846, 2), (13.422, 813, 1), (13.94, 508, 1)]
    observed = [(t + (x - 515) / 660, kind) for t, x, kind in samples]
    track, origin = music.identify_chart(charts, 3.037, observed[:2])
    assert track == 'beatgame_01' and 6.35 < origin < 6.56
    assert music.identify_chart(charts, 3.037, observed[-2:]) is None
    assert music.input_lead(0.94) == music.input_lead(1.23) == .32
    assert music.input_lead(0.1) == pytest.approx(.04)


def test_t18_low_frame_rate_groups_two_opening_blues():
    sent = []
    device = SimpleNamespace(stuck_record_clear=lambda: None,
                             touch_send=lambda builder: sent.append(list(builder.commands)))
    chords = group_music_chords(load_minigames()['music']['beatgame_01']['notes'])
    assert music.play_due(device, chords, 0, 2.4, frame_time=.93) == 2
    assert len(sent) == 1
    assert [int(cmd.split()[1]) for cmd in sent[0] if cmd.startswith('w ')] == [209, 50, 732, 50]


@pytest.mark.parametrize('text, expected', [('15.76 %', 15.76), ('100％', 100), ('110%', None), ('11/45', None)])
def test_t18_result_is_a_percentage(text, expected):
    assert music.completion_percent(text) == expected


@pytest.mark.parametrize('end_button, summary', [(True, True), (False, True), (True, False)])
def test_t18_result_requires_both_templates_and_repeated_percentage(monkeypatch, end_button, summary):
    from assets.explore.asset import MG_MUSIC_RESULT_CHECK, MG_MUSIC_RESULT_END

    wm = ExtraMinigameSolversMixin()
    spec = minigame_spec(20357)
    wm.device = MagicMock(image=object())
    wm.loop = lambda **kw: range(4)
    wm.appear = lambda b, **kw: {MG_MUSIC_RESULT_CHECK: summary, MG_MUSIC_RESULT_END: end_button}.get(b, False)
    wm.appear_then_click = lambda *a, **k: False
    readings = iter(['1.76%', '15.76%', '15.76%'])
    monkeypatch.setattr(music.OCR_MUSIC_COMPLETION, 'ocr_single_line', lambda _: next(readings))
    wm.is_in_main = lambda: wm.device.click.called
    wm._mg_claim_all_rewards = MagicMock(return_value=FAILED)
    assert wm._t18_result(spec) == FAILED
    if end_button and summary:
        wm.device.click.assert_called_once_with(MG_MUSIC_RESULT_END)
        wm._mg_claim_all_rewards.assert_called_once_with(spec, require_chest=True)
    else:
        wm.device.click.assert_not_called()
        wm._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('percent, claim, result', [
    ('30.63%', 'done', FAILED),  # B result adjacent to an iron chest
    ('49.99%', 'done', FAILED),
    ('50.00%', 'done', 'done'),
    ('100%', FAILED, FAILED),
])
def test_t18_both_the_gold_percentage_and_reward_are_required(monkeypatch, percent, claim, result):
    from assets.explore.asset import MG_MUSIC_RESULT_CHECK, MG_MUSIC_RESULT_END

    wm = ExtraMinigameSolversMixin()
    spec = minigame_spec(20357)
    wm.device = MagicMock(image=object())
    wm.loop = lambda **kw: range(4)
    wm.appear = lambda button, **kw: button in (MG_MUSIC_RESULT_CHECK, MG_MUSIC_RESULT_END)
    wm.appear_then_click = lambda *a, **k: False
    monkeypatch.setattr(music.OCR_MUSIC_COMPLETION, 'ocr_single_line', lambda _: percent)
    wm.is_in_main = lambda: wm.device.click.called
    wm._mg_claim_all_rewards = MagicMock(return_value=claim)
    assert wm._t18_result(spec) == result
    wm.device.click.assert_called_once_with(MG_MUSIC_RESULT_END)
    wm._mg_claim_all_rewards.assert_called_once_with(spec, require_chest=True)


def test_t18_no_completion_without_the_result_screen():
    wm = ExtraMinigameSolversMixin()
    wm.device = SimpleNamespace()
    wm.loop = lambda **kw: range(4)
    wm.is_in_main = lambda: True
    wm._mg_claim_all_rewards = MagicMock(return_value='done')
    assert wm._t18_result(minigame_spec(20357)) == FAILED


def test_t18_group_boundary_preserves_a_usable_screenshot_gap():
    # Long notes at 26.35/27.65/28.96 leave .52 and .26 s gaps. A .45 s
    # screenshot between the second and third would lose the 2.35 s dual hold.
    chart = load_minigames()['music']['beatgame_01']['notes']
    chords = group_music_chords(chart)
    boundary = music.group_end(chords, 19, .78)
    assert boundary == 22
    assert music.group_end(chords, 36, .85) == 38
    assert music.group_end(chords, 38, .85) == 40
    assert chords[21][1:3] == (True, True)
    sent = []
    device = SimpleNamespace(stuck_record_clear=lambda: None,
                             touch_send=lambda builder: sent.append(list(builder.commands)))
    timing = {'skipped': 0}
    assert music.play_due(device, chords, 18, 26.25, frame_time=.45, timing=timing) == 22
    assert timing['skipped'] == 1
    assert sent[0][-4:] == ['w 2348\n', 'u 0\n', 'u 1\n', 'c\n']


def test_t18_62072_keeps_dense_runs_together_but_budgets_the_entire_hold():
    chart = load_minigames()['music']['beatgame_07']['notes']
    chords = group_music_chords(chart)
    window = .638 * 1.35 + .16
    # A capture after note 47 (319 ms gap) lost the next blue/pink pair.
    assert music.group_end(chords, 43, window) == 51
    assert music.group_end(chords, 50, window) == 57
    # The final 3.44 s dual hold must not silently lengthen the batch.
    assert music.group_end(chords, 54, window) == 57
    assert music.group_end(chords, 57, window) == 59
    for key, entry in load_minigames()['music'].items():
        if not key.startswith('beatgame_'):
            continue
        chords = group_music_chords(entry['notes'])
        for i, (hit, _, _, duration) in enumerate(chords):
            stop = music.group_end(chords, i, window)
            assert i < stop <= len(chords)
            last, _, _, hold = chords[stop - 1]
            assert last + max(hold, .05) - hit <= max(5.4, duration) + .001


def test_t18_all_counted_boards_have_an_executable_chart_and_three_reward_slots():
    db = load_minigames()['music']
    boards = [spec for spec in minigame_specs(types=[18]) if spec.counts_for_exploration]
    lengths = []
    for spec in boards:
        params = spec.parsed_params()
        chart = resolve_music_chart(db, params['noteTrackName'], params['musicName'])
        lengths.append(len(chart))
        assert len(spec.objects_by_tag('base')) == 1
        for index, spawner in enumerate((50000, 50010, 50030)):
            assert [o.spawner for o in spec.objects_by_tag(f'chest_{index}')] == [spawner]
        assert spec.target_3star_score == 5000
    assert lengths.count(40) == 7 and lengths.count(66) == 3


@pytest.mark.parametrize('track, duration, holds, dual, shortest_gap', [
    ('beatgame_01', 56.3478, 22, 7, .2109),
    ('beatgame_06', 84.4117, 22, 11, .2941),
])
def test_t18_complete_charts_dispatch_on_the_ss_capture_clock(track, duration, holds, dual, shortest_gap):
    from itertools import cycle

    notes = load_minigames()['music'][track]['notes']
    chords = group_music_chords(notes)
    assert len(chords) == len(notes)
    assert chords[-1][0] + chords[-1][3] == pytest.approx(duration)
    assert sum(hold > 0 for _, _, _, hold in chords) == holds
    assert sum(left and right for _, left, right, _ in chords) == dual
    gaps = [b[0] - a[0] - max(.05, a[3]) for a, b in zip(chords, chords[1:])]
    assert min(gaps) == pytest.approx(shortest_gap, abs=.0001)

    # PL20357 SS: first control frame 3.254 s, previous frame 2.760 s. Replay
    # the observed opening capture gaps as a synthetic trace for both tracks.
    # This tests command timing and held-contact balance, not a live score.
    controls = (3.254 + 2.760) / 2
    measured = (.362, .387, .382, .363, .358, .585, .513, .494, .567, .647, .525, .533, .522, .629)
    for offset in range(len(measured)):
        intervals = cycle(measured[offset:] + measured[:offset])
        origin = 6.5
        now = 6.677
        observations = []
        charts = {k: v['notes'] for k, v in load_minigames()['music'].items() if k.startswith('beatgame_')}
        for _ in range(30):
            dt = next(intervals)
            now += dt
            captured = now - dt / 2
            for hit, kind, _ in notes:
                x = music.HIT_X + music.SCROLL_SPEED * (origin + hit - captured)
                if music.HIT_X - 20 <= x <= 1130:
                    observations.append((captured + (x - music.HIT_X) / music.SCROLL_SPEED, kind))
            match = music.identify_chart(charts, controls, observations)
            if match is not None:
                break
        assert match is not None and match[0] == track
        assert abs(match[1] - origin) < 0.1 and now < 24
        clock = now - match[1] + music.input_lead(dt)
        frame_time = dt
        timing = {'skipped': 0}
        downs = []
        pressed = set()

        def dispatch(builder):
            nonlocal clock
            for line in builder.commands:
                op, *args = line.split()
                if op == 'd':
                    assert args[0] not in pressed
                    pressed.add(args[0])
                    downs.append(tuple(map(int, args[1:3])))
                elif op == 'u':
                    pressed.remove(args[0])
            assert not pressed
            clock += builder.delay / 1000 + .01

        ui = SimpleNamespace(stuck_record_clear=lambda: None, touch_send=dispatch)
        index = 0
        while index < len(chords):
            index = music.play_due(ui, chords, index, clock, frame_time, timing=timing)
            interval = next(intervals)
            frame_time = .7 * frame_time + .3 * interval
            clock += interval
            assert clock < duration + 2
        assert timing['skipped'] <= 3
        assert len(downs) >= len(chords) + dual - 2 * timing['skipped']
        assert set(downs) == {music.BLUE_BUTTON, music.PINK_BUTTON}


def test_t18_20213_and_20357_are_distinct_despite_identical_declared_tracks():
    assert minigame_spec(20357).parsed_params() == minigame_spec(20213).parsed_params()
    charts = {k: v['notes'] for k, v in load_minigames()['music'].items() if k.startswith('beatgame_')}
    # Three actual observations of PL20213 relative to the measured countdown
    # origin. The blue and pink notes in the second frame are 324 px apart.
    raw = [(2.187 + (719 - 515) / 660, 1), (2.982 + (701 - 515) / 660, 2), (2.982 + (1025 - 515) / 660, 1)]
    track, origin = music.identify_chart(charts, -3.4, raw)
    assert track == 'beatgame_08' and len(charts[track]) == 81
    assert abs(origin) < 0.1
    assert music.identify_chart({'a': charts[track], 'b': charts[track]}, -3.4, raw) is None


def test_t18_opening_requires_a_white_music_glyph_not_a_glowing_blue_particle():
    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    cv2.circle(frame, (954, 340), 28, (87, 190, 245), -1)
    assert music.opening_heads(frame) == []
    cv2.rectangle(frame, (951, 324), (957, 350), (255, 255, 255), -1)
    cv2.rectangle(frame, (954, 324), (966, 331), (255, 255, 255), -1)
    cv2.circle(frame, (947, 350), 7, (255, 255, 255), -1)
    assert len(music.opening_heads(frame)) == 1


def test_t18_all_catalogue_openings_are_distinguishable_with_ss_frame_gaps():
    from itertools import cycle

    charts = {k: v['notes'] for k, v in load_minigames()['music'].items() if k.startswith('beatgame_')}
    measured = (.362, .387, .382, .363, .358, .585, .513, .494, .567, .647, .525, .533, .522, .629)
    assert len(charts) >= 11
    for name, chart in charts.items():
        for offset in range(len(measured)):
            intervals = cycle(measured[offset:] + measured[:offset])
            observations = []
            now = 3.0
            for _ in range(35):
                dt = next(intervals)
                now += dt
                captured = now - dt * .5
                for hit, kind, _hold in chart:
                    x = round(music.HIT_X + music.SCROLL_SPEED * (hit + 6.5 - captured))
                    if not music.HIT_X - 20 <= x <= 1130:
                        continue
                    observations.append((captured + (x - music.HIT_X) / music.SCROLL_SPEED, kind))
                match = music.identify_chart(charts, 3.0, observations)
                if match is not None:
                    break
            assert match is not None and match[0] == name, (name, offset, match)
            assert abs(match[1] - 6.5) <= .1
            assert now < 24


@pytest.mark.parametrize('track, observations', [
    ('beatgame_09', [(5.0, 1), (5.31, 2)]),  # PL62101's compact pair
    ('beatgame_06', [(4.58, 1), (9.21, 1), (11.64, 1)]),  # PL20102 with missing frames
    ('beatgame_04', [(1.55, 1), (1.60, 1), (2.34, 2), (3.17, 3)]),
    ('beatgame_05', [(4.01, 3), (4.03, 3), (4.78, 1), (5.54, 2)]),
])
def test_t18_trusts_the_actual_track_over_the_quest_label(track, observations):
    charts = {k: v['notes'] for k, v in load_minigames()['music'].items() if k.startswith('beatgame_')}
    selected, phase = music.identify_chart(charts, -3.4, observations)
    assert selected == track
    assert abs(phase) < 0.1


def test_t18_sparse_20102_never_guesses_track_05_from_two_distant_blues():
    charts = {k: v['notes'] for k, v in load_minigames()['music'].items() if k.startswith('beatgame_')}
    sparse = [(4.623, 1), (4.712, 1), (7.375, 1), (9.773, 1)]
    assert music.identify_chart(charts, -3.4, sparse) is None


def test_t18_dusk_score_label_keeps_the_exit_confirmation_strict(monkeypatch):
    from assets.explore.asset import MG_MUSIC_RESULT_CHECK, MG_MUSIC_RESULT_END

    wm = ExtraMinigameSolversMixin()
    spec = minigame_spec(20213)
    wm.device = MagicMock(image=object())
    wm.loop = lambda **kw: range(4)
    wm.appear_then_click = lambda *a, **k: False
    wm.is_in_main = lambda: wm.device.click.called
    wm._mg_claim_all_rewards = MagicMock(return_value='done')
    percentages = iter(['57.72 %', '57.72%'])
    monkeypatch.setattr(music.OCR_MUSIC_COMPLETION, 'ocr_single_line', lambda _: next(percentages))
    labels = iter([.691, .835, .838])

    def appear(button, similarity=None):
        if button == MG_MUSIC_RESULT_CHECK:
            return next(labels) >= (similarity or .85)
        if button == MG_MUSIC_RESULT_END:
            assert similarity is None
            return True
        return False

    wm.appear = appear
    assert wm._t18_result(spec) == 'done'
    wm.device.click.assert_called_once_with(MG_MUSIC_RESULT_END)
    wm._mg_claim_all_rewards.assert_called_once_with(spec, require_chest=True)


def test_t18_62067_static_capture_delay_is_not_song_drift():
    # The first four observations of a 62067 run scored consecutive PERFECTs.
    # The same timing around the middle and end must not push the clock 179 ms later.
    notes = load_minigames()['music']['beatgame_04']['notes']
    starts = [
        (11.312, [(2, 973)]), (14.691, [(2, 923)]), (17.043, [(1, 693)]),
        (24.191, [(3, 896)]), (28.874, [(1, 911)]), (32.539, [(2, 1105), (1, 863)]),
        (34.844, [(3, 965)]), (38.603, [(2, 839)]), (43.757, [(1, 930)]), (46.657, [(1, 909)]),
        (51.159, [(2, 962)]), (55.435, [(1, 850)]), (64.740, [(2, 915)]), (69.132, [(2, 919)]),
        (71.992, [(3, 1009)]), (76.558, [(2, 755)]), (78.951, [(2, 916)]), (85.69, [(1, 703)]),
        (88.758, [(2, 671)]), (91.134, [(3, 908)]), (97.728, [(2, 883)]),
    ]
    clock = music.SongClock(6.483, .299)
    shifts = [clock.update(t, heads, notes) - clock.origin for t, heads in starts]
    assert clock.baseline is not None
    assert max(map(abs, shifts)) <= .055
    assert abs(shifts[-1]) <= .03


def test_t18_chart_clock_corrects_only_sustained_drift_and_limits_each_step():
    clock = music.SongClock(1., .25)
    notes = [(1., 1, 0)]
    for _ in range(5):
        assert clock.update(1.8, [(1, 779)], notes) == 1.
    for _ in range(2):
        assert clock.update(1.92, [(1, 779)], notes) == 1.
    assert clock.update(1.92, [(1, 779)], notes) == pytest.approx(1.015)
    assert clock.update(1.92, [(2, 779)], notes) == pytest.approx(1.015)


@pytest.mark.parametrize('lead, samples', [
    (.145, [(1, 0), (2, 9)]),   # PL20357: first visible 1% at x=261..263
    (.213, [(1, 0), (3, 34)]),  # PL20102
    (.173, [(1, 0), (9, 60)]),  # PL62101: intervening frames lack both controls
])
def test_t18_early_progress_preserves_the_original_lead(lead, samples):
    calibration = music.OpeningCalibration(lead)
    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    frame[620:639, 259:276] = (195, 101, 199)
    for played, pixels in samples:
        for i in range(pixels):
            frame[642 + i % 4, 261 + i // 4] = (150, 113, 151)
        assert music.score_started(frame) == bool(pixels)
        assert calibration.update(frame, played) == lead
    frame[:] = 0
    assert calibration.update(frame, 12) == lead
    assert calibration.update(frame, 18) == lead


@pytest.mark.parametrize('frame_time', [.430, .726])
def test_t18_zero_score_retimes_only_after_distinct_played_batches(frame_time):
    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    lead = music.input_lead(frame_time)
    calibration = music.OpeningCalibration(lead)
    for played in [0, 0, 1, 1, 2, 2]:
        assert calibration.update(frame, played) == lead
    early = calibration.update(frame, 3)
    assert early == pytest.approx(lead + .18)
    for played in [3, 3, 4, 4, 5]:
        assert calibration.update(frame, played) == early
    frame[642:645, 260:263] = (195, 101, 199)
    assert calibration.update(frame, 6) == early
    frame[:] = 0
    assert calibration.update(frame, 10) == early


def test_t18_a_single_dense_batch_and_repeated_frames_never_exhaust_the_calibration():
    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    calibration = music.OpeningCalibration(.21)
    for _ in range(10):
        assert calibration.update(frame, 6) == .21
    for _ in range(10):
        assert calibration.update(frame, 9) == pytest.approx(.39)
    assert calibration.update(frame, 13) == pytest.approx(.39)
    assert calibration.update(frame, 14) == pytest.approx(.06)
    assert calibration.update(frame, 22) == pytest.approx(.06)
    assert calibration.update(frame, 30) == pytest.approx(.06)


def test_t18_62072_recovers_before_the_first_sustained_notes():
    # 09:18:04: two empty groups (#2–3, #4–6), then 8% after the next hold group.
    # The first missed chart entry was never sent and must not count as a trial.
    chords = group_music_chords(load_minigames()['music']['beatgame_07']['notes'])
    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    device = SimpleNamespace(stuck_record_clear=lambda: None, touch_send=lambda builder: None)
    calibration = music.OpeningCalibration(music.input_lead(.387))
    timing = {'skipped': 0}
    index = 0
    for now, stop, expected in [(8.280, 3, .155), (9.630, 6, .155), (11.818, 9, .335)]:
        lead = calibration.update(frame, index - timing['skipped'])
        assert lead == pytest.approx(expected, abs=.001)
        index = music.play_due(device, chords, index, now + lead, .387, timing=timing)
        assert index == stop
        assert timing['skipped'] == 1
    frame[643:646, 260:285] = (195, 101, 199)
    assert calibration.update(frame, 8) == pytest.approx(.335, abs=.001)
    assert not calibration.trials


def test_t18_skipped_notes_and_missing_controls_are_not_score_feedback(monkeypatch):
    from tasks.explore.minigames import solvers_extra

    ui = ExtraMinigameSolversMixin()
    ui.device = MagicMock(image=np.zeros((720, 1280, 3), dtype=np.uint8))
    ui._mg_dismount = MagicMock()
    ui._mg_trigger_prompt = MagicMock(return_value='触摸花瓣')
    ui._t18_sync = MagicMock(return_value=('beatgame_01', 10., .43))
    ui._t18_result = MagicMock(return_value=FAILED)
    ui.loop = lambda **kw: range(6)
    ui.is_in_main = ui.appear = lambda *a, **kw: False
    controls = iter([True, True, False, True, True, True])
    monkeypatch.setattr(music, 'controls_visible', lambda _ui: next(controls))
    monkeypatch.setattr(solvers_extra, '_time', SimpleNamespace(monotonic=lambda: 13.))
    offsets = []

    def dispatch(device, chords, index, elapsed, frame_time, *, timing):
        offsets.append(elapsed - 3.)
        timing['skipped'] = 5
        return {0: 5, 5: 6, 6: 7, 7: 8, 8: len(chords)}[index]

    monkeypatch.setattr(music, 'play_due', dispatch)
    assert ui.solve_t18_flower_music(minigame_spec(62044)) == FAILED
    assert offsets == pytest.approx([.172, .172, .172, .172, .352])
    ui._t18_result.assert_called_once()


def test_t18_batch_cost_is_measured_but_stalls_are_not_learned(monkeypatch):
    stamps = iter([1., 1.07, 2., 2.8])
    monkeypatch.setattr(music, 'time', SimpleNamespace(monotonic=lambda: next(stamps)))
    device = SimpleNamespace(stuck_record_clear=lambda: None, touch_send=lambda builder: None)
    timing = {'skipped': 0}
    chords = group_music_chords([(0., 1, 0)])
    for _ in range(2):
        assert music.play_due(device, chords, 0, 0, timing=timing) == 1
        assert timing['overhead_ms'] == pytest.approx(3.)


def test_pl62067_existing_petal_row_precedes_walk_and_overlay_never_retries():
    ui = ExtraMinigameSolversMixin()
    ui._mg_dismount = MagicMock()
    ui.is_in_main = lambda: True
    ui.is_field_combat = lambda: False
    ui._mg_move_to = MagicMock(return_value=True)
    ui._mg_face_nearby = MagicMock()
    ui._t18_sync = MagicMock(return_value=None)
    ui._mg_trigger_prompt = MagicMock(side_effect=['触摸花瓣', 'overlay', None, None, '触摸花瓣'])
    ui.device = MagicMock()
    spec = minigame_spec(62067)
    assert ui.solve_t18_flower_music(spec) == FAILED
    assert ui.solve_t18_flower_music(spec) == FAILED
    ui._mg_move_to.assert_not_called()
    ui._t18_sync.assert_called_once()
    assert ui.solve_t18_flower_music(spec) == FAILED
    ui._mg_move_to.assert_called_once()
    ui._mg_face_nearby.assert_called_once_with(spec.object_world_pos(spec.objects_by_tag('base')[0]))
    assert ui._t18_sync.call_count == 2


@pytest.mark.parametrize('row, expected', [('触摸花瓣', True), ('overlay', False), ('调查', False)])
def test_t18_20212_step_off_the_bud_and_check_the_row_before_turning(row, expected):
    spec = minigame_spec(20212)
    base = spec.object_world_pos(spec.objects_by_tag('base')[0])
    ui = ExtraMinigameSolversMixin()
    ui.device = MagicMock()
    ui.is_in_main = lambda: True
    ui.is_field_combat = lambda: False
    ui.minimap = MagicMock()
    here = (710.73, -57.7)
    ui.minimap.update.return_value = SimpleNamespace(position=here, similarity=.932, inlier=.68)
    ui._mg_trigger_prompt = MagicMock(side_effect=[None, row])
    ui._mg_move_to = MagicMock(return_value=True)
    ui._mg_face_nearby = MagicMock()
    assert ui._t18_touch_petal(spec, base) == expected
    ui._mg_move_to.assert_called_once()
    destination = ui._mg_move_to.call_args.args[1]
    assert np.linalg.norm(np.subtract(destination[:2], base[:2])) == pytest.approx(1.3)
    assert destination[2] == base[2] and destination[1] < here[1]
    assert ui._mg_move_to.call_args.kwargs['allow_fly'] is False
    ui._mg_face_nearby.assert_not_called()
    assert all(c.kwargs['keywords'] == ('触摸花瓣',) for c in ui._mg_trigger_prompt.call_args_list)


@pytest.mark.parametrize('combat, sim, inlier, at_centre', [
    (True, .95, .7, False), (False, .55, .7, False), (False, .95, .30, False), (False, .95, .7, True),
])
def test_t18_cannot_guess_an_exit_direction_or_move_in_combat(combat, sim, inlier, at_centre):
    spec = minigame_spec(12038)
    base = spec.object_world_pos(spec.objects_by_tag('base')[0])
    ui = ExtraMinigameSolversMixin()
    ui.device = MagicMock()
    ui.is_in_main = lambda: True
    ui.is_field_combat = lambda: combat
    ui.minimap = MagicMock()
    here = base[:2] if at_centre else (base[0], base[1] + .4)
    ui.minimap.update.return_value = SimpleNamespace(position=here, similarity=sim, inlier=inlier)
    ui._mg_trigger_prompt = MagicMock(return_value=None)
    ui._mg_move_to = MagicMock()
    assert not ui._t18_touch_petal(spec, base)
    ui._mg_move_to.assert_not_called()


@pytest.mark.parametrize('scene, retry', [('world', True), ('transition', False), ('popup', False), ('guide', False)])
def test_t18_12038_only_retries_after_continuous_world_hud(monkeypatch, scene, retry):
    from tasks.explore.minigames import solvers_extra

    ui = ExtraMinigameSolversMixin()
    ui.loop = lambda **kw: range(7)
    ui.handle_guide_card = MagicMock()
    frames = iter([True, scene != 'transition', True, True, True, True, True])
    ui.is_in_main = lambda: next(frames)
    ui.appear = lambda b, **kw: scene == ('popup' if b == solvers_extra.POPUP_CONFIRM else 'guide')
    stamps = iter(range(8))
    monkeypatch.setattr(solvers_extra, '_time', SimpleNamespace(monotonic=lambda: next(stamps)))
    monkeypatch.setattr(music, 'controls_visible', lambda _: False)
    assert ui._t18_sync({}) is (music.STILL_IN_WORLD if retry else None)


@pytest.mark.parametrize('combat, calls', [(False, 2), (True, 1)])
def test_t18_only_one_petal_retry_and_no_retry_in_combat(combat, calls):
    ui = ExtraMinigameSolversMixin()
    ui.device = MagicMock()
    ui._mg_dismount = MagicMock()
    ui._t18_touch_petal = MagicMock(return_value=True)
    ui._t18_sync = MagicMock(return_value=music.STILL_IN_WORLD)
    ui.is_field_combat = lambda: combat
    assert ui.solve_t18_flower_music(minigame_spec(12038)) == FAILED
    assert ui._t18_touch_petal.call_count == ui._t18_sync.call_count == calls
    ui.device.touch_send.assert_not_called()
    ui.device.screenshot_interval_set.assert_called_with()
