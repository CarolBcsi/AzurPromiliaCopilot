"""Use the head positions before a turn to predict a later observed crossing, without storing pictures."""
import math
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import totem, totem_phase as phase
from tasks.explore.minigames.data import minigame_spec
from tasks.map.world.world import FAILED

# Three uninterrupted approaches on PL10219, whose carrier has the
# same trajectory. Each tuple ends before the two withheld samples.
ARCS = (
    (((-.925, 679, 146, .294), (-.623, 588, 91, .302), (-.334, 511, 68, .289), (0., 464, 94, .334)),
     (.946, 598, .273), (1.233, 678, .287)),
    (((-.952, 744, 179, .331), (-.592, 646, 126, .36), (-.28, 541, 70, .312), (0., 480, 77, .28)),
     (1.313, 640, .33), (1.624, 738, .311)),
    (((-.882, 729, 174, .358), (-.576, 620, 109, .306), (-.289, 528, 67, .287), (0., 477, 79, .289)),
     (1.255, 645, .295), (1.587, 734, .332)),
)


@pytest.mark.parametrize('arc,first,last', ARCS)
def test_held_out_centre_is_close_to_the_prediction(arc, first, last):
    track = phase.CarrierTrack('left')
    for t, x, y, interval in arc:
        delay = track.observe((x, y), t, interval)
    a = first[0] - first[2]*.25
    b = last[0] - last[2]*.25
    crossing = a + (649-first[1])/(last[1]-first[1])*(b-a)
    assert .055 <= delay <= .50 and track.pending[0] == 'left'
    assert delay + .78 == pytest.approx(crossing, abs=.03)


@pytest.mark.parametrize('arc,first,last', ARCS)
def test_mirrored_right_turn_is_pressed_the_measured_lead_before_the_crossing(arc, first, last):
    """The same approaches mirrored about x=649 reach the right turn. Times are receipt times there."""
    track = phase.CarrierTrack('right')
    for t, x, y, interval in arc:
        delay = track.observe((1298 - x, y), t, interval)
    crossing = first[0] + (649-first[1])/(last[1]-first[1])*(last[0]-first[0])
    assert .055 <= delay <= .50 and track.pending[0] == 'right'
    assert delay + phase.RIGHT_LEAD == pytest.approx(crossing, abs=.03)


@pytest.mark.parametrize('board', [10219, 10221, 10222, 10223, 10224])
def test_each_tower_board_waits_for_the_right_turn(monkeypatch, board):
    monkeypatch.setattr(phase, 'game_lang', lambda: 'cn')
    track = phase.CarrierTrack.for_board(minigame_spec(board))
    assert track is not None and track.side == 'right'


@pytest.mark.parametrize('other', [10220, 20100, 20403, 'jp', 'layout'])
def test_does_not_change_other_boards_or_the_pillow_motion(monkeypatch, other):
    monkeypatch.setattr(phase, 'game_lang', lambda: 'jp' if other == 'jp' else 'cn')
    spec = minigame_spec(other if isinstance(other, int) else 10222)
    if other == 'layout':
        spec = replace(spec, objects=spec.objects[:-1])
    assert phase.CarrierTrack.for_board(spec) is None


@pytest.mark.parametrize('angle,side,seconds', [
    (math.pi, 'left', .975), (math.pi * .75, 'left', .4875), (0., 'right', .975), (-math.pi/4, 'right', .4875),
])
def test_direction_comes_from_both_axes(angle, side, seconds):
    samples = []
    for t in (-.81, -.54, -.27, 0.):
        a = angle - t*math.tau/3.9
        samples.append((t, 649+191*math.cos(a), 123-58*math.sin(2*a)))
    wait, observed, rms = phase.fit_arc(samples)
    assert observed == side and wait == pytest.approx(seconds)
    assert rms < .01


