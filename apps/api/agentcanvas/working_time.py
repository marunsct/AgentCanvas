"""How long a piece of work has been going on, by the work it did and not by the clock on the wall.

Conditions, templates and schema checks run inside the server, so each has a time limit. Measured by the clock, a
machine that stood still for a second (a busy host, a paused virtual machine, a laptop waking up) ended runs whose
condition needs a thousandth of one. No import but Python's: every export carries this module.
"""

from __future__ import annotations

import time


class Budget:
    """`seconds` of work for the thread that makes it. `spent()` is asked at every step of the work.

    Counted is the thread's own processor time, so waiting for a turn costs nothing. A paused virtual machine may still
    be charged for its pause, and Python's memory clean-up for its sweep: each shows as one long gap between two steps,
    so the longest gap is left out. Work without end takes many steps, and is stopped as before; one long step cannot
    be interrupted anyway, and the work gets at most the time of one such step more."""

    __slots__ = ("_last", "_longest", "_start", "seconds")

    def __init__(self, seconds: float):
        self.seconds = seconds
        self._start = self._last = time.thread_time()
        self._longest = 0.0

    def spent(self) -> bool:
        now = time.thread_time()
        self._longest = max(self._longest, now - self._last)
        self._last = now
        return now - self._start - self._longest > self.seconds
