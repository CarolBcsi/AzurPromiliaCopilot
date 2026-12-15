"""
The amounts of the nine 元素微粒 as the game shows them (placeholder until the page is pinned live).
"""
from tasks.base.ui import UI
from tasks.item.keywords import Currency


class ParticleUI(UI):
    @staticmethod
    def particle_name(currency):
        """'火元素微粒' -> '火'"""
        return Currency.find(currency).cn[:1]

    def particle_read(self):
        """
        Returns:
            tuple[dict[int, int], dict[int, int]]: currency id -> amount, currency id -> cap; ({}, {}) if unread
        """
        return {}, {}