@pytest.mark.parametrize('bad', [
    'one', 'two', 'backwards', 'old', 'nan', 'inf', 'irregular', 'fetch', 'blank', 'frozen', 'reset',
    'late', 'outlier', 'right', 'noise',
])
def test_no_release_across_bad_observations(bad):
    track = phase.CarrierTrack('left')
    arc = list(ARCS[0][0])
    arc[-1] = {
        'backwards': (-.36, 464, 94, .334), 'old': (.68, 464, 94, .334),
        'nan': (0., float('nan'), 94, .334), 'inf': (float('inf'), 464, 94, .334),
        'irregular': (0., 501, 198, .334), 'fetch': (0., 526, 30, .334),
        'frozen': (0., 511, 68, .334), 'late': (0., 464, 94, .62), 'outlier': (0., 465, 188, .334),
        'noise': (0., 510, 70, .334),
    }.get(bad, arc[-1])
    if bad == 'one':
        arc = arc[-1:]
    if bad == 'two':
        arc = arc[-2:]
    for t, x, y, interval in arc:
        if t == 0. and bad == 'reset':
            track.reset()
        point = (1298-x if bad == 'right' else x, y)
        if t == 0. and bad == 'blank':
            point = None
        wait = track.observe(point, t, interval)
    assert wait is None and track.pending is None


@pytest.mark.parametrize('bad', [
    None, 'overlay', 'lost', 'missing', 'old', 'image', 'counter', 'repeated', 'no_ack', 'delay',
])
def test_one_confirmed_throw_never_means_one_point(monkeypatch, bad):
    ui = Mock()
    ui.appear.return_value = ui.is_in_main.return_value = ui.handle_guide_card.return_value = False
    clock = SimpleNamespace(now=0.)
    arc = ARCS[0][0]
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)

    def frames(**kw):
        for i in range(10):
            ui.index = i
            ui.device.image = np.full((720, 1280, 3), i, np.uint8)
            clock.now += 1.12 if bad == 'old' and i == 4 else .3 if i < 2 else arc[(i-2)%4][3]
            ui.appear.return_value = bad == 'overlay' and i == 5
            yield

    def head(image):
        if ui.index == 5 and bad == 'image':
            ui.device.image = image.copy()
        if ui.index == 5 and bad == 'delay':
            clock.now += .4
        if bad == 'missing' and ui.index == 4:
            return None
        x, y = arc[0 if bad == 'repeated' else (ui.index-2)%4][1:3]
        # Mirrored about x=649: the same approach to the right turn.
        return 1298 - x, y

    def count(*args):
        return None if bad == 'counter' or (ui.index > 5 and bad != 'no_ack') else 0

    ui.loop.side_effect = frames
    inputs = []
    ui.device.touch_send.side_effect = lambda **kw: inputs.append(ui.index)
    monkeypatch.setattr(phase, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(totem, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(totem, 'time', SimpleNamespace(monotonic=lambda: clock.now))
    monkeypatch.setattr(totem, 'running', lambda _: not (bad == 'lost' and ui.index == 4))
    monkeypatch.setattr(totem, 'carrier', head)
    monkeypatch.setattr(totem, 'stack_count', count)
    assert totem.play_totem(ui, minigame_spec(10222)) == FAILED
    # A missing detection, stalled capture or expired prediction cancels
    # the first opportunity. A later complete arc is independent.
    if bad in ('missing', 'old', 'delay'):
        assert inputs == [9]
    else:
        assert inputs == ([5] if bad in (None, 'no_ack') else [])
    ui.device.click.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()
    ui.device.screenshot_interval_set.assert_called_with()


def test_release_offset_searches_on_the_live_score():
    """10219 12:51 stacked none of 12 at the fitted timing, 10:51 five of 11: search the offset per throw."""
    lead = totem.LeadSearch()
    offsets = []
    for stacked in ('00000', '00000', '00001', '00002', '00002', '00003', '00003', '00003'):
        lead.observe(stacked)
        offsets.append(round(lead.offset, 2))
    # miss -> later, miss -> later still, hit -> keep, hit, one miss -> keep, hit, two misses -> search again
    assert offsets == [.08, .16, .16, .16, .16, .16, .16, .24]
    lead.observe('0000')  # an unreadable score changes nothing
    assert round(lead.offset, 2) == .24
