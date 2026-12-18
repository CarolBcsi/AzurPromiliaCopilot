"""Tests for the 75 Side Quests (长路余音) graph and step classifier."""
from __future__ import annotations

from types import SimpleNamespace

from tasks.story.keywords import Quest, QuestObjective
from tasks.story.side_quests import (
    CORE_STEP_TYPES,
    SIDE_QUEST_TYPE,
    classify_objective,
    classify_step,
    get_side_quest_graph,
    is_indoor_plane,
    plan_side_quests,
)
from tasks.story.story import StoryQuest
from tasks.story.tracker import QuestState


def test_all_75_side_quests_indexed_and_topologically_ordered():
    graph = get_side_quest_graph()
    # 70, and 5 more since the 12-17 update (源千代·胧夜狩刀姬 and others)
    assert len(graph) == 75

    topo = graph.topological_order()
    assert len(topo) == 75

    seen: set[int] = set()
    for info in topo:
        for pre in info.prev_side_quests:
            assert pre in seen, f'Side quest {info.quest_id} ordered before prerequisite {pre}'
        seen.add(info.quest_id)


def test_all_nine_core_step_types_observed_across_side_quests():
    graph = get_side_quest_graph()
    observed = {
        cls.step_type
        for info in graph.topological_order()
        for cls in info.step_classifications
    }
    missing = CORE_STEP_TYPES - observed
    assert not missing, f'Missing core step classifications: {missing}'


def test_step_classifier_covers_all_required_categories():
    # navigate
    nav = classify_objective(QuestObjective(kind='TaskAliveNpcInteractive', form=16400, plane=100000))
    assert nav.step_type == 'navigate' and nav.auto_safe is True

    # talk
    talk = classify_objective(QuestObjective(kind='TaskAliveNpcInteractive', form=15950, plane=100000, story=1001))
    assert talk.step_type == 'talk' and talk.auto_safe is True

    # interact
    inter = classify_objective(QuestObjective(kind='ClientNpcAction', form=14800, plane=100000))
    assert inter.step_type == 'interact' and inter.auto_safe is True

    # time_adjust
    t_adj = classify_objective(QuestObjective(kind='ClientTriggerTime', form=15600, time=(10, 14)))
    assert t_adj.step_type == 'time_adjust' and t_adj.auto_safe is True

    # deliver (standard vs choose-item)
    deliv = classify_objective(QuestObjective(kind='TaskSubmitItem', form=15400, plane=101000))
    assert deliv.step_type == 'deliver' and deliv.auto_safe is True
    choose = classify_objective(QuestObjective(kind='TaskSubChooseItem', form=15300, plane=100000))
    assert choose.step_type == 'deliver' and choose.auto_safe is False and choose.blocker_reason == 'choose_item'

    # cook (9006701 = 红茄烘蛋 in HomeCooking)
    cook = classify_objective(
        QuestObjective(kind='TaskGuidedAchievementFinish', form=15920, condition='12041|9006701|1')
    )
    assert cook.step_type == 'cook' and cook.auto_safe is True

    # quest_combat
    combat = classify_objective(QuestObjective(kind='TaskEnemiesGroupCreateBattle', form=16000, plane=100000))
    assert combat.step_type == 'quest_combat' and combat.auto_safe is True

    # story_dungeon
    dung = classify_objective(QuestObjective(kind='DungeonClear', form=14400, dungeon=10059))
    assert dung.step_type == 'story_dungeon' and dung.auto_safe is False and dung.blocker_reason == 'story_dungeon'

    # indoor_multifloor (263000 = 弗利斯领主家)
    indoor = classify_objective(QuestObjective(kind='TaskAliveNpcInteractive', form=15950, plane=263000))
    assert indoor.step_type == 'indoor_multifloor'
    assert indoor.auto_safe is False
    assert indoor.underlying_type == 'talk'
    assert is_indoor_plane(263000) is True
    assert is_indoor_plane(100000) is False

    # photo minigame & kibo duel blocked cleanly
    photo = classify_objective(QuestObjective(kind='TaskPhotoSceneCheck', form=15000, plane=101000))
    assert photo.step_type == 'photo' and photo.auto_safe is False and photo.blocker_reason == 'photo_minigame'

    duel = classify_objective(QuestObjective(kind='TaskGuidedAchievementFinish', form=15920, condition='50002|3001'))
    assert duel.step_type == 'kibo_duel' and duel.auto_safe is False and duel.blocker_reason == 'kibo_duel'


