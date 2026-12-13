from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/explore/nest_pin'

# Gold distance marker above the tracked objective at PL20090 and PL20322
MG_NEST_DISTANCE_STAR = Asset(
    path=_path_, name='MG_NEST_DISTANCE_STAR',
    search=(944, 161, 985, 492),
    similarity=0.95,
    colordiff=20,
    template=lambda: (
        Template(
            area=(948, 165, 980, 197), color=(145, 132, 109)
            # source='~nest_distance_masked.webp'
        ),
    )
)
