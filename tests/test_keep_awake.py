from __future__ import annotations

import pytest

from trainer import keep_awake


class FakeProc:
    def __init__(self, cmd, **_kw):
        self.cmd = cmd
        self.terminated = False

    def terminate(self):
        self.terminated = True

    def wait(self, timeout=None):
        return 0


@pytest.fixture
def popen(monkeypatch):
    started: list[FakeProc] = []

    def fake(cmd, **kw):
        started.append(FakeProc(cmd, **kw))
        return started[-1]

    monkeypatch.setattr(keep_awake.sys, "platform", "darwin")
    monkeypatch.setattr(keep_awake.subprocess, "Popen", fake)
    yield started
    keep_awake.release()


def test_caffeinate_follows_our_pid():
    assert keep_awake.caffeinate_cmd(123) == ["caffeinate", "-d", "-i", "-w", "123"]


def test_acquire_and_release_are_idempotent(popen):
    keep_awake.release()
    keep_awake.acquire()
    keep_awake.acquire()
    assert len(popen) == 1 and keep_awake.is_held()
    keep_awake.release()
    keep_awake.release()
    assert popen[0].terminated and not keep_awake.is_held()
    keep_awake.acquire()
    assert len(popen) == 2


def test_failure_is_not_raised(monkeypatch):
    def boom(*_a, **_kw):
        raise FileNotFoundError("caffeinate")

    monkeypatch.setattr(keep_awake.sys, "platform", "darwin")
    monkeypatch.setattr(keep_awake.subprocess, "Popen", boom)
    keep_awake.acquire()
    assert not keep_awake.is_held()


def test_other_platforms_do_nothing(monkeypatch):
    monkeypatch.setattr(keep_awake.sys, "platform", "linux")
    keep_awake.acquire()
    assert not keep_awake.is_held()
