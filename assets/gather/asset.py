from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/gather'

GATHER_CHOP = Asset(
    path=_path_, name='GATHER_CHOP',
    search=(720, 110, 800, 620),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(744, 377, 772, 403), color=(203, 210, 221)
            # source='~p_tree2_row.webp'
        ),
    )
)
# Pickaxe icon of a 采集 row of the interaction list (stones, ores, trees, a few swings)
GATHER_HIT = Asset(
    path=_path_, name='GATHER_HIT',
    search=(720, 110, 800, 620),
    match=Template.match_template_luma,
    interval=2,
    template=lambda: (
        Template(
            area=(744, 352, 772, 378), color=(213, 216, 224)
            # source='~e5_stone_01.webp'
        ),
    )
)
# Hand icon of a 采集 row of the interaction list (plants, picked at once)
GATHER_PICK = Asset(
    path=_path_, name='GATHER_PICK',
    search=(720, 110, 800, 620),
    match=Template.match_template_luma,
    interval=2,
    template=lambda: (
        Template(
            area=(744, 352, 772, 378), color=(189, 198, 213)
            # source='~e1_node_00.webp'
        ),
    )
)
