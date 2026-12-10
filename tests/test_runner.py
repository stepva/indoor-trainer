from __future__ import annotations

import asyncio

from trainer.workout.model import Step, Workout
from trainer.workout.runner import BIAS_LIMIT_W, BIAS_MIN_TARGET_W, State, WorkoutRunner

FTP = 200


def run(fn):
    """Run `fn(runner, sent)` inside an event loop so fire-and-forget target writes land."""

    async def body(workout):
        sent: list[int] = []

        async def set_target(w: int) -> None:
            sent.append(w)

        runner = WorkoutRunner(workout, set_target, FTP)
        result = fn(runner, sent)
        if asyncio.iscoroutine(result):
            await result
        await asyncio.sleep(0)
        return runner, sent

    return body


async def drain() -> None:
    await asyncio.sleep(0)


def test_full_progression(workout):
    async def go(runner, sent):
        runner.start()
        results = [runner.tick() for _ in range(workout.total_duration_s)]
        await drain()
        assert not any(r.finished for r in results)
        assert runner.elapsed_s == workout.total_duration_s
        changes = [i for i, r in enumerate(results) if r.step_changed]
        assert changes == [10, 15, 18]
        # Ramp 50->70% over 10 s, then 100%, free (no target), then 50%.
        assert results[0].target_w == 100
        assert results[9].target_w == 136
        assert results[10].target_w == 200
        assert results[15].target_w is None
        assert results[18].target_w == 100
        end = runner.tick()
        assert end.finished and runner.state == State.FINISHED
        # Only changes are sent to the trainer; the free step sends nothing.
        assert sent == [100 + 4 * t for t in range(10)] + [200, 100]

    asyncio.run(run(go)(workout))


def test_pause_holds_clock_and_resends_on_resume(workout):
    async def go(runner, sent):
        runner.start()
        runner.tick()
        runner.pause()
        for _ in range(5):
            r = runner.tick()
            assert r.finished is False
        assert runner.elapsed_s == 1
        runner.resume()
        runner.tick()
        await drain()
        assert runner.elapsed_s == 2
        assert sent[-1] == runner.last_target_w

    asyncio.run(run(go)(workout))


def test_resume_forces_resend_of_same_target():
    w = Workout(steps=[Step(kind="steady", duration_s=60, target_pct=100)])

    async def go(runner, sent):
        runner.start()
        runner.tick()
        runner.tick()
        await drain()
        assert sent == [200]
        runner.pause()
        runner.resume()
        runner.tick()
        await drain()
        assert sent == [200, 200]

    asyncio.run(run(go)(w))


def test_skip_step_moves_clock(workout):
    async def go(runner, sent):
        runner.start()
        runner.tick()
        assert runner.skip_step() is True
        assert runner.step_idx == 1
        assert runner.elapsed_s == 10
        assert runner.step_elapsed_s == 0

    asyncio.run(run(go)(workout))


def test_skip_on_last_step_finishes(workout):
    async def go(runner, sent):
        runner.start()
        assert runner.skip_to_last_step() is True
        assert runner.step_idx == 3
        assert runner.skip_to_last_step() is False
        assert runner.skip_step() is False
        assert runner.state == State.FINISHED
        assert runner.tick().finished

    asyncio.run(run(go)(workout))


def test_bias_clamped_and_floored():
    w = Workout(steps=[Step(kind="steady", duration_s=60, target_pct=20)])  # 40 W

    async def go(runner, sent):
        assert runner.set_bias(500) == BIAS_LIMIT_W
        assert runner.set_bias(-500) == -BIAS_LIMIT_W
        runner.start()
        assert runner.tick().target_w == BIAS_MIN_TARGET_W
        runner.set_bias(10)
        assert runner.tick().target_w == 50

    asyncio.run(run(go)(w))


def test_bias_change_forces_resend():
    w = Workout(steps=[Step(kind="steady", duration_s=60, target_pct=100)])

    async def go(runner, sent):
        runner.start()
        runner.tick()
        runner.set_bias(5)
        assert runner.last_target_w is None
        runner.tick()
        runner.set_bias(5)  # unchanged: no forced resend
        assert runner.last_target_w == 205
        await drain()
        assert sent == [200, 205]

    asyncio.run(run(go)(w))


def test_trainer_write_failure_is_swallowed():
    w = Workout(steps=[Step(kind="steady", duration_s=60, target_pct=100)])

    async def go():
        async def boom(_w: int) -> None:
            raise OSError("BLE gone")

        runner = WorkoutRunner(w, boom, FTP)
        runner.start()
        assert runner.tick().target_w == 200
        await drain()
        assert runner.state == State.RUNNING

    asyncio.run(go())


def test_empty_workout_finishes_immediately():
    async def go(runner, sent):
        runner.start()
        assert runner.tick().finished
        assert runner.skip_to_last_step() is False

    asyncio.run(run(go)(Workout(steps=[])))
