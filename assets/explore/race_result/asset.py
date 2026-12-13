from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/explore/race_result'

# Timed mount course CHALLENGE FAILED heading
MG_RACE_FAILED = Asset(
    path=_path_, name='MG_RACE_FAILED',
    search=(394, 352, 886, 418),
    match=Template.match_template_luma,
    similarity=0.88,
    template=lambda: (
        Template(
            area=(402, 360, 878, 410), color=(49, 52, 52)
            # source='~mg_race_result_masked.webp'
        ),
    )
)
# Timed race 结算退出 on the left of the retry button
MG_RACE_RESULT_EXIT = Asset(
    path=_path_, name='MG_RACE_RESULT_EXIT',
    search=(410, 434, 508, 484),
    button=(367, 446, 541, 466),
    match=Template.match_template_luma,
    similarity=0.87,
    template=lambda: (
        Template(
            area=(420, 444, 498, 474), color=(87, 89, 90)
            # source='~mg_race_exit_masked.webp'
        ),
    )
)
