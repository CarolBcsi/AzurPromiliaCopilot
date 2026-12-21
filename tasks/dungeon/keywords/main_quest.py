from .classes import MainQuestChapter, MainQuestStage, MainQuestStar

# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.keyword_extract --data <AzurPromiliaData projection> ```
# Data: client 1.0.1, resources 2868078.35614636.35614636.35614636.35614636
# Data: ja-JP texts from client jp-android-1.0.0, resources 3538220.35381905.3538220.35381905

# 萨满手札
MainQuestChapter_1 = MainQuestChapter(
    id=1,
    name='MainQuestChapter_1',
    cn='萨满手札',
    en='',
    jp='シャーマンの手記',
    label='Chp.Ⅰ',
    sort=1,
    stages=(1, 2, 3, 4, 5, 6, 7, 8),
    unlock='2004#1',
)
# 祖赞卡神话
MainQuestChapter_2 = MainQuestChapter(
    id=2,
    name='MainQuestChapter_2',
    cn='祖赞卡神话',
    en='',
    jp='ソザンカ神話',
    label='Chp.Ⅱ',
    sort=2,
    stages=(9, 10, 11, 12, 13, 14, 15),
    unlock='2004#16',
)
# 狼神传说
MainQuestChapter_3 = MainQuestChapter(
    id=3,
    name='MainQuestChapter_3',
    cn='狼神传说',
    en='',
    jp='大狼伝説',
    label='Chp.Ⅲ',
    sort=3,
    stages=(16, 17, 18, 19, 20, 21, 22),
    unlock='2004#16',
)
# 狂风将至
MainQuestChapter_4 = MainQuestChapter(
    id=4,
    name='MainQuestChapter_4',
    cn='狂风将至',
    en='',
    jp='狂風来たりて',
    label='Chp.Ⅳ',
    sort=4,
    stages=(23, 24, 25, 26, 27, 28, 29, 30, 31, 32),
    unlock='2004#30',
)
# 1-1 离故土
MainQuestStage_1 = MainQuestStage(
    id=1,
    name='MainQuestStage_1',
    cn='离故土',
    en='',
    jp='故郷を離れて',
    code='1-1',
    chapter=1,
    sort=1,
    level=10,
    stamina=30,
    dungeon_id=3590,
    unlock='2004#1',
    enemy_elements=(4, 5),
    stars=(
        MainQuestStar(condition='3006#99999', text='完成委托', reward=(('common_item', 1531001, 1),)),
        MainQuestStar(condition='60010#0#1', text='未有角色处于倒地状态', reward=(('common_item', 1531002, 1),)),
        MainQuestStar(condition='3006#90', text='90秒内完成挑战', reward=(('currency', 1, 50),)),
    ),
)
# 1-2 寻生机
MainQuestStage_2 = MainQuestStage(
    id=2,
    name='MainQuestStage_2',
    cn='寻生机',
    en='',
    jp='生きる道を求めて',
    code='1-2',
    chapter=1,
    sort=2,
    level=15,
    stamina=30,
    dungeon_id=3780,
    unlock='13044#1#1',
    enemy_elements=(1, 3, 6),
    stars=(
        MainQuestStar(condition='3006#99999', text='完成委托', reward=(('common_item', 1531003, 1),)),
        MainQuestStar(condition='60010#0#1', text='未有角色处于倒地状态', reward=(('common_item', 1531004, 1),)),
        MainQuestStar(condition='3006#90', text='90秒内完成挑战', reward=(('currency', 1, 50),)),
    ),
)
# 1-3 涉万里
MainQuestStage_3 = MainQuestStage(
    id=3,
    name='MainQuestStage_3',
    cn='涉万里',
    en='',
    jp='万里を越えて',
    code='1-3',
    chapter=1,
    sort=3,
    level=20,
    stamina=30,
    dungeon_id=3890,
    unlock='13044#2#1',
    enemy_elements=(3, 4),
    stars=(
        MainQuestStar(condition='3006#99999', text='完成委托', reward=(('common_item', 1531005, 1),)),
        MainQuestStar(condition='60010#0#1', text='未有角色处于倒地状态', reward=(('common_item', 1531006, 1),)),
        MainQuestStar(condition='3006#90', text='90秒内完成挑战', reward=(('currency', 1, 50),)),
    ),
)
# 1-4 居陌谷
MainQuestStage_4 = MainQuestStage(
    id=4,
    name='MainQuestStage_4',
    cn='居陌谷',
    en='',
    jp='未知の谷',
    code='1-4',
    chapter=1,
    sort=4,
    level=22,
    stamina=30,
    dungeon_id=31340,
    unlock='13044#3#1',
    enemy_elements=(9, 7, 2),
    stars=(
        MainQuestStar(condition='3006#99999', text='完成委托', reward=(('common_item', 1531007, 1),)),
        MainQuestStar(condition='60010#0#1', text='未有角色处于倒地状态', reward=(('common_item', 1531008, 1),)),
        MainQuestStar(condition='3006#90', text='90秒内完成挑战', reward=(('currency', 1, 50),)),
    ),
)
# 1-5 衍子民
MainQuestStage_5 = MainQuestStage(
    id=5,
    name='MainQuestStage_5',
    cn='衍子民',
    en='',
    jp='民の繁栄',
    code='1-5',
    chapter=1,
    sort=5,
    level=24,
    stamina=30,
    dungeon_id=3800,
    unlock='13044#4#1',
    enemy_elements=(2, 7, 6),
    stars=(
        MainQuestStar(condition='3006#99999', text='完成委托', reward=(('common_item', 1531009, 1),)),
        MainQuestStar(condition='60010#0#1', text='未有角色处于倒地状态', reward=(('common_item', 1531001, 1),)),
        MainQuestStar(condition='3006#90', text='90秒内完成挑战', reward=(('currency', 1, 50),)),
    ),
)
# 1-6 御灾陨
MainQuestStage_6 = MainQuestStage(
    id=6,
    name='MainQuestStage_6',
    cn='御灾陨',
    en='',
    jp='災厄降臨',
    code='1-6',
    chapter=1,
    sort=6,
    level=26,
    stamina=30,
    dungeon_id=3900,
    unlock='13044#5#1',
    enemy_elements=(9,),
    stars=(
        MainQuestStar(condition='3006#99999', text='完成委托', reward=(('common_item', 1531002, 1),)),
        MainQuestStar(condition='60010#0#1', text='未有角色处于倒地状态', reward=(('common_item', 1531003, 1),)),
        MainQuestStar(condition='3006#90', text='90秒内完成挑战', reward=(('currency', 1, 50),)),
    ),
)
# 1-7 惘百约
MainQuestStage_7 = MainQuestStage(
    id=7,
    name='MainQuestStage_7',
    cn='惘百约',
    en='',
    jp='百朔の迷い',
    code='1-7',
    chapter=1,
    sort=7,
    level=28,
    stamina=30,
    dungeon_id=3600,
    unlock='13044#6#1',
    enemy_elements=(7, 3, 1, 2),
    stars=(
        MainQuestStar(condition='3006#99999', text='完成委托', reward=(('common_item', 1531004, 1),)),
        MainQuestStar(condition='60010#0#1', text='未有角色处于倒地状态', reward=(('common_item', 1531005, 1),)),
        MainQuestStar(condition='3006#90', text='90秒内完成挑战', reward=(('currency', 1, 50),)),
    ),
)
# 1-8 逢星临
MainQuestStage_8 = MainQuestStage(
    id=8,
    name='MainQuestStage_8',
    cn='逢星临',
    en='',
    jp='星の導き',
    code='1-8',
    chapter=1,
    sort=8,
    level=30,
    stamina=30,
    dungeon_id=3690,
    unlock='13044#7#1',
    enemy_elements=(9, 2, 8),
    stars=(
        MainQuestStar(condition='3006#99999', text='完成委托', reward=(('common_item', 1531006, 1),)),
        MainQuestStar(condition='60010#0#1', text='未有角色处于倒地状态', reward=(('common_item', 1531007, 1),)),
        MainQuestStar(condition='3006#90', text='90秒内完成挑战', reward=(('currency', 1, 50),)),
    ),
)
# 2-1 天地混沌
MainQuestStage_9 = MainQuestStage(
    id=9,
    name='MainQuestStage_9',
    cn='天地混沌',
    en='',
    jp='天地混沌',
    code='2-1',
    chapter=2,
    sort=1,
    level=30,
    stamina=30,
    dungeon_id=31350,
    unlock='2004#16|13044#8#1',
    enemy_elements=(9, 4),
    stars=(
        MainQuestStar(condition='3006#99999', text='完成委托', reward=(('common_item', 1532001, 1),)),
        MainQuestStar(condition='60010#0#1', text='未有角色处于倒地状态', reward=(('common_item', 1532002, 1),)),
        MainQuestStar(condition='3006#90', text='90秒内完成挑战', reward=(('currency', 1, 50),)),
    ),
)
# 2-2 七灵初生
MainQuestStage_10 = MainQuestStage(
    id=10,
    name='MainQuestStage_10',
    cn='七灵初生',
    en='',
    jp='七霊誕生',
    code='2-2',
    chapter=2,
    sort=2,
    level=32,
    stamina=30,
    dungeon_id=31370,
    unlock='2004#16|13044#9#1',
    enemy_elements=(1, 3, 5),
    stars=(
        MainQuestStar(condition='3006#99999', text='完成委托', reward=(('common_item', 1532003, 1),)),
        MainQuestStar(condition='60010#0#1', text='未有角色处于倒地状态', reward=(('common_item', 1532004, 1),)),
        MainQuestStar(condition='3006#90', text='90秒内完成挑战', reward=(('currency', 1, 50),)),
    ),
)
# 2-3 世界以成
MainQuestStage_11 = MainQuestStage(
    id=11,
    name='MainQuestStage_11',
    cn='世界以成',
    en='',
    jp='世界創成',
    code='2-3',
    chapter=2,
    sort=3,
    level=34,
    stamina=30,
    dungeon_id=3610,
    unlock='2004#16|13044#10#1',
    enemy_elements=(6, 8),
    stars=(
        MainQuestStar(condition='3006#99999', text='完成委托', reward=(('common_item', 1532005, 1),)),
        MainQuestStar(condition='60010#0#1', text='未有角色处于倒地状态', reward=(('common_item', 1532006, 1),)),
        MainQuestStar(condition='3006#90', text='90秒内完成挑战', reward=(('currency', 1, 50),)),
    ),
)
# 2-4 万灵懵懂
MainQuestStage_12 = MainQuestStage(
    id=12,
    name='MainQuestStage_12',
    cn='万灵懵懂',
    en='',
    jp='万霊の黎明',
    code='2-4',
    chapter=2,
    sort=4,
    level=36,
    stamina=30,
    dungeon_id=3720,
    unlock='2004#16|13044#11#1',
    enemy_elements=(4, 3),
    stars=(
        MainQuestStar(condition='3006#99999', text='完成委托', reward=(('common_item', 1532007, 1),)),
        MainQuestStar(condition='60010#0#1', text='未有角色处于倒地状态', reward=(('common_item', 1532008, 1),)),
        MainQuestStar(condition='3006#90', text='90秒内完成挑战', reward=(('currency', 1, 50),)),
    ),
)
# 2-5 灾厄环伺
MainQuestStage_13 = MainQuestStage(
    id=13,
    name='MainQuestStage_13',
    cn='灾厄环伺',
    en='',
    jp='災厄の包囲',
    code='2-5',
    chapter=2,
    sort=5,
    level=38,
    stamina=30,
    dungeon_id=3840,
    unlock='2004#16|13044#12#1',
    enemy_elements=(7, 2),
    stars=(
        MainQuestStar(condition='3006#99999', text='完成委托', reward=(('common_item', 1532009, 1),)),
        MainQuestStar(condition='60010#0#1', text='未有角色处于倒地状态', reward=(('common_item', 1532010, 1),)),
        MainQuestStar(condition='3006#90', text='90秒内完成挑战', reward=(('currency', 1, 50),)),
    ),
)
# 2-6 鏖战求生
MainQuestStage_14 = MainQuestStage(
    id=14,
    name='MainQuestStage_14',
    cn='鏖战求生',
    en='',
    jp='死闘と生存',
    code='2-6',
    chapter=2,
    sort=6,
    level=40,
    stamina=30,
    dungeon_id=31280,
    unlock='2004#16|13044#13#1',
    enemy_elements=(1, 7),
    stars=(
        MainQuestStar(condition='3006#99999', text='完成委托', reward=(('common_item', 1532011, 1),)),
        MainQuestStar(condition='60010#0#1', text='未有角色处于倒地状态', reward=(('common_item', 1532012, 1),)),
        MainQuestStar(condition='3006#90', text='90秒内完成挑战', reward=(('currency', 1, 50),)),
    ),
)
# 2-7 铭继图腾
MainQuestStage_15 = MainQuestStage(
    id=15,
    name='MainQuestStage_15',
    cn='铭继图腾',
    en='',
    jp='受け継がれた誓い',
    code='2-7',
    chapter=2,
    sort=7,
    level=42,
    stamina=30,
    dungeon_id=3640,
    unlock='2004#16|13044#14#1',
    enemy_elements=(6, 9, 2),
    stars=(
        MainQuestStar(condition='3006#99999', text='完成委托', reward=(('common_item', 1532013, 1),)),
        MainQuestStar(condition='60010#0#1', text='未有角色处于倒地状态', reward=(('common_item', 1532014, 1),)),
        MainQuestStar(condition='3006#90', text='90秒内完成挑战', reward=(('currency', 1, 50),)),
    ),
)
# 3-1 银河星途
MainQuestStage_16 = MainQuestStage(
    id=16,
    name='MainQuestStage_16',
    cn='银河星途',
    en='',
    jp='銀河の旅路',
    code='3-1',
    chapter=3,
    sort=1,
    level=44,
    stamina=30,
    dungeon_id=3740,
    unlock='2004#16|13044#15#1',
    enemy_elements=(5, 9),
    stars=(
        MainQuestStar(condition='3006#99999', text='完成委托', reward=(('common_item', 1532007, 1),)),
        MainQuestStar(condition='60010#0#1', text='未有角色处于倒地状态', reward=(('common_item', 1533001, 1),)),
        MainQuestStar(condition='3006#90', text='90秒内完成挑战', reward=(('currency', 1, 50),)),
    ),
)
# 3-2 眸光所向
MainQuestStage_17 = MainQuestStage(
    id=17,
    name='MainQuestStage_17',
    cn='眸光所向',
    en='',
    jp='瞳のさきへ',
    code='3-2',
    chapter=3,
    sort=2,
    level=45,
    stamina=30,
    dungeon_id=3850,
    unlock='2004#16|13044#16#1',
    enemy_elements=(1, 3, 7),
    stars=(
        MainQuestStar(condition='3006#99999', text='完成委托', reward=(('common_item', 1532008, 1),)),
        MainQuestStar(condition='60010#0#1', text='未有角色处于倒地状态', reward=(('common_item', 1533002, 1),)),
        MainQuestStar(condition='3006#90', text='90秒内完成挑战', reward=(('currency', 1, 50),)),
    ),
)
# 3-3 无岸之桥
MainQuestStage_18 = MainQuestStage(
    id=18,
    name='MainQuestStage_18',
    cn='无岸之桥',
    en='',
    jp='果てなき橋',
    code='3-3',
    chapter=3,
    sort=3,
    level=46,
    stamina=30,
    dungeon_id=31300,
    unlock='2004#16|13044#17#1',
    enemy_elements=(1, 3, 7),
    stars=(
        MainQuestStar(condition='3006#99999', text='完成委托', reward=(('common_item', 1532009, 1),)),
        MainQuestStar(condition='60010#0#1', text='未有角色处于倒地状态', reward=(('common_item', 1533003, 1),)),
        MainQuestStar(condition='3006#90', text='90秒内完成挑战', reward=(('currency', 1, 50),)),
    ),
)
# 3-4 前路茫茫
MainQuestStage_19 = MainQuestStage(
    id=19,
    name='MainQuestStage_19',
    cn='前路茫茫',
    en='',
    jp='未知の前路',
    code='3-4',
    chapter=3,
    sort=4,
    level=47,
    stamina=30,
    dungeon_id=31400,
    unlock='2004#16|13044#18#1',
    enemy_elements=(9,),
    stars=(
        MainQuestStar(condition='3006#99999', text='完成委托', reward=(('common_item', 1532010, 1),)),
        MainQuestStar(condition='60010#0#1', text='未有角色处于倒地状态', reward=(('common_item', 1533004, 1),)),
        MainQuestStar(condition='3006#90', text='90秒内完成挑战', reward=(('currency', 1, 50),)),
    ),
)
# 3-5 悠长回声
MainQuestStage_20 = MainQuestStage(
    id=20,
    name='MainQuestStage_20',
    cn='悠长回声',
    en='',
    jp='永遠の残響',
    code='3-5',
    chapter=3,
    sort=5,
    level=48,
    stamina=30,
    dungeon_id=31230,
    unlock='2004#16|13044#19#1',
    enemy_elements=(1, 4, 3),
    stars=(
        MainQuestStar(condition='3006#99999', text='完成委托', reward=(('common_item', 1532011, 1),)),
        MainQuestStar(condition='60010#0#1', text='未有角色处于倒地状态', reward=(('common_item', 1533005, 1),)),
        MainQuestStar(condition='3006#90', text='90秒内完成挑战', reward=(('currency', 1, 50),)),
    ),
)
# 3-6 诚祈庇护
MainQuestStage_21 = MainQuestStage(
    id=21,
    name='MainQuestStage_21',
    cn='诚祈庇护',
    en='',
    jp='加護への祈り',
    code='3-6',
    chapter=3,
    sort=6,
    level=49,
    stamina=30,
    dungeon_id=31260,
    unlock='2004#16|13044#20#1',
    enemy_elements=(3, 2),
    stars=(
        MainQuestStar(condition='3006#99999', text='完成委托', reward=(('common_item', 1532012, 1),)),
        MainQuestStar(condition='60010#0#1', text='未有角色处于倒地状态', reward=(('common_item', 1533006, 1),)),
        MainQuestStar(condition='3006#90', text='90秒内完成挑战', reward=(('currency', 1, 50),)),
    ),
)
# 3-7 狼神守望
MainQuestStage_22 = MainQuestStage(
    id=22,
    name='MainQuestStage_22',
    cn='狼神守望',
    en='',
    jp='大狼の守護',
    code='3-7',
    chapter=3,
    sort=7,
    level=50,
    stamina=30,
    dungeon_id=31320,
    unlock='2004#16|13044#21#1',
    enemy_elements=(3, 7, 8),
    stars=(
        MainQuestStar(condition='3006#99999', text='完成委托', reward=(('common_item', 1532013, 1),)),
        MainQuestStar(condition='60010#0#1', text='未有角色处于倒地状态', reward=(('common_item', 1533007, 1),)),
        MainQuestStar(condition='3006#90', text='90秒内完成挑战', reward=(('currency', 1, 50),)),
    ),
)
# 4-1 守新土
MainQuestStage_23 = MainQuestStage(
    id=23,
    name='MainQuestStage_23',
    cn='守新土',
    en='',
    jp='新天地を守れ',
    code='4-1',
    chapter=4,
    sort=1,
    level=50,
    stamina=30,
    dungeon_id=31000,
    unlock='2004#30|13044#22#1',
    enemy_elements=(4, 3, 6),
    stars=(
        MainQuestStar(condition='3006#99999', text='完成委托', reward=(('common_item', 1532014, 1),)),
        MainQuestStar(condition='60010#0#1', text='未有角色处于倒地状态', reward=(('common_item', 1533008, 1),)),
        MainQuestStar(condition='3006#90', text='90秒内完成挑战', reward=(('currency', 1, 60),)),
    ),
)
# 4-2 祭己身
MainQuestStage_24 = MainQuestStage(
    id=24,
    name='MainQuestStage_24',
    cn='祭己身',
    en='',
    jp='身命を賭して',
    code='4-2',
    chapter=4,
    sort=2,
    level=51,
    stamina=30,
    dungeon_id=3930,
    unlock='2004#30|13044#23#1',
    enemy_elements=(9,),
    stars=(
        MainQuestStar(condition='3006#99999', text='完成委托', reward=(('common_item', 1532008, 1),)),
        MainQuestStar(condition='60010#0#1', text='未有角色处于倒地状态', reward=(('common_item', 1533009, 1),)),
        MainQuestStar(condition='3006#90', text='90秒内完成挑战', reward=(('currency', 1, 60),)),
    ),
)
# 4-3 镇狂灵
MainQuestStage_25 = MainQuestStage(
    id=25,
    name='MainQuestStage_25',
    cn='镇狂灵',
    en='',
    jp='狂霊の封印',
    code='4-3',
    chapter=4,
    sort=3,
    level=52,
    stamina=30,
    dungeon_id=31010,
    unlock='2004#30|13044#24#1',
    enemy_elements=(1, 7, 9),
    stars=(
        MainQuestStar(condition='3006#99999', text='完成委托', reward=(('common_item', 1533001, 1),)),
        MainQuestStar(condition='60010#0#1', text='未有角色处于倒地状态', reward=(('common_item', 1534001, 1),)),
        MainQuestStar(condition='3006#90', text='90秒内完成挑战', reward=(('currency', 1, 60),)),
    ),
)
# 4-4 轮回世
MainQuestStage_26 = MainQuestStage(
    id=26,
    name='MainQuestStage_26',
    cn='轮回世',
    en='',
    jp='輪廻の世',
    code='4-4',
    chapter=4,
    sort=4,
    level=53,
    stamina=30,
    dungeon_id=31470,
    unlock='2004#30|13044#25#1',
    enemy_elements=(9, 5, 2),
    stars=(
        MainQuestStar(condition='3006#99999', text='完成委托', reward=(('common_item', 1533002, 1),)),
        MainQuestStar(condition='60010#0#1', text='未有角色处于倒地状态', reward=(('common_item', 1534002, 1),)),
        MainQuestStar(condition='3006#90', text='90秒内完成挑战', reward=(('currency', 1, 60),)),
    ),
)
# 4-5 重相逢
MainQuestStage_27 = MainQuestStage(
    id=27,
    name='MainQuestStage_27',
    cn='重相逢',
    en='',
    jp='再会',
    code='4-5',
    chapter=4,
    sort=5,
    level=54,
    stamina=30,
    dungeon_id=31110,
    unlock='2004#30|13044#26#1',
    enemy_elements=(3, 1),
    stars=(
        MainQuestStar(condition='3006#99999', text='完成委托', reward=(('common_item', 1533004, 1),)),
        MainQuestStar(condition='60010#0#1', text='未有角色处于倒地状态', reward=(('common_item', 1534003, 1),)),
        MainQuestStar(condition='3006#90', text='90秒内完成挑战', reward=(('currency', 1, 60),)),
    ),
)
# 4-6 杀机起
MainQuestStage_28 = MainQuestStage(
    id=28,
    name='MainQuestStage_28',
    cn='杀机起',
    en='',
    jp='殺意の覚醒',
    code='4-6',
    chapter=4,
    sort=6,
    level=55,
    stamina=30,
    dungeon_id=31200,
    unlock='2004#30|13044#27#1',
    enemy_elements=(3, 1, 6),
    stars=(
        MainQuestStar(condition='3006#99999', text='完成委托', reward=(('common_item', 1533005, 1),)),
        MainQuestStar(condition='60010#0#1', text='未有角色处于倒地状态', reward=(('common_item', 1534004, 1),)),
        MainQuestStar(condition='3006#90', text='90秒内完成挑战', reward=(('currency', 1, 60),)),
    ),
)
# 4-7 生意灭
MainQuestStage_29 = MainQuestStage(
    id=29,
    name='MainQuestStage_29',
    cn='生意灭',
    en='',
    jp='生命の消滅',
    code='4-7',
    chapter=4,
    sort=7,
    level=56,
    stamina=30,
    dungeon_id=31030,
    unlock='2004#30|13044#28#1',
    enemy_elements=(0,),
    stars=(
        MainQuestStar(condition='3006#99999', text='完成委托', reward=(('common_item', 1533006, 1),)),
        MainQuestStar(condition='60010#0#1', text='未有角色处于倒地状态', reward=(('common_item', 1534005, 1),)),
        MainQuestStar(condition='3006#90', text='90秒内完成挑战', reward=(('currency', 1, 60),)),
    ),
)
# 4-8 联异族
MainQuestStage_30 = MainQuestStage(
    id=30,
    name='MainQuestStage_30',
    cn='联异族',
    en='',
    jp='異種族同盟',
    code='4-8',
    chapter=4,
    sort=8,
    level=57,
    stamina=30,
    dungeon_id=31500,
    unlock='2004#30|13044#29#1',
    enemy_elements=(8, 1, 4, 3),
    stars=(
        MainQuestStar(condition='3006#99999', text='完成委托', reward=(('common_item', 1533007, 1),)),
        MainQuestStar(condition='60010#0#1', text='未有角色处于倒地状态', reward=(('common_item', 1534006, 1),)),
        MainQuestStar(condition='3006#90', text='90秒内完成挑战', reward=(('currency', 1, 60),)),
    ),
)
# 4-9 合众心
MainQuestStage_31 = MainQuestStage(
    id=31,
    name='MainQuestStage_31',
    cn='合众心',
    en='',
    jp='心をひとつに',
    code='4-9',
    chapter=4,
    sort=9,
    level=58,
    stamina=30,
    dungeon_id=31240,
    unlock='2004#30|13044#30#1',
    enemy_elements=(2, 6, 3),
    stars=(
        MainQuestStar(condition='3006#99999', text='完成委托', reward=(('common_item', 1533008, 1),)),
        MainQuestStar(condition='60010#0#1', text='未有角色处于倒地状态', reward=(('common_item', 1534007, 1),)),
        MainQuestStar(condition='3006#90', text='90秒内完成挑战', reward=(('currency', 1, 60),)),
    ),
)
# 4-10 除狂厄
MainQuestStage_32 = MainQuestStage(
    id=32,
    name='MainQuestStage_32',
    cn='除狂厄',
    en='',
    jp='災厄の討滅',
    code='4-10',
    chapter=4,
    sort=10,
    level=60,
    stamina=30,
    dungeon_id=31510,
    unlock='2004#30|13044#31#1',
    enemy_elements=(9, 3, 8),
    stars=(
        MainQuestStar(condition='3006#99999', text='完成委托', reward=(('common_item', 1533009, 1),)),
        MainQuestStar(condition='60010#0#1', text='未有角色处于倒地状态', reward=(('common_item', 1534008, 1),)),
        MainQuestStar(condition='3006#90', text='90秒内完成挑战', reward=(('currency', 1, 60),)),
    ),
)
