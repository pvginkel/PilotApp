"""The calling thread's frames in the backend's own code, as the pool guard
(app/utils/pool_guard.py), the statement cap (app/utils/statement_cap.py) and the
line guard (app/utils/line_guard.py) tell where a test's checkout or statement came
from."""

import sys
from functools import cache
from pathlib import Path
from types import FrameType

# The app's code, from backend/.
APP = ("app/", "pilot_mcp/")

_ROOT = f"{Path(__file__).resolve().parents[2]}/"
_VENV = f"{_ROOT}.venv/"

# A frame: its file from backend/, its line and its function's qualname.
Frame = tuple[str, int, str]


@cache
def _from_backend(file: str) -> str | None:
    """A file of the backend's own code from backend/, and None for any other."""
    if file.startswith(_ROOT) and not file.startswith(_VENV):
        return file[len(_ROOT) :]
    return None


def backend_stack() -> tuple[Frame, ...]:
    """The frames in the backend's own code of whatever called the calling
    function, outermost first."""
    frames: list[Frame] = []
    frame: FrameType | None = sys._getframe(2)
    while frame is not None:
        code = frame.f_code
        path = _from_backend(code.co_filename)
        if path is not None:
            frames.append((path, frame.f_lineno, code.co_qualname))
        frame = frame.f_back
    frames.reverse()
    return tuple(frames)


def shared_stack(one: tuple[Frame, ...], other: tuple[Frame, ...]) -> tuple[Frame, ...]:
    """The frames of `other` that `one` has too, from the outermost on: the last is
    the function that the two part in, at whichever line. None when they share
    none."""
    shared = 0
    for of_one, of_other in zip(one, other, strict=False):
        if (of_one[0], of_one[2]) != (of_other[0], of_other[2]):
            break
        shared += 1
        if of_one[1] != of_other[1]:
            break
    return other[:shared]


def format_stack(stack: tuple[Frame, ...]) -> str:
    return "\n".join(f"    {path}:{line} in {name}" for path, line, name in stack)
