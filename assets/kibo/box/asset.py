from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/kibo/box'

# A card over 奇波小屋 (快速选择, 放生确认): the compass before its title, the button is the X of the card
BOX_DIALOG_CHECK = Asset(
    path=_path_, name='BOX_DIALOG_CHECK',
    button=(1222, 104, 1256, 138),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(38, 112, 80, 162), color=(223, 223, 221)
            # source='~jp_release_confirm.webp'
        ),
    )
)
# 奇波小屋 while a filter is on: no number of a house, this X in its place takes the filter off
KIBO_BOX_FILTERED = Asset(
    path=_path_, name='KIBO_BOX_FILTERED',
    template=lambda: (
        Template(
            area=(28, 656, 59, 686), color=(78, 72, 67)
            # source='~jp_kibo_box_filtered.webp'
        ),
    )
)
# Inside of the red "!" upper right above a slot of 奇波小屋, the place of slot 1-6
KIBO_SIGN_DOT = Asset(
    path=_path_, name='KIBO_SIGN_DOT',
    template=lambda: (
        Template(
            area=(679, 66, 688, 76), color=(221, 140, 137)
            # source='~box_locks.webp'
        ),
    )
)
# Inside of NEW upper right above a slot of 奇波小屋, the place of slot 1-1
KIBO_SIGN_NEW = Asset(
    path=_path_, name='KIBO_SIGN_NEW',
    template=lambda: (
        Template(
            area=(150, 71, 172, 79), color=(222, 163, 159)
            # source='~box_locks.webp'
        ),
    )
)
# The 放生 mode of 奇波小屋: the round X that ends it. 喂食 lies there outside of it
RELEASE_MODE_CHECK = Asset(
    path=_path_, name='RELEASE_MODE_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(1194, 652, 1230, 688), color=(139, 142, 140)
            # source='~jp_release_mode.webp'
        ),
    )
)
# 放生确认: 取消, left of 确认. The card 快速选择 has 重置 at the same place
RELEASE_PAGE_CANCEL = Asset(
    path=_path_, name='RELEASE_PAGE_CANCEL',
    button=(744, 624, 840, 642),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(702, 622, 738, 658), color=(90, 89, 89)
            # source='~jp_release_confirm.webp'
        ),
    )
)
# 放生确认: the arrow from the kibo to what they give
RELEASE_PAGE_CHECK = Asset(
    path=_path_, name='RELEASE_PAGE_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(612, 350, 646, 384), color=(219, 219, 219)
            # source='~jp_release_confirm.webp'
        ),
    )
)
# 放生确认: what every kibo gives on top of its materials, about 30 a day; the number stands under it
RELEASE_PAGE_REWARD = Asset(
    path=_path_, name='RELEASE_PAGE_REWARD',
    template=lambda: (
        Template(
            area=(710, 320, 776, 390), color=(209, 202, 179)
            # source='~jp_release_confirm.webp'
        ),
    )
)
