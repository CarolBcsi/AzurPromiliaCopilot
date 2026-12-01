from assets.base.popup.asset import GET_REWARD
from module.base.base import ModuleBase


class PopupHandler(ModuleBase):
    def handle_reward(self, interval=2):
        """
        The "获得" popup that lists obtained items, closed by clicking the blank area below

        Returns:
            bool: If clicked
        """
        if self.appear_then_click(GET_REWARD, interval=interval):
            return True
        return False
