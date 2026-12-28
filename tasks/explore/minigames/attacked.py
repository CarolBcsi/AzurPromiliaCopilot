"""
Wild kibo attack her before a round has begun: nothing is hit back, she leaves, and the challenge has not lost.

12-28 18:33 at 20268: a wild Lv.53 stood beside her where she landed, went from ? to ! and attacked, two Lv.51 with it.
For 22 s at 1.2 m from the board there was no row 阅读. No picture of our films has a row and an enemy bar together (291
with a bar, of 23 visits), so waiting on is no use. Nothing on an attacker tells a 闪光 one from an ordinary one, so it
is not struck. She leaves by teleport: the big map opens in a fight, and a way on foot could lead past other wild ones.
What lives there is back in its place when she returns, so that is an hour later and once a day (RouteRecord.attacked),
not a second walk into the same fight.
"""
import time

from alasio.logger import logger

from tasks.combat import enemy

# Pictures with a sign of a fight, and the seconds within: the attackers are behind the camera most of the time
SIGNS = 2
SIGNS_SECONDS = 12.


class Attacked(Exception):
    """Something fights her where she waits for the row of a challenge"""


def fight_sign(ui):
    """
    Returns:
        str: What on the picture shows a fight, '' for none. The banner and the combo counter come with fights of her
            own, attackers have a bar over them
    """
    if ui.is_field_combat() or ui.is_auto_fighting():
        return 'banner'
    if ui.is_combo():
        return 'combo'
    bars = enemy.enemy_bars(ui.device.image)
    return f'bar {bars[0]}' if bars else ''


def noticed(ui):
    """
    Returns:
        bool: If what attacks her has just ended this visit (watch)
    """
    return len(ui.__dict__.get('_mg_attack_signs') or ()) >= SIGNS


def watch(ui, spec):
    """
    Call it for every picture that has no row while she waits for one. A round that is on is played to its end.

    Raises:
        Attacked: At the second sign of a fight. Not where the challenge has enemies of its own
    """
    from tasks.explore.minigames.runner import minigame_has_fight

    # (time, picture) of the signs, None outside of a visit: nobody would take the exception
    signs, image = ui.__dict__.get('_mg_attack_signs'), ui.device.image
    if signs is None or getattr(image, 'shape', None) != (720, 1280, 3) or minigame_has_fight(spec):
        return
    now = time.monotonic()
    signs[:] = [sign for sign in signs if now - sign[0] <= SIGNS_SECONDS]
    if any(seen is image for _, seen in signs):
        return
    what = fight_sign(ui)
    if not what or ui._mg_is_challenge_hud():
        return
    signs.append((now, image))
    logger.info(f'Minigame {spec.id}: sign {len(signs)} of a fight before the round: {what}')
    if len(signs) >= SIGNS:
        raise Attacked(spec.id)


def leave(ui, spec):
    """
    Away without a strike, a lock-on or the own kibo, which comes out again only at another landing.

    Returns:
        bool: If a special kibo is near as well, there is no second visit on this day then

    Pages:
        in: page_main, in a fight
        out: page_main, at another landing
    """
    logger.warning(f'小游戏 {spec.id}：还没开始就被野生奇波攻击，不还手，先离开，晚些再来 / '
                   f'Minigame {spec.id}: attacked by wild kibo before it began, nothing is hit back, away from here')
    ui.control_release()
    special = ui.field_special_kibo() is not None
    follower = ui.__dict__.pop('_mg_follower_waits', False)
    away = ui.field_go_away()
    if not away:
        logger.warning(f'Minigame {spec.id}: no teleport away from the attack, the route goes on from here')
    if follower and away:
        ui.follower_set(True)
    elif follower:
        # Not beside the attackers, after the next teleport
        ui.follower_later()
    return special
