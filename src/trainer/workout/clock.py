"""Wall-clock pacing for the 1 Hz ride tick.

QTimer ticks can be delayed or dropped (App Nap, a busy main thread, display
sleep). Counting ticks would then silently lose ride time, so the ride view
asks this clock how many whole seconds are due and runs that many ticks.
"""

from __future__ import annotations

MAX_CATCH_UP_S = 600


class TickClock:
    def __init__(self) -> None:
        self._anchor = 0.0
        self._done = 0

    def reset(self, now: float) -> None:
        """Start counting from `now` (ride start, and every tick while not running)."""
        self._anchor = now
        self._done = 0

    def due(self, now: float) -> int:
        """Whole seconds elapsed since the last call that haven't been ticked yet."""
        # round(), not floor(): a timer firing a few ms early shouldn't defer a second.
        expected = round(now - self._anchor)
        n = max(0, expected - self._done)
        self._done += n
        return n
