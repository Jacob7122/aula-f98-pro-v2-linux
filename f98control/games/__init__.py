"""Games played on the key lights. The rules (grid, blocks, pong) use no Qt; the page is loaded when asked for."""
from .blocks import Blocks
from .pong import Pong

__all__ = ["Blocks", "Pong", "GamesPage"]


def __getattr__(name):
    if name == "GamesPage":
        from .page import GamesPage
        return GamesPage
    raise AttributeError(name)
