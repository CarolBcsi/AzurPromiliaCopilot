from tasks.crisis.keywords import CrisisStage
from tasks.dungeon.keywords import DailyDungeon, MainQuestStage
from tasks.weekly.keywords import WeeklyBoss


def test_stage_enemy_elements():
    # Every commission stage has the elements of its enemies, Element ids (0 .. 9)
    stages = [stage for dungeon in DailyDungeon.instances.values() for stage in dungeon.stages]
    stages += [stage for boss in WeeklyBoss.instances.values() for stage in boss.stages]
    stages += list(MainQuestStage.instances.values()) + list(CrisisStage.instances.values())
    assert stages and all(stage.enemy_elements for stage in stages)
    assert all(0 <= element <= 9 for stage in stages for element in stage.enemy_elements)
