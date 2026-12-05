"""
Run APC from the command line, without the web UI.

    python apc.py                                     # run the scheduler of config "apc"
    python apc.py -c main                             # run the scheduler of config "main"
    python apc.py -t DailyQuest                       # run one task now and exit, for development
    python apc.py --preset casual                     # apply an onboarding preset and exit
    python apc.py -c main --preset full_auto --preset-dry-run
"""
from __future__ import annotations

import argparse
import os
import sys
from typing import Any, Dict, Optional, Sequence

from alasio.backport.patch import patch_startup

patch_startup()


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser for `apc.py`."""
    from module.config.presets import PRESETS

    parser = argparse.ArgumentParser(prog='apc')
    parser.add_argument('-c', '--config', default='apc', help='config name, a file under ./config')
    parser.add_argument('-t', '--task', default='', help='run this task once instead of the scheduler loop')
    parser.add_argument(
        '--preset',
        choices=tuple(PRESETS.keys()),
        default='',
        help='apply a curated onboarding preset (casual, full_auto, shiny_hunter) and exit',
    )
    parser.add_argument(
        '--preset-dry-run',
        action='store_true',
        help='preview preset changes without modifying the config (requires --preset)',
    )
    return parser


def run_preset_cli(config_name: str, profile: str, dry_run: bool = False) -> Dict[str, Dict[str, Any]]:
    """
    Apply (or preview) an onboarding preset on `config_name` without connecting to any device.
    """
    from module.config.config import Config
    from tasks.tool.preset import apply_and_log_preset

    config = Config(config_name)
    return apply_and_log_preset(config, profile, dry_run=dry_run)


def main(argv: Optional[Sequence[str]] = None) -> int:
    root = os.path.dirname(os.path.abspath(__file__))
    if not sys.path or sys.path[0] != root:
        sys.path.insert(0, root)

    parser = build_parser()
    args = parser.parse_args(argv)
    if args.preset_dry_run and not args.preset:
        parser.error('--preset-dry-run requires --preset')
    if args.preset and args.task:
        parser.error('--preset cannot be combined with -t/--task')

    os.chdir(root)

    from alasio.ext import env

    env.PROCESS_ROLE = 'worker'
    env.set_project_root(root)

    from alasio.logger import logger

    logger.set_log_name(args.config)
    if args.preset:
        run_preset_cli(args.config, args.preset, dry_run=args.preset_dry_run)
        return 0

    from module.main import Scheduler

    scheduler = Scheduler(args.config)
    if args.task:
        # The way a tool of the GUI runs: once, whatever its Scheduler says, and
        # config.task_switched() only answers a stop request
        success = scheduler.run_task(args.task)
        return 0 if success else 1
    scheduler.run()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
