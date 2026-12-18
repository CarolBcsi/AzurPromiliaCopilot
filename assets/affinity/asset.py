from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/affinity'

# 赠礼, the affinity page of a character (its title)
AFFINITY_CHECK = Asset(
    path=_path_, name='AFFINITY_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(38, 30, 122, 58), color=(116, 139, 132)
            # source='~172353_a02_affinity.webp'
        ),
        Template(
            frame=2, area=(38, 30, 122, 58), color=(178, 135, 121)
            # source='~172553_a14_row0_aff.webp'
        ),
        Template(
            lang='jp', area=(38, 30, 162, 58), search=(20, 15, 182, 73), color=(160, 190, 208)
            # source='~affinity_2_gift_page.webp'
        ),
    )
)
# Red dot on the affinity level badge, level rewards to claim (tap the badge)
AFFINITY_REWARD = Asset(
    path=_path_, name='AFFINITY_REWARD',
    search=(185, 410, 230, 455),
    template=lambda: (
        Template(
            area=(199, 425, 214, 441), color=(185, 128, 129)
            # source='~172353_a02_affinity.webp'
        ),
    )
)
# 牵绊 panel of the affinity levels (its left arrow), opened by the badge
BOND_CHECK = Asset(
    path=_path_, name='BOND_CHECK',
    template=lambda: (
        Template(
            area=(78, 318, 118, 350), color=(66, 90, 75)
            # source='~172413_a04_after_claim.webp'
        ),
    )
)
# Blue tick of the quantity bar above a selected gift card (inside its circle, the rim is translucent), gives the gifts
GIFT_CONFIRM = Asset(
    path=_path_, name='GIFT_CONFIRM',
    search=(300, 500, 1280, 556),
    template=lambda: (
        Template(
            area=(731, 518, 751, 538), color=(47, 171, 245)
            # source='~173934_a49_max.webp'
        ),
    )
)
# Heart at the top left of a gift card, the character likes the gift
GIFT_HEART = Asset(
    path=_path_, name='GIFT_HEART',
    search=(40, 555, 1240, 595),
    template=lambda: (
        Template(
            area=(522, 566, 539, 583), color=(192, 165, 164)
            # source='~173827_a45_lan_gift.webp'
        ),
    )
)
# 送你份礼物！, opens the gift panel
GIFT_OPTION = Asset(
    path=_path_, name='GIFT_OPTION',
    template=lambda: (
        Template(
            area=(840, 374, 975, 398), color=(189, 197, 207)
            # source='~172353_a02_affinity.webp'
        ),
        Template(
            lang='jp', area=(840, 374, 988, 398), search=(820, 354, 1008, 418), color=(201, 212, 221)
            # source='~affinity_2_gift_page.webp'
        ),
    )
)
# 今日可赠送礼物次数, the gift panel is open
GIFT_PANEL_CHECK = Asset(
    path=_path_, name='GIFT_PANEL_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(1030, 44, 1172, 62), color=(107, 148, 181)
            # source='~173827_a45_lan_gift.webp'
        ),
        Template(
            frame=2, area=(1023, 44, 1165, 62), color=(141, 150, 134)
            # source='~185028_c02_midi_panel.webp'
        ),
        Template(
            frame=3, area=(1030, 44, 1172, 62), color=(215, 203, 178)
            # source='~182452_b01_panel.webp'
        ),
        Template(
            lang='jp', area=(973, 44, 1160, 62), search=(940, 34, 1190, 72), color=(141, 182, 186)
            # source='~affinity_3_gift_panel.webp'
        ),
    )
)
