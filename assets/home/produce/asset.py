from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/home/produce'

# Panel of a production building (熔炉, 工作台 ...), the label 生产效率 under the building tile
PRODUCE_CHECK = Asset(
    path=_path_, name='PRODUCE_CHECK',
    template=lambda: (
        Template(
            area=(148, 331, 206, 348), color=(185, 179, 166)
            # source='~produce_furnace.webp'
        ),
    )
)
