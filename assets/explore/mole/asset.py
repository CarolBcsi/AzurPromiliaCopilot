from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/explore/mole'

# COMPLETE!! banner of a finished mole round, one or more stars above it
MG_MOLE_COMPLETE = Asset(
    path=_path_, name='MG_MOLE_COMPLETE',
    search=(300, 200, 660, 330),
    match=Template.match_template_luma,
    similarity=0.8,
    template=lambda: (
        Template(
            area=(330, 228, 630, 298), color=(208, 176, 125)
            # source='~mole_complete_masked.webp'
        ),
    )
)
# 阻止捣乱的地息灵 objective on the open-world challenge HUD
MG_MOLE_GOAL = Asset(
    path=_path_, name='MG_MOLE_GOAL',
    search=(20, 244, 164, 277),
    match=Template.match_template_luma_glyph,
    similarity=0.79,
    template=lambda: (
        Template(
            area=(26, 250, 158, 271), color=(84, 84, 81)
            # source='~mole_masked.webp'
        ),
    )
)
# Upper half of a raised earth spirit in the grass on PL12056
MG_MOLE_MEADOW_MOUND = Asset(
    path=_path_, name='MG_MOLE_MEADOW_MOUND',
    search=(240, 340, 1040, 514),
    similarity=0.84,
    colordiff=34,
    template=lambda: (
        Template(
            area=(738, 380, 805, 428), color=(167, 160, 101)
            # source='~mole_meadow_mound_masked.webp'
        ),
    )
)
# Raised earth spirit on PL12055
MG_MOLE_MOUND = Asset(
    path=_path_, name='MG_MOLE_MOUND',
    search=(245, 230, 1020, 530),
    match=Template.match_template_color,
    similarity=0.77,
    template=lambda: (
        Template(
            area=(380, 319, 451, 382), color=(135, 103, 88)
            # source='~mole_masked.webp'
        ),
        Template(
            frame=2, area=(665, 321, 736, 384), color=(106, 88, 81)
            # source='~mole_shade_masked.webp'
        ),
        Template(
            frame=3, area=(740, 320, 811, 383), color=(102, 101, 84)
            # source='~mole_day_masked.webp'
        ),
        Template(
            frame=4, area=(515, 334, 561, 375), color=(154, 119, 71)
            # source='~mole_sunlit_spirit_masked.webp'
        ),
    )
)
# Golden question over an active mole, paired with the mound below
MG_MOLE_QUESTION = Asset(
    path=_path_, name='MG_MOLE_QUESTION',
    search=(255, 190, 1035, 466),
    match=Template.match_template_color,
    similarity=0.8,
    template=lambda: (
        Template(
            area=(419, 288, 452, 319), color=(140, 113, 89)
            # source='~mole_masked.webp'
        ),
        Template(
            frame=2, area=(704, 291, 737, 322), color=(141, 112, 80)
            # source='~mole_shade_masked.webp'
        ),
        Template(
            frame=3, area=(549, 311, 569, 333), color=(151, 123, 86)
            # source='~mole_sunlit_spirit_masked.webp'
        ),
    )
)
# Exit door left of 退出 on the finished mole round panel
MG_MOLE_RESULT_EXIT = Asset(
    path=_path_, name='MG_MOLE_RESULT_EXIT',
    search=(342, 538, 430, 630),
    button=(425, 570, 540, 596),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(363, 555, 409, 611), color=(169, 170, 195)
            # source='~mole_complete_masked.webp'
        ),
    )
)
# Near edge of the T24 field, for walking only
MG_MOLE_RING = Asset(
    path=_path_, name='MG_MOLE_RING',
    search=(255, 300, 995, 510),
    match=Template.match_template_luma,
    similarity=0.83,
    template=lambda: (
        Template(
            area=(731, 350, 811, 376), color=(106, 109, 86)
            # source='~mole_ring_masked.webp'
        ),
        Template(
            frame=2, area=(707, 371, 778, 397), color=(156, 139, 88)
            # source='~mole_sunlit_ring_masked.webp'
        ),
    )
)
# Empty front hole at the edge of shade on PL12055
MG_MOLE_SHADED_RING = Asset(
    path=_path_, name='MG_MOLE_SHADED_RING',
    search=(270, 331, 1000, 430),
    similarity=0.91,
    colordiff=34,
    template=lambda: (
        Template(
            area=(622, 353, 711, 395), color=(125, 118, 83)
            # source='~mole_shaded_ring_masked.webp'
        ),
    )
)
# Fixed slash between the two panels of the timed mole counter
MG_MOLE_TIMER = Asset(
    path=_path_, name='MG_MOLE_TIMER',
    search=(624, 85, 656, 170),
    match=Template.match_template_color,
    similarity=0.83,
    template=lambda: (
        Template(
            area=(630, 91, 650, 164), color=(167, 145, 133)
            # source='~mole_masked.webp'
        ),
    )
)
# Unselected white reticle and its bright rim over the sunlit PL12055 plaza
MG_MOLE_UNLOCKED = Asset(
    path=_path_, name='MG_MOLE_UNLOCKED',
    search=(797, 497, 865, 565),
    match=Template.match_template_luma,
    similarity=0.91,
    template=lambda: (
        Template(
            area=(801, 501, 861, 561), color=(174, 147, 112)
            # source='~mole_unlocked_masked.webp'
        ),
    )
)
