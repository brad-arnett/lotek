"""what a render stage produced, and what it dropped on the floor"""

from typing import NamedTuple


class RenderReport(NamedTuple):
    """Outcome of a batch render stage.

    items: metadata for the content this stage is responsible for
    failures: how many items raised instead of rendering.  Non-zero means the
    build is incomplete and must not report success.
    """

    items: list
    failures: int
