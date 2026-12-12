"""Recognise the build challenge and its three separate chest ticks before making a choice."""
from assets.base.popup.asset import POPUP_CONFIRM
from assets.explore.asset import MG_DRAWER_CHECKED, MG_DRAWER_START, MG_TOTEM_TITLE


def checked_rewards(ui):
    if ui.is_in_main() or ui.appear(POPUP_CONFIRM):
        return None
    if not ui.appear(MG_TOTEM_TITLE) or not ui.appear(MG_DRAWER_START):
        return None
    rows = ui.match_multi(MG_DRAWER_CHECKED, search=(820, 282, 866, 406))
    tiers = []
    for row in rows:
        x, y = row.area[:2]
        index = round((y - 308) / 32)
        if (index not in (0, 1, 2) or index in tiers or abs(x - 835) > 4
                or abs(y - 308 - index * 32) > 4):
            return None
        tiers.append(index)
    return tuple(sorted(tiers))


def inspect_totem(ui):
    previous = None
    for _ in ui.loop(skip_first=False, timeout=7.):
        if ui.appear(POPUP_CONFIRM):
            return None
        tiers = checked_rewards(ui)
        if tiers is not None and tiers == previous:
            return tiers
        previous = tiers
    return None
