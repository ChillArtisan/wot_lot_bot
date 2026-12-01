"""How many pictures a lot gets: PayGame takes at most ten per offer."""
from __future__ import annotations

from collections.abc import Sequence

MAX_PICTURES = 10


def allocate(needs: Sequence[int], budget: int) -> list[int]:
    """Pages per section, handed out one at a time in turn until the budget or the needs run out.

    [11, 8] with 9 pages → [5, 4]; [1, 20] with 9 → [1, 8].
    """
    given = [0] * len(needs)
    budget = max(0, budget)
    while budget:
        before = budget
        for index, need in enumerate(needs):
            if budget and given[index] < need:
                given[index] += 1
                budget -= 1
        if budget == before:
            break
    return given


def split(total: int, count: int) -> list[int]:
    """Pictures of each of `count` sets sharing `total`; the last sets get the remainder.

    The bot lists World of Tanks before Tanks Blitz, so an odd picture goes to Blitz.
    """
    if count <= 0:
        return []
    base, extra = divmod(total, count)
    return [base + (index >= count - extra) for index in range(count)]
