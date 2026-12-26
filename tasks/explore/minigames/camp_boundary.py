"""The end of a fight that a challenge's own rules stop."""
from tasks.map.world.world import FAILED


class PursuitStopped(Exception):
    """End this encounter without issuing another input or claiming a reward."""

    def __init__(self, reason, result=FAILED):
        super().__init__(reason)
        self.result = result
