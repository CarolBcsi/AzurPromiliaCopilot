"""
What the orders of the home board are short of, for the 订单所需 option of Gather.

The production planner (tasks/home/produce.py) writes the raw materials it misses after each read of the board;
Gather only reads them. One small JSON file per Alasio config, next to the route record:

    config/<config name>.needs.json
    {"version": 1, "time": 1796172000, "items": {"common_item:303000": 40, "currency:700": 25}}

Keys are "<table>:<id>" of the raw materials, values the amounts still short (item counts). Entries that are not
gathered in the field (ranch products, currencies) are ignored by Gather.
"""
import json
import os
import time

from alasio.ext import env

from tasks.gather.keywords import GatherItem


def needs_file(config_name):
    return os.path.join(str(env.PROJECT_ROOT), 'config', f'{config_name}.needs.json')


def save_needs(config_name, raw, now=None, file=None):
    """
    Args:
        config_name (str):
        raw (dict[tuple[str, int], int]): (table, id) of a raw material -> amount short
        now (float): Unix time of the reading
        file (str): Another file than the one of the config
    """
    items = {f'{table}:{ident}': int(amount) for (table, ident), amount in sorted(raw.items()) if amount > 0}
    data = {'version': 1, 'time': int(time.time() if now is None else now), 'items': items}
    file = file or needs_file(config_name)
    os.makedirs(os.path.dirname(file) or '.', exist_ok=True)
    temp = file + '.tmp'
    with open(temp, 'w', encoding='utf-8') as f:
        json.dump(data, f, separators=(',', ':'))
    os.replace(temp, file)


def load_needs(config_name, file=None):
    """
    Returns:
        dict[GatherItem, int]: Items gathered in the field that the orders are short of, and the amounts;
            {} without a file
    """
    file = file or needs_file(config_name)
    if not os.path.exists(file):
        return {}
    with open(file, encoding='utf-8') as f:
        data = json.load(f)
    by_item = {item.item: item for item in GatherItem.instances.values()}
    out = {}
    for key, amount in data.get('items', {}).items():
        table, _, ident = key.partition(':')
        if table != 'common_item' or not ident.isdigit() or amount <= 0:
            continue
        item = by_item.get(int(ident))
        if item is not None:
            out[item] = out.get(item, 0) + int(amount)
    return out
