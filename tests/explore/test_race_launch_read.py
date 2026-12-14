"""PL12061 may read two launch labels together. Every later score still needs the ordinary counter."""
from unittest.mock import Mock

import numpy as np
import pytest

from assets.explore.race.asset import MG_RACE_SEED
from module.base.button import get_button
from tasks.explore.minigames import race, race_ascent as ascent
from tasks.map.control.joystick import CONTACT_ACTION, FLY_UP_BUTTON
from tests.explore.test_race_ascent import _session


def _scene(x=652):
    a = np.zeros((720, 1280, 3), np.uint8)
    a[122:142, x-12:x+12] = get_button(MG_RACE_SEED).templates[0].image
    score = a[247:275, 108:175]
    score[7:15, 10:14] = 220
    score[7:12, 25:28] = 230
    score[7:16, 36:40] = 240
    distance = a[143:160, x-20:x+20]
    distance[6:10, 5:10] = 250
    distance[6:11, 14:19] = 240
    distance[7:11, 22:31] = 212
    return a


@pytest.mark.parametrize('bad', [
    None, 'small_noise', 'empty', 'duplicate', 'shift', 'different_score', 'no_slash', 'missing_total',
    'missing_digit', 'changed_shape', 'score', 'total', 'unit', 'metres', 'merged', 'unreadable',
])
def test_second_frame_requires_both_fresh_labels_at_the_same_marker(monkeypatch, bad):
    a = _scene()
    centre = ascent._marker_centre(a)
    reference = (centre, *ascent._launch_labels(a, centre)[2:])
    b = a.copy()
    if bad == 'small_noise':
        b[149, 637] = 200
    if bad == 'empty':
        b[122:142, 640:664] = 0
    if bad == 'duplicate':
        b[420:440, 640:664] = a[122:142, 640:664]
    if bad == 'shift':
        b = _scene(654)
    if bad == 'different_score':
        b[254:269, 116:128] = 0
    if bad == 'no_slash':
        b[254:268, 130:140] = 0
    if bad == 'missing_total':
        b[254:269, 142:155] = 0
    if bad == 'missing_digit':
        b[143:160, 645:654] = 0
    if bad == 'changed_shape':
        b[149, 637:642] = 0
    text = {'score': '1/8 26m', 'total': '0/9 26m', 'unit': '0/8 26', 'metres': '0/8 25m',
            'merged': '0/826m', 'unreadable': ''}.get(bad, '0/8 26m')
    read = Mock(return_value=text)
    monkeypatch.setattr(ascent.OCR_LAUNCH, 'ocr_single_line', read)
    before = b.copy()
    actual = ascent._read_launch(b, reference)
    assert np.array_equal(before, b)
    if bad in (None, 'small_noise'):
        assert actual == (0, (652, 132, 26))
        canvas, = read.call_args.args
        assert canvas.shape == (100, 240, 3)
        assert canvas[:, :110].any() and canvas[:, 114:].any()
    else:
        assert actual is None


@pytest.mark.parametrize('case', [
    'ordinary', 'merged', 'first_score', 'wild', 'special', 'stale', 'timeout', 'locked', 'frozen', 'fallback',
    'confirmed', 'unchanged',
])
def test_launch_keeps_both_protection_checks_and_both_first_pickup_reads(monkeypatch, case):
    ui, course, timer, stick = _session(monkeypatch, 'confirmed' if case == 'confirmed' else 'unchanged')
    old_loop = ui.loop.side_effect
    reads = []
    lock_checks = []

    def frames(**kw):
        for _ in old_loop(**kw):
            image = _scene()
            image[270:330, 470:610] = 0 if case == 'frozen' else ui.step * 20
            ui.device.image = image
            if ui.step == 1 and case == 'timeout':
                ui.elapsed += 2.
            yield None
            if ui.step == 1 and case not in ('confirmed', 'unchanged'):
                return

    def combined(_):
        if case == 'stale':
            ui.elapsed += .81
        if case == 'wild':
            ui.field_kibo_plates.return_value = [object()]
        if case == 'special':
            ui.field_special_kibo.return_value = ('rare',)
        if case == 'locked':
            ui.is_fly_up_locked.return_value = True
        return '0/826m' if case in ('merged', 'fallback') else '0/8 26m'

    def score(_, total):
        assert total == 8
        reads.append(ui.step)
        if case == 'first_score' or case == 'fallback' and ui.step == 1:
            return 1
        return int(case == 'confirmed' and ui.step >= 8)

    ui.loop.side_effect = frames
    ui.field_special_kibo.side_effect = lambda: lock_checks.append(ui.step) or (
        ('rare',) if case == 'special' and ui.step == 1 and lock_checks.count(1) == 2 else None)
    read = Mock(side_effect=combined)
    monkeypatch.setattr(ascent.OCR_LAUNCH, 'ocr_single_line', read)
    monkeypatch.setattr(race, '_score', score)
    assert ascent.first_ascent(ui, course, timer, stick) is (case == 'confirmed')
    if case in ('ordinary', 'merged', 'confirmed', 'unchanged'):
        assert stick.tap.call_args_list[0].args == (FLY_UP_BUTTON,)
        assert stick.tap.call_args_list[0].kwargs == {'contact': CONTACT_ACTION, 'wait_ms': 1100}
        assert lock_checks.count(1) == 2
        assert read.call_count == 1
        assert (1 in reads) == (case == 'merged')
        if case in ('confirmed', 'unchanged'):
            assert reads[-2:] == [8, 9]
    else:
        stick.tap.assert_not_called()
        stick.steer.assert_not_called()
    assert stick.release.called and stick.fly_vertical_release.called
    ui._mg_claim_all_rewards.assert_not_called()
