"""
The AUTO button of a story scene, on or off.

The story page of the client (pageStory, client data 35614636) draws both states at the same place with the same icon
and lettering: white while AUTO is off, while it is on the gold that SKIP next to it always has. So STORY_AUTO matches
either and the colour tells them apart. On 57 different frames of CN and JP with AUTO off the lettering is 0.00 to 0.05
redder than blue, SKIP 0.31 (0.09 in the middle of a fade, in a recording of low quality). AUTO on was not seen live
yet: SKIP on the same frame is the measure, whatever the picture does to the colours it does to both.
"""
import numpy as np

from alasio.base.image.imfile import crop

from assets.story.asset import STORY_AUTO, STORY_SKIP
from module.base.button import get_button

# Pixels of a label that are surely lettering, the brightest ones
SCENE_LETTERING = 120
# SKIP less gold than this: something covers it (the glow of a tap), the frame does not tell
SCENE_GOLD = 0.06


def label_gold(image, asset):
    """
    Args:
        image: RGB image
        asset (Asset):

    Returns:
        float: How much redder than blue the lettering of the button is: 0 for white, 0.3 for the gold of SKIP
    """
    pixels = crop(image, get_button(asset).area, copy=False).reshape(-1, 3).astype(np.float32)
    light = pixels.max(axis=1)
    red, _, blue = pixels[light >= np.partition(light, -SCENE_LETTERING)[-SCENE_LETTERING]].mean(axis=0)
    return float((red - blue) / max(red, 1.))


def is_auto_on(image):
    """
    Args:
        image: RGB image of a scene, STORY_AUTO and STORY_SKIP match on it

    Returns:
        bool | None: If the game plays the scene by itself, None if the frame does not tell
    """
    gold = label_gold(image, STORY_SKIP)
    if gold < SCENE_GOLD:
        return None
    return label_gold(image, STORY_AUTO) > gold / 2
