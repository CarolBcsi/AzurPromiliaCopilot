"""
The rotary pillars (列序石柱) of the altars, as the game places them: how far each ring stands from its place when the
altar is opened, how far a press turns it, and which rings turn with which button. So the presses are known before the
first one. The table is printed by dev_tools/altar_pillars_extract.py.
"""
from collections import deque
from dataclasses import dataclass


@dataclass(frozen=True)
class RotaryPillar:
    start: tuple[int, int, int]  # degrees of the upper, middle and lower ring, 0 is their place
    turn: int  # degrees of one press
    links: tuple[tuple[int, ...], ...]  # the rings that turn with 上层, 中层, 下层

    def presses(self):
        """
        Returns:
            tuple[int, ...]: The buttons to press, 0 上层, 1 中层, 2 下层, the fewest that bring all rings to their
                place; empty if there are none
        """
        seen = {tuple(a % 360 for a in self.start): ()}
        todo = deque(seen)
        while todo:
            rings = todo.popleft()
            if not any(rings):
                return seen[rings]
            for button, link in enumerate(self.links):
                after = tuple((a + self.turn * (i in link)) % 360 for i, a in enumerate(rings))
                if after not in seen:
                    seen[after] = (*seen[rings], button)
                    todo.append(after)
        return ()


_EACH = ((0,), (1,), (2,))
# child challenge: {index of the pillar among its objects: pillar}
PILLARS = {
    10203: {1: RotaryPillar((120, 240, 120), 120, _EACH), 2: RotaryPillar((0, 240, 120), 120, _EACH)},
    10210: {1: RotaryPillar((120, 120, 240), 120, _EACH), 2: RotaryPillar((0, 120, 120), 120, _EACH)},
    10217: {1: RotaryPillar((120, 240, 0), 120, _EACH), 2: RotaryPillar((120, 240, 120), 120, _EACH)},
    10218: {1: RotaryPillar((90, 360, 180), 90, ((0,), (0, 1), (0, 1, 2))),
            2: RotaryPillar((180, 270, 360), 90, ((0, 1), (1,), (0, 1, 2)))},
    12065: {1: RotaryPillar((120, 240, 0), 120, _EACH), 2: RotaryPillar((120, 240, 120), 120, _EACH)},
}


def pillar_presses(child, idx):
    """The presses that solve pillar `idx` of a child challenge just opened, empty if it is not in the table"""
    pillar = PILLARS.get(child, {}).get(idx)
    return pillar.presses() if pillar else ()
