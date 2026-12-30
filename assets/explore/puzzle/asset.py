from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/explore/puzzle'

# The kibo on the skill button next to an unsolved puzzle, inside a ring of light
PUZZLE_READY = Asset(
    path=_path_, name='PUZZLE_READY',
    search=(944, 379, 996, 429),
    match=Template.match_template_luma_glyph,
    similarity=0.75,
    template=lambda: (
        Template(
            area=(954, 389, 986, 419), color=(122, 154, 169)
            # source='~plate_world_night.webp'
        ),
    )
)
