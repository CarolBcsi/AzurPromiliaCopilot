"""PL11024's bout is the plain field fight: the stronghold loop keeps its checks between bouts."""
from unittest.mock import Mock

import pytest

from tasks.combat.field import FIELD_ENGAGE
from tasks.explore.minigames import stronghold_bank as bank
from tasks.explore.minigames.data import minigame_spec
from tasks.map.world.world import FAILED


@pytest.mark.parametrize('provoke,engaged,timeout', [
    (True, False, 24.), (False, True, 24.), (False, False, FIELD_ENGAGE - 1.),
])
def test_11024_bout_is_the_plain_field_fight(provoke, engaged, timeout):
    # 12-19 06:45:08: the provoked bout was stopped 0.7 s in by the old island watch.
    ui = Mock()
    ui.is_field_combat.return_value = engaged
    ui.is_combo.return_value = False
    ui.field_fight.return_value = 'win'
    assert bank.island_bout(ui, minigame_spec(11024), 24., provoke=provoke) == 'win'
    ui.field_fight.assert_called_once_with(provoke=provoke, timeout=timeout, shiny_action='abort')


def test_other_sites_and_no_time_do_not_fight():
    ui = Mock()
    assert bank.island_bout(ui, minigame_spec(11025), 24.) == FAILED
    assert bank.island_bout(ui, minigame_spec(11024), 0.) == FAILED
    ui.field_fight.assert_not_called()


def test_a_special_kibo_ends_the_bout_at_once():
    # The plain bout runs under _mg_provoked: runner.field_special_kibo raises at the first sight of a special kibo.
    from tasks.explore.minigames.camp_boundary import PursuitStopped

    ui = Mock()
    ui._mg_provoked = False
    seen = []

    def fight(**kwargs):
        seen.append(ui._mg_provoked)
        raise PursuitStopped('special kibo near the provoked bout', 'avoid')

    ui.field_fight.side_effect = fight
    assert bank.island_bout(ui, minigame_spec(11024), 24., provoke=True) == 'avoid'
    assert seen == [True] and ui._mg_provoked is False
    ui.control_release.assert_called()
