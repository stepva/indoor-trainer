from __future__ import annotations

from trainer.recording.recorder import Record


def make_records(
    powers: list[int | None],
    *,
    hr: int | None = 140,
    step_idx: list[int] | None = None,
) -> list[Record]:
    """1 Hz records with t_s starting at 1, like Recorder produces."""
    out = []
    dist = 0.0
    for i, p in enumerate(powers):
        dist += 8.0
        out.append(
            Record(
                t_s=float(i + 1),
                power_w=p,
                cadence_rpm=90 if p else 0,
                speed_kph=28.8,
                hr_bpm=hr,
                distance_m=dist,
                target_w=None,
                step_idx=step_idx[i] if step_idx else 0,
            )
        )
    return out
