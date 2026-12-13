"""Exit a verified PL20009 round when the tree darkens its upper-left HUD."""
import time
from dataclasses import dataclass

import cv2
import numpy as np

from assets.base.popup.asset import POPUP_CANCEL, POPUP_CONFIRM
from assets.explore.asset import (
    MG_BOWLING_LEAVE,
    MG_BOWLING_LEAVE_CHECK,
    MG_BOWLING_ROLL,
    MG_CHALLENGE_CHECK,
    MG_EXIT,
)
from module.base.lang import game_lang
from tasks.explore.minigames import bowling
from tasks.explore.minigames.data import minigame_spec


@dataclass(frozen=True)
class _Round:
    device: object
    spec: object
    started: float


def clear_20009_round(ui):
    vars(ui).pop('_bowling_20009_round', None)


def _controls(ui):
    """The ball and rear view distinguish the launch HUD from its overhead replay."""
    image = ui.device.image
    if not ui.appear(MG_BOWLING_ROLL) or not bowling._rear_view(image):
        return False
    if ui.appear(MG_EXIT) and ui._mg_is_challenge_hud():
        return True
    # 07:28:18–19: the icon scored .83 and the heading .81 in luma.
    # The white icon itself scored .986 on all three frames.
    return (ui.match_white(MG_EXIT, threshold=215, similarity=.97)
            and ui.appear(MG_CHALLENGE_CHECK, similarity=.80))


def mark_20009_round(ui, spec):
    """Called only after the two opening counter readings in wait_for_roll."""
    clear_20009_round(ui)
    if (game_lang() != 'cn' or spec != minigame_spec(20009) or spec is None
            or ui.is_in_main() or ui.appear(POPUP_CONFIRM) or ui.appear(MG_BOWLING_LEAVE_CHECK)
            or not ui.appear(MG_BOWLING_ROLL) or not ui._mg_is_challenge_hud()):
        return False
    # The opening countdown already owns the screen before the rear view settles.
    ui._bowling_20009_round = _Round(ui.device, spec, time.monotonic())
    return True


def leave_20009(ui, spec):
    """Consume one round's exit permission. Never start, retry, or confirm an unowned dialog."""
    current = vars(ui).pop('_bowling_20009_round', None)
    if (not isinstance(current, _Round) or current.device is not ui.device or current.spec is not spec
            or game_lang() != 'cn' or spec != minigame_spec(20009)
            or not 0. <= time.monotonic() - current.started <= 150.):
        return False
    opened = confirmed = False
    previous = None
    for _ in ui.loop(skip_first=False, timeout=(12., 2)):
        if ui.is_in_main():
            return True
        image = ui.device.image
        if getattr(image, 'shape', None) != (720, 1280, 3) or ui.appear(POPUP_CONFIRM):
            return False
        if confirmed:
            continue
        dialog = (ui.appear(MG_BOWLING_LEAVE_CHECK) and ui.appear(MG_BOWLING_LEAVE)
                  and ui.appear(POPUP_CANCEL))
        if dialog:
            # BACK may already have opened this exact prompt. Only a round
            # registered on the launch HUD can reach this branch.
            if ui.appear(MG_BOWLING_ROLL):
                return False
            opened = True
        elif opened:
            # The first transition frame at 07:28:27 scored only .89 on
            # the title. Wait for the full three-template match.
            previous = None
            continue
        elif (ui.appear(MG_BOWLING_LEAVE_CHECK) or ui.appear(MG_BOWLING_LEAVE)
              or ui.appear(POPUP_CANCEL) or not _controls(ui)):
            return False
        sample = image[230:560:5, 40:1160:5]
        if previous and previous[0] == dialog and np.count_nonzero(
                cv2.absdiff(sample, previous[1]).max(axis=2) > 20) < 8:
            continue
        if dialog:
            if not bowling._leave_dialog(image):
                return False
            state = None
        else:
            state = bowling.read_rolls(image, 6)
            if state is None or not 0 <= state[0] < 6 or not 1 <= state[1] <= 3:
                return False
        if previous and previous[0] == dialog and previous[2] == state:
            if dialog:
                ui.device.click(MG_BOWLING_LEAVE)
                confirmed = True
            else:
                ui.device.click(MG_EXIT)
                opened = True
            previous = None
            continue
        previous = dialog, sample.copy(), state
    return False
