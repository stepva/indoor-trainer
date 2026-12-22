"""Workout runner: drives the trainer's ERG target through the workout steps."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from enum import StrEnum

from .model import Step, Workout

log = logging.getLogger(__name__)


class State(StrEnum):
    IDLE = "idle"
    RUNNING = "running"
    PAUSED = "paused"
    FINISHED = "finished"


@dataclass
class TickResult:
    """Outcome of a single 1 Hz tick."""

    target_w: int | None
    step_changed: bool
    finished: bool


BIAS_LIMIT_W = 100
BIAS_MIN_TARGET_W = 30

KEEP_RIDING_CHUNK_S = 600  # the extra block grows by this much each time it runs out
KEEP_RIDING_MAX_PCT = 150  # ceiling for its target, so a held arrow key can't run away
KEEP_RIDING_LABEL = "Keep riding"


class WorkoutRunner:
    """Pure logic — UI calls tick() every second.

    The BLE write to set the trainer target is dispatched fire-and-forget on
    the asyncio loop so `tick()` itself stays synchronous (lets the caller
    detect step changes without waiting on a coroutine).

    With `keep_riding` on, a ride doesn't end when the last block runs out: an
    extra block starts at the current target and grows by KEEP_RIDING_CHUNK_S
    for as long as the flag stays on. It is added to a ride-local copy of the
    workout, so the rider's saved workout never changes.
    """

    def __init__(
        self,
        workout: Workout,
        set_target_cb: Callable[[int], Awaitable[None]],
        ftp: int,
    ) -> None:
        self.workout = replace(workout, steps=list(workout.steps))
        self.planned_steps = len(workout.steps)  # steps from this index on are extra
        self.keep_riding = False
        self.revision = 0  # bumped whenever the ride-local steps change
        self._extra_idx: int | None = None  # the open extra block, if one was started
        self.ftp = ftp  # converts the workout's %FTP targets to watts
        self._set_target = set_target_cb
        self.state = State.IDLE
        self.elapsed_s: int = 0
        self.step_idx: int = 0
        self.step_elapsed_s: int = 0
        self.last_target_w: int | None = None
        self.bias_w: int = 0

    @property
    def total_s(self) -> int:
        return self.workout.total_duration_s

    @property
    def current_step(self):
        if 0 <= self.step_idx < len(self.workout.steps):
            return self.workout.steps[self.step_idx]
        return None

    @property
    def step_remaining_s(self) -> int:
        step = self.current_step
        if step is None:
            return 0
        return max(0, step.duration_s - self.step_elapsed_s)

    @property
    def in_extra(self) -> bool:
        """Riding the extra block, past the end of the plan."""
        return self._extra_idx is not None and self.step_idx == self._extra_idx

    @property
    def extra_started(self) -> bool:
        return self._extra_idx is not None

    @property
    def on_last_step(self) -> bool:
        return self.step_idx == len(self.workout.steps) - 1

    def set_bias(self, bias_w: int) -> int:
        """Set the whole-workout watt bias (clamped). Returns the applied value.

        The next tick re-sends the trainer target, so a mid-step change takes
        effect within a second.
        """
        bias = max(-BIAS_LIMIT_W, min(BIAS_LIMIT_W, int(bias_w)))
        if bias != self.bias_w:
            self.bias_w = bias
            self.last_target_w = None
        return self.bias_w

    def biased_watts(self, step, t_in_step_s: float) -> int:
        """Step target at t with the ride-wide bias applied (ERG steps only)."""
        return max(BIAS_MIN_TARGET_W, step.watts_at(t_in_step_s, self.ftp) + self.bias_w)

    def nudge_extra_target(self, delta_w: int) -> int | None:
        """Change the extra block's own target. Returns the new watts (None on a free ride).

        There is no plan left to be biased from, so this isn't limited to ±BIAS_LIMIT_W.
        """
        step = self.current_step
        if step is None or not self.in_extra or not step.is_erg():
            return None
        ceiling = max(BIAS_MIN_TARGET_W, int(self.ftp * KEEP_RIDING_MAX_PCT / 100))
        watts = max(BIAS_MIN_TARGET_W, min(ceiling, step.watts_at(0, self.ftp) + int(delta_w)))
        step.target_pct = watts / self.ftp * 100.0
        self.last_target_w = None
        self.revision += 1
        return watts

    def _start_extra_block(self) -> None:
        """Append the extra block, holding whatever target is being ridden right now."""
        step = self.current_step
        if step is not None and step.is_erg():
            watts = self.biased_watts(step, self.step_elapsed_s)
            extra = Step(
                kind="steady",
                duration_s=KEEP_RIDING_CHUNK_S,
                target_pct=watts / self.ftp * 100.0,
                label=KEEP_RIDING_LABEL,
            )
        else:
            extra = Step(
                kind="free", duration_s=KEEP_RIDING_CHUNK_S, target_pct=None, label=KEEP_RIDING_LABEL
            )
        self.bias_w = 0  # already part of the new target
        self.workout.steps.append(extra)
        self._extra_idx = len(self.workout.steps) - 1
        self.revision += 1

    def _wind_down(self) -> None:
        """Leave the extra block for another go at the planned last step, then end."""
        self.current_step.duration_s = self.step_elapsed_s  # keep the clock and bar honest
        self.workout.steps.append(replace(self.workout.steps[self.planned_steps - 1]))
        self.keep_riding = False
        self.revision += 1
        self._jump_to_step(len(self.workout.steps) - 1)

    def start(self) -> None:
        self.state = State.RUNNING
        self.elapsed_s = 0
        self.step_idx = 0
        self.step_elapsed_s = 0
        self.last_target_w = None

    def pause(self) -> None:
        if self.state == State.RUNNING:
            self.state = State.PAUSED

    def resume(self) -> None:
        if self.state == State.PAUSED:
            self.state = State.RUNNING
            self.last_target_w = None  # force re-send of target on next tick

    def finish(self) -> None:
        self.state = State.FINISHED

    def _jump_to_step(self, idx: int) -> None:
        self.step_idx = idx
        self.step_elapsed_s = 0
        self.last_target_w = None
        # Advance the workout clock to the step's start so the progress
        # cursor (driven by elapsed_s) visibly jumps with the skip.
        self.elapsed_s = sum(s.duration_s for s in self.workout.steps[:idx])

    def skip_step(self) -> bool:
        """Jump to the next step. Returns True if a step boundary was crossed.

        Skipping the last step ends the ride, or starts the extra block when
        `keep_riding` is on. The extra block itself can't be skipped.
        """
        if self.in_extra:
            return False
        if self.on_last_step and self.keep_riding:
            self._start_extra_block()
        if self.step_idx < len(self.workout.steps) - 1:
            self._jump_to_step(self.step_idx + 1)
            return True
        self.finish()
        return False

    def skip_to_last_step(self) -> bool:
        """Jump straight to the final step (the cooldown on most workouts).

        Lets the rider bail out of an FTP ramp (or any workout) without
        clicking through every remaining step. From the extra block it rides the
        planned last step again and ends there. Returns True if it jumped.
        """
        if self.in_extra:
            self._wind_down()
            return True
        last = len(self.workout.steps) - 1
        if last < 0 or self.step_idx >= last:
            return False
        self._jump_to_step(last)
        return True

    def tick(self) -> TickResult:
        """Advance one second. Returns target, whether the step changed, and finish flag."""
        if self.state != State.RUNNING:
            return TickResult(self.last_target_w, False, self.state == State.FINISHED)

        step = self.current_step
        if step is None:
            self.finish()
            return TickResult(None, False, True)

        step_changed = False
        while step is not None and self.step_elapsed_s >= step.duration_s:
            if self.keep_riding and self.on_last_step:
                if self.in_extra:
                    step.duration_s += KEEP_RIDING_CHUNK_S
                    self.revision += 1
                    continue
                self._start_extra_block()
            self.step_idx += 1
            self.step_elapsed_s = 0
            step_changed = True
            if self.step_idx >= len(self.workout.steps):
                self.finish()
                return TickResult(self.last_target_w, step_changed, True)
            step = self.current_step
            self.last_target_w = None

        target: int | None = None
        if step.is_erg():
            target = self.biased_watts(step, self.step_elapsed_s)
            if target != self.last_target_w:
                try:
                    asyncio.ensure_future(self._set_target_safe(int(target)))
                except RuntimeError:
                    pass
                self.last_target_w = target

        self.elapsed_s += 1
        self.step_elapsed_s += 1
        return TickResult(target, step_changed, False)

    async def _set_target_safe(self, watts: int) -> None:
        try:
            await self._set_target(watts)
        except Exception as exc:
            log.warning("Failed to set target power: %s", exc)
