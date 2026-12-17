from .classes import BattlePassTask

# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.keyword_extract --data <AzurPromiliaData projection> ```
# Data: client 1.0.1, resources 2868078.35089360.35102512.35102511.35102512
# Data: ja-JP texts from client jp-android-1.0.0, resources 3510736.35107083.3510736.35107083

# 登录游戏
BattlePassTask_1001101 = BattlePassTask(
    id=1001101,
    name='BattlePassTask_1001101',
    cn='登录游戏',
    en='',
    jp='ログインする',
    tab='daily',
    target=1,
    exp=300,
    jump=0,
    condition='12001|1',
)
# 消耗100点原初之流
BattlePassTask_1001102 = BattlePassTask(
    id=1001102,
    name='BattlePassTask_1001102',
    cn='消耗100点原初之流',
    en='',
    jp='原初の潮を100消費する',
    tab='daily',
    target=100,
    exp=250,
    jump=9023,
    condition='11006|100',
)
# 日常活跃度达到100
BattlePassTask_1001103 = BattlePassTask(
    id=1001103,
    name='BattlePassTask_1001103',
    cn='日常活跃度达到100',
    en='',
    jp='デイリー活躍度が100に到達する',
    tab='daily',
    target=100,
    exp=250,
    jump=10011,
    condition='15008|100',
)
# 星结1只奇波
BattlePassTask_1001104 = BattlePassTask(
    id=1001104,
    name='BattlePassTask_1001104',
    cn='星结1只奇波',
    en='',
    jp='キボ1体とスターリンクする',
    tab='daily',
    target=1,
    exp=200,
    jump=0,
    condition='13109|0|0|1',
)
# 周常活跃度达到100
BattlePassTask_1001201 = BattlePassTask(
    id=1001201,
    name='BattlePassTask_1001201',
    cn='周常活跃度达到100',
    en='',
    jp='ウィークリー活躍度が100に到達する',
    tab='weekly',
    target=100,
    exp=1200,
    jump=10012,
    condition='15009|100',
)
# 完成2次往厄残影
BattlePassTask_1001202 = BattlePassTask(
    id=1001202,
    name='BattlePassTask_1001202',
    cn='完成2次往厄残影',
    en='',
    jp='災厄の残影を2回クリアする',
    tab='weekly',
    target=2,
    exp=600,
    jump=9023,
    condition='15004|0|0|2',
)
# 完成5次日常委托-武备获取
BattlePassTask_1001203 = BattlePassTask(
    id=1001203,
    name='BattlePassTask_1001203',
    cn='完成5次日常委托-武备获取',
    en='',
    jp='デイリー依頼-装備品の獲得を5回完了する',
    tab='weekly',
    target=5,
    exp=600,
    jump=60017,
    condition='15010|0|3|0|0|5',
)
# 完成5次日常委托-基础材料
BattlePassTask_1001204 = BattlePassTask(
    id=1001204,
    name='BattlePassTask_1001204',
    cn='完成5次日常委托-基础材料',
    en='',
    jp='デイリー依頼-基本素材を5回完了する',
    tab='weekly',
    target=5,
    exp=600,
    jump=60013,
    condition='15010|0|1|0|0|5',
)
# 完成5次主线委托
BattlePassTask_1001205 = BattlePassTask(
    id=1001205,
    name='BattlePassTask_1001205',
    cn='完成5次主线委托',
    en='',
    jp='メインストーリー依頼を5回完了する',
    tab='weekly',
    target=5,
    exp=600,
    jump=9023,
    condition='12251|5',
)
# 完成3次危机讨伐
BattlePassTask_1001206 = BattlePassTask(
    id=1001206,
    name='BattlePassTask_1001206',
    cn='完成3次危机讨伐',
    en='',
    jp='危機討伐を3回クリアする',
    tab='weekly',
    target=3,
    exp=800,
    jump=60018,
    condition='15007|0|0|3',
)
# 参与3次任意模式的奇波对决
BattlePassTask_1001207 = BattlePassTask(
    id=1001207,
    name='BattlePassTask_1001207',
    cn='参与3次任意模式的奇波对决',
    en='',
    jp='キボファイトに3回参加する',
    tab='weekly',
    target=3,
    exp=800,
    jump=60044,
    condition='15071|0|3',
)
# 在家园中打造5件装备
BattlePassTask_1001208 = BattlePassTask(
    id=1001208,
    name='BattlePassTask_1001208',
    cn='在家园中打造5件装备',
    en='',
    jp='農園で装備を5個製作する',
    tab='weekly',
    target=5,
    exp=600,
    jump=60050,
    condition='12018|8|33|0|5',
)
# 完成8个家园交易站订单
BattlePassTask_1001209 = BattlePassTask(
    id=1001209,
    name='BattlePassTask_1001209',
    cn='完成8个家园交易站订单',
    en='',
    jp='農園の取引所の注文を8件完了する',
    tab='weekly',
    target=8,
    exp=800,
    jump=60005,
    condition='15003|0|0|8',
)
# 星结20只奇波
BattlePassTask_1001210 = BattlePassTask(
    id=1001210,
    name='BattlePassTask_1001210',
    cn='星结20只奇波',
    en='',
    jp='キボ20体とスターリンクする',
    tab='weekly',
    target=20,
    exp=600,
    jump=0,
    condition='13109|0|0|20',
)
# 挑战或星结3只特异体奇波
BattlePassTask_1001211 = BattlePassTask(
    id=1001211,
    name='BattlePassTask_1001211',
    cn='挑战或星结3只特异体奇波',
    en='',
    jp='特異体のキボ3体に挑戦するか、スターリンクする',
    tab='weekly',
    target=3,
    exp=800,
    jump=0,
    condition='15014|3',
)
# 完成主线任务「森与雾之庭」
BattlePassTask_1001301 = BattlePassTask(
    id=1001301,
    name='BattlePassTask_1001301',
    cn='完成主线任务「森与雾之庭」',
    en='',
    jp='メインストーリークエスト「森と霧のガーデン」をクリアする',
    tab='season',
    target=1,
    exp=2000,
    jump=10023,
    condition='2007|108016',
)
# 完成主线任务「予你星光」
BattlePassTask_1001302 = BattlePassTask(
    id=1001302,
    name='BattlePassTask_1001302',
    cn='完成主线任务「予你星光」',
    en='',
    jp='メインストーリークエスト「あなたに星の輝きを」をクリアする',
    tab='season',
    target=1,
    exp=2000,
    jump=10023,
    condition='2007|106023',
)
# 完成主线任务「鬼魂沉没于此」
BattlePassTask_1001303 = BattlePassTask(
    id=1001303,
    name='BattlePassTask_1001303',
    cn='完成主线任务「鬼魂沉没于此」',
    en='',
    jp='メインストーリークエスト「亡霊はここに沈む」をクリアする',
    tab='season',
    target=1,
    exp=3000,
    jump=10023,
    condition='2007|102019',
)
# 通过日渡尘影 「恒溯圜影VII」
BattlePassTask_1001304 = BattlePassTask(
    id=1001304,
    name='BattlePassTask_1001304',
    cn='通过日渡尘影 「恒溯圜影VII」',
    en='',
    jp='天道の余塵「悠久の円環VII」をクリアする',
    tab='season',
    target=1,
    exp=2000,
    jump=9024,
    condition='13111|20007',
)
# 累计进行40次观测
BattlePassTask_1001305 = BattlePassTask(
    id=1001305,
    name='BattlePassTask_1001305',
    cn='累计进行40次观测',
    en='',
    jp='観測を40回行う',
    tab='season',
    target=40,
    exp=2000,
    jump=3008,
    condition='15005|0|0|40',
)
# 累计消耗20000个「流光棱片」
BattlePassTask_1001306 = BattlePassTask(
    id=1001306,
    name='BattlePassTask_1001306',
    cn='累计消耗20000个「流光棱片」',
    en='',
    jp='「流光の欠片」を20,000個消費する',
    tab='season',
    target=20000,
    exp=2000,
    jump=70001,
    condition='15099|10|10011|20000',
)
# 在活动「花会缘结之约」中达成所有结局
BattlePassTask_1001307 = BattlePassTask(
    id=1001307,
    name='BattlePassTask_1001307',
    cn='在活动「花会缘结之约」中达成所有结局',
    en='',
    jp='イベント「花逢ひの縁契りて」ですべてのエンディングを達成する',
    tab='season',
    target=5,
    exp=2500,
    jump=40006,
    condition='80003|60001|5',
)
# 在活动「刃鸣！狩猎盛典！」中达成所有结局
BattlePassTask_1001308 = BattlePassTask(
    id=1001308,
    name='BattlePassTask_1001308',
    cn='在活动「刃鸣！狩猎盛典！」中达成所有结局',
    en='',
    jp='イベント「刃鳴散る！狩猟の祭典」ですべてのエンディングを達成する',
    tab='season',
    target=5,
    exp=2500,
    jump=40007,
    condition='80003|60002|5',
)
# 在活动「祖灵战歌」中通过「激奏之章」
BattlePassTask_1001309 = BattlePassTask(
    id=1001309,
    name='BattlePassTask_1001309',
    cn='在活动「祖灵战歌」中通过「激奏之章」',
    en='',
    jp='イベント「御霊の戦歌」で「激奏の章」をクリアする',
    tab='season',
    target=1,
    exp=2000,
    jump=40005,
    condition='81000|10110|0|1',
)
# 在活动「奇波侦察队」中，完成25次侦察任务
BattlePassTask_1001310 = BattlePassTask(
    id=1001310,
    name='BattlePassTask_1001310',
    cn='在活动「奇波侦察队」中，完成25次侦察任务',
    en='',
    jp='イベント「キボ偵察隊」で、偵察クエストを25回クリアする',
    tab='season',
    target=25,
    exp=1000,
    jump=40008,
    condition='81012|7001|25',
)
