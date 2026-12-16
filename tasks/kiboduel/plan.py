"""
Which duel to challenge next.

The duel map lists the duelists of a region level with a check on the beaten ones; the game opens it on the
lowest level with a duelist left (推荐训练家). Of the duelists not beaten there, the easiest stage first (lowest
recommended level), the bigger first win loot first among equal ones, and none that waits for a stronger deck
(DuelRecord.parked). A duelist the data does not place in a map with a walk grid is left out.
"""
from module.ocr.keyword import normalize
from tasks.kiboduel.keywords import DuelStage


def stage_of(name, tier):
    """
    Args:
        name (str): Duelist name as read on the duel map
        tier (int): Region level of the list

    Returns:
        DuelStage | None: His region challenge at that level
    """
    target = normalize(name)
    if not target:
        return None
    stages = [s for s in DuelStage.instances.values() if s.kind == 'region' and s.tier == tier]
    for stage in stages:
        if target in stage.keywords():
            return stage
    # OCR may drop or misread a character of a 2-4 character name
    found = DuelStage.find_ocr(name, candidates=stages)
    return found


def choose_stage(rows, tier, record, now=None):
    """
    Args:
        rows (list[tuple[str, bool]]): (name, beaten) of the duel map list
        tier (int): Region level of the list
        record (DuelRecord):
        now (float): Unix time

    Returns:
        DuelStage | None:
    """
    candidates = []
    for name, beaten in rows:
        if beaten:
            continue
        stage = stage_of(name, tier)
        if stage is None or not stage.plane or record.parked(stage, now):
            continue
        candidates.append(stage)
    if not candidates:
        return None
    return min(candidates, key=lambda s: (s.recommend_level, -s.region_exp, -s.kibo_exp, s.id))
