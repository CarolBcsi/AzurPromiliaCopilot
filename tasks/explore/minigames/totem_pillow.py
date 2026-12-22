"""Inspect the CN pillow challenge at PL20100. Only the build row can open the preview."""

import cv2
import numpy as np

from assets.base.popup.asset import GET_REWARD, POPUP_CONFIRM
from assets.explore.asset import MG_DRAWER_CHECKED, MG_DRAWER_GOLD, MG_DRAWER_SILVER, MG_DRAWER_START
from assets.explore.pillow.asset import MG_PILLOW_GOLD, MG_PILLOW_TITLE
from assets.explore.totem.asset import MG_TOTEM_PAUSED
from module.base.lang import game_lang
from tasks.explore.minigames.data import minigame_spec

_BASE = (-97.23, 621.676, 236.133)


def _layout(spec, base):
    if (game_lang() != 'cn' or spec.id != 20100 or spec.plane != 101000 or spec.type != 16
            or spec != minigame_spec(20100) or spec.scores != (2, 7, 11) or base != _BASE):
        return False
    bases = spec.objects_by_tag('base')
    params = spec.parsed_params()
    return (len(bases) == 1 and bases[0].spawner == 6044000 and spec.object_world_pos(bases[0]) == base
            and params.get('IsActiveJenga') == '1' and params.get('TargetMaxCount') == '14'
            and params.get('JengaArchiveName') == 'TestDieDieLe_8')


def inspect_pillow(ui, spec):
    """Verify the distinct pillow preview, including its gold condition and the original start button."""
    if not _layout(spec, _BASE):
        return None
    before = None
    for _ in ui.loop(skip_first=False, timeout=7.):
        if ui.appear(POPUP_CONFIRM) or ui.appear(GET_REWARD) or ui.appear(MG_TOTEM_PAUSED):
            return None
        if (ui.is_in_main() or not all(ui.appear(a) for a in (
                MG_PILLOW_TITLE, MG_PILLOW_GOLD, MG_DRAWER_GOLD, MG_DRAWER_SILVER, MG_DRAWER_START))):
            before = None
            continue
        rows = ui.match_multi(MG_DRAWER_CHECKED, search=(820, 278, 866, 411))
        checked = []
        for row in rows:
            x, y = row.area[:2]
            i = round((y-308)/32)
            if i not in (0, 1, 2) or i in checked or abs(x-835) > 4 or abs(y-308-32*i) > 4:
                return None
            checked.append(i)
        current = tuple(sorted(checked))
        image = ui.device.image
        sample = image[100:563:6, 90:680:6]
        if before and before[0] == current and np.count_nonzero(cv2.absdiff(sample, before[1]).max(axis=2) > 23) >= 24:
            return current
        before = current, sample.copy()
    return None
