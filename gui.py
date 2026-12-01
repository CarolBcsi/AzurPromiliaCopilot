# =============================================================================
# PROCESS BOUNDARY -- heavy imports must stay inside the `if __name__ ==
# '__main__':` block.
#
# This entry script is re-executed by EVERY spawn child (as __mp_main__):
# backend and worker children run the module level of this file. Module
# level must stay minimal (patch_startup only).
# =============================================================================

from alasio.backport.patch import patch_startup

patch_startup()

if __name__ == '__main__':
    import os
    import sys

    root = os.path.dirname(os.path.abspath(__file__))

    # --run apc,apc2: start the scheduler of these configs once the backend is up
    run = ''
    argv = sys.argv[1:]
    for index, arg in enumerate(argv):
        if arg == '--run' and index + 1 < len(argv):
            run = argv[index + 1]
            del argv[index:index + 2]
            break
        if arg.startswith('--run='):
            run = arg[len('--run='):]
            del argv[index]
            break
    sys.argv[1:] = argv
    if run:
        sys.path.insert(0, root)
        from module.gui.autorun import start_autorun_thread

        start_autorun_thread(root, [name.strip() for name in run.split(',') if name.strip()])

    from alasio.backend.backend import BackendWithSupervisor

    supervisor = BackendWithSupervisor().multiprocessing_freeze_support()
    # --root is passed down to the backend (and then the worker) so the
    # process chain works even when gui.py is started from another cwd
    supervisor.run_gui(root=root)
