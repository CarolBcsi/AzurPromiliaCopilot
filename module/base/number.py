"""
Amounts as the game abbreviates them: 2.1万 on the CN client, 4.2K / 1.5M on the JP client.
"""
import re

UNITS = {'万': 10_000, '萬': 10_000, '千': 1_000, '亿': 100_000_000, '億': 100_000_000,
         'k': 1_000, 'm': 1_000_000}
# A number and its unit, to put in a larger pattern
AMOUNT = r'(\d+(?:\.\d+)?)([万萬千亿億kKmM]?)'
REGEX_AMOUNT = re.compile(AMOUNT)


def scale(unit):
    """
    Args:
        unit (str): '', '万', 'K', 'M' ...

    Returns:
        int: What the number is multiplied by
    """
    return UNITS.get(unit.lower() if unit.isascii() else unit, 1)


def parse_amount(text):
    """
    Args:
        text (str): '2850', '2.1万', '4.2K'

    Returns:
        int | None: The first amount of the text, None if it holds no number
    """
    found = REGEX_AMOUNT.search(text.replace(',', ''))
    if found is None:
        return None
    return int(float(found.group(1)) * scale(found.group(2)))
