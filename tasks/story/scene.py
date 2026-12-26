"""
The AUTO button of a story scene, on or off.

The story page of the client (pageStory, client data 35614636) draws both states at the same place with the same icon
and lettering: white while AUTO is off, while it is on the gold that SKIP next to it always has. So STORY_AUTO matches
either and the colour tells them apart, measured against SKIP on the same frame: a fade dims both, a compressed
picture (cloud gaming) lets the colour of the sky behind into both. On 408 different frames of CN and JP, all with AUTO
off, SKIP is 0.07 to 0.34 more golden than AUTO. AUTO on, a talk of 78 seconds on JP (12-26): within 0.02 of SKIP, the
button has a lit frame as well. While it comes in after the tap and in the last frame of the scene a picture of JPEG
quality 75 is up to 0.09 off, one frame each: two looks have to agree before a tap (StoryQuest.PLAY_AUTO_OFF).
"""
import numpy as np

from alasio.base.image.imfile import crop

from assets.story.asset import STORY_AUTO, STORY_SKIP
from module.base.button import get_button

# Pixels of a label that are surely lettering, the brightest ones
SCENE_LETTERING = 120
# How much more golden than AUTO the lettering of SKIP is while AUTO is off
SCENE_GOLD = 0.07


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
    if gold < 0:
        # The blue flash of a tap on it
        return None
    return gold - label_gold(image, STORY_AUTO) < SCENE_GOLD
