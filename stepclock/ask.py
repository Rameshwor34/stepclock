"""Questions that only a person can answer, such as "faces may show here, add it anyway?".

The part of the program that knows the answer matters raises a Question. The page shows it with a
Yes and a No, and the command line prints it. Both try again with the names of what was answered.
"""
from .words import Listed, Said


class Question(ValueError):
    def __init__(self, items: list[tuple[str, Said]]):
        super().__init__(Listed([text for _, text in items], " "))
        self.items = items


def settle(items: list[tuple[str, Said]], sure=()):
    """Go on only if a person said yes to each of these."""
    if open_ := [(name, text) for name, text in items if name not in sure]:
        raise Question(open_)
