"""
The lines at the left of the screen that say what was just got: a kibo that is defeated gives one of its kibo products
(ParticleCamp.products), 遗落旧蜕x3. By the game tables nothing else in the open world does, trees and ore give other
items.
"""
from difflib import SequenceMatcher
from functools import lru_cache

from module.ocr.ocr import Ocr
from tasks.gather.interact import fold, toast_name
from tasks.item.keywords import Item
from tasks.particle.keywords import ParticleCamp

# The line that came last and the one it pushed down
OCR_PARTICLE_DROP = tuple(Ocr((160, y, 345, y + 30), name='OCR_PARTICLE_DROP') for y in (548, 582))
# Least similarity of a name with a character misread, of the four most have
DROP_SIMILARITY = .75


@lru_cache(maxsize=1)
def item_names():
    """
    Returns:
        dict[str, int]: Name as fold() has it, CN and JP -> item id
    """
    return {fold(name): item.id for item in Item.instances.values() for name in (item.cn, item.jp) if name}


@lru_cache(maxsize=1)
def product_names():
    products = {product for camp in ParticleCamp.instances.values() for product in camp.products}
    return {name: item for name, item in item_names().items() if item in products}


def drop_product(text):
    """
    Args:
        text (str): OCR of a line, e.g. 遗落旧蜕x3

    Returns:
        int: Item id of the kibo product it names, 0 if it names something else or is not surely read
    """
    text = fold(toast_name(text))
    if text in item_names():
        return product_names().get(text, 0)

    def alike(name):
        return SequenceMatcher(None, text, name).ratio()

    if max(map(alike, product_names())) < DROP_SIMILARITY:
        return 0
    ranked = sorted(((alike(name), name) for name in item_names()), reverse=True)
    (best, name), (second, _) = ranked[:2]
    return product_names().get(name, 0) if best > second else 0


def drop_products(image):
    """
    Returns:
        frozenset[int]: The kibo products the lines on the screen name
    """
    found = (drop_product(ocr.ocr_single_line(image)) for ocr in OCR_PARTICLE_DROP)
    return frozenset(product for product in found if product)
