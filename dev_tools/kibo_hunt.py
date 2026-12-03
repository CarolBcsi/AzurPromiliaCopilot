"""
Print the codex hunt plan (tasks/kibo/hunt.py) of a config: the species its codex lacks, ranked by the walk from its
usable landings. A check for a developer; the output is an account's state and is not kept anywhere.

    python -m dev_tools.kibo_hunt --config apc                 # config/apc.codex.json, config/apc.teleports.json
    python -m dev_tools.kibo_hunt --codex <file> --teleports <file> --top 40
"""
import argparse
import json
import os
import sys
import time
from collections import Counter


def read(file):
    if not os.path.exists(file):
        return {}
    with open(file, encoding='utf-8') as f:
        return json.load(f)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--config', default='apc', help='config name whose codex and teleport records to read')
    parser.add_argument('--codex', help='the codex record (default config/<config>.codex.json)')
    parser.add_argument('--teleports', help='the teleport record (default config/<config>.teleports.json)')
    parser.add_argument('--top', type=int, default=40)
    args = parser.parse_args(argv)
    import module  # noqa: F401
    from alasio.ext import env
    from tasks.kibo.hunt import hunt_plan
    from tasks.kibo.keywords import KiboSource
    folder = os.path.join(str(env.PROJECT_ROOT), 'config')
    # The two records as KiboCodex and World write them: {'collected': [species]}, {'locked': {teleport: until}}
    codex = read(args.codex or os.path.join(folder, f'{args.config}.codex.json'))
    collected = {int(k) for k in codex.get('collected', [])}
    now = time.time()
    locked = {int(k) for k, until in read(args.teleports or os.path.join(
        folder, f'{args.config}.teleports.json')).get('locked', {}).items() if until > now}
    plan = hunt_plan(collected, locked)
    missing = {t.species for t in plan}
    have = len(collected & set(KiboSource.instances))
    print(f'codex {have} of {len(KiboSource.instances)}, {len(missing)} missing, {len(locked)} teleports locked; '
          f'planned in {time.time() - now:.0f}s')
    best = {}
    for target in plan:
        best.setdefault(target.species, target)
    print('missing species by their best source:', dict(Counter(t.kind for t in best.values())))
    for target in plan[:args.top]:
        print(' ', target)
    return 0


if __name__ == '__main__':
    sys.exit(main())
