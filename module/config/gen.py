from alasio.config.entry.mod_entry import ModEntry
from alasio.config_dev.gen_index import IndexGenerator
from alasio.ext.env import set_project_root
from alasio.logger import logger


class Generator(IndexGenerator):
    pass


if __name__ == '__main__':
    set_project_root(__file__, up=3)
    entry = ModEntry.create(__file__, uppath=3)
    logger.info(f'ModEntry: {entry.data}')
    Generator(entry).generate()
