"""
Print the codex hunt plan (tasks/kibo/hunt.py) of a config: the species its codex lacks, ranked by the walk from its
usable landings. A check for a developer; the output is an account's state and is not kept anywhere.

    python -m dev_tools.kibo_hunt --config apc                 # config/apc.codex.json, config/apc.teleports.json
    python -m dev_tools.kibo_hunt --codex <file> --teleports <file> --top 40
"""
import argparse
import os
import sys
import time
from collections import Counter


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--config', default='apc', help='config name whose codex and teleport records to read')
    parser.add_argument('--codex', help='the codex record (default config/<config>.codex.json)')
    parser.add_argument('--teleports', help='the teleport record (default config/<config>.teleports.json)')
    parser.add_argument('--top', type=int, default=40)
    args = parser.parse_args(argv)
    import module  # noqa: F401
    from alasio.ext import env
    from tasks.codex.record import CodexRecord
    from tasks.kibo.hunt import hunt_plan
    from tasks.kibo.keywords import KiboSource
    from tasks.map.world.teleports import TeleportRecord
    folder = os.path.join(str(env.PROJECT_ROOT), 'config')
    codex = CodexRecord(args.codex or os.path.join(folder, f'{args.config}.codex.json'))
    teleports = TeleportRecord(args.teleports or os.path.join(folder, f'{args.config}.teleports.json'))
    started = time.time()
    plan = hunt_plan(codex.collected, teleports.teleports())
    missing = {t.species for t in plan}
    have = len(codex.collected & set(KiboSource.instances))
    print(f'codex {have} of {len(KiboSource.instances)}, {len(missing)} missing, '
          f'{len(teleports.teleports())} teleports locked; planned in {time.time() - started:.0f}s')
    best = {}
    for target in plan:
        best.setdefault(target.species, target)
    print('missing species by their best source:', dict(Counter(t.kind for t in best.values())))
    for target in plan[:args.top]:
        print(' ', target)
    return 0


if __name__ == '__main__':
    sys.exit(main())
