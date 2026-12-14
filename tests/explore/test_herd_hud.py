"""The 嘟噜回巢 HUD stays readable when white reeds hide the 挑战目标 heading."""
from alasio.testing.screenshot import image

from tasks.base.ui import UI
from tasks.explore.minigames.dulu import escort_hud


@image('explore/herd/grass_heading.webp')
def test_reeds_behind_the_heading_keep_the_count_panel(main: UI):
    # PL12054 01:35:56, the Dulu 9 m ahead was never read on this HUD
    assert escort_hud(main)


@image('explore/herd/finished_chests.webp')
def test_finished_challenge_has_no_herd_hud(main: UI):
    # PL12039 08:27, the chests after the third delivery
    assert not escort_hud(main)
