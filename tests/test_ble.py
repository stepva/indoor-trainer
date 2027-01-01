"""Bluetooth clients: decoding sensor bytes, and the connection lifecycle against a fake BleakClient."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import ClassVar

import pytest

from trainer.ble import ftms, hrm
from trainer.ble.ftms import BikeSample, FtmsClient, TrainerRefused, _parse_indoor_bike_data
from trainer.ble.hrm import HrmClient, _parse_hr

# ---- decoding ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        # flags 0x0044: speed 30.00 km/h, cadence 90 rpm, power 200 W
        ("4400 b80b b400 c800", BikeSample(30.0, 90.0, 200)),
        # cadence counts half revolutions
        ("0400 b80b b300", BikeSample(30.0, 89.5, None)),
        # flags 0x007e: average speed and cadence, distance (3 bytes) and resistance are skipped
        ("7e00 b80b ffff b400 ffff ffffff ffff c800", BikeSample(30.0, 90.0, 200)),
        # flags 0x0041: "more data" set means there is no speed field
        ("4100 c800", BikeSample(None, None, 200)),
        # fields after power (average power, heart rate) are ignored
        ("c002 b80b c800 ffff 8c", BikeSample(30.0, None, 200)),
        # power is signed and uses both bytes
        ("4100 fbff", BikeSample(None, None, -5)),
        ("4100 e803", BikeSample(None, None, 1000)),
        ("4400 0000 0000 0000", BikeSample(0.0, 0.0, 0)),
        # cut short: keep what is complete, never guess the rest
        ("4400 b80b b400 c8", BikeSample(30.0, 90.0, None)),
        ("4400 b80b", BikeSample(30.0, None, None)),
        ("44", BikeSample()),
        ("", BikeSample()),
    ],
)
def test_parse_indoor_bike_data(payload, expected):
    assert _parse_indoor_bike_data(bytes.fromhex(payload)) == expected


@pytest.mark.parametrize(
    ("payload", "bpm"),
    [
        ("00 8c", 140),
        ("16 8c 2003", 140),  # contact and R-R interval flags don't move the value
        ("01 2c01", 300),  # 16-bit format
        ("01 8c", None),  # cut short
        ("00", None),
        ("", None),
    ],
)
def test_parse_hr(payload, bpm):
    assert _parse_hr(bytes.fromhex(payload)) == bpm


# ---- connection lifecycle ---------------------------------------------------

DEVICE = SimpleNamespace(name="D500", address="AA")


class FakeBleak:
    """Stands in for bleak's BleakClient; `made` lists every client created."""

    made: list[FakeBleak]
    power_range: bytes | None
    fail_notify: bool
    results: dict[int, list[int]]  # op code -> results to answer with, then success
    silent: bool  # never answers control point commands
    needs_subscription: bool  # refuses commands until the control point is subscribed to

    def __init__(self, _device, disconnected_callback) -> None:
        self._on_disconnect = disconnected_callback
        self.is_connected = False
        self.writes: list[str] = []
        self.notify: dict = {}
        self.made.append(self)

    async def connect(self) -> None:
        self.is_connected = True

    async def disconnect(self) -> None:
        self.is_connected = False
        self._on_disconnect(self)  # bleak reports our own disconnects too

    async def read_gatt_char(self, _uuid) -> bytes:
        if self.power_range is None:
            raise RuntimeError("not supported")
        return self.power_range

    async def start_notify(self, uuid, callback) -> None:
        if self.fail_notify:
            raise RuntimeError("no such characteristic")
        self.notify[uuid] = callback

    async def stop_notify(self, uuid) -> None:
        self.notify.pop(uuid)

    async def write_gatt_char(self, uuid, payload, response) -> None:
        assert uuid == ftms.FITNESS_MACHINE_CONTROL_POINT and response
        answer = self.notify.get(uuid)
        if self.needs_subscription and not answer:
            raise RuntimeError("CCCD improperly configured")
        self.writes.append(payload.hex())
        if answer and not self.silent:
            queued = self.results.get(payload[0])
            result = queued.pop(0) if queued else 1
            asyncio.get_running_loop().call_soon(answer, None, bytearray([0x80, payload[0], result]))

    def lose_link(self) -> None:
        self.is_connected = False
        self._on_disconnect(self)


@pytest.fixture
def bleak(monkeypatch):
    class Fake(FakeBleak):
        made: ClassVar = []
        power_range = bytes.fromhex("0000 2003 0100")  # 0-800 W
        fail_notify = False
        results: ClassVar = {}
        silent = False
        needs_subscription = False

    monkeypatch.setattr(ftms, "BleakClient", Fake)
    monkeypatch.setattr(hrm, "BleakClient", Fake)
    return Fake


def test_trainer_connects_takes_control_and_delivers_samples(bleak):
    async def go():
        client, samples = FtmsClient(), []
        await client.connect(DEVICE, samples.append)
        [link] = bleak.made
        assert client.connected and (client.min_w, client.max_w) == (0, 800)
        assert link.writes == ["00", "07"]  # request control, then start
        link.notify[ftms.INDOOR_BIKE_DATA](None, bytearray.fromhex("4400b80bb400c800"))
        assert samples == [BikeSample(30.0, 90.0, 200)]

    asyncio.run(go())


def test_target_power_bytes_and_clamping(bleak):
    async def go():
        client = FtmsClient()
        await client.connect(DEVICE, lambda _s: None)
        [link] = bleak.made
        link.writes.clear()
        for watts in (200, 300, 2000, -50):
            await client.set_target_power(watts)
        assert link.writes == ["05c800", "052c01", "052003", "050000"]

    asyncio.run(go())


