from tasks.combat.field import FieldCombat, FieldWorldGuard
from tasks.map.world.world import World


class FieldLeave(FieldWorldGuard, FieldCombat, World):
    """
    Out of a fight of the open world for a task that has no part in it: the menu, 编队 (UI.ui_leave_combat)
    """
