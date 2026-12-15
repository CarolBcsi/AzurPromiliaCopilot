"""T02 finish: the world after the last pickup, the CLEARED screen, and finish chests left for a later visit."""
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from tasks.explore.minigames import race, race_finish, race_pilot
from tasks.explore.minigames.data import minigame_spec
from tasks.map.route.record import RouteRecord
from tasks.map.world.world import DONE, FAILED
from tests.explore.test_race_pilot import Rider


class Record(RouteRecord):
    def __init__(self):
        self.entries = {}
        self.saved = 0

    def save(self, now=None):
        self.saved += 1


def _screens(frames):
    """A ui that shows one screen per frame: 'world', 'race', 'cleared', 'banner' or 'popup'."""
    ui = MagicMock()
    shown = iter(frames)
    state = {'now': None}

    def loop(**kw):
        for screen in shown:
            state['now'] = screen
            yield None

    ui.loop.side_effect = loop
    ui.is_in_main.side_effect = lambda: state['now'] in ('world', 'race')
    ui._mg_is_challenge_hud.side_effect = lambda: state['now'] == 'race'
    ui.match_white.return_value = False

    def appear(button, **kw):
        if button is race.POPUP_CONFIRM:
            return state['now'] == 'popup'
        if button in (race_finish.MG_RACE_CLEARED, race_finish.MG_RACE_RESULT_EXIT):
            return state['now'] == 'cleared'
        return False

    ui.appear.side_effect = appear
    return ui


def test_level_up_banner_and_toast_are_waited_out_without_a_tap():
    # PL12081, 09:12:24-28: race HUD gone, banner over the world, then the plain world
    ui = _screens(['race', 'banner', 'banner', 'banner', 'world', 'world'])
    assert race_finish.wait_finish(ui, minigame_spec(12081))
    ui.device.click.assert_not_called()


def test_cleared_screen_is_left_by_its_exit_after_two_frames():
    # PL10053, 09:07:59: CHALLENGE CLEARED with 结算退出 / 重新挑战
    ui = _screens(['cleared', 'cleared', 'cleared', 'world', 'world'])
    assert race_finish.wait_finish(ui, minigame_spec(10053))
    ui.device.click.assert_called_once_with(race_finish.MG_RACE_RESULT_EXIT)


@pytest.mark.parametrize('frames', [['cleared'] + ['popup'] * 3, ['banner'] * 60, ['race'] * 60])
def test_no_world_after_the_finish_is_no_claim(frames):
    ui = _screens(frames)
    assert not race_finish.wait_finish(ui, minigame_spec(12081))


def _claiming_ui(opened, gold_drop=False):
    ui = MagicMock()
    ui.chest_count = 0
    ui._active_route_record = Record()

    def claim(spec, require_chest):
        ui.chest_count += opened
        if gold_drop:
            ui._mg_race_gold = spec.id
        return DONE if opened else FAILED

    ui._mg_claim_all_rewards.side_effect = claim
    return ui


@pytest.mark.parametrize('gold,drop,expected', [(True, False, DONE), (False, False, FAILED), (False, True, DONE)])
def test_finish_claims_chests_and_only_gold_counts_three_stars(gold, drop, expected):
    spec = minigame_spec(12081)
    ui = _claiming_ui(3, gold_drop=drop)
    race_finish.remember_finish(ui, spec, gold)
    assert race_finish.pending_finish(ui, spec) == ('gold' if gold else 'cleared')
    assert race_finish.claim_finish(ui, spec, gold) == expected
    # Opened chests do not come back
    assert race_finish.pending_finish(ui, spec) is None


def test_finished_race_with_chests_left_is_claimed_without_racing(monkeypatch):
    spec = minigame_spec(12081)
    ui = _claiming_ui(3)
    race_finish.remember_finish(ui, spec, True)
    ui._mg_move_to.return_value = True
    started = MagicMock()
    monkeypatch.setattr(race, '_start', started)
    assert race.mount_race(ui, spec) == DONE
    started.assert_not_called()
    gold_chest = spec.object_world_pos(spec.objects_by_tag('chest_2')[0])
    assert ui._mg_move_to.call_args.args[1] == gold_chest
    assert race_finish.pending_finish(ui, spec) is None