def test_missing_power_range_keeps_the_default(bleak):
    async def go():
        bleak.power_range = None
        client = FtmsClient()
        await client.connect(DEVICE, lambda _s: None)
        assert client.connected and (client.min_w, client.max_w) == (0, 1000)

    asyncio.run(go())


def test_target_without_a_connection_raises():
    with pytest.raises(RuntimeError):
        asyncio.run(FtmsClient().set_target_power(200))


def test_trainer_is_stopped_on_disconnect(bleak):
    async def go():
        client = FtmsClient()
        await client.connect(DEVICE, lambda _s: None)
        [link] = bleak.made
        await client.disconnect()
        assert link.writes[-1] == "0801" and not link.is_connected
        assert ftms.INDOOR_BIKE_DATA not in link.notify

    asyncio.run(go())


def test_strict_trainer_gets_a_subscription_before_the_first_command(bleak):
    async def go():
        bleak.needs_subscription = True
        client = FtmsClient()
        await client.connect(DEVICE, lambda _s: None)
        await client.set_target_power(200)
        assert bleak.made[-1].writes == ["00", "07", "05c800"]

    asyncio.run(go())


def test_refused_control_fails_the_connection(bleak):
    async def go():
        bleak.results = {0x00: [5]}
        client = FtmsClient()
        with pytest.raises(RuntimeError, match="won't let this app control it"):
            await client.connect(DEVICE, lambda _s: None)
        assert not client.connected and not bleak.made[-1].is_connected

    asyncio.run(go())


def test_refused_start_still_connects(bleak):
    async def go():
        bleak.results = {0x07: [4]}
        client = FtmsClient()
        await client.connect(DEVICE, lambda _s: None)
        assert client.connected

    asyncio.run(go())


def test_lost_control_is_taken_back_and_the_target_resent(bleak):
    async def go():
        client = FtmsClient()
        await client.connect(DEVICE, lambda _s: None)
        [link] = bleak.made
        link.writes.clear()
        bleak.results = {0x05: [5]}
        await client.set_target_power(200)
        assert link.writes == ["05c800", "00", "05c800"]

        bleak.results = {0x05: [3]}
        with pytest.raises(TrainerRefused, match="invalid value"):
            await client.set_target_power(200)

    asyncio.run(go())


def test_silent_trainer_is_waited_for_only_once(bleak, monkeypatch):
    monkeypatch.setattr(ftms, "RESPONSE_TIMEOUT_S", 0.01)

    async def go():
        bleak.silent = True
        client = FtmsClient()
        await client.connect(DEVICE, lambda _s: None)
        assert client.connected
        monkeypatch.setattr(ftms, "RESPONSE_TIMEOUT_S", 60)
        await asyncio.wait_for(client.set_target_power(200), 1)
        assert bleak.made[-1].writes == ["00", "07", "05c800"]

    asyncio.run(go())


def test_dropped_link_ends_a_waiting_command(bleak):
    async def go():
        client = FtmsClient()
        await client.connect(DEVICE, lambda _s: None)
        bleak.silent = True
        sending = asyncio.ensure_future(client.set_target_power(200))
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        bleak.made[-1].lose_link()
        with pytest.raises(ConnectionError):
            await asyncio.wait_for(sending, 1)

    asyncio.run(go())


def test_empty_power_range_is_ignored(bleak):
    async def go():
        bleak.power_range = bytes(6)
        client = FtmsClient()
        await client.connect(DEVICE, lambda _s: None)
        assert (client.min_w, client.max_w) == (0, 1000)

    asyncio.run(go())


def test_scan_finds_ftms_trainers_and_kickrs(monkeypatch):
    def seen(name, *uuids):
        return SimpleNamespace(name=name, address=name), SimpleNamespace(local_name=name, service_uuids=uuids)

    async def discover(**_kwargs):
        devices = [
            seen("D500", ftms.FTMS_SERVICE),
            seen("KICKR CORE 1234", "00001818-0000-1000-8000-00805f9b34fb"),
            seen("Power pedals", "00001818-0000-1000-8000-00805f9b34fb"),
            seen(None),
        ]
        return dict(enumerate(devices))

    monkeypatch.setattr(ftms.BleakScanner, "discover", discover)
    assert [d.name for d in asyncio.run(FtmsClient.scan())] == ["D500", "KICKR CORE 1234"]


@pytest.fixture(params=[FtmsClient, HrmClient])
def client(request):
    return request.param()


def test_only_unexpected_disconnects_count_as_drops(bleak, client):
    async def go():
        drops = []
        await client.connect(DEVICE, lambda _v: None, lambda: drops.append(1))
        await client.disconnect()
        assert not client.connected and not drops

        await client.connect(DEVICE, lambda _v: None, lambda: drops.append(1))
        bleak.made[-1].lose_link()
        assert not client.connected and drops == [1]

        # A late callback from the lost link must not disturb the new one.
        await client.connect(DEVICE, lambda _v: None, lambda: drops.append(1))
        bleak.made[-2].lose_link()
        assert client.connected and drops == [1]

    asyncio.run(go())


def test_failed_connect_cleans_up_and_is_not_a_drop(bleak, client):
    async def go():
        drops = []
        bleak.fail_notify = True
        with pytest.raises(RuntimeError):
            await client.connect(DEVICE, lambda _v: None, lambda: drops.append(1))
        assert not client.connected and not bleak.made[-1].is_connected and not drops

    asyncio.run(go())


def test_heart_rate_is_delivered_and_bad_packets_ignored(bleak):
    async def go():
        client, values = HrmClient(), []
        await client.connect(DEVICE, values.append)
        notify = bleak.made[-1].notify[hrm.HR_MEASUREMENT]
        for packet in ("008c", "00", "008d"):
            notify(None, bytearray.fromhex(packet))
        assert values == [140, 141]

    asyncio.run(go())
