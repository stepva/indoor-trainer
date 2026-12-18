"""Rolling history behind the ride screen's metric tiles (pure logic, no Qt)."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

TREND_WINDOW_S = 60


@dataclass
class Trend:
    """Last `window` one-second samples of a metric and its target (None = no reading / no target)."""

    window: int = TREND_WINDOW_S
    smooth_s: int = 1
    min_half_range: float = 10.0
    values: deque[float | None] = field(init=False)
    targets: deque[float | None] = field(init=False)
    _raw: deque[float | None] = field(init=False)

    def __post_init__(self) -> None:
        self.values = deque(maxlen=self.window)
        self.targets = deque(maxlen=self.window)
        self._raw = deque(maxlen=self.smooth_s)

    def clear(self) -> None:
        self.values.clear()
        self.targets.clear()
        self._raw.clear()

    def push(self, value: float | None, target: float | None = None) -> None:
        self._raw.append(value)
        if value is None:
            # A stale sensor breaks the line instead of averaging into the gap.
            self._raw.clear()
            self.values.append(None)
        else:
            vals = [v for v in self._raw if v is not None]
            self.values.append(sum(vals) / len(vals))
        self.targets.append(target)

    def y_range(self) -> tuple[float, float] | None:
        """(low, high) centred on the latest target (or the data), at least ±min_half_range."""
        data = [v for v in self.values if v is not None]
        tgts = [t for t in self.targets if t is not None]
        if not data:
            return None
        allv = data + tgts
        centre = tgts[-1] if tgts else (min(data) + max(data)) / 2
        half = max(self.min_half_range, *(abs(v - centre) for v in allv)) * 1.15
        return centre - half, centre + half
