from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/map/track'

# World HUD: the marker of a tracked 简易节点, the node icon with its distance below
TRACK_SIMPLE_NODE = Asset(
    path=_path_, name='TRACK_SIMPLE_NODE',
    search=(0, 0, 1280, 720),
    match=Template.match_template,
    similarity=0.8,
    template=lambda: (
        Template(
            area=(930, 180, 946, 212), color=(90, 119, 125)
            # source='~track_hud_1000014c.webp'
        ),
    )
)
# World HUD: the marker of a tracked 星脉节点 (追踪 on the big map), the node icon with its distance below
TRACK_STAR_NODE = Asset(
    path=_path_, name='TRACK_STAR_NODE',
    search=(0, 0, 1280, 720),
    match=Template.match_template,
    similarity=0.8,
    template=lambda: (
        Template(
            area=(217, 326, 236, 357), color=(136, 163, 170)
            # source='~track_hud_1000003.webp'
        ),
    )
)
