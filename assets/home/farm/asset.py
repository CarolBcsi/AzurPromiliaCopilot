from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/home/farm'

# Farm page: the label 自动领取收获物中的种子; the button is the 开启 half of its switch
AUTO_SEED = Asset(
    path=_path_, name='AUTO_SEED',
    button=(427, 583, 478, 602),
    template=lambda: (
        Template(
            area=(179, 584, 330, 603), color=(72, 71, 69)
            # source='~cn_farm_auto.webp'
        ),
        Template(
            lang='jp', area=(182, 585, 366, 601), color=(105, 95, 89)
            # source='~jp_farm_auto.webp'
        ),
    )
)
# Farm page: the switch of 自动领取收获物中的种子 on (开启 highlighted)
AUTO_SEED_ON = Asset(
    path=_path_, name='AUTO_SEED_ON',
    template=lambda: (
        Template(
            area=(336, 583, 440, 603), color=(187, 174, 156)
            # source='~cn_farm_auto.webp'
        ),
        Template(
            lang='jp', area=(376, 583, 480, 603), color=(202, 187, 164)
            # source='~jp_farm_auto.webp'
        ),
    )
)
# Farm: the title 耕作小屋
FARM_CHECK = Asset(
    path=_path_, name='FARM_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(78, 58, 178, 86), color=(110, 109, 110)
            # source='~farm_ready.webp'
        ),
        Template(
            lang='jp', area=(76, 51, 160, 87), color=(106, 104, 106)
            # source='~page_home_farm.webp'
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
        Template(
            lang='jp', area=(947, 557, 1061, 587), color=(185, 152, 119)
            # source='~page_home_farm.webp'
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
# Seed warehouse: the label 优先播种高星种子; the button is its round tick box
HIGH_STAR_SEED = Asset(
    path=_path_, name='HIGH_STAR_SEED',
    button=(1140, 510, 1172, 542),
    template=lambda: (
        Template(
            area=(1015, 515, 1139, 535), color=(177, 161, 140)
            # source='~cn_seed_star.webp'
        ),
        Template(
            lang='jp', area=(918, 515, 1138, 535), color=(195, 174, 145)
            # source='~jp_seed_star.webp'
        ),
    )
)
# Seed warehouse: the gold tick in the box of 优先播种高星种子 (both servers)
HIGH_STAR_SEED_ON = Asset(
    path=_path_, name='HIGH_STAR_SEED_ON',
    template=lambda: (
        Template(
            area=(1146, 516, 1168, 538), color=(131, 122, 99)
            # source='~jp_seed_star_on.webp'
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
        Template(
            lang='jp', area=(597, 95, 685, 131), color=(190, 180, 160)
            # source='~page_home_seed.webp'
        ),
    )
)
# Seed quantity card: the 存入 button. The card is drawn over the selected stack, so it is searched along the whole row
SEED_DEPOSIT = Asset(
    path=_path_, name='SEED_DEPOSIT',
    search=(0, 490, 1280, 540),
    button=(60, 496, 270, 534),
    template=lambda: (
        Template(
            area=(130, 503, 200, 527), color=(71, 73, 75)
            # source='~farm_wheat_add.webp'
        ),
        Template(
            lang='jp', area=(130, 501, 200, 527), color=(104, 106, 107)
            # source='~jp_seed_card1.webp'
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
        Template(
            lang='jp', area=(284, 279, 346, 300), color=(212, 205, 187)
            # source='~jp_seed_queue.webp'
        ),
    )
)
# Seed warehouse inventory: lower half of one quality star under a seed icon, counted to tell the quality
SEED_STAR = Asset(
    path=_path_, name='SEED_STAR',
    match=Template.match_template_luma,
    similarity=0.8,
    template=lambda: (
        Template(
            area=(119, 643, 128, 650), color=(180, 192, 204)
            # source='~seed_empty.webp'
        ),
    )
)
