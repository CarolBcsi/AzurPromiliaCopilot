"""The start drawer of a scored challenge: a green tick on every tier won before."""
from assets.explore.asset import MG_DRAWER_CHECKED

# Where the ticks sit, px: one column, a row for gold, silver and bronze each. The column goes up and down with the
# length of the description
COLUMN = (820, 240, 866, 560)
LEFT = 835
ROW = 32


def stars_before(ui):
    """
    Returns:
        int: Stars won in earlier rounds, 0 without a tick or without a drawer
    """
    rows = [row.area[1] for row in ui.match_multi(MG_DRAWER_CHECKED, search=COLUMN) if abs(row.area[0] - LEFT) <= 4]
    if not rows or len(rows) > 3 or any(abs((y - rows[0]) - i * ROW) > 4 for i, y in enumerate(rows)):
        return 0
    return len(rows)


def note_stars(ui):
    """Before the start button is clicked: the round of now may end below what was won before"""
    ui._mg_stars_before = max(ui._mg_stars_before or 0, stars_before(ui))
