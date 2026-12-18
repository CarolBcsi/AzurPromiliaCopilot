from .classes import ActivityQuest

# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.keyword_extract --data <AzurPromiliaData projection> ```
# Data: client 1.0.1, resources 2868078.35089360.35102512.35102511.35102512
# Data: ja-JP texts from client jp-android-1.0.0, resources 3510736.35107083.3510736.35107083

# 每日登录
ActivityQuest_1 = ActivityQuest(
    id=1,
    name='ActivityQuest_1',
    cn='每日登录',
    en='',
    jp='ログインする',
    tab='daily',
    target=1,
    points=20,
    jump=0,
    condition='12001#1',
)
# 消耗200点原初之流
ActivityQuest_2 = ActivityQuest(
    id=2,
    name='ActivityQuest_2',
    cn='消耗200点原初之流',
    en='',
    jp='原初の潮を200消費する',
    tab='daily',
    target=200,
    points=40,
    jump=9023,
    condition='11006#200',
)
# 提升1次角色等级
ActivityQuest_3 = ActivityQuest(
    id=3,
    name='ActivityQuest_3',
    cn='提升1次角色等级',
    en='',
    jp='キャラクターを1回レベルアップする',
    tab='daily',
    target=1,
    points=20,
    jump=0,
    condition='15000#0#1',
)
# 提升1次灵子等级
ActivityQuest_4 = ActivityQuest(
    id=4,
    name='ActivityQuest_4',
    cn='提升1次灵子等级',
    en='',
    jp='アニマを1回レベルアップする',
    tab='daily',
    target=1,
    points=20,
    jump=0,
    condition='15001#0#1',
)
# 提升1次奇波等级
ActivityQuest_5 = ActivityQuest(
    id=5,
    name='ActivityQuest_5',
    cn='提升1次奇波等级',
    en='',
    jp='キボを1回レベルアップする',
    tab='daily',
    target=1,
    points=20,
    jump=0,
    condition='15002#0#1',
)
# 星结1只奇波
ActivityQuest_6 = ActivityQuest(
    id=6,
    name='ActivityQuest_6',
    cn='星结1只奇波',
    en='',
    jp='キボ1体とスターリンクする',
    tab='daily',
    target=1,
    points=20,
    jump=0,
    condition='13109#0#0#1',
)
# 累计击败30个敌人
ActivityQuest_7 = ActivityQuest(
    id=7,
    name='ActivityQuest_7',
    cn='累计击败30个敌人',
    en='',
    jp='敵を30体倒す',
    tab='daily',
    target=30,
    points=20,
    jump=0,
    condition='12002#0#0#0#0#30',
)
# 完成1次危机讨伐
ActivityQuest_8 = ActivityQuest(
    id=8,
    name='ActivityQuest_8',
    cn='完成1次危机讨伐',
    en='',
    jp='危機討伐を1回クリアする',
    tab='daily',
    target=1,
    points=20,
    jump=9008,
    condition='15007#0#0#1',
)
# 参与1次任意模式的奇波对决
ActivityQuest_9 = ActivityQuest(
    id=9,
    name='ActivityQuest_9',
    cn='参与1次任意模式的奇波对决',
    en='',
    jp='キボファイトに1回参加する',
    tab='daily',
    target=1,
    points=20,
    jump=0,
    condition='15071#0#1',
)
# 进行1次家园制造/烹饪
ActivityQuest_10 = ActivityQuest(
    id=10,
    name='ActivityQuest_10',
    cn='进行1次家园制造/烹饪',
    en='',
    jp='農園製作／料理を1回行う',
    tab='daily',
    target=1,
    points=20,
    jump=2000,
    condition='15011#1',
)
# 击败或星结1只头目或特异体奇波
ActivityQuest_11 = ActivityQuest(
    id=11,
    name='ActivityQuest_11',
    cn='击败或星结1只头目或特异体奇波',
    en='',
    jp='ボスまたは特異体キボを1体、倒すかスターリンクする',
    tab='daily',
    target=1,
    points=20,
    jump=0,
    condition='15014#1',
)
# 累计登录5天
ActivityQuest_1001 = ActivityQuest(
    id=1001,
    name='ActivityQuest_1001',
    cn='累计登录5天',
    en='',
    jp='合計5日間ログインする',
    tab='weekly',
    target=5,
    points=20,
    jump=0,
    condition='12001#5',
)
# 消耗1000点原初之流
ActivityQuest_1002 = ActivityQuest(
    id=1002,
    name='ActivityQuest_1002',
    cn='消耗1000点原初之流',
    en='',
    jp='原初の潮を1000消費する',
    tab='weekly',
    target=1000,
    points=40,
    jump=9023,
    condition='11006#1000',
)
# 参与3次任意模式的奇波对决
ActivityQuest_1003 = ActivityQuest(
    id=1003,
    name='ActivityQuest_1003',
    cn='参与3次任意模式的奇波对决',
    en='',
    jp='キボファイトに3回参加する',
    tab='weekly',
    target=3,
    points=20,
    jump=0,
    condition='15071#0#3',
)
# 完成5笔家园交易站订单
ActivityQuest_1004 = ActivityQuest(
    id=1004,
    name='ActivityQuest_1004',
    cn='完成5笔家园交易站订单',
    en='',
    jp='農園の取引所の注文を5件完了する',
    tab='weekly',
    target=5,
    points=20,
    jump=2000,
    condition='15003#0#0#5',
)
# 星结10只奇波
ActivityQuest_1005 = ActivityQuest(
    id=1005,
    name='ActivityQuest_1005',
    cn='星结10只奇波',
    en='',
    jp='キボ10体とスターリンクする',
    tab='weekly',
    target=10,
    points=20,
    jump=0,
    condition='13109#0#0#10',
)
# 完成2次往厄残影委托
ActivityQuest_1006 = ActivityQuest(
    id=1006,
    name='ActivityQuest_1006',
    cn='完成2次往厄残影委托',
    en='',
    jp='災厄の残影の依頼を2回クリアする',
    tab='weekly',
    target=2,
    points=20,
    jump=0,
    condition='15004#0#0#2',
)
# 开启10个野外随机宝箱
ActivityQuest_1007 = ActivityQuest(
    id=1007,
    name='ActivityQuest_1007',
    cn='开启10个野外随机宝箱',
    en='',
    jp='フィールドのランダム宝箱を10個開ける',
    tab='weekly',
    target=10,
    points=20,
    jump=10030,
    condition='12072#0#10',
)
# 完成3次危机讨伐
ActivityQuest_1008 = ActivityQuest(
    id=1008,
    name='ActivityQuest_1008',
    cn='完成3次危机讨伐',
    en='',
    jp='危機討伐を3回クリアする',
    tab='weekly',
    target=3,
    points=20,
    jump=9008,
    condition='15007#0#0#3',
)
# 击败或星结3只头目或特异体奇波
ActivityQuest_1009 = ActivityQuest(
    id=1009,
    name='ActivityQuest_1009',
    cn='击败或星结3只头目或特异体奇波',
    en='',
    jp='ボスまたは特異体キボを3体、倒すかスターリンクする',
    tab='weekly',
    target=3,
    points=20,
    jump=0,
    condition='15014#3',
)
