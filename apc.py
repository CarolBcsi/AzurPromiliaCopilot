"""
Run APC from the command line, without the web UI.

    python apc.py                      # run the scheduler of config "apc"
    python apc.py -c main              # run the scheduler of config "main"
    python apc.py -t DailyQuest        # run one task now and exit, for development
"""
from alasio.backport.patch import patch_startup

patch_startup()

if __name__ == '__main__':
    import argparse
    import os
    import sys

    parser = argparse.ArgumentParser(prog='apc')
    parser.add_argument('-c', '--config', default='apc', help='config name, a file under ./config')
    parser.add_argument('-t', '--task', default='', help='run this task once instead of the scheduler loop')
    args = parser.parse_args()

    root = os.path.dirname(os.path.abspath(__file__))
    os.chdir(root)
    sys.path[0] = root

    from alasio.ext import env

    env.PROCESS_ROLE = 'worker'
    env.set_project_root(root)

    from alasio.logger import logger

    from module.main import Scheduler

    logger.set_log_name(args.config)
    scheduler = Scheduler(args.config)
    if args.task:
        scheduler.config.task = args.task
        scheduler.config.init_task()
        logger.hr0(args.task)
        success = scheduler._run_task(args.task)
        logger.info(f'Task `{args.task}` ended, success={success}')
        sys.exit(0 if success else 1)
    else:
        scheduler.run()
