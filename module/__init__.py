from alasio.ext import env

# The worker and gui.py set the project root themselves, this covers a plain
# `import module.xxx` from tests and dev tools
if not env.PROJECT_ROOT:
    env.set_project_root(__file__, 2)
