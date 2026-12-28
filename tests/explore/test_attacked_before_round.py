"""
Wild kibo attack before a round has begun, played after 20268 on 12-28 18:33: no strike, away by teleport, once more an
hour later, then not before the next day.
"""
from types import SimpleNamespace

import numpy as np
import pytest

from module.config.config_file import ConfigFile
from tasks.explore.minigames import attacked, mole, prompt, runner as runner_mod
from tasks.explore.minigames.data import exploration_challenge_targets, minigame_spec
from tasks.explore.minigames.runner import WorldMinigames
from tasks.map.route.record import RouteRecord
from tasks.map.world.world import FAILED, SKIP
from tests.explore.test_minigame_mole import _session

DAY = 86400
# 12:00 of a server day
NOON = 1797912000.


class Attackers:
    """What the pictures show: `fight(n)` says if picture n has a bar over an attacker"""

    def __init__(self, monkeypatch, fight):
        self.fight, self.n, self.image = fight, -1, None
        monkeypatch.setattr('tasks.combat.enemy.enemy_bars', lambda image: ['bar'] if self.fight(self.n) else [])

    def frames(self, ui, count=30):
        def loop(**_):
            for _ in range(count):
                self.n += 1
                ui.device.image = np.zeros((720, 1280, 3), np.uint8)
                yield None
        return loop


@pytest.fixture
def record(tmp_path):
    return RouteRecord(ConfigFile('apc', 'route', folder=str(tmp_path)))


def visitor(monkeypatch, target, fight, record=None):
    """She is at a challenge and waits for its row with the real code, nothing of hers may touch the screen"""
    ui = WorldMinigames.__new__(WorldMinigames)
    ui._active_route_record = record
    ui.mg_rest_enabled = False
    ui.chest_count = 0
    ui.done = []

    def touch(*_a, **_kw):
        raise AssertionError('a touch while she is attacked')

    ui.device = SimpleNamespace(image=None, click=touch)
    ui.minimap = SimpleNamespace(position=None, plane=target.plane)
    ui.world = Attackers(monkeypatch, fight)
    ui.loop = ui.world.frames(ui)
    ui.field_special_kibo = lambda: None
    ui.field_must_leave = lambda *a, **k: False
    ui.is_in_main = lambda: True
    ui.is_field_combat = ui.is_auto_fighting = ui.is_combo = ui._mg_is_challenge_hud = lambda: False
    ui._mg_diag = lambda *a: None
    ui._mg_stats_record = lambda spec, outcome: ui.done.append(outcome)
    ui._mg_hud_left = lambda: False
    ui.field_fight = ui.field_attack = ui.field_tap = ui.joystick_hold = touch
    ui.control_release = lambda: ui.done.append('release')
    ui.field_go_away = lambda: ui.done.append('teleport') or True
    ui.follower_set = lambda out: ui.done.append(f'follower {out}')
    ui.solver_for_type = lambda _: lambda spec: ui._mg_trigger_prompt(spec, wait_s=0.) and 'played' or FAILED
    monkeypatch.setattr(runner_mod, 'find_safe_interact_row', lambda image, keywords: None)
    return ui


def a_race():
    return next(t for t in exploration_challenge_targets(100000) if t.spawner == 2)


def go(ui, target, record, now):
    monkey = pytest.MonkeyPatch()
    monkey.setattr('tasks.map.route.record.time.time', lambda: now)
    try:
        res = ui.collect_minigame(SimpleNamespace(target=target, position=target.position, plane=target.plane))
        assert res == SKIP
        record.skipped(target, now=now)
    finally:
        monkey.undo()


def test_attacked_she_leaves_and_comes_back_once_a_day(record, monkeypatch):
    target = a_race()
    ui = visitor(monkeypatch, target, lambda n: True, record)
    go(ui, target, record, NOON)
    assert ui.done == ['release', 'teleport', SKIP]
    # Not lost, and an hour of rest
    entry = record.entries[target.key]
    assert entry['status'] == 'skipped' and not entry.get('tries') and not entry.get('fails')
    assert not record.available(target, now=NOON + 1800) and record.available(target, now=NOON + 3600)
    # Still there: no third visit on this day, the next one starts anew
    go(ui, target, record, NOON + 3600)
    assert not record.available(target, now=NOON + 10 * 3600)
    assert record.available(target, now=NOON + DAY)
    go(ui, target, record, NOON + DAY)
    assert record.available(target, now=NOON + DAY + 3600)


def test_with_a_special_one_near_there_is_no_second_visit_and_a_restart_forgets_nothing(record, monkeypatch):
    target = a_race()
    ui = visitor(monkeypatch, target, lambda n: True, record)
    ui.field_special_kibo = lambda: ('marker', 0., 0., 0.)
    go(ui, target, record, NOON)
    assert ui.done == ['release', 'teleport', SKIP]
    record.save(now=NOON)
    again = RouteRecord(record.file)
    assert not again.available(target, now=NOON + 10 * 3600) and again.available(target, now=NOON + DAY)


