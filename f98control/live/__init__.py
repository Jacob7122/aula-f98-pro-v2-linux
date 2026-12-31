"""Live lighting: engines that compute key colours many times a second. Nothing here is stored on the keyboard."""
from .base import Engine, LiveError, Option, to_screen
from .effects import Aurora, Comet, Fire, Gradient, Lava, Plasma, Rain, Starfield
from .info import Clock, System, Timer
from .music import Music
from .picture import Picture

ENGINES: dict[str, type[Engine]] = {e.id: e for e in (
    Music, Aurora, Fire, Plasma, Rain, Starfield, Lava, Comet, Gradient, System, Clock, Timer, Picture)}

__all__ = ["ENGINES", "Engine", "LiveError", "Option", "to_screen"]
