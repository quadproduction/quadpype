"""Public API

Anything that isn't defined here is INTERNAL and unreliable for external use.

"""

from .launch_logic import stub

from .pipeline import (
    PhotoshopHost,
    ls,
    containerise,
    set_colorspace_from_settings
)
from .plugin import (
    PhotoshopLoader,
    get_unique_layer_name
)


from .lib import (
    maintained_selection,
    maintained_visibility
)

from .constants import ColorEnum

__all__ = [
    # launch_logic
    "stub",

    # pipeline
    "PhotoshopHost",
    "ls",
    "containerise",
    "set_colorspace_from_settings",

    # Plugin
    "PhotoshopLoader",
    "get_unique_layer_name",

    # lib
    "maintained_selection",
    "maintained_visibility",

    # constants
    "ColorEnum"
    ]
