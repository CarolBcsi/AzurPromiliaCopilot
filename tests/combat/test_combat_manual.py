from tasks.combat.combat import Combat


def _combat():
    return Combat.__new__(Combat)


def test_second_manual_fight_stops_leaving_at_the_chest():
    combat = _combat()
    combat.combat_cleared_by_hand = True
    combat.combat_leave_at_chest = True
    combat.combat_manual_confirm()
    assert combat.combat_leave_at_chest is False


def test_first_manual_fight_still_leaves_at_the_chest():
    combat = _combat()
    combat.combat_cleared_by_hand = False
    combat.combat_leave_at_chest = True
    combat.combat_manual_confirm()
    assert combat.combat_leave_at_chest is True