def test_finish_with_nothing_left_races_again_next_time(monkeypatch):
    spec = minigame_spec(12081)
    ui = _claiming_ui(0)
    race_finish.remember_finish(ui, spec, True)
    ui._mg_move_to.return_value = True
    assert race.mount_race(ui, spec) == FAILED
    assert race_finish.pending_finish(ui, spec) is None


def test_done_entry_or_no_record_has_nothing_pending():
    spec = minigame_spec(12081)
    ui = _claiming_ui(3)
    race_finish.remember_finish(ui, spec, True)
    ui._active_route_record.entries[spec.to_route_target().key]['status'] = DONE
    assert race_finish.pending_finish(ui, spec) is None
    assert race_finish.pending_finish(SimpleNamespace(), spec) is None


def test_pilot_counts_a_finish_behind_the_level_up_banner(clock, monkeypatch):
    # PL12081: 13/14 read, the last pickup cleared the HUD before the next read, then the banner
    rider = Rider(clock, 12081)
    total = len(rider.course.seeds)
    seen = {'gone': None}

    def hud():
        if rider.count >= total and seen['gone'] is None:
            seen['gone'] = rider.frame
        return rider.count < total

    rider.ui._mg_is_challenge_hud = hud
    rider.ui.is_in_main = lambda: seen['gone'] is None or rider.frame <= seen['gone'] + 1
    monkeypatch.setattr(race.OCR_SEEDS, 'ocr_single_line',
                        lambda _: (min(rider.count, total - 1), total - min(rider.count, total - 1), total))
    monkeypatch.setattr(race_pilot, 'read_markers', rider.markers)
    monkeypatch.setattr(race_pilot, 'fly_pulse', rider.pulse)
    from alasio.base.timer import Timer

    assert race_pilot.Pilot(rider.ui, rider.course, Timer(rider.course.limit).start(), rider).run()
    assert rider.count == total


def test_pilot_still_fails_on_a_screen_change_mid_course(clock, monkeypatch):
    rider = Rider(clock, 12081)
    rider.ui.is_in_main = lambda: rider.count < 5
    monkeypatch.setattr(race.OCR_SEEDS, 'ocr_single_line', rider.score)
    monkeypatch.setattr(race_pilot, 'read_markers', rider.markers)
    monkeypatch.setattr(race_pilot, 'fly_pulse', rider.pulse)
    from alasio.base.timer import Timer

    assert not race_pilot.Pilot(rider.ui, rider.course, Timer(rider.course.limit).start(), rider).run()
    assert rider.count == 5


def _at_sign(ui, spec, monkeypatch):
    course = race.Course.from_spec(spec)
    def start(ui, *a):
        ui._mg_race_sign = None
        return False

    monkeypatch.setattr(race, '_start', start)
    ui.is_in_main.return_value = True
    ui.appear.return_value = False
    ui.is_field_combat.return_value = False
    ui._mg_is_challenge_hud.return_value = False
    ui.match_white.return_value = False
    ui.minimap.update.return_value = SimpleNamespace(position=course.entrance[:2], local=True,
                                                     similarity=.95, inlier=.8)
    ui._mg_move_to.return_value = True


@pytest.mark.parametrize('opened,expected', [(3, DONE), (0, FAILED)])
def test_sign_without_a_race_sends_the_rider_to_the_finish_once(monkeypatch, opened, expected):
    # PL12081, 10:04: no 坐骑挑战 at the sign after the won race, chests at the finish
    spec = minigame_spec(12081)
    ui = _claiming_ui(opened)
    _at_sign(ui, spec, monkeypatch)
    assert race.mount_race(ui, spec) == expected
    gold_chest = spec.object_world_pos(spec.objects_by_tag('chest_2')[0])
    assert ui._mg_move_to.call_args.args[1] == gold_chest
    ui._mg_move_to.reset_mock()
    race.mount_race(ui, spec)
    # An empty finish is checked once; an opened one is no longer pending either
    if not opened:
        ui._mg_move_to.assert_not_called()
    assert race_finish.pending_finish(ui, spec) is None


def test_failed_start_away_from_the_sign_does_not_fly_to_the_finish(monkeypatch):
    spec = minigame_spec(12081)
    ui = _claiming_ui(3)
    _at_sign(ui, spec, monkeypatch)
    ui.minimap.update.return_value = SimpleNamespace(position=(0., 0.), local=True, similarity=.95, inlier=.8)
    assert race.mount_race(ui, spec) == FAILED
    ui._mg_move_to.assert_not_called()
