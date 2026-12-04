from datetime import datetime, timezone

from tasks.abyss.keywords import (AbyssMilestone, AbyssMode_1, AbyssMode_2, AbyssMode_3, AbyssRotation, AbyssStage,
                                  AbyssText)


class TestModes:
    def test_fixed(self):
        assert AbyssMode_1.cn == '塑流圜影' and AbyssMode_1.teams == 1 and not AbyssMode_1.rotating
        assert [s.index for s in AbyssMode_1.stage_keywords()] == [1, 2, 3, 4, 5, 6, 7]
        assert AbyssMode_1.milestones == (3, 6, 9, 12, 15, 18, 21)
        assert [m.stars for m in AbyssMode_1.milestone_keywords()] == list(AbyssMode_1.milestones)
        # 恒溯圜影 opens once 塑流圜影Ⅶ is passed
        assert AbyssMode_2.teams == 2 and AbyssMode_2.unlock_stage == AbyssStage.find(10007)

    def test_rotating(self):
        assert AbyssMode_3.rotating and AbyssMode_3.stages == () and AbyssMode_3.rotations == (1, 2)
        assert AbyssMode_3.teams == 2
        # A naive time is server time
        now = datetime(2026, 12, 4, 12, 0)
        assert AbyssMode_3.rotation(now) == AbyssRotation.find(1)
        assert [s.id for s in AbyssMode_3.stage_keywords(now)][:2] == [101001, 101002]
        assert [m.stars for m in AbyssMode_3.milestone_keywords(now)][0] == 3
        # Rotations change at 04:00 server time, 20:00 UTC the day before
        assert AbyssRotation.current(datetime(2026, 12, 21, 19, 59, tzinfo=timezone.utc)).id == 1
        assert AbyssRotation.current(datetime(2026, 12, 21, 20, 0, tzinfo=timezone.utc)).id == 2
        # Between rotations the mode has no stage (汐变之契关闭)
        assert AbyssMode_3.rotation(datetime(2027, 2, 1)) is None
        assert AbyssMode_3.stage_keywords(datetime(2027, 2, 1)) == []
        # A new rotation passes the first stages with three stars for a past best of 6 or 7
        assert (AbyssMode_3.skip(7), AbyssMode_3.skip(6), AbyssMode_3.skip(5)) == (4, 3, 0)


class TestStages:
    def test_one_team(self):
        stage = AbyssStage.find('塑流圜影Ⅲ')
        assert (stage.id, stage.mode, stage.index, stage.teams, stage.level, stage.time_limit, stage.stamina) == \
            (10003, 1, 3, 1, 50, 300, 20)
        assert stage.stars == ('击败所有敌人', '无人倒地', '剩余时间大于3分钟')
        assert stage.max_stars == 3 and stage.star_tasks[2].condition == '3006#120'
        assert stage.previous == AbyssStage.find(10002) and stage.mode_keyword == AbyssMode_1
        assert AbyssStage.find(10001).previous is None
        assert ('common_item', 400002, 2) in stage.first_clear

    def test_two_teams(self):
        stage = AbyssStage.find(20001)
        assert stage.dungeons == (34830, 34840) and stage.levels == (60, 60) and stage.time_limit == 600
        assert stage.stars == ('击败所有敌人', '剩余时间大于4分钟', '剩余时间大于6分钟')
        rotation = AbyssStage.find(101001)
        assert rotation.rotation == 1 and rotation.rotation_keyword == AbyssRotation.find(1)
        assert rotation.rooms[0].buff_choices == (2101001, 2101002, 2101003)
        assert rotation.rooms[0].elements == (2, 1)

    def test_texts(self):
        assert AbyssText.find('需要通关上一难度才能解锁').key == 'notice_ui_abyys_3'
        pattern = AbyssText.find('AbyssText_ui_abbys_rewardname').pattern()
        assert pattern.fullmatch('获得9颗星星').group(1) == '9'
        assert AbyssMilestone.of(AbyssMode_1.milestone_group)[2].cn == '获得9颗星星'

    def test_enemy_elements(self):
        # The boss's element first: 钻山蜥 earth (V), 霜刃狼 ice (VI), VII's final boss 菜鸡 wood (not the preview)
        assert AbyssStage.find(10005).rooms[0].enemy_elements[0] == 3
        assert AbyssStage.find(10006).rooms[0].enemy_elements[0] == 5
        vii = AbyssStage.find(10007).rooms[0]
        assert vii.enemy_elements[0] == 4 and vii.boss == 320010
        # Every room of every stage has its enemies' elements, without repeats
        rooms = [room for stage in AbyssStage.instances.values() for room in stage.rooms]
        assert all(room.enemy_elements for room in rooms)
        assert all(len(set(room.enemy_elements)) == len(room.enemy_elements) for room in rooms)

