"""PL20011: the seeds above the pergola roofs."""
import math

from module.base.lang import game_lang

# The three 258.46 m seeds float 3.5 m over the pergola roof (mesh 254.8-255.2 m under the first and
# the third), the 259.36 m row over the roofs to the south. A flight tap under a roof never climbs
# through it: live 18:01:46-18:02:10 tapped at each 258.46 m column and stayed 13/25, and 18:01:10-25
# the same under the row at 8/25. The 19/25 run lifted on open ground south of the roof (08:44:17),
# scored the middle seed and the third with airborne strides and walked the row in the air.
LIFT = (89.76, 704.25)
MIDDLE = (89.57, 705.86)
UPPER = 257.


def pergola_plan(spec, here, available, dest, height, flying):
    """
    Args:
        here: (x, z, height) of the chick
        available: seeds not deferred
        dest: the seed the collect loop chose

    Returns:
        tuple | None: (dest, via, lift_at): the low seeds first, then the upper level from the lift
            point, None to keep the collect loop's choice
    """
    if spec.id != 20011 or game_lang() != 'cn' or flying or height >= UPPER or dest[2] < UPPER:
        return None
    low = [p for p in available if p[2] < UPPER]
    if low:
        return min(low, key=lambda p: math.dist(here, p)), [], None
    middle = next((p for p in available if p[:2] == MIDDLE), None)
    return middle or dest, [LIFT], LIFT
