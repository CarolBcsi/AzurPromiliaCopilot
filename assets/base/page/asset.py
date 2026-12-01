from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/base/page'

# World HUD: the chat icon at the bottom left, on its own dark disc
MAIN_CHAT = Asset(
    path=_path_, name='MAIN_CHAT',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(54, 630, 85, 659), color=(123, 127, 119)
            # source='~hud_world.webp'
        ),
    )
)
# World HUD: the gift icon of the top right row, opens the activity page
MAIN_GOTO_ACTIVITY = Asset(
    path=_path_, name='MAIN_GOTO_ACTIVITY',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(1013, 37, 1044, 69), color=(158, 179, 188)
            # source='~hud_world.webp'
        ),
    )
)
# World HUD: the spiral icon at the top left, opens the main menu. The area avoids the red badge
MAIN_GOTO_MENU = Asset(
    path=_path_, name='MAIN_GOTO_MENU',
    button=(45, 27, 83, 64),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(45, 38, 74, 64), color=(167, 174, 180)
            # source='~hud_world.webp'
        ),
    )
)
# Main menu: the label of the commission entry
MENU_CHECK = Asset(
    path=_path_, name='MENU_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(1060, 522, 1120, 550), color=(66, 68, 70)
            # source='~c3cbaeb8774cb4777a8239b506c78c50d65fc50afbee1411b9a00a9238db1438.webp'
        ),
    )
)
# The X at the top right of the main menu and of most full screen pages
MENU_CLOSE = Asset(
    path=_path_, name='MENU_CLOSE',
    button=(1218, 18, 1257, 57),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(1224, 24, 1251, 51), color=(92, 92, 90)
            # source='~c3cbaeb8774cb4777a8239b506c78c50d65fc50afbee1411b9a00a9238db1438.webp'
        ),
    )
)
