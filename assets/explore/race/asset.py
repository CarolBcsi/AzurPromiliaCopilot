from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/explore/race'

# Blue guidance marker above the changing distance to the next seed
MG_RACE_SEED = Asset(
    path=_path_, name='MG_RACE_SEED',
    search=(520, 90, 760, 615),
    match=Template.match_template_luma,
    similarity=0.87,
    template=lambda: (
        Template(
            area=(631, 372, 655, 392), color=(100, 161, 199)
            # source='~race_seed_masked.webp'
        ),
    )
)
