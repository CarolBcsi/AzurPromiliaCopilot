from .classes import AbyssMode

# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.keyword_extract --data <AzurPromiliaData projection> ```
# Data: client 1.0.1, resources 2868078.35614636.35614636.35614636.35614636
# Data: ja-JP texts from client jp-android-1.0.0, resources 3538220.35381905.3538220.35381905

# 塑流圜影
AbyssMode_1 = AbyssMode(
    id=1,
    name='AbyssMode_1',
    cn='塑流圜影',
    en='',
    jp='創流の円環',
    type=1,
    teams=1,
    stages=(10001, 10002, 10003, 10004, 10005, 10006, 10007),
    rotations=(),
    milestone_group=10001,
    milestones=(3, 6, 9, 12, 15, 18, 21),
    unlock='',
)
# 恒溯圜影
AbyssMode_2 = AbyssMode(
    id=2,
    name='AbyssMode_2',
    cn='恒溯圜影',
    en='',
    jp='悠久の円環',
    type=1,
    teams=2,
    stages=(20001, 20002, 20003, 20004, 20005, 20006, 20007),
    rotations=(),
    milestone_group=20001,
    milestones=(3, 6, 9, 12, 15, 18, 21),
    unlock='13111#10007',
)
# 汐变圜影
AbyssMode_3 = AbyssMode(
    id=3,
    name='AbyssMode_3',
    cn='汐变圜影',
    en='',
    jp='潮汐の円環',
    type=2,
    teams=2,
    stages=(),
    rotations=(1, 2),
    milestone_group=0,
    milestones=(),
    unlock='13111#20007',
    direct_pass=((7, 4), (6, 3)),
)
