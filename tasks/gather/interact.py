"""
The 采集 interaction of the world HUD at a gathering node.
"""
from tasks.base.ui import UI


class GatherInteract(UI):
    def gather_interact(self, stop):
        """
        Returns:
            str: 'done', 'failed' or 'skip'
        """
        return 'failed'