def test_safe_and_blocked_side_quests_partition_and_rewards():
    graph = get_side_quest_graph()
    safe = graph.safe_auto_quests()
    blocked = graph.blocked_quests()

    assert len(safe) + len(blocked) == 75
    assert len(safe) >= 15
    assert all(q.auto_completable and not q.blockers for q in safe)
    assert all(not q.auto_completable and q.blockers for q in blocked)

    # Known safe high-value gacha-ticket side quest: 202007 让我们一起唱首歌
    sing = graph.get(202007)
    assert sing is not None
    assert sing.auto_completable is True
    assert sing.gacha_tickets >= 1
    assert 'gacha' in sing.reward_tags

    # Known photo side quest: 216008 拜托了，请微笑 -> flagged as photo_minigame
    smile = graph.get(216008)
    assert smile is not None
    assert smile.auto_completable is False
    assert 'photo_minigame' in smile.blockers

    # Unnamed internal test quest 9994200 is safely blocked
    internal = graph.get(9994200)
    assert internal is not None
    assert internal.auto_completable is False
    assert 'unnamed_internal' in internal.blockers


def test_available_side_quests_prerequisite_and_level_filtering():
    graph = get_side_quest_graph()

    # Quest 202015 (咿欧咿欧) requires level 25
    q25 = graph.get(202015)
    assert q25 is not None and q25.required_level == 25
    assert graph.is_unlocked(202015, completed_quests=set(), player_level=20) is False
    assert graph.is_unlocked(202015, completed_quests=set(), player_level=25) is True

    # Quest 202001 requires main/side prereqs (102035, 206047)
    q_dep = graph.get(202001)
    assert q_dep is not None
    assert graph.is_unlocked(202001, completed_quests=set(), player_level=60) is False
    all_main = {q.id for q in Quest.instances.values() if q.type == 1}
    assert graph.is_unlocked(202001, completed_quests=all_main, player_level=60) is False
    assert graph.is_unlocked(202001, completed_quests=all_main | {206047}, player_level=60) is True

    # plan_side_quests(safe_only=True) only returns safe unlocked quests sorted by value
    avail = plan_side_quests(completed_quests=all_main, player_level=60, safe_only=True)
    assert len(avail) > 0
    assert all(q.auto_completable for q in avail)
    values = [q.exploration_value for q in avail]
    assert values == sorted(values, reverse=True)


def test_story_quest_flags_blocked_side_quest_step_without_hanging():
    # Use real photo side quest 216008 (拜托了，请微笑), step 21600802 (photo step)
    quest = Quest.instances[216008]
    assert quest.type == SIDE_QUEST_TYPE
    photo_step = next(s for s in quest.step_keywords if s.id == 21600802)
    target = photo_step.target_keywords[0] if photo_step.target_keywords else None
    cls = classify_step(quest, photo_step, target)
    assert cls.step_type == 'photo' and cls.auto_safe is False

    # Construct minimal headless StoryQuest stub (never touches device/UI)
    stub = object.__new__(StoryQuest)
    stub.story_blocker = ''
    stub.story_progress = None
    state = QuestState(quest=quest, target=target) if target is not None else SimpleNamespace(
        quest=quest, step=photo_step, target=None, window=None, goto='', text=''
    )
    stub.story_step(state)
    assert stub.story_blocker == 'photo_minigame'
