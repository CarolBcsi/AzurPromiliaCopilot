from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/home/farm'

# Farm: the title 耕作小屋
FARM_CHECK = Asset(
    path=_path_, name='FARM_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(78, 58, 178, 86), color=(110, 109, 110)
            # source='~farm_ready.webp'
        ),
    )
)
# Farm: label 一键收取 above the harvest chest, only when there is a harvest
FARM_COLLECT = Asset(
    path=_path_, name='FARM_COLLECT',
    button=(965, 615, 1035, 688),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(972, 565, 1042, 586), color=(185, 153, 124)
            # source='~farm_live_harvest_ready.webp'
        ),
    )
)
# Farm: the green 种子管理 button
FARM_GOTO_SEED = Asset(
    path=_path_, name='FARM_GOTO_SEED',
    button=(1120, 600, 1200, 680),
    template=lambda: (
        Template(
            area=(1138, 616, 1188, 661), color=(174, 210, 167)
            # source='~farm_ready.webp'
        ),
    )
)
# Seed warehouse: the title 种子仓库
SEED_CHECK = Asset(
    path=_path_, name='SEED_CHECK',
    template=lambda: (
        Template(
            area=(588, 99, 696, 129), color=(192, 182, 162)
            # source='~farm_wheat_deposit.webp'
        ),
    )
)
# Seed quantity card: the 存入 button
SEED_DEPOSIT = Asset(
    path=_path_, name='SEED_DEPOSIT',
    button=(60, 496, 270, 534),
    template=lambda: (
        Template(
            area=(130, 503, 200, 527), color=(71, 73, 75)
            # source='~farm_wheat_add.webp'
        ),
    )
)
# Seed quantity card: the + button
SEED_PLUS = Asset(
    path=_path_, name='SEED_PLUS',
    template=lambda: (
        Template(
            area=(204, 452, 248, 478), color=(108, 110, 113)
            # source='~farm_wheat_add.webp'
        ),
    )
)
# Seed warehouse: 待添加 under the first queue slot, the queue is empty
SEED_SLOT_EMPTY = Asset(
    path=_path_, name='SEED_SLOT_EMPTY',
    search=(284, 271, 348, 309),
    template=lambda: (
        Template(
            area=(292, 281, 340, 299), color=(209, 202, 183)
            # source='~farm_wheat_deposit.webp'
        ),
    )
)
# Seed warehouse inventory: 普通金麦种子
SEED_WHEAT = Asset(
    path=_path_, name='SEED_WHEAT',
    search=(70, 560, 1140, 660),
    template=lambda: (
        Template(
            area=(91, 577, 165, 650), color=(211, 200, 177)
            # source='~farm_wheat_deposit.webp'
        ),
    )
)
# Seed quantity card: the title 普通金麦种子
SEED_WHEAT_TITLE = Asset(
    path=_path_, name='SEED_WHEAT_TITLE',
    template=lambda: (
        Template(
            area=(36, 211, 155, 231), color=(191, 187, 172)
            # source='~farm_wheat_add.webp'
        ),
    )
)
