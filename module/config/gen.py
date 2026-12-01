import os
import sys

from alasio.config.entry.mod_entry import ModEntry
from alasio.config_dev.gen_index import IndexGenerator
from alasio.ext.env import set_project_root
from alasio.logger import logger


class Generator(IndexGenerator):
    pass


def check_alasio():
    """
    The generated files depend on the patches of the Alasio build, a stale wheel
    regenerates them differently than CI does without any error
    """
    deploy = os.path.join(os.path.dirname(__file__), '../../deploy')
    if not os.path.isfile(os.path.join(deploy, 'check_alasio.py')):
        logger.warning('deploy/ is absent, the Alasio build is not checked')
        return
    sys.path.insert(0, os.path.abspath(deploy))
    from check_alasio import check_alasio as check
    problem = check()
    if problem:
        logger.critical(f'Stale alasio: {problem}')
        logger.critical('Rebuild it with python deploy/build_alasio.py and reinstall the wheel')
        raise SystemExit(1)


if __name__ == '__main__':
    check_alasio()
    set_project_root(__file__, up=3)
    entry = ModEntry.create(__file__, uppath=3)
    logger.info(f'ModEntry: {entry.data}')
    Generator(entry).generate()
