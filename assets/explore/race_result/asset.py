from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/explore/race_result'

# Timed mount course CHALLENGE CLEARED heading, a finish below three stars
MG_RACE_CLEARED = Asset(
    path=_path_, name='MG_RACE_CLEARED',
    search=(392, 356, 928, 414),
    match=Template.match_template_luma,
    similarity=0.88,
    template=lambda: (
        Template(
            area=(400, 364, 920, 402), color=(126, 105, 60)
            # source='~mg_race_cleared_masked.webp'
        ),
    )
)
# Timed mount course CHALLENGE FAILED heading: 0.84 to 1.0 on the 6 pictures of it, below 0.7 on 16,500 others
MG_RACE_FAILED = Asset(
    path=_path_, name='MG_RACE_FAILED',
    search=(394, 352, 886, 418),
    match=Template.match_template_luma,
    similarity=0.78,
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
    search=(402, 434, 516, 484),
    button=(367, 446, 541, 466),
    match=Template.match_template_luma,
    similarity=0.87,
    template=lambda: (
        Template(
            area=(420, 444, 498, 474), color=(87, 89, 90)
            # source='~mg_race_exit_masked.webp'
        ),
        Template(
            lang='jp', area=(410, 451, 507, 474), color=(107, 107, 110)
            # source='~jp_race_failed_masked.webp'
        ),
    )
)
