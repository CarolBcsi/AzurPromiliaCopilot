from .classes import HomeBuilding

# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.keyword_extract --data <AzurPromiliaData projection> ```
# Data: client 1.0.1, resources 2868078.3325092.3325092.3325092.3325092
# Data: ja-JP texts from client jp-pc-1.0.2, resources 3075915.3075915.3075915.3075915.3075915

# 工作台
HomeBuilding_1000 = HomeBuilding(
    id=1000,
    name='HomeBuilding_1000',
    cn='工作台',
    en='',
    jp='作業台',
    type=2,
    levels=(10000,),
    tabs=('301', '303', '1008', '1009'),
    production_group=1,
    queues=4,
    job=4001,
    labor_types=(2, 10),
    pet_sizes=(1, 2),
    list_type=1,
    labor_places=((2, 1),),
    limits=((1, 1), (15, 1)),
)
# 奇波餐桌
HomeBuilding_1001 = HomeBuilding(
    id=1001,
    name='HomeBuilding_1001',
    cn='奇波餐桌',
    en='',
    jp='キボの食堂',
    type=6,
    levels=(10011,),
    tabs=(),
    limits=((1, 1),),
)
# 熔炉
HomeBuilding_2004 = HomeBuilding(
    id=2004,
    name='HomeBuilding_2004',
    cn='熔炉',
    en='',
    jp='溶鉱炉',
    type=2,
    levels=(20041,),
    tabs=(),
    production_group=4,
    queues=4,
    job=3003,
    labor_types=(1,),
    pet_sizes=(1, 2),
    list_type=2,
    labor_places=((1, 1),),
    limits=((1, 1), (10, 1)),
)
# 武器台
HomeBuilding_2005 = HomeBuilding(
    id=2005,
    name='HomeBuilding_2005',
    cn='武器台',
    en='',
    jp='武器製作台',
    type=8,
    levels=(20051,),
    tabs=('5001', '5002', '5003'),
    production_group=10,
    queues=4,
    job=4002,
    labor_types=(11,),
    pet_sizes=(1, 2),
    list_type=0,
    labor_places=((11, 1),),
)
# 制革台
HomeBuilding_2007 = HomeBuilding(
    id=2007,
    name='HomeBuilding_2007',
    cn='制革台',
    en='',
    jp='製革台',
    type=2,
    levels=(20071,),
    tabs=(),
    production_group=6,
    queues=4,
    job=3004,
    labor_types=(2, 10),
    pet_sizes=(1, 2),
    list_type=2,
    labor_places=((2, 1),),
    limits=((1, 1), (25, 1)),
)
# 纺车
HomeBuilding_2008 = HomeBuilding(
    id=2008,
    name='HomeBuilding_2008',
    cn='纺车',
    en='',
    jp='紡ぎ車',
    type=2,
    levels=(20081,),
    tabs=(),
    production_group=5,
    queues=4,
    job=3007,
    labor_types=(2, 10),
    pet_sizes=(1, 2),
    list_type=2,
    labor_places=((2, 1),),
    limits=((1, 1), (25, 1)),
)
# 元素石炉
HomeBuilding_2009 = HomeBuilding(
    id=2009,
    name='HomeBuilding_2009',
    cn='元素石炉',
    en='',
    jp='元素石炉',
    type=2,
    levels=(20091,),
    tabs=(),
    production_group=7,
    queues=4,
    job=3005,
    labor_types=(4,),
    pet_sizes=(1, 2),
    list_type=1,
    labor_places=((4, 1),),
    limits=((1, 1),),
)
# 防具台
HomeBuilding_2010 = HomeBuilding(
    id=2010,
    name='HomeBuilding_2010',
    cn='防具台',
    en='',
    jp='防具製作台',
    type=8,
    levels=(20101,),
    tabs=('5004', '5005', '5006', '5007'),
    production_group=11,
    queues=4,
    job=4003,
    labor_types=(10,),
    pet_sizes=(1, 2),
    list_type=0,
    labor_places=((10, 1),),
)
# 磨坊
HomeBuilding_2014 = HomeBuilding(
    id=2014,
    name='HomeBuilding_2014',
    cn='磨坊',
    en='',
    jp='製粉所',
    type=2,
    levels=(20141,),
    tabs=('201',),
    production_group=14,
    queues=4,
    job=3006,
    labor_types=(2, 10),
    pet_sizes=(1, 2),
    list_type=2,
    labor_places=((2, 1),),
    limits=((1, 1),),
)
# 旱田
HomeBuilding_2016 = HomeBuilding(
    id=2016,
    name='HomeBuilding_2016',
    cn='旱田',
    en='',
    jp='畑',
    type=15,
    levels=(20161,),
    tabs=(),
    limits=(
        (1, 4),
        (4, 4),
        (7, 4),
        (10, 4),
        (13, 4),
        (16, 4),
        (20, 4),
        (24, 4),
        (28, 4),
        (32, 4),
        (36, 4),
        (40, 4),
        (45, 2),
    ),
)
# 耕作小屋
HomeBuilding_2017 = HomeBuilding(
    id=2017,
    name='HomeBuilding_2017',
    cn='耕作小屋',
    en='',
    jp='畑小屋',
    type=16,
    levels=(20171,),
    tabs=(),
    labor_places=((5, 2), (6, 1)),
    limits=((1, 1),),
)
# 熔炼铺
HomeBuilding_2020 = HomeBuilding(
    id=2020,
    name='HomeBuilding_2020',
    cn='熔炼铺',
    en='',
    jp='精錬所',
    type=2,
    levels=(20201,),
    tabs=(),
    production_group=17,
    queues=4,
    job=3003,
    labor_types=(1,),
    pet_sizes=(1, 2, 3, 4),
    list_type=2,
    labor_places=((1, 1),),
    limits=((1, 1),),
)
# 制革铺
HomeBuilding_2021 = HomeBuilding(
    id=2021,
    name='HomeBuilding_2021',
    cn='制革铺',
    en='',
    jp='製革所',
    type=2,
    levels=(20211,),
    tabs=(),
    production_group=18,
    queues=4,
    job=3004,
    labor_types=(2, 10),
    pet_sizes=(1, 2, 3, 4),
    list_type=2,
    labor_places=((2, 1),),
    limits=((1, 1),),
)
# 纺织铺
HomeBuilding_2022 = HomeBuilding(
    id=2022,
    name='HomeBuilding_2022',
    cn='纺织铺',
    en='',
    jp='織物工房',
    type=2,
    levels=(20221,),
    tabs=(),
    production_group=19,
    queues=4,
    job=3007,
    labor_types=(2, 10),
    pet_sizes=(1, 2, 3, 4),
    list_type=2,
    labor_places=((2, 1),),
    limits=((1, 1),),
)
# 工作室
HomeBuilding_2023 = HomeBuilding(
    id=2023,
    name='HomeBuilding_2023',
    cn='工作室',
    en='',
    jp='工作工房',
    type=2,
    levels=(20231,),
    tabs=('301', '303', '1008', '1009'),
    production_group=20,
    queues=4,
    job=4001,
    labor_types=(2, 10),
    pet_sizes=(1, 2, 3, 4),
    list_type=1,
    labor_places=((2, 1),),
    limits=((1, 1),),
)
# 锻造铺
HomeBuilding_2024 = HomeBuilding(
    id=2024,
    name='HomeBuilding_2024',
    cn='锻造铺',
    en='',
    jp='武器工房',
    type=8,
    levels=(20241,),
    tabs=('5001', '5002', '5003'),
    production_group=21,
    queues=4,
    job=4002,
    labor_types=(11,),
    pet_sizes=(1, 2, 3, 4),
    list_type=1,
    labor_places=((11, 1),),
    limits=((1, 1),),
)
# 防具铺
HomeBuilding_2025 = HomeBuilding(
    id=2025,
    name='HomeBuilding_2025',
    cn='防具铺',
    en='',
    jp='防具工房',
    type=8,
    levels=(20251,),
    tabs=('5004', '5005', '5006', '5007'),
    production_group=22,
    queues=4,
    job=4003,
    labor_types=(10,),
    pet_sizes=(1, 2, 3, 4),
    list_type=1,
    labor_places=((10, 1),),
)
# 料理铺
HomeBuilding_2027 = HomeBuilding(
    id=2027,
    name='HomeBuilding_2027',
    cn='料理铺',
    en='',
    jp='調理場',
    type=10,
    levels=(20271,),
    tabs=('201', '203', '204', '206', '207'),
    production_group=24,
    queues=4,
    job=4007,
    labor_types=(1,),
    pet_sizes=(1, 2, 3, 4),
    list_type=1,
    labor_places=((1, 1),),
    limits=((1, 1),),
)
# 良田
HomeBuilding_2033 = HomeBuilding(
    id=2033,
    name='HomeBuilding_2033',
    cn='良田',
    en='',
    jp='沃土',
    type=19,
    levels=(20331,),
    tabs=(),
    limits=(
        (1, 0),
        (18, 4),
        (22, 4),
        (26, 4),
        (30, 4),
        (34, 4),
        (38, 4),
        (42, 4),
        (47, 4),
        (52, 4),
        (57, 4),
        (62, 2),
        (67, 2),
        (73, 2),
        (79, 2),
        (85, 2),
    ),
)
# 汁石木船
HomeBuilding_3005 = HomeBuilding(
    id=3005,
    name='HomeBuilding_3005',
    cn='汁石木船',
    en='',
    jp='チシキの丸木舟',
    type=3,
    levels=(30051,),
    tabs=(),
    limits=((1, 6),),
)
# 篝火柱
HomeBuilding_3006 = HomeBuilding(
    id=3006,
    name='HomeBuilding_3006',
    cn='篝火柱',
    en='',
    jp='かがり火の柱',
    type=3,
    levels=(30061,),
    tabs=(),
    limits=((1, 6),),
)
# 火盆
HomeBuilding_3007 = HomeBuilding(
    id=3007,
    name='HomeBuilding_3007',
    cn='火盆',
    en='',
    jp='火鉢',
    type=3,
    levels=(30071,),
    tabs=(),
    limits=((1, 6),),
)
# 木板车
HomeBuilding_3008 = HomeBuilding(
    id=3008,
    name='HomeBuilding_3008',
    cn='木板车',
    en='',
    jp='板台車',
    type=3,
    levels=(30081,),
    tabs=(),
    limits=((1, 6),),
)
# 祭灵之鼓
HomeBuilding_3009 = HomeBuilding(
    id=3009,
    name='HomeBuilding_3009',
    cn='祭灵之鼓',
    en='',
    jp='祭霊の神鼓',
    type=3,
    levels=(30091,),
    tabs=(),
    limits=((1, 6),),
)
# 夏露露特色鱼肉摊
HomeBuilding_3010 = HomeBuilding(
    id=3010,
    name='HomeBuilding_3010',
    cn='夏露露特色鱼肉摊',
    en='',
    jp='シャルル村の魚屋台',
    type=3,
    levels=(30101,),
    tabs=(),
)
# 「紫丁花」盆栽
HomeBuilding_3011 = HomeBuilding(
    id=3011,
    name='HomeBuilding_3011',
    cn='「紫丁花」盆栽',
    en='',
    jp='ライラックの鉢植え',
    type=3,
    levels=(30111,),
    tabs=(),
    limits=((1, 6),),
)
# 「储备粮」
HomeBuilding_3012 = HomeBuilding(
    id=3012,
    name='HomeBuilding_3012',
    cn='「储备粮」',
    en='',
    jp='『備蓄食糧』',
    type=3,
    levels=(30121,),
    tabs=(),
    limits=((1, 6),),
)
# 小木马
HomeBuilding_3013 = HomeBuilding(
    id=3013,
    name='HomeBuilding_3013',
    cn='小木马',
    en='',
    jp='木馬',
    type=3,
    levels=(30131,),
    tabs=(),
    limits=((1, 6),),
)
# 「笔直」的灯柱
HomeBuilding_3014 = HomeBuilding(
    id=3014,
    name='HomeBuilding_3014',
    cn='「笔直」的灯柱',
    en='',
    jp='『まっすぐ』な灯柱',
    type=3,
    levels=(30141,),
    tabs=(),
    limits=((1, 6),),
)
# 「木桩开会」
HomeBuilding_3015 = HomeBuilding(
    id=3015,
    name='HomeBuilding_3015',
    cn='「木桩开会」',
    en='',
    jp='『切り株会合』',
    type=3,
    levels=(30151,),
    tabs=(),
    limits=((1, 6),),
)
# 鸮面图腾
HomeBuilding_3016 = HomeBuilding(
    id=3016,
    name='HomeBuilding_3016',
    cn='鸮面图腾',
    en='',
    jp='梟のトーテム',
    type=3,
    levels=(30161,),
    tabs=(),
    limits=((1, 6),),
)
# 狼神礼赞
HomeBuilding_3017 = HomeBuilding(
    id=3017,
    name='HomeBuilding_3017',
    cn='狼神礼赞',
    en='',
    jp='大狼礼賛',
    type=3,
    levels=(30171,),
    tabs=(),
    limits=((1, 6),),
)
# 「蜜粉花」盆栽
HomeBuilding_3018 = HomeBuilding(
    id=3018,
    name='HomeBuilding_3018',
    cn='「蜜粉花」盆栽',
    en='',
    jp='ミーファの鉢植え',
    type=3,
    levels=(30181,),
    tabs=(),
    limits=((1, 6),),
)
# 「野山团」盆栽
HomeBuilding_3019 = HomeBuilding(
    id=3019,
    name='HomeBuilding_3019',
    cn='「野山团」盆栽',
    en='',
    jp='フィルダの鉢植え',
    type=3,
    levels=(30191,),
    tabs=(),
    limits=((1, 6),),
)
# 「倾斜」的灯柱
HomeBuilding_3020 = HomeBuilding(
    id=3020,
    name='HomeBuilding_3020',
    cn='「倾斜」的灯柱',
    en='',
    jp='『傾いた』灯柱',
    type=3,
    levels=(30201,),
    tabs=(),
    limits=((1, 6),),
)
# 「弯曲」的灯柱
HomeBuilding_3021 = HomeBuilding(
    id=3021,
    name='HomeBuilding_3021',
    cn='「弯曲」的灯柱',
    en='',
    jp='『曲がった』灯柱',
    type=3,
    levels=(30211,),
    tabs=(),
    limits=((1, 6),),
)
# 蘑菇树桩
HomeBuilding_3022 = HomeBuilding(
    id=3022,
    name='HomeBuilding_3022',
    cn='蘑菇树桩',
    en='',
    jp='キノコの切り株',
    type=3,
    levels=(30221,),
    tabs=(),
    limits=((1, 6),),
)
# 孵化桩
HomeBuilding_3023 = HomeBuilding(
    id=3023,
    name='HomeBuilding_3023',
    cn='孵化桩',
    en='',
    jp='孵化ポスト',
    type=12,
    levels=(30231,),
    tabs=(),
    production_group=0,
    queues=4,
    job=5001,
    labor_types=(9,),
    pet_sizes=(1, 2),
    list_type=1,
    labor_places=((9, 1),),
    limits=((1, 1), (25, 1), (35, 1)),
)
# 奇波神龛
HomeBuilding_3024 = HomeBuilding(
    id=3024,
    name='HomeBuilding_3024',
    cn='奇波神龛',
    en='',
    jp='キボの祠',
    type=3,
    levels=(30241,),
    tabs=(),
    limits=((1, 6),),
)
# 野外派驻上限
HomeBuilding_3026 = HomeBuilding(
    id=3026,
    name='HomeBuilding_3026',
    cn='野外派驻上限',
    en='',
    jp='フィールド派遣上限',
    type=3,
    levels=(30261,),
    tabs=(),
)
# 夏露露风宿舍
HomeBuilding_5001 = HomeBuilding(
    id=5001,
    name='HomeBuilding_5001',
    cn='夏露露风宿舍',
    en='',
    jp='シャルル風の寮',
    type=5,
    levels=(50011,),
    tabs=(),
    limits=((1, 3),),
)
# 弗利斯风宿舍
HomeBuilding_5002 = HomeBuilding(
    id=5002,
    name='HomeBuilding_5002',
    cn='弗利斯风宿舍',
    en='',
    jp='フリス風の寮',
    type=5,
    levels=(50021,),
    tabs=(),
    limits=((1, 2),),
)
# 交易站
HomeBuilding_6001 = HomeBuilding(
    id=6001,
    name='HomeBuilding_6001',
    cn='交易站',
    en='',
    jp='取引所',
    type=18,
    levels=(60011,),
    tabs=(),
    limits=((1, 1),),
)
# 元素星楔
HomeBuilding_8001 = HomeBuilding(
    id=8001,
    name='HomeBuilding_8001',
    cn='元素星楔',
    en='',
    jp='元素の星楔',
    type=17,
    levels=(80011,),
    tabs=(),
    limits=((1, 2), (40, 1), (50, 1), (60, 1)),
)
# 炼金台
HomeBuilding_9001 = HomeBuilding(
    id=9001,
    name='HomeBuilding_9001',
    cn='炼金台',
    en='',
    jp='錬金台',
    type=2,
    levels=(90011,),
    tabs=(),
    production_group=30,
    queues=4,
    job=4006,
    labor_types=(4,),
    pet_sizes=(1, 2),
    list_type=1,
    labor_places=((4, 1),),
    limits=((1, 1),),
)
# 烹饪锅
HomeBuilding_10001 = HomeBuilding(
    id=10001,
    name='HomeBuilding_10001',
    cn='烹饪锅',
    en='',
    jp='調理鍋',
    type=10,
    levels=(100011,),
    tabs=('201', '203', '204', '206', '207'),
    production_group=9,
    queues=4,
    job=4007,
    labor_types=(1,),
    pet_sizes=(1, 2),
    list_type=1,
    labor_places=((1, 1),),
    limits=((1, 1), (15, 1)),
)
# 共鸣石台
HomeBuilding_11001 = HomeBuilding(
    id=11001,
    name='HomeBuilding_11001',
    cn='共鸣石台',
    en='',
    jp='共鳴の石台',
    type=2,
    levels=(110011,),
    tabs=('7001', '7002', '7003'),
    production_group=8,
    queues=4,
    job=4006,
    labor_types=(4,),
    pet_sizes=(1, 2),
    list_type=2,
    labor_places=((4, 1),),
    limits=((1, 1),),
)
# 林果园
HomeBuilding_13001 = HomeBuilding(
    id=13001,
    name='HomeBuilding_13001',
    cn='林果园',
    en='',
    jp='果樹園',
    type=24,
    levels=(130011,),
    tabs=(),
    labor_places=((3, 1),),
    limits=((1, 1),),
)
# 风铜矿场
HomeBuilding_13002 = HomeBuilding(
    id=13002,
    name='HomeBuilding_13002',
    cn='风铜矿场',
    en='',
    jp='風銅採鉱場',
    type=24,
    levels=(130021,),
    tabs=(),
    labor_places=((7, 1),),
    limits=((1, 1),),
)
# 星辉矿场
HomeBuilding_13003 = HomeBuilding(
    id=13003,
    name='HomeBuilding_13003',
    cn='星辉矿场',
    en='',
    jp='星輝採鉱場',
    type=24,
    levels=(130031,),
    tabs=(),
    labor_places=((7, 1),),
    limits=((1, 1),),
)
# 元素祭坛
HomeBuilding_13004 = HomeBuilding(
    id=13004,
    name='HomeBuilding_13004',
    cn='元素祭坛',
    en='',
    jp='元素祭壇',
    type=24,
    levels=(130041,),
    tabs=(),
    labor_places=((4, 1),),
    limits=((1, 1),),
)
# 投食点
HomeBuilding_13005 = HomeBuilding(
    id=13005,
    name='HomeBuilding_13005',
    cn='投食点',
    en='',
    jp='餌やり場',
    type=24,
    levels=(130051,),
    tabs=(),
    labor_places=((9, 1),),
    limits=((1, 1),),
)
# 奇波展示台
HomeBuilding_13010 = HomeBuilding(
    id=13010,
    name='HomeBuilding_13010',
    cn='奇波展示台',
    en='',
    jp='キボ展示台',
    type=66,
    levels=(130101,),
    tabs=(),
    limits=((1, 6),),
)
# 闪锡矿场
HomeBuilding_13011 = HomeBuilding(
    id=13011,
    name='HomeBuilding_13011',
    cn='闪锡矿场',
    en='',
    jp='閃錫採鉱場',
    type=24,
    levels=(130111,),
    tabs=(),
    labor_places=((7, 1),),
    limits=((1, 1),),
)
# 镜铁矿场
HomeBuilding_13012 = HomeBuilding(
    id=13012,
    name='HomeBuilding_13012',
    cn='镜铁矿场',
    en='',
    jp='鏡鉄採鉱場',
    type=24,
    levels=(130121,),
    tabs=(),
    labor_places=((7, 1),),
    limits=((1, 1),),
)
# 空铁矿场
HomeBuilding_13013 = HomeBuilding(
    id=13013,
    name='HomeBuilding_13013',
    cn='空铁矿场',
    en='',
    jp='空鉄採鉱場',
    type=24,
    levels=(130131,),
    tabs=(),
    labor_places=((7, 1),),
    limits=((1, 1),),
)
# 图腾柱
HomeBuilding_14000 = HomeBuilding(
    id=14000,
    name='HomeBuilding_14000',
    cn='图腾柱',
    en='',
    jp='トーテム',
    type=65,
    levels=(140001, 140002, 140003, 140004, 140005, 140006, 140007, 140008, 140009, 140010),
    tabs=(),
    limits=((1, 9999),),
)
