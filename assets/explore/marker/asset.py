from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/explore/marker'

# Exploration tent with a completed challenge tick
MG_MARKER_COMPLETE = Asset(
    path=_path_, name='MG_MARKER_COMPLETE',
    search=(63, 44, 201, 181),
    match=Template.match_template_luma,
    similarity=0.83,
    template=lambda: (
        Template(
            area=(121, 81, 138, 102), color=(144, 168, 162)
            # source='~marker_complete_masked.webp'
        ),
        Template(
            frame=2, area=(130, 84, 147, 105), color=(144, 175, 124)
            # source='~marker_green_masked.webp'
        ),
        Template(
            frame=3, area=(143, 113, 160, 134), color=(136, 165, 140)
            # source='~marker_fris_masked.webp'
        ),
    )
)
# Unfinished white exploration tent before claiming PL10179
MG_MARKER_PENDING = Asset(
    path=_path_, name='MG_MARKER_PENDING',
    search=(63, 44, 201, 181),
    match=Template.match_template_luma,
    similarity=0.83,
    template=lambda: (
        Template(
            area=(121, 81, 138, 102), color=(152, 176, 171)
            # source='~marker_pending_masked.webp'
        ),
    )
)