def test_a_won_challenge_visited_for_more_stars_rests_too(record, monkeypatch):
    target = a_race()
    record.entries[target.key] = {'status': 'done', 'time': 0, 'until': None, 'stars': 1}
    ui = visitor(monkeypatch, target, lambda n: True, record)
    assert record.available(target, now=NOON)
    go(ui, target, record, NOON)
    assert record.entries[target.key]['stars'] == 1 and record.entries[target.key]['status'] == 'done'
    assert not record.available(target, now=NOON + 1800) and record.available(target, now=NOON + 3600)
    go(ui, target, record, NOON + 3600)
    assert not record.available(target, now=NOON + 10 * 3600) and record.available(target, now=NOON + DAY)


@pytest.mark.parametrize('fight', [lambda n: False, lambda n: n == 0])
def test_one_picture_with_a_bar_is_no_attack(monkeypatch, fight):
    target = a_race()
    ui = visitor(monkeypatch, target, fight)
    ui.collect_minigame(SimpleNamespace(target=target, position=target.position, plane=target.plane))
    assert 'teleport' not in ui.done


def test_the_same_picture_read_twice_is_one_sign(monkeypatch):
    spec = minigame_spec(a_race().ref)
    ui = visitor(monkeypatch, a_race(), lambda n: True)
    ui._mg_attack_signs = []
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    for _ in range(3):
        attacked.watch(ui, spec)
    ui.device.image = ui.device.image.copy()
    with pytest.raises(attacked.Attacked):
        attacked.watch(ui, spec)


@pytest.mark.parametrize('case', ['own enemies', 'round on', 'no visit', 'long ago'])
def test_where_an_enemy_does_not_end_the_visit(monkeypatch, case):
    spec = minigame_spec(10309 if case == 'own enemies' else a_race().ref)
    ui = visitor(monkeypatch, a_race(), lambda n: True)
    ui._mg_attack_signs = None if case == 'no visit' else []
    ui._mg_is_challenge_hud = lambda: case == 'round on'
    clock = iter(range(0, 1000, 60 if case == 'long ago' else 1))
    monkeypatch.setattr(attacked.time, 'monotonic', lambda: next(clock))
    for _ in range(5):
        ui.device.image = np.zeros((720, 1280, 3), np.uint8)
        attacked.watch(ui, spec)


def board(monkeypatch, fight):
    ui, spec = _session(monkeypatch)
    world = Attackers(monkeypatch, fight)
    ui.loop = world.frames(ui)
    ui.is_combo = ui.is_auto_fighting = lambda: False
    ui._mg_is_challenge_hud = lambda: False
    ui._mg_attack_signs = []
    sets = []
    ui.follower_state = lambda: 'out'
    ui.follower_set = sets.append
    monkeypatch.setattr(runner_mod, 'find_safe_interact_row', lambda image, keywords: None)
    return ui, spec, sets


def test_20268_attacked_at_the_board_nothing_is_struck_and_her_kibo_stays_away(monkeypatch):
    ui, spec, sets = board(monkeypatch, lambda n: n in (2, 9))
    with pytest.raises(attacked.Attacked):
        mole.observe_mole(ui, spec)
    ui.device.click.assert_not_called()
    assert sets == [False]
    # Out again at the other landing
    ui.control_release = lambda: None
    ui.field_go_away = lambda: sets.append('teleport') or True
    attacked.leave(ui, spec)
    assert sets == [False, 'teleport', True]


def test_without_a_teleport_her_kibo_waits_for_the_next_one(monkeypatch):
    ui = visitor(monkeypatch, a_race(), lambda n: True)
    ui._mg_follower_waits = True
    ui.field_go_away = lambda: False
    ui.follower_later = lambda: ui.done.append('later')
    attacked.leave(ui, minigame_spec(20268))
    assert ui.done == ['release', 'later']


def test_the_log_says_what_was_taken_for_a_fight(monkeypatch):
    ui = visitor(monkeypatch, a_race(), lambda n: True)
    ui._mg_attack_signs, lines = [], []
    monkeypatch.setattr(attacked.logger, 'info', lines.append)
    for combo in (False, True):
        ui.is_combo = lambda combo=combo: combo
        ui.device.image = np.zeros((720, 1280, 3), np.uint8)
        try:
            attacked.watch(ui, minigame_spec(20268))
        except attacked.Attacked:
            assert combo
    assert [line.split(': ')[-1] for line in lines] == ['bar bar', 'combo']


def test_attacked_after_the_board_was_read(monkeypatch):
    """Before the HUD of the round it is no lost round either"""
    ui, spec, _ = board(monkeypatch, lambda n: ui.device.click.called)
    monkeypatch.setattr(runner_mod, 'find_safe_interact_row', lambda image, keywords: ('阅读', 'sign'))
    with pytest.raises(attacked.Attacked):
        mole.observe_mole(ui, spec)
    ui.device.click.assert_called_once_with('sign')


def test_attacked_while_going_round_an_object(monkeypatch):
    spec = minigame_spec(12039)
    ui = visitor(monkeypatch, a_race(), lambda n: True)
    ui._mg_attack_signs = []
    ui.appear = lambda *a, **k: False
    ui.is_flying = ui.is_mounted = ui._has_nav_context = lambda: False
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    ui.minimap.update = lambda image, rotation: SimpleNamespace(position=(0., 1.), plane=spec.plane, local=True)
    monkeypatch.setattr(runner_mod.OCR_MG_INTERACT, 'detect_and_ocr', lambda image: [])
    with pytest.raises(attacked.Attacked):
        prompt.open_prompt(ui, spec, (0., 0., 0.), ('对话',))
