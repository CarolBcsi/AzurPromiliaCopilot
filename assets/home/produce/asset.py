from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/home/produce'

# Building management: label 一键收取 above the chest, shown when goods are ready in any building
BUILDING_COLLECT = Asset(
    path=_path_, name='BUILDING_COLLECT',
    search=(16, 476, 126, 538),
    button=(25, 540, 110, 640),
    template=lambda: (
        Template(
            area=(36, 496, 106, 518), color=(233, 209, 180)
            # source='~building_list_top_bubble.webp'
        ),
    )
)
# Panel of a production building (熔炉, 工作台 ...), 开始生产 of the start bar; the label 生产效率 is missing when no kibo is stationed
PRODUCE_CHECK = Asset(
    path=_path_, name='PRODUCE_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(1044, 600, 1111, 620), color=(107, 109, 111)
            # source='~produce_furnace.webp'
        ),
    )
)
