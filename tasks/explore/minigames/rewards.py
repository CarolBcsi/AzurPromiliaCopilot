"""Claim the specified challenge reward, keeping bronze and silver distinct from gold."""
from __future__ import annotations

import math
from typing import TYPE_CHECKING

from alasio.logger import logger

from tasks.chest.chest import CHEST_INTERACTIONS
from tasks.explore.minigames.data import MinigameSpec
from tasks.map.world.world import DONE, FAILED, SKIP

if TYPE_CHECKING:
    from tasks.explore.minigames.runner import WorldMinigames


def open_reward(ui: WorldMinigames, spec: MinigameSpec, tag: str) -> bool:
    """Only credit the row at this reward slot. A nearby field chest cannot complete the challenge."""
    matches = spec.objects_by_tag(tag)
    if len(matches) != 1:
        return False
    pos = spec.object_world_pos(matches[0])
    dest = pos
    if tag == 'chest_2':
        # All three rows say 宝箱. They can be as close as 1.76 m, and gold can be in the
        # middle. Stand on the side furthest from both lower tiers and verify separation.
        others = [spec.object_world_pos(obj)[:2] for obj in spec.objects_by_tag('chest_1', 'chest_0')]
        if len(others) != 2:
            return False
        ring = [(pos[0] + math.cos(i * math.pi / 12), pos[1] + math.sin(i * math.pi / 12), pos[2])
                for i in range(24)]
        dest = max(ring, key=lambda p: min(math.dist(p[:2], other) for other in others))
    # PL11006 grants the chest at 1.5 m. Its solid centre stops the player before 0.8 m.
    # Scored challenges keep tighter separation from adjacent lower-tier chests.
    radius = 1.6 if spec.type == 28 else 0.8
    arrived = ui._mg_move_to(spec.plane, dest, threshold=radius, allow_fly=False, speed='walk', timeout=12.0)
    if not arrived and spec.type != 28:
        return False
    here = ui.minimap.position
    if not arrived:
        for _ in ui.loop(skip_first=False, timeout=3.0):
            if not ui.is_in_main() or ui.is_field_combat():
                return False
            fix = ui.minimap.update(ui.device.image, rotation=False)
            if fix.position is not None and fix.similarity >= 0.68 and fix.inlier >= 0.42:
                here = fix.position
                break
        else:
            return False
    if here is None or math.dist(here, pos[:2]) > 1.8:
        return False
    if tag == 'chest_2' and any(math.dist(here, other) <= 2.0 for other in others):
        return False
    if not ui.interact_until_gone(CHEST_INTERACTIONS, wait=4.0, settle=0.6):
        if spec.type != 28 or not ui.is_in_main() or ui.is_field_combat():
            return False
        # A route can arrive on the lid with the character facing away (0 m indicator,
        # no row). Approach from the safe zone, where the chest spawned during delivery.
        end = spec.object_world_pos(spec.objects_by_tag('trigger03')[0])
        distance = math.dist(pos[:2], end[:2])
        if distance < 1:
            return False
        side = tuple(a + (b - a) * 2.4 / distance for a, b in zip(pos, end))
        if not ui._mg_move_to(spec.plane, side, threshold=0.65, speed='walk', allow_fly=False, timeout=7.):
            return False
        ui._mg_move_to(spec.plane, pos, threshold=1.35, speed='walk', allow_fly=False, timeout=6.)
        if not ui.is_in_main():
            return False
        fix = ui.minimap.update(ui.device.image, rotation=False)
        if (fix.position is None or fix.similarity < 0.68 or fix.inlier < 0.42
                or math.dist(fix.position, pos[:2]) > 1.8):
            return False
        if not ui.interact_until_gone(CHEST_INTERACTIONS, wait=3.0, settle=0.6):
            return False
    ui.chest_count += 1
    return True


def claim_scored_rewards(ui: WorldMinigames, spec: MinigameSpec) -> str:
    """Open gold from its isolated side first. A lower tier or a nearby field chest cannot certify three stars."""
    tags = ('chest_2', 'chest_1', 'chest_0')
    positions = {}
    for tag, spawner in zip(tags, (50030, 50010, 50000)):
        matches = spec.objects_by_tag(tag)
        if len(matches) != 1 or matches[0].spawner != spawner:
            logger.warning(f'T{spec.type:02d} pl={spec.id}: missing or ambiguous {tag}, no tier claim')
            return SKIP
        positions[tag] = spec.object_world_pos(matches[0])
    if not ui.is_in_main() or ui._mg_is_challenge_hud():
        return FAILED

    # Race rewards can be several hundred metres from the start. Only approach a reward
    # after the course has actually carried us to its finish, never fly to an unspawned chest.
    here = ui.minimap.position
    if here is None or min(math.dist(here, pos[:2]) for pos in positions.values()) > 35.0:
        logger.info(f'T{spec.type:02d} pl={spec.id}: not at the finish, no tier claim')
        return FAILED
    ui._mg_dismount()
    if math.dist(here, positions['chest_2'][:2]) > 7.0:
        if not ui._mg_move_to(spec.plane, positions['chest_2'], threshold=3.0, allow_fly=False, timeout=16.0):
            return FAILED
    opened = []
    for tag in tags:
        if not ui.is_in_main() or ui.is_field_combat():
            break
        if open_reward(ui, spec, tag):
            opened.append(tag)
    logger.info(f'T{spec.type:02d} pl={spec.id}: opened reward slots {opened}')
    return DONE if 'chest_2' in opened else FAILED
