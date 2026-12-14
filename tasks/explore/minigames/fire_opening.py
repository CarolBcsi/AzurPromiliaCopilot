"""Read the altar objective against the bright stone steps at PL10270."""
from assets.explore.asset import MG_SUBMAP_CHALLENGE_CHECK, MG_SUBMAP_RESTART
from module.base.lang import game_lang
from tasks.explore.minigames.data import minigame_spec


def fire_hud(ui, spec):
    """Supplement the normal HUD test only. The runner still requires two matching frames."""
    if (spec.id != 10270 or spec.type != 9 or spec.plane != 100000 or game_lang() != 'cn'
            or spec != minigame_spec(10270) or getattr(ui.device.image, 'shape', ()) != (720, 1280, 3)):
        return False
    bowls = spec.objects_by_tag('sz')
    params = spec.parsed_params()
    if ([(o.idx, o.spawner) for o in bowls] != [(i, 6021522) for i in range(7)]
            or params.get('defaultActiveIndexStr') != '3'
            or params.get('mutualExclusionStr') != '0:1-1:0,2,3-2:1-3:1,5-4:5-5:3,4,6-6:5'):
        return False
    # 11:52:11-16: title .773 and restart .676, but the white title glyphs
    # scored .940-.947. Before the tap and during the fade they stayed below .68.
    return (ui.appear(MG_SUBMAP_CHALLENGE_CHECK, similarity=.72)
            and ui.appear(MG_SUBMAP_RESTART, similarity=.62)
            and ui.match_white(MG_SUBMAP_CHALLENGE_CHECK, threshold=215, similarity=.90))
