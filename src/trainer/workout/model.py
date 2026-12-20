"""Workout data model."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Literal

# Bumped when the on-disk shape changes. Format 1 (no "format" key) stored
# absolute watts; format 2 stores targets as % of FTP.
FORMAT_VERSION = 2

StepKind = Literal["steady", "ramp", "free"]


@dataclass
class Step:
    kind: StepKind = "steady"
    duration_s: int = 60
    target_pct: float | None = 60  # for steady, % of FTP
    ramp_from_pct: float | None = None  # for ramp, % of FTP
    ramp_to_pct: float | None = None
    label: str = ""

    def pct_at(self, t_in_step_s: float) -> float:
        """Target %FTP at offset t (seconds) within this step."""
        if self.kind == "steady":
            return float(self.target_pct or 0)
        if self.kind == "ramp":
            a = self.ramp_from_pct or 0
            b = self.ramp_to_pct or 0
            d = max(self.duration_s, 1)
            frac = max(0.0, min(1.0, t_in_step_s / d))
            return a + (b - a) * frac
        # free ride: no ERG target.
        return 0.0

    def watts_at(self, t_in_step_s: float, ftp: int) -> int:
        """Target watts at offset t (seconds) within this step for the given FTP."""
        return int(round(self.pct_at(t_in_step_s) * ftp / 100.0))

    def is_erg(self) -> bool:
        return self.kind in ("steady", "ramp")


@dataclass
class Workout:
    name: str = "New Workout"
    ftp_test: bool = False  # finishing this workout offers to update the FTP setting
    steps: list[Step] = field(default_factory=list)
    created_at: float | None = None  # unix time; set by WorkoutLibrary.save, older files lack it
    description: str = ""

    @property
    def total_duration_s(self) -> int:
        return sum(s.duration_s for s in self.steps)

    def to_dict(self) -> dict:
        d = {"format": FORMAT_VERSION, **asdict(self)}
        if not d["ftp_test"]:
            del d["ftp_test"]
        if d["created_at"] is None:
            del d["created_at"]
        if not d["description"]:
            del d["description"]
        return d

    @classmethod
    def from_dict(cls, d: dict) -> Workout:
        """Raises ValueError for files in an older format (absolute watts)."""
        if d.get("format") != FORMAT_VERSION:
            raise ValueError(
                f"unsupported workout format {d.get('format', 1)!r} (expected {FORMAT_VERSION}, "
                "targets as % of FTP)"
            )
        return cls(
            name=d.get("name", "Untitled"),
            ftp_test=bool(d.get("ftp_test", False)),
            steps=[Step(**s) for s in d.get("steps", [])],
            created_at=d.get("created_at"),
            description=str(d.get("description") or ""),
        )
