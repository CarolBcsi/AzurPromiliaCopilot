"""PL20322 observations never send input, claim a clear, or reset the bout budget."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from assets.base.popup.asset import POPUP_CONFIRM
from tasks.combat.enemy import EnemyBar
from tasks.explore.minigames import stronghold, stronghold_contact as contact
from tasks.explore.minigames.data import minigame_spec
from tasks.map.world.world import FAILED, SKIP
from tests.explore.test_stronghold import _scene

FAR = EnemyBar(857, 236, 56, 2)
NEAR = EnemyBar(752, 302, 169, 6)
SECOND = EnemyBar(692, 351, 108, 5)


@pytest.fixture
def sighting(monkeypatch):
    ui, spec, fix, _ = _scene(monkeypatch, 20322)
    fix.position = (668.49, -57.79)
    ui.is_mounted.return_value = ui.is_flying.return_value = False
    ui.is_combo.return_value = False
    ui.is_hp_bar.return_value = True
    ui.hp_ratio.return_value = 1.
    ui.nav_gate_at.return_value = False
    ui.nav_flight_clear_of_gates.return_value = True
    ui._has_nav_context.return_value = True
    ui.appear.side_effect = lambda button, **kw: button != POPUP_CONFIRM
    ui.nav_height_here.return_value = 236.63
    ui.nav_walk.return_value.mesh = SimpleNamespace(tags=True, vertex_y=True)
    ui.bars = [FAR]
    ui.now = 10.
    ui.states = ['close', 'combo']

    def frames(**kw):
        assert not kw['skip_first']
        for i, state in enumerate(ui.states):
            ui.now += .7
            if state != 'frozen':
                ui.device.image[120:280, 240:420] = (i + 1) * 55
            ui.bars = [SECOND if i else NEAR, FAR]
            ui.is_combo.return_value = state in ('combo', 'far_combo', 'lone_combo', 'frozen')
            ui.is_field_combat.return_value = state == 'combat'
            if state in ('far', 'far_combo'):
                ui.bars = [FAR]
            if state == 'lone_combo':
                ui.bars = []
            if state == 'top':
                ui.bars = [EnemyBar(605, 55, 118, 6)]
            if state == 'swapped':
                ui.bars = [EnemyBar(120, 302, 82, 6)]
            if state == 'drift':
                fix.position = (668.94, -57.79)
            if state == 'lost':
                fix.local = False
            if state == 'gate':
                ui.nav_gate_at.return_value = True
            if state == 'wild':
                ui.field_kibo_plates.return_value = [object()]
            if state == 'special':
                ui.field_special_kibo.return_value = ('special',)
            if state == 'slow':
                ui.now += 6.
            if state == 'dialog':
                ui.appear.side_effect = lambda *a, **kw: True
            yield None

    ui.loop.side_effect = frames
    monkeypatch.setattr(contact, 'time', SimpleNamespace(monotonic=lambda: ui.now))
    monkeypatch.setattr(contact, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(contact, '_close_plate', lambda _: False)
    monkeypatch.setattr(contact, 'boss_hp_ratio', lambda _: None)
    monkeypatch.setattr(contact, 'boss_active_layer_ratio', lambda _: None)
    monkeypatch.setattr(stronghold, '_dry_height', lambda *args: 236.63)
    monkeypatch.setattr(stronghold, 'enemy_bars', lambda _: ui.bars)
    monkeypatch.setattr(stronghold, 'progress', Mock(return_value=(0, 0)))
    yield ui, spec, fix
    ui.device.click.assert_not_called()
    ui.field_attack.assert_not_called()
    ui.field_fight.assert_not_called()
    ui.joystick_hold.assert_not_called()
    ui.camera_set.assert_not_called()
    ui._mg_move_to.assert_not_called()


@pytest.mark.parametrize('states,deadline,expected', [
    (['close', 'combo'], 90., 22.6),
    (['combat', 'close'], 90., 22.6),
    (['far', 'close', 'combat'], 90., 21.9),
    (['combo', 'close'], 15., 3.6),
    (['combo', 'close'], 12., FAILED),
    (['combo', 'slow'], 90., FAILED),
])
def test_contact_reuses_only_the_remainder_of_the_same_bout(sighting, states, deadline, expected):
    ui, spec, fix = sighting
    ui.states = states
    result = contact.observe_contact(ui, spec, fix, deadline)
    assert result == (pytest.approx(expected) if isinstance(expected, float) else expected)
    if result != FAILED:
        assert stronghold.progress.call_count == 2


@pytest.mark.parametrize('states', [
    ['far', 'far_combo'], ['close', 'close'], ['combo'], ['combo', 'lone_combo'], ['combo', 'far'],
    ['combo', 'far', 'close'], ['close', 'frozen'], ['combo', 'swapped'], ['combo', 'top'],
    ['combo', 'drift'], ['combo', 'gate'], ['combo', 'lost'], ['combo', 'dialog'],
    ['combo', 'special'], ['combo', 'wild'],
])
def test_close_bars_need_independent_active_combat_and_stable_fresh_frames(sighting, states):
    ui, spec, fix = sighting
    ui.states = states
    outcome = SKIP if states[-1] in ('special', 'wild') else FAILED
    assert contact.observe_contact(ui, spec, fix, 90.) == outcome


@pytest.mark.parametrize('bad', [
    'other', 'jp', 'missing', 'wrong_plane', 'global', 'weak', 'no_ground', 'layer', 'moved', 'gate',
    'boss', 'hp', 'mounted', 'flying', 'protected', 'score', 'reward', 'unreadable', 'expired', 'near',
])
def test_contact_preserves_guards_and_existing_short_limit(sighting, monkeypatch, bad):
    ui, spec, fix = sighting
    deadline = 90.
    if bad == 'other':
        spec = minigame_spec(20090)
    elif bad == 'jp':
        monkeypatch.setattr(contact, 'game_lang', lambda: 'jp')
    elif bad == 'missing':
        ui.bars = []
    elif bad == 'wrong_plane':
        fix.plane = 100000
    elif bad == 'global':
        fix.local = False
    elif bad == 'weak':
        fix.inlier = .3
    elif bad == 'no_ground':
        # 05:58:41–43. No exact dry surface beneath either near-bar frame.
        fix.position = (675.18, -62.80)
        monkeypatch.setattr(stronghold, '_dry_height', lambda *a: None)
    elif bad == 'layer':
        ui.nav_height_here.return_value = 244.
    elif bad == 'moved':
        fix.position = (664.55, -53.61)
    elif bad == 'gate':
        ui.nav_flight_clear_of_gates.return_value = False
    elif bad == 'boss':
        monkeypatch.setattr(contact, 'boss_active_layer_ratio', lambda _: .5)
    elif bad == 'hp':
        ui.hp_ratio.return_value = .35
    elif bad == 'mounted':
        ui.is_mounted.return_value = True
    elif bad == 'flying':
        ui.is_flying.return_value = True
    elif bad == 'protected':
        monkeypatch.setattr(contact, '_close_plate', lambda _: True)
    elif bad in ('score', 'reward', 'unreadable'):
        changed = {'score': (1, 0), 'reward': (0, 1), 'unreadable': None}
        stronghold.progress.side_effect = [(0, 0), changed[bad]]
    elif bad == 'expired':
        deadline = 10.1
    elif bad == 'near':
        ui.bars = [NEAR]
    assert contact.observe_contact(ui, spec, fix, deadline) == {'protected': SKIP, 'near': 7.}.get(bad, FAILED)
    if bad in ('near', 'no_ground', 'expired'):
        ui.loop.assert_not_called()


@pytest.mark.parametrize('states,expected', [
    (['far', 'far_combo'], 0), (['close', 'close'], 0), (['close', 'combo'], 3),
])
def test_20322_first_contact_uses_the_normal_three_bouts(sighting, monkeypatch, states, expected):
    from tasks.explore.minigames import stronghold_edge

    ui, spec, fix = sighting
    # Short encounters: none of these bouts ends with the fight still on screen
    monkeypatch.setattr(stronghold, '_fight_on', lambda ui, spec=None: False)
    ui.states = states
    observations = ui.loop.side_effect
    ui.loop.side_effect = lambda **kw: range(10) if kw['timeout'] == 220. else observations(**kw)
    review = Mock(wraps=contact.observe_contact)
    bout = Mock(return_value='timeout')
    monkeypatch.setattr(contact, 'observe_contact', review)
    monkeypatch.setattr(stronghold_edge, 'guard_bout', bout)
    monkeypatch.setattr(stronghold, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(stronghold, 'time', contact.time)
    assert stronghold.clear_stronghold(ui, spec) == FAILED
    review.assert_called_once_with(ui, spec, fix, 230.)
    assert bout.call_count == expected
    if expected:
        assert [c.kwargs['timeout'] for c in bout.call_args_list] == pytest.approx((22.6, 24., 24.))
