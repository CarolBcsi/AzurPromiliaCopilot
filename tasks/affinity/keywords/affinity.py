from .classes import AffinityGift, AffinityHero

# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.affinity_extract --data <AzurPromiliaData> ```
# Data: client 1.0.1, data 35102512+jp3510736

# Affinity from each level to the next, level 0 to the top level (hero_favorability_exp)
AFFINITY_STEPS = (1000, 2000, 3000, 4500, 6000, 7500, 9000, 10500, 12500, 16000)
# Gifts a character takes a day (game HERO_FAVORABILITY_GIFT_NUM)
GIFTS_PER_CHARACTER = 10
# game HERO_FAVORABILITY_ALL_GIFT_NUM, no cap of the gifts of a day (12-18: 22 gifts taken)
GIFTS_PER_DAY = 20

# 苗鸡玩偶
AffinityGift_110001 = AffinityGift(
    id=110001,
    name='AffinityGift_110001',
    cn='苗鸡玩偶',
    en='',
    jp='キャベッコのぬいぐるみ',
    normal=80,
    favour=120,
    heroes=(101008, 107001, 107002, 108003, 112001, 112002, 101014),
)
# 满盛果篮
AffinityGift_110002 = AffinityGift(
    id=110002,
    name='AffinityGift_110002',
    cn='满盛果篮',
    en='',
    jp='山盛り果物かご',
    normal=80,
    favour=120,
    heroes=(101007, 108001, 108005, 109002, 111001),
)
# 手捧花束
AffinityGift_110003 = AffinityGift(
    id=110003,
    name='AffinityGift_110003',
    cn='手捧花束',
    en='',
    jp='ブーケ',
    normal=80,
    favour=120,
    heroes=(101010, 102001, 104001, 108002, 109001),
)
# 红宝虫手帕
AffinityGift_110004 = AffinityGift(
    id=110004,
    name='AffinityGift_110004',
    cn='红宝虫手帕',
    en='',
    jp='ルビッツのハンカチ',
    normal=80,
    favour=120,
    heroes=(101003, 103002, 107003, 199003, 199008),
)
# 皮革手帐本
AffinityGift_110005 = AffinityGift(
    id=110005,
    name='AffinityGift_110005',
    cn='皮革手帐本',
    en='',
    jp='皮革の手帳',
    normal=160,
    favour=240,
    heroes=(101003, 107001, 107002, 109001, 112002),
)
# 烤肉饭兑换券
AffinityGift_110006 = AffinityGift(
    id=110006,
    name='AffinityGift_110006',
    cn='烤肉饭兑换券',
    en='',
    jp='炙り肉丼の引換券',
    normal=160,
    favour=240,
    heroes=(101007, 107003, 108001, 108003, 112001),
)
# 特制花草茶
AffinityGift_110007 = AffinityGift(
    id=110007,
    name='AffinityGift_110007',
    cn='特制花草茶',
    en='',
    jp='特製ハーブティー',
    normal=160,
    favour=240,
    heroes=(101008, 104001, 108005, 199008),
)
# 冷香蜡烛
AffinityGift_110008 = AffinityGift(
    id=110008,
    name='AffinityGift_110008',
    cn='冷香蜡烛',
    en='',
    jp='冷香キャンドル',
    normal=160,
    favour=240,
    heroes=(101010, 102001, 103002, 108002, 109002, 111001, 199003, 101014),
)
# 水晶饰品套装
AffinityGift_110009 = AffinityGift(
    id=110009,
    name='AffinityGift_110009',
    cn='水晶饰品套装',
    en='',
    jp='水晶の装飾セット',
    normal=240,
    favour=360,
    heroes=(102001, 103002, 107001, 107002, 107003, 108002, 108005, 109001, 109002, 199003, 101014),
)
# 桌上游戏组合
AffinityGift_110010 = AffinityGift(
    id=110010,
    name='AffinityGift_110010',
    cn='桌上游戏组合',
    en='',
    jp='卓上ゲームセット',
    normal=240,
    favour=360,
    heroes=(101003, 101007, 101008, 101010, 104001, 108001, 108003, 111001, 112001, 112002, 199008),
)
# 寒悠悠
AffinityHero_101003 = AffinityHero(
    id=101003,
    name='AffinityHero_101003',
    cn='寒悠悠',
    en='',
    jp='寒悠悠',
    attributes=((1, ((2001, 6),)), (3, ((2005, 55),)), (5, ((2001, 6),)), (7, ((2005, 55),)), (9, ((2001, 6),))),
    rewards=(
        (2, (('currency', 2, 20000),)),
        (4, (('common_item', 400002, 5),)),
        (6, (('currency', 2, 60000),)),
        (8, (('common_item', 400003, 5),)),
        (10, (('common_item', 112009, 1),)),
    ),
)
# 芃芃
AffinityHero_101007 = AffinityHero(
    id=101007,
    name='AffinityHero_101007',
    cn='芃芃',
    en='',
    jp='ポンポン',
    attributes=((1, ((2001, 6),)), (3, ((2005, 55),)), (5, ((2001, 6),)), (7, ((2005, 55),)), (9, ((2001, 6),))),
    rewards=(
        (2, (('currency', 2, 20000),)),
        (4, (('common_item', 400002, 5),)),
        (6, (('currency', 2, 60000),)),
        (8, (('common_item', 400003, 5),)),
        (10, (('common_item', 112012, 1),)),
    ),
)
# 佩佩
AffinityHero_101008 = AffinityHero(
    id=101008,
    name='AffinityHero_101008',
    cn='佩佩',
    en='',
    jp='ペイペイ',
    attributes=((1, ((2001, 6),)), (3, ((2005, 55),)), (5, ((2001, 6),)), (7, ((2005, 55),)), (9, ((2001, 6),))),
    rewards=(
        (2, (('currency', 2, 20000),)),
        (4, (('common_item', 400002, 5),)),
        (6, (('currency', 2, 60000),)),
        (8, (('common_item', 400003, 5),)),
        (10, (('common_item', 112024, 1),)),
    ),
)
# 涂山小玉
AffinityHero_101010 = AffinityHero(
    id=101010,
    name='AffinityHero_101010',
    cn='涂山小玉',
    en='',
    jp='塗山小玉',
    attributes=((1, ((2001, 6),)), (3, ((2005, 55),)), (5, ((2001, 6),)), (7, ((2005, 55),)), (9, ((2001, 6),))),
    rewards=(
        (2, (('currency', 2, 20000),)),
        (4, (('common_item', 400002, 5),)),
        (6, (('currency', 2, 60000),)),
        (8, (('common_item', 400003, 5),)),
        (10, (('common_item', 112019, 1),)),
    ),
)
# 兰香子
AffinityHero_101014 = AffinityHero(
    id=101014,
    name='AffinityHero_101014',
    cn='兰香子',
    en='',
    jp='蘭香子',
    attributes=((1, ((2001, 6),)), (3, ((2005, 55),)), (5, ((2001, 6),)), (7, ((2005, 55),)), (9, ((2001, 6),))),
    rewards=(
        (2, (('currency', 2, 20000),)),
        (4, (('common_item', 400002, 5),)),
        (6, (('currency', 2, 60000),)),
        (8, (('common_item', 400003, 5),)),
        (10, (('common_item', 112022, 1),)),
    ),
)
# 莉莉
AffinityHero_102001 = AffinityHero(
    id=102001,
    name='AffinityHero_102001',
    cn='莉莉',
    en='',
    jp='リリィ',
    attributes=((1, ((2001, 6),)), (3, ((2005, 55),)), (5, ((2001, 6),)), (7, ((2005, 55),)), (9, ((2001, 6),))),
    rewards=(
        (2, (('currency', 2, 20000),)),
        (4, (('common_item', 400002, 5),)),
        (6, (('currency', 2, 60000),)),
        (8, (('common_item', 400003, 5),)),
        (10, (('common_item', 112010, 1),)),
    ),
)
# 红宝石
AffinityHero_103002 = AffinityHero(
    id=103002,
    name='AffinityHero_103002',
    cn='红宝石',
    en='',
    jp='ルビーナ',
    attributes=((1, ((2001, 6),)), (3, ((2005, 55),)), (5, ((2001, 6),)), (7, ((2005, 55),)), (9, ((2001, 6),))),
    rewards=(
        (2, (('currency', 2, 20000),)),
        (4, (('common_item', 400002, 5),)),
        (6, (('currency', 2, 60000),)),
        (8, (('common_item', 400003, 5),)),
        (10, (('common_item', 112014, 1),)),
    ),
)
# 源千代
AffinityHero_104001 = AffinityHero(
    id=104001,
    name='AffinityHero_104001',
    cn='源千代',
    en='',
    jp='源千代',
    attributes=((1, ((2001, 6),)), (3, ((2005, 55),)), (5, ((2001, 6),)), (7, ((2005, 55),)), (9, ((2001, 6),))),
    rewards=(
        (2, (('currency', 2, 20000),)),
        (4, (('common_item', 400002, 5),)),
        (6, (('currency', 2, 60000),)),
        (8, (('common_item', 400003, 5),)),
        (10, (('common_item', 112004, 1),)),
    ),
)
# 西芙莉雅
AffinityHero_107001 = AffinityHero(
    id=107001,
    name='AffinityHero_107001',
    cn='西芙莉雅',
    en='',
    jp='シンフォーリア',
    attributes=((1, ((2001, 6),)), (3, ((2005, 55),)), (5, ((2001, 6),)), (7, ((2005, 55),)), (9, ((2001, 6),))),
    rewards=(
        (2, (('currency', 2, 20000),)),
        (4, (('common_item', 400002, 5),)),
        (6, (('currency', 2, 60000),)),
        (8, (('common_item', 400003, 5),)),
        (10, (('common_item', 112008, 1),)),
    ),
)
# 米砂
AffinityHero_107002 = AffinityHero(
    id=107002,
    name='AffinityHero_107002',
    cn='米砂',
    en='',
    jp='メーツァ',
    attributes=((1, ((2001, 6),)), (3, ((2005, 55),)), (5, ((2001, 6),)), (7, ((2005, 55),)), (9, ((2001, 6),))),
    rewards=(
        (2, (('currency', 2, 20000),)),
        (4, (('common_item', 400002, 5),)),
        (6, (('currency', 2, 60000),)),
        (8, (('common_item', 400003, 5),)),
        (10, (('common_item', 112016, 1),)),
    ),
)
# 阿比
AffinityHero_107003 = AffinityHero(
    id=107003,
    name='AffinityHero_107003',
    cn='阿比',
    en='',
    jp='アビィ',
    attributes=((1, ((2001, 6),)), (3, ((2005, 55),)), (5, ((2001, 6),)), (7, ((2005, 55),)), (9, ((2001, 6),))),
    rewards=(
        (2, (('currency', 2, 20000),)),
        (4, (('common_item', 400002, 5),)),
        (6, (('currency', 2, 60000),)),
        (8, (('common_item', 400003, 5),)),
        (10, (('common_item', 112001, 1),)),
    ),
)
# 忒拉拉
AffinityHero_108001 = AffinityHero(
    id=108001,
    name='AffinityHero_108001',
    cn='忒拉拉',
    en='',
    jp='テララ',
    attributes=((1, ((2001, 6),)), (3, ((2005, 55),)), (5, ((2001, 6),)), (7, ((2005, 55),)), (9, ((2001, 6),))),
    rewards=(
        (2, (('currency', 2, 20000),)),
        (4, (('common_item', 400002, 5),)),
        (6, (('currency', 2, 60000),)),
        (8, (('common_item', 400003, 5),)),
        (10, (('common_item', 112007, 1),)),
    ),
)
# 璐璐卡
AffinityHero_108002 = AffinityHero(
    id=108002,
    name='AffinityHero_108002',
    cn='璐璐卡',
    en='',
    jp='ルルカ',
    attributes=((1, ((2001, 6),)), (3, ((2005, 55),)), (5, ((2001, 6),)), (7, ((2005, 55),)), (9, ((2001, 6),))),
    rewards=(
        (2, (('currency', 2, 20000),)),
        (4, (('common_item', 400002, 5),)),
        (6, (('currency', 2, 60000),)),
        (8, (('common_item', 400003, 5),)),
        (10, (('common_item', 112005, 1),)),
    ),
)
# 米蒂
AffinityHero_108003 = AffinityHero(
    id=108003,
    name='AffinityHero_108003',
    cn='米蒂',
    en='',
    jp='ミィティ',
    attributes=((1, ((2001, 6),)), (3, ((2005, 55),)), (5, ((2001, 6),)), (7, ((2005, 55),)), (9, ((2001, 6),))),
    rewards=(
        (2, (('currency', 2, 20000),)),
        (4, (('common_item', 400002, 5),)),
        (6, (('currency', 2, 60000),)),
        (8, (('common_item', 400003, 5),)),
        (10, (('common_item', 112011, 1),)),
    ),
)
# 卡塔露
AffinityHero_108005 = AffinityHero(
    id=108005,
    name='AffinityHero_108005',
    cn='卡塔露',
    en='',
    jp='カタル',
    attributes=((1, ((2001, 6),)), (3, ((2005, 55),)), (5, ((2001, 6),)), (7, ((2005, 55),)), (9, ((2001, 6),))),
    rewards=(
        (2, (('currency', 2, 20000),)),
        (4, (('common_item', 400002, 5),)),
        (6, (('currency', 2, 60000),)),
        (8, (('common_item', 400003, 5),)),
        (10, (('common_item', 112018, 1),)),
    ),
)
# 末音
AffinityHero_109001 = AffinityHero(
    id=109001,
    name='AffinityHero_109001',
    cn='末音',
    en='',
    jp='モーレン',
    attributes=((1, ((2001, 6),)), (3, ((2005, 55),)), (5, ((2001, 6),)), (7, ((2005, 55),)), (9, ((2001, 6),))),
    rewards=(
        (2, (('currency', 2, 20000),)),
        (4, (('common_item', 400002, 5),)),
        (6, (('currency', 2, 60000),)),
        (8, (('common_item', 400003, 5),)),
        (10, (('common_item', 112017, 1),)),
    ),
)
# 夏儿
AffinityHero_109002 = AffinityHero(
    id=109002,
    name='AffinityHero_109002',
    cn='夏儿',
    en='',
    jp='シャル',
    attributes=((1, ((2001, 6),)), (3, ((2005, 55),)), (5, ((2001, 6),)), (7, ((2005, 55),)), (9, ((2001, 6),))),
    rewards=(
        (2, (('currency', 2, 20000),)),
        (4, (('common_item', 400002, 5),)),
        (6, (('currency', 2, 60000),)),
        (8, (('common_item', 400003, 5),)),
        (10, (('common_item', 112021, 1),)),
    ),
)
# 法兰塔
AffinityHero_111001 = AffinityHero(
    id=111001,
    name='AffinityHero_111001',
    cn='法兰塔',
    en='',
    jp='ファランタ',
    attributes=((1, ((2001, 6),)), (3, ((2005, 55),)), (5, ((2001, 6),)), (7, ((2005, 55),)), (9, ((2001, 6),))),
    rewards=(
        (2, (('currency', 2, 20000),)),
        (4, (('common_item', 400002, 5),)),
        (6, (('currency', 2, 60000),)),
        (8, (('common_item', 400003, 5),)),
        (10, (('common_item', 112003, 1),)),
    ),
)
# 姬瑟贝露
AffinityHero_112001 = AffinityHero(
    id=112001,
    name='AffinityHero_112001',
    cn='姬瑟贝露',
    en='',
    jp='キャスベル',
    attributes=((1, ((2001, 6),)), (3, ((2005, 55),)), (5, ((2001, 6),)), (7, ((2005, 55),)), (9, ((2001, 6),))),
    rewards=(
        (2, (('currency', 2, 20000),)),
        (4, (('common_item', 400002, 5),)),
        (6, (('currency', 2, 60000),)),
        (8, (('common_item', 400003, 5),)),
        (10, (('common_item', 112015, 1),)),
    ),
)
# 艾妮丝
AffinityHero_112002 = AffinityHero(
    id=112002,
    name='AffinityHero_112002',
    cn='艾妮丝',
    en='',
    jp='アニス',
    attributes=((1, ((2001, 6),)), (3, ((2005, 55),)), (5, ((2001, 6),)), (7, ((2005, 55),)), (9, ((2001, 6),))),
    rewards=(
        (2, (('currency', 2, 20000),)),
        (4, (('common_item', 400002, 5),)),
        (6, (('currency', 2, 60000),)),
        (8, (('common_item', 400003, 5),)),
        (10, (('common_item', 112013, 1),)),
    ),
)
# 诺诺
AffinityHero_199003 = AffinityHero(
    id=199003,
    name='AffinityHero_199003',
    cn='诺诺',
    en='',
    jp='ノノ',
    attributes=((1, ((2001, 6),)), (3, ((2005, 55),)), (5, ((2001, 6),)), (7, ((2005, 55),)), (9, ((2001, 6),))),
    rewards=(
        (2, (('currency', 2, 20000),)),
        (4, (('common_item', 400002, 5),)),
        (6, (('currency', 2, 60000),)),
        (8, (('common_item', 400003, 5),)),
        (10, (('common_item', 112006, 1),)),
    ),
)
# 枫糖
AffinityHero_199008 = AffinityHero(
    id=199008,
    name='AffinityHero_199008',
    cn='枫糖',
    en='',
    jp='メイプル',
    attributes=((1, ((2001, 6),)), (3, ((2005, 55),)), (5, ((2001, 6),)), (7, ((2005, 55),)), (9, ((2001, 6),))),
    rewards=(
        (2, (('currency', 2, 20000),)),
        (4, (('common_item', 400002, 5),)),
        (6, (('currency', 2, 60000),)),
        (8, (('common_item', 400003, 5),)),
        (10, (('common_item', 112023, 1),)),
    ),
)
