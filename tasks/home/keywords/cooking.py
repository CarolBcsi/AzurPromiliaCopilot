from .classes import HomeCooking, Material

# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.keyword_extract --data <AzurPromiliaData projection> ```
# Data: client 1.0.1, resources 2868078.35089360.35102512.35102511.35102512
# Data: ja-JP texts from client jp-android-1.0.0, resources 3510736.35107083.3510736.35107083

# 金麦面包
HomeCooking_1001 = HomeCooking(
    id=1001,
    name='HomeCooking_1001',
    cn='金麦面包',
    en='',
    jp='金麦パン',
    materials=(Material(amount=6, items=(1400101, 1400102, 1400103, 1400104, 1400105)),),
    variants=(
        (1, 9100101, 9000101),
        (2, 9100102, 9000102),
        (3, 9100103, 9000103),
        (4, 9100104, 9000104),
        (5, 9100105, 9000105),
    ),
    time=20,
)
# 玉米煎饼
HomeCooking_1002 = HomeCooking(
    id=1002,
    name='HomeCooking_1002',
    cn='玉米煎饼',
    en='',
    jp='コーンクラッカー',
    materials=(
        Material(amount=6, items=(400101, 400102, 400103, 400104, 400105)),
        Material(amount=6, items=(400301, 400302, 400303, 400304, 400305)),
    ),
    variants=(
        (1, 9100201, 9000201),
        (2, 9100202, 9000202),
        (3, 9100203, 9000203),
        (4, 9100204, 9000204),
        (5, 9100205, 9000205),
    ),
    time=10,
)
# 惊奇爆谷
HomeCooking_1003 = HomeCooking(
    id=1003,
    name='HomeCooking_1003',
    cn='惊奇爆谷',
    en='',
    jp='弾けるどっきりコーン',
    materials=(Material(amount=6, items=(400301, 400302, 400303, 400304, 400305)),),
    variants=(
        (1, 9100301, 9000301),
        (2, 9100302, 9000302),
        (3, 9100303, 9000303),
        (4, 9100304, 9000304),
        (5, 9100305, 9000305),
    ),
    time=10,
)
# 禽肉卷饼
HomeCooking_1004 = HomeCooking(
    id=1004,
    name='HomeCooking_1004',
    cn='禽肉卷饼',
    en='',
    jp='若鳥のブリトー',
    materials=(
        Material(amount=4, items=(400301, 400302, 400303, 400304, 400305)),
        Material(amount=1, items=(308003,), quality=False),
    ),
    variants=(
        (1, 9100401, 9000401),
        (2, 9100402, 9000402),
        (3, 9100403, 9000403),
        (4, 9100404, 9000404),
        (5, 9100405, 9000405),
    ),
    time=10,
)
# 大块头炭烤肉
HomeCooking_1005 = HomeCooking(
    id=1005,
    name='HomeCooking_1005',
    cn='大块头炭烤肉',
    en='',
    jp='がっつり炭火炙り肉',
    materials=(
        Material(amount=2, items=(400201, 400202, 400203, 400204, 400205)),
        Material(amount=2, items=(308000,), quality=False),
    ),
    variants=(
        (1, 9100501, 9000601),
        (2, 9100502, 9000602),
        (3, 9100503, 9000603),
        (4, 9100504, 9000604),
        (5, 9100505, 9000605),
    ),
    time=10,
)
# 卷卷蛋饼
HomeCooking_1006 = HomeCooking(
    id=1006,
    name='HomeCooking_1006',
    cn='卷卷蛋饼',
    en='',
    jp='卵くるくる巻き',
    materials=(
        Material(amount=6, items=(1400101, 1400102, 1400103, 1400104, 1400105)),
        Material(amount=1, items=(353006,), quality=False),
        Material(amount=1, items=(308009,), quality=False),
    ),
    variants=(
        (1, 9100601, 9000701),
        (2, 9100602, 9000702),
        (3, 9100603, 9000703),
        (4, 9100604, 9000704),
        (5, 9100605, 9000705),
    ),
    time=20,
)
# 奶香薯泥
HomeCooking_1007 = HomeCooking(
    id=1007,
    name='HomeCooking_1007',
    cn='奶香薯泥',
    en='',
    jp='クリーミーポテト',
    materials=(
        Material(amount=4, items=(1400201, 1400202, 1400203, 1400204, 1400205)),
        Material(amount=2, items=(308010,), quality=False),
    ),
    variants=(
        (1, 9100701, 9001001),
        (2, 9100702, 9001002),
        (3, 9100703, 9001003),
        (4, 9100704, 9001004),
        (5, 9100705, 9001005),
    ),
    time=20,
)
# 红茄汁
HomeCooking_1008 = HomeCooking(
    id=1008,
    name='HomeCooking_1008',
    cn='红茄汁',
    en='',
    jp='潤いトマトジュース',
    materials=(
        Material(amount=2, items=(1400401, 1400402, 1400403, 1400404, 1400405)),
        Material(amount=2, items=(1400301, 1400302, 1400303, 1400304, 1400305)),
        Material(amount=1, items=(360004,), quality=False),
    ),
    variants=(
        (1, 9100801, 9001101),
        (2, 9100802, 9001102),
        (3, 9100803, 9001103),
        (4, 9100804, 9001104),
        (5, 9100805, 9001105),
    ),
    time=40,
)
# 茄红肉丸
HomeCooking_1009 = HomeCooking(
    id=1009,
    name='HomeCooking_1009',
    cn='茄红肉丸',
    en='',
    jp='トマトミートボール',
    materials=(
        Material(amount=2, items=(1400401, 1400402, 1400403, 1400404, 1400405)),
        Material(amount=4, items=(400601, 400602, 400603, 400604, 400605)),
        Material(amount=2, items=(353006,), quality=False),
        Material(amount=5, items=(308000,), quality=False),
    ),
    variants=(
        (1, 9100901, 9001201),
        (2, 9100902, 9001202),
        (3, 9100903, 9001203),
        (4, 9100904, 9001204),
        (5, 9100905, 9001205),
    ),
    time=40,
)
# 暖洋洋炖菜
HomeCooking_1010 = HomeCooking(
    id=1010,
    name='HomeCooking_1010',
    cn='暖洋洋炖菜',
    en='',
    jp='ポカポカポトフ',
    materials=(
        Material(amount=2, items=(1400501, 1400502, 1400503, 1400504, 1400505)),
        Material(amount=4, items=(1400401, 1400402, 1400403, 1400404, 1400405)),
        Material(amount=2, items=(1400301, 1400302, 1400303, 1400304, 1400305)),
        Material(amount=2, items=(400601, 400602, 400603, 400604, 400605)),
    ),
    variants=(
        (1, 9101001, 9001401),
        (2, 9101002, 9001402),
        (3, 9101003, 9001403),
        (4, 9101004, 9001404),
        (5, 9101005, 9001405),
    ),
    time=80,
)
# 红烩肉排
HomeCooking_1011 = HomeCooking(
    id=1011,
    name='HomeCooking_1011',
    cn='红烩肉排',
    en='',
    jp='トマトと肉のシチュー',
    materials=(
        Material(amount=2, items=(1400401, 1400402, 1400403, 1400404, 1400405)),
        Material(amount=2, items=(308000,), quality=False),
    ),
    variants=(
        (1, 9101101, 9001501),
        (2, 9101102, 9001502),
        (3, 9101103, 9001503),
        (4, 9101104, 9001504),
        (5, 9101105, 9001505),
    ),
    time=20,
)
# 新月炖肉
HomeCooking_1012 = HomeCooking(
    id=1012,
    name='HomeCooking_1012',
    cn='新月炖肉',
    en='',
    jp='シンゲツイモの煮込み',
    materials=(
        Material(amount=4, items=(1400201, 1400202, 1400203, 1400204, 1400205)),
        Material(amount=2, items=(308000,), quality=False),
    ),
    variants=(
        (1, 9101201, 9001601),
        (2, 9101202, 9001602),
        (3, 9101203, 9001603),
        (4, 9101204, 9001604),
        (5, 9101205, 9001605),
    ),
    time=20,
)
# 狼牙月薯
HomeCooking_1013 = HomeCooking(
    id=1013,
    name='HomeCooking_1013',
    cn='狼牙月薯',
    en='',
    jp='ウルフリット',
    materials=(
        Material(amount=2, items=(1400301, 1400302, 1400303, 1400304, 1400305)),
        Material(amount=4, items=(400201, 400202, 400203, 400204, 400205)),
    ),
    variants=(
        (1, 9101301, 9001701),
        (2, 9101302, 9001702),
        (3, 9101303, 9001703),
        (4, 9101304, 9001704),
        (5, 9101305, 9001705),
    ),
    time=20,
)
# 夏露露风味烤串
HomeCooking_1014 = HomeCooking(
    id=1014,
    name='HomeCooking_1014',
    cn='夏露露风味烤串',
    en='',
    jp='シャルル流串焼き',
    materials=(
        Material(amount=2, items=(1400301, 1400302, 1400303, 1400304, 1400305)),
        Material(amount=1, items=(360005,), quality=False),
        Material(amount=2, items=(308000,), quality=False),
    ),
    variants=(
        (1, 9101401, 9001801),
        (2, 9101402, 9001802),
        (3, 9101403, 9001803),
        (4, 9101404, 9001804),
        (5, 9101405, 9001805),
    ),
    time=20,
)
# 甘味酱菜
HomeCooking_1015 = HomeCooking(
    id=1015,
    name='HomeCooking_1015',
    cn='甘味酱菜',
    en='',
    jp='蜜漬けピクルス',
    materials=(
        Material(amount=6, items=(400401, 400402, 400403, 400404, 400405)),
        Material(amount=1, items=(360004,), quality=False),
    ),
    variants=(
        (1, 9101501, 9002101),
        (2, 9101502, 9002102),
        (3, 9101503, 9002103),
        (4, 9101504, 9002104),
        (5, 9101505, 9002105),
    ),
    time=10,
)
# 浓郁茄汁烩面
HomeCooking_1016 = HomeCooking(
    id=1016,
    name='HomeCooking_1016',
    cn='浓郁茄汁烩面',
    en='',
    jp='濃厚トマトパスタ',
    materials=(
        Material(amount=2, items=(1400401, 1400402, 1400403, 1400404, 1400405)),
        Material(amount=6, items=(1400101, 1400102, 1400103, 1400104, 1400105)),
        Material(amount=1, items=(314003,), quality=False),
        Material(amount=1, items=(308010,), quality=False),
    ),
    variants=(
        (1, 9101601, 9002401),
        (2, 9101602, 9002402),
        (3, 9101603, 9002403),
        (4, 9101604, 9002404),
        (5, 9101605, 9002405),
    ),
    time=40,
)
# 红萝排骨汤
HomeCooking_1017 = HomeCooking(
    id=1017,
    name='HomeCooking_1017',
    cn='红萝排骨汤',
    en='',
    jp='紅あまコンソメスープ',
    materials=(
        Material(amount=4, items=(400401, 400402, 400403, 400404, 400405)),
        Material(amount=1, items=(308010,), quality=False),
        Material(amount=2, items=(308000,), quality=False),
    ),
    variants=(
        (1, 9101701, 9002501),
        (2, 9101702, 9002502),
        (3, 9101703, 9002503),
        (4, 9101704, 9002504),
        (5, 9101705, 9002505),
    ),
    time=10,
)
# 金麦腿扒千层
HomeCooking_1018 = HomeCooking(
    id=1018,
    name='HomeCooking_1018',
    cn='金麦腿扒千层',
    en='',
    jp='金麦とハムのサンド',
    materials=(
        Material(amount=4, items=(1400601, 1400602, 1400603, 1400604, 1400605)),
        Material(amount=6, items=(1400101, 1400102, 1400103, 1400104, 1400105)),
        Material(amount=4, items=(1400201, 1400202, 1400203, 1400204, 1400205)),
        Material(amount=1, items=(308000,), quality=False),
    ),
    variants=(
        (1, 9101801, 9002601),
        (2, 9101802, 9002602),
        (3, 9101803, 9002603),
        (4, 9101804, 9002604),
        (5, 9101805, 9002605),
    ),
    time=80,
)
# 蛋烧满味
HomeCooking_1019 = HomeCooking(
    id=1019,
    name='HomeCooking_1019',
    cn='蛋烧满味',
    en='',
    jp='たっぷり卵トースト',
    materials=(
        Material(amount=2, items=(1400101, 1400102, 1400103, 1400104, 1400105)),
        Material(amount=6, items=(400501, 400502, 400503, 400504, 400505)),
        Material(amount=2, items=(308009,), quality=False),
        Material(amount=1, items=(314003,), quality=False),
    ),
    variants=(
        (1, 9101901, 9002701),
        (2, 9101902, 9002702),
        (3, 9101903, 9002703),
        (4, 9101904, 9002704),
        (5, 9101905, 9002705),
    ),
    time=20,
)
# 清爽沙拉
HomeCooking_1020 = HomeCooking(
    id=1020,
    name='HomeCooking_1020',
    cn='清爽沙拉',
    en='',
    jp='さっぱりリーフサラダ',
    materials=(
        Material(amount=6, items=(400601, 400602, 400603, 400604, 400605)),
        Material(amount=1, items=(360004,), quality=False),
    ),
    variants=(
        (1, 9102401, 9003001),
        (2, 9102402, 9003002),
        (3, 9102403, 9003003),
        (4, 9102404, 9003004),
        (5, 9102405, 9003005),
    ),
    time=10,
)
# 风拂麦田
HomeCooking_1021 = HomeCooking(
    id=1021,
    name='HomeCooking_1021',
    cn='风拂麦田',
    en='',
    jp='ウィンドフィールパイ',
    materials=(
        Material(amount=4, items=(400601, 400602, 400603, 400604, 400605)),
        Material(amount=6, items=(1400501, 1400502, 1400503, 1400504, 1400505)),
        Material(amount=2, items=(308000,), quality=False),
    ),
    variants=(
        (1, 9102501, 9003101),
        (2, 9102502, 9003102),
        (3, 9102503, 9003103),
        (4, 9102504, 9003104),
        (5, 9102505, 9003105),
    ),
    time=20,
)
# 丰获恩典
HomeCooking_1022 = HomeCooking(
    id=1022,
    name='HomeCooking_1022',
    cn='丰获恩典',
    en='',
    jp='ハーベストグリル',
    materials=(
        Material(amount=2, items=(1400401, 1400402, 1400403, 1400404, 1400405)),
        Material(amount=4, items=(400601, 400602, 400603, 400604, 400605)),
        Material(amount=4, items=(1400101, 1400102, 1400103, 1400104, 1400105)),
        Material(amount=2, items=(308003,), quality=False),
    ),
    variants=(
        (1, 9102601, 9003201),
        (2, 9102602, 9003202),
        (3, 9102603, 9003203),
        (4, 9102604, 9003204),
        (5, 9102605, 9003205),
    ),
    time=40,
)
# 南瓜杰克蛋糕
HomeCooking_1023 = HomeCooking(
    id=1023,
    name='HomeCooking_1023',
    cn='南瓜杰克蛋糕',
    en='',
    jp='カボチャ霊のケーキ',
    materials=(
        Material(amount=2, items=(1400101, 1400102, 1400103, 1400104, 1400105)),
        Material(amount=2, items=(1400501, 1400502, 1400503, 1400504, 1400505)),
        Material(amount=2, items=(400901, 400902, 400903, 400904, 400905)),
        Material(amount=1, items=(308009,), quality=False),
    ),
    variants=(
        (1, 9102701, 9003301),
        (2, 9102702, 9003302),
        (3, 9102703, 9003303),
        (4, 9102704, 9003304),
        (5, 9102705, 9003305),
    ),
    time=40,
)
# 浮浮云朵糖
HomeCooking_1024 = HomeCooking(
    id=1024,
    name='HomeCooking_1024',
    cn='浮浮云朵糖',
    en='',
    jp='クロディキャンディ',
    materials=(
        Material(amount=2, items=(400801, 400802, 400803, 400804, 400805)),
        Material(amount=1, items=(360004,), quality=False),
    ),
    variants=(
        (1, 9102801, 9003401),
        (2, 9102802, 9003402),
        (3, 9102803, 9003403),
        (4, 9102804, 9003404),
        (5, 9102805, 9003405),
    ),
    time=10,
)
# 秋日田园派
HomeCooking_1025 = HomeCooking(
    id=1025,
    name='HomeCooking_1025',
    cn='秋日田园派',
    en='',
    jp='ハニーハーベスト',
    materials=(
        Material(amount=2, items=(400901, 400902, 400903, 400904, 400905)),
        Material(amount=6, items=(1400101, 1400102, 1400103, 1400104, 1400105)),
        Material(amount=1, items=(360004,), quality=False),
    ),
    variants=(
        (1, 9102901, 9003501),
        (2, 9102902, 9003502),
        (3, 9102903, 9003503),
        (4, 9102904, 9003504),
        (5, 9102905, 9003505),
    ),
    time=20,
)
# 圆滚滚南瓜包
HomeCooking_1026 = HomeCooking(
    id=1026,
    name='HomeCooking_1026',
    cn='圆滚滚南瓜包',
    en='',
    jp='うっとりカボチャパン',
    materials=(
        Material(amount=2, items=(400901, 400902, 400903, 400904, 400905)),
        Material(amount=4, items=(1400501, 1400502, 1400503, 1400504, 1400505)),
        Material(amount=1, items=(308010,), quality=False),
        Material(amount=2, items=(308000,), quality=False),
    ),
    variants=(
        (1, 9103001, 9003601),
        (2, 9103002, 9003602),
        (3, 9103003, 9003603),
        (4, 9103004, 9003604),
        (5, 9103005, 9003605),
    ),
    time=20,
)
# 双色派派糖
HomeCooking_1027 = HomeCooking(
    id=1027,
    name='HomeCooking_1027',
    cn='双色派派糖',
    en='',
    jp='二色のペペアメ',
    materials=(
        Material(amount=2, items=(400901, 400902, 400903, 400904, 400905)),
        Material(amount=2, items=(400801, 400802, 400803, 400804, 400805)),
        Material(amount=2, items=(401001, 401002, 401003, 401004, 401005)),
        Material(amount=1, items=(360004,), quality=False),
    ),
    variants=(
        (1, 9103101, 9003901),
        (2, 9103102, 9003902),
        (3, 9103103, 9003903),
        (4, 9103104, 9003904),
        (5, 9103105, 9003905),
    ),
    time=10,
)
# 金麦面粉
HomeCooking_1028 = HomeCooking(
    id=1028,
    name='HomeCooking_1028',
    cn='金麦面粉',
    en='',
    jp='金麦粉',
    materials=(Material(amount=3, items=(400101, 400102, 400103, 400104, 400105)),),
    variants=(
        (1, 400101, 1400101),
        (2, 400102, 1400102),
        (3, 400103, 1400103),
        (4, 400104, 1400104),
        (5, 400105, 1400105),
    ),
    time=3,
)
# 新月薯泥
HomeCooking_1029 = HomeCooking(
    id=1029,
    name='HomeCooking_1029',
    cn='新月薯泥',
    en='',
    jp='イモペースト',
    materials=(Material(amount=3, items=(400201, 400202, 400203, 400204, 400205)),),
    variants=(
        (1, 400201, 1400201),
        (2, 400202, 1400202),
        (3, 400203, 1400203),
        (4, 400204, 1400204),
        (5, 400205, 1400205),
    ),
    time=3,
)
# 狼椒粉
HomeCooking_1030 = HomeCooking(
    id=1030,
    name='HomeCooking_1030',
    cn='狼椒粉',
    en='',
    jp='レッチルフの粉',
    materials=(Material(amount=3, items=(400701, 400702, 400703, 400704, 400705)),),
    variants=(
        (1, 400301, 1400301),
        (2, 400302, 1400302),
        (3, 400303, 1400303),
        (4, 400304, 1400304),
        (5, 400305, 1400305),
    ),
    time=3,
)
# 红茄酱
HomeCooking_1031 = HomeCooking(
    id=1031,
    name='HomeCooking_1031',
    cn='红茄酱',
    en='',
    jp='潤いトマトソース',
    materials=(Material(amount=3, items=(400501, 400502, 400503, 400504, 400505)),),
    variants=(
        (1, 400401, 1400401),
        (2, 400402, 1400402),
        (3, 400403, 1400403),
        (4, 400404, 1400404),
        (5, 400405, 1400405),
    ),
    time=3,
)
# 玉米粉
HomeCooking_1032 = HomeCooking(
    id=1032,
    name='HomeCooking_1032',
    cn='玉米粉',
    en='',
    jp='コーンミール',
    materials=(Material(amount=3, items=(400301, 400302, 400303, 400304, 400305)),),
    variants=(
        (1, 400501, 1400501),
        (2, 400502, 1400502),
        (3, 400503, 1400503),
        (4, 400504, 1400504),
        (5, 400505, 1400505),
    ),
    time=3,
)
# 派派粉
HomeCooking_1033 = HomeCooking(
    id=1033,
    name='HomeCooking_1033',
    cn='派派粉',
    en='',
    jp='ペペパウダー',
    materials=(Material(amount=3, items=(401001, 401002, 401003, 401004, 401005)),),
    variants=(
        (1, 400601, 1400601),
        (2, 400602, 1400602),
        (3, 400603, 1400603),
        (4, 400604, 1400604),
        (5, 400605, 1400605),
    ),
    time=3,
)
# 友爱团子
HomeCooking_1034 = HomeCooking(
    id=1034,
    name='HomeCooking_1034',
    cn='友爱团子',
    en='',
    jp='友愛団子',
    materials=(
        Material(amount=4, items=(400101, 400102, 400103, 400104, 400105)),
        Material(amount=1, items=(308010,), quality=False),
    ),
    variants=(
        (1, 9103201, 9006301),
        (2, 9103202, 9006302),
        (3, 9103203, 9006303),
        (4, 9103204, 9006304),
        (5, 9103205, 9006305),
    ),
    time=10,
)
# 幸运甜糕
HomeCooking_1035 = HomeCooking(
    id=1035,
    name='HomeCooking_1035',
    cn='幸运甜糕',
    en='',
    jp='幸運の蒸しパン',
    materials=(
        Material(amount=6, items=(1400501, 1400502, 1400503, 1400504, 1400505)),
        Material(amount=2, items=(400601, 400602, 400603, 400604, 400605)),
        Material(amount=1, items=(360004,), quality=False),
    ),
    variants=(
        (1, 9103301, 9006401),
        (2, 9103302, 9006402),
        (3, 9103303, 9006403),
        (4, 9103304, 9006404),
        (5, 9103305, 9006405),
    ),
    time=20,
)
# 璐璐卡爱心药膳(改)
HomeCooking_1036 = HomeCooking(
    id=1036,
    name='HomeCooking_1036',
    cn='璐璐卡爱心药膳(改)',
    en='',
    jp='ルルカの真心薬膳（改）',
    materials=(Material(amount=3, items=(306002,), quality=False), Material(amount=3, items=(306004,), quality=False)),
    variants=((0, 9102101, 9004001),),
    time=0,
)
# 璐璐卡营养餐
HomeCooking_1037 = HomeCooking(
    id=1037,
    name='HomeCooking_1037',
    cn='璐璐卡营养餐',
    en='',
    jp='ルルカの特製料理',
    materials=(
        Material(amount=2, items=(400401, 400402, 400403, 400404, 400405)),
        Material(amount=1, items=(308000,), quality=False),
        Material(amount=3, items=(306000,), quality=False),
    ),
    variants=(
        (1, 9102201, 9004101),
        (2, 9102202, 9004102),
        (3, 9102203, 9004103),
        (4, 9102204, 9004104),
        (5, 9102205, 9004105),
    ),
    time=10,
)
# 星临者素肉丸
HomeCooking_1038 = HomeCooking(
    id=1038,
    name='HomeCooking_1038',
    cn='星临者素肉丸',
    en='',
    jp='星臨者の野菜肉団子',
    materials=(
        Material(amount=1, items=(400201, 400202, 400203, 400204, 400205)),
        Material(amount=1, items=(400501, 400502, 400503, 400504, 400505)),
        Material(amount=1, items=(400701, 400702, 400703, 400704, 400705)),
    ),
    variants=(
        (1, 9102301, 9004201),
        (2, 9102302, 9004202),
        (3, 9102303, 9004203),
        (4, 9102304, 9004204),
        (5, 9102305, 9004205),
    ),
    time=10,
)
# 红茄蜜
HomeCooking_1039 = HomeCooking(
    id=1039,
    name='HomeCooking_1039',
    cn='红茄蜜',
    en='',
    jp='蜜焼き潤いトマト',
    materials=(
        Material(amount=2, items=(400501, 400502, 400503, 400504, 400505)),
        Material(amount=1, items=(360005,), quality=False),
    ),
    variants=(
        (1, 9103401, 9004301),
        (2, 9103402, 9004302),
        (3, 9103403, 9004303),
        (4, 9103404, 9004304),
        (5, 9103405, 9004305),
    ),
    time=10,
)
# 金红蜜语
HomeCooking_1040 = HomeCooking(
    id=1040,
    name='HomeCooking_1040',
    cn='金红蜜语',
    en='',
    jp='金紅のスウィーティ',
    materials=(
        Material(amount=10, items=(306000,), quality=False),
        Material(amount=1, items=(314001,), quality=False),
        Material(amount=1, items=(360005,), quality=False),
    ),
    variants=((0, 9103501, 9004501),),
    time=0,
)
# 汁汁炖肉
HomeCooking_1041 = HomeCooking(
    id=1041,
    name='HomeCooking_1041',
    cn='汁汁炖肉',
    en='',
    jp='ホロホロ肉煮込み',
    materials=(
        Material(amount=2, items=(1400301, 1400302, 1400303, 1400304, 1400305)),
        Material(amount=2, items=(308000,), quality=False),
        Material(amount=1, items=(314003,), quality=False),
    ),
    variants=(
        (1, 9103601, 9004601),
        (2, 9103602, 9004602),
        (3, 9103603, 9004603),
        (4, 9103604, 9004604),
        (5, 9103605, 9004605),
    ),
    time=20,
)
# 飞燕舒芙蕾
HomeCooking_1042 = HomeCooking(
    id=1042,
    name='HomeCooking_1042',
    cn='飞燕舒芙蕾',
    en='',
    jp='スイフトスフレ',
    materials=(
        Material(amount=2, items=(314003,), quality=False),
        Material(amount=2, items=(308009,), quality=False),
        Material(amount=1, items=(308010,), quality=False),
    ),
    variants=((0, 9103701, 9004801),),
    time=0,
)
# 派派酥
HomeCooking_1043 = HomeCooking(
    id=1043,
    name='HomeCooking_1043',
    cn='派派酥',
    en='',
    jp='ペペパイ',
    materials=(
        Material(amount=6, items=(401001, 401002, 401003, 401004, 401005)),
        Material(amount=6, items=(1400101, 1400102, 1400103, 1400104, 1400105)),
        Material(amount=1, items=(360004,), quality=False),
    ),
    variants=(
        (1, 9103801, 9004901),
        (2, 9103802, 9004902),
        (3, 9103803, 9004903),
        (4, 9103804, 9004904),
        (5, 9103805, 9004905),
    ),
    time=20,
)
# 珍珠薯泥
HomeCooking_1044 = HomeCooking(
    id=1044,
    name='HomeCooking_1044',
    cn='珍珠薯泥',
    en='',
    jp='真珠ポテトピュレ',
    materials=(
        Material(amount=6, items=(1400501, 1400502, 1400503, 1400504, 1400505)),
        Material(amount=6, items=(1400201, 1400202, 1400203, 1400204, 1400205)),
        Material(amount=1, items=(308010,), quality=False),
    ),
    variants=(
        (1, 9103901, 9005101),
        (2, 9103902, 9005102),
        (3, 9103903, 9005103),
        (4, 9103904, 9005104),
        (5, 9103905, 9005105),
    ),
    time=40,
)
# 跑得快
HomeCooking_1045 = HomeCooking(
    id=1045,
    name='HomeCooking_1045',
    cn='跑得快',
    en='',
    jp='俊足焼き',
    materials=(
        Material(amount=2, items=(1400301, 1400302, 1400303, 1400304, 1400305)),
        Material(amount=2, items=(308003,), quality=False),
        Material(amount=1, items=(360005,), quality=False),
    ),
    variants=(
        (1, 9104001, 9005301),
        (2, 9104002, 9005302),
        (3, 9104003, 9005303),
        (4, 9104004, 9005304),
        (5, 9104005, 9005305),
    ),
    time=20,
)
# 蜜汁新月薯
HomeCooking_1046 = HomeCooking(
    id=1046,
    name='HomeCooking_1046',
    cn='蜜汁新月薯',
    en='',
    jp='蜜がけシンゲツイモ',
    materials=(
        Material(amount=4, items=(400201, 400202, 400203, 400204, 400205)),
        Material(amount=1, items=(360005,), quality=False),
    ),
    variants=(
        (1, 9104101, 9005501),
        (2, 9104102, 9005502),
        (3, 9104103, 9005503),
        (4, 9104104, 9005504),
        (5, 9104105, 9005505),
    ),
    time=10,
)
# 三花露
HomeCooking_1047 = HomeCooking(
    id=1047,
    name='HomeCooking_1047',
    cn='三花露',
    en='',
    jp='スリーフラワーデュー',
    materials=(
        Material(amount=3, items=(314001,), quality=False),
        Material(amount=3, items=(314002,), quality=False),
        Material(amount=3, items=(314003,), quality=False),
        Material(amount=3, items=(360005,), quality=False),
    ),
    variants=((0, 9104201, 9005601),),
    time=0,
)
# 火辣辣辣红果
HomeCooking_1048 = HomeCooking(
    id=1048,
    name='HomeCooking_1048',
    cn='火辣辣辣红果',
    en='',
    jp='超激辛エイプル',
    materials=(
        Material(amount=2, items=(400701, 400702, 400703, 400704, 400705)),
        Material(amount=2, items=(1400301, 1400302, 1400303, 1400304, 1400305)),
        Material(amount=2, items=(306000,), quality=False),
        Material(amount=1, items=(360005,), quality=False),
    ),
    variants=(
        (1, 9104301, 9005801),
        (2, 9104302, 9005802),
        (3, 9104303, 9005803),
        (4, 9104304, 9005804),
        (5, 9104305, 9005805),
    ),
    time=20,
)
# 谷仓满溢
HomeCooking_1049 = HomeCooking(
    id=1049,
    name='HomeCooking_1049',
    cn='谷仓满溢',
    en='',
    jp='豊作の悦び',
    materials=(
        Material(amount=4, items=(400101, 400102, 400103, 400104, 400105)),
        Material(amount=4, items=(400301, 400302, 400303, 400304, 400305)),
        Material(amount=4, items=(400201, 400202, 400203, 400204, 400205)),
        Material(amount=2, items=(400901, 400902, 400903, 400904, 400905)),
    ),
    variants=(
        (1, 9104401, 9006001),
        (2, 9104402, 9006002),
        (3, 9104403, 9006003),
        (4, 9104404, 9006004),
        (5, 9104405, 9006005),
    ),
    time=20,
)
# 滋滋盐焗肉
HomeCooking_1050 = HomeCooking(
    id=1050,
    name='HomeCooking_1050',
    cn='滋滋盐焗肉',
    en='',
    jp='ジュージュー塩焼き肉',
    materials=(Material(amount=1, items=(353006,), quality=False), Material(amount=10, items=(308000,), quality=False)),
    variants=((0, 9104501, 9006201),),
    time=0,
)
# 小份波波饼
HomeCooking_1051 = HomeCooking(
    id=1051,
    name='HomeCooking_1051',
    cn='小份波波饼',
    en='',
    jp='ポポクッキー（小）',
    materials=(Material(amount=4, items=(400101, 400102, 400103, 400104, 400105)),),
    variants=(
        (1, 9102001, 9002901),
        (2, 9102002, 9002902),
        (3, 9102003, 9002903),
        (4, 9102004, 9002904),
        (5, 9102005, 9002905),
    ),
    time=10,
)
# 隔夜金麦
HomeCooking_1054 = HomeCooking(
    id=1054,
    name='HomeCooking_1054',
    cn='隔夜金麦',
    en='',
    jp='宵越しの金麦',
    materials=(
        Material(amount=4, items=(400101, 400102, 400103, 400104, 400105)),
        Material(amount=1, items=(1400601, 1400602, 1400603, 1400604, 1400605)),
        Material(amount=2, items=(308010,), quality=False),
    ),
    variants=(
        (1, 9104601, 9005701),
        (2, 9104602, 9005702),
        (3, 9104603, 9005703),
        (4, 9104604, 9005704),
        (5, 9104605, 9005705),
    ),
    time=20,
)
# 红茄烘蛋
HomeCooking_1055 = HomeCooking(
    id=1055,
    name='HomeCooking_1055',
    cn='红茄烘蛋',
    en='',
    jp='潤いトマトのオムレツ',
    materials=(
        Material(amount=1, items=(1400401, 1400402, 1400403, 1400404, 1400405)),
        Material(amount=1, items=(1400601, 1400602, 1400603, 1400604, 1400605)),
        Material(amount=1, items=(353006,), quality=False),
        Material(amount=1, items=(308009,), quality=False),
    ),
    variants=(
        (1, 9104901, 9006701),
        (2, 9104902, 9006702),
        (3, 9104903, 9006703),
        (4, 9104904, 9006704),
        (5, 9104905, 9006705),
    ),
    time=40,
)
# 蜂蜜松饼
HomeCooking_1062 = HomeCooking(
    id=1062,
    name='HomeCooking_1062',
    cn='蜂蜜松饼',
    en='',
    jp='ハチミツパンケーキ',
    materials=(
        Material(amount=5, items=(1400101, 1400102, 1400103, 1400104, 1400105)),
        Material(amount=2, items=(360005,), quality=False),
        Material(amount=2, items=(308009,), quality=False),
        Material(amount=1, items=(308010,), quality=False),
    ),
    variants=(
        (1, 9105601, 9007401),
        (2, 9105602, 9007402),
        (3, 9105603, 9007403),
        (4, 9105604, 9007404),
        (5, 9105605, 9007405),
    ),
    time=20,
)
# 金麦奶早餐
HomeCooking_1063 = HomeCooking(
    id=1063,
    name='HomeCooking_1063',
    cn='金麦奶早餐',
    en='',
    jp='金麦ミルクの朝食',
    materials=(
        Material(amount=2, items=(400101, 400102, 400103, 400104, 400105)),
        Material(amount=1, items=(1400201, 1400202, 1400203, 1400204, 1400205)),
        Material(amount=2, items=(360004,), quality=False),
        Material(amount=2, items=(308010,), quality=False),
    ),
    variants=(
        (1, 9105701, 9007501),
        (2, 9105702, 9007502),
        (3, 9105703, 9007503),
        (4, 9105704, 9007504),
        (5, 9105705, 9007505),
    ),
    time=20,
)
