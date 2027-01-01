"""FTMS (Fitness Machine Service) client for the trainer.

Parses Indoor Bike Data notifications and writes ERG target power to the
Fitness Machine Control Point.
"""

from __future__ import annotations

import asyncio
import logging
import struct
from collections.abc import Callable
from dataclasses import dataclass

from bleak import BleakClient, BleakScanner
from bleak.backends.device import BLEDevice

log = logging.getLogger(__name__)

# Standard FTMS UUIDs
FTMS_SERVICE = "00001826-0000-1000-8000-00805f9b34fb"
INDOOR_BIKE_DATA = "00002ad2-0000-1000-8000-00805f9b34fb"
FITNESS_MACHINE_CONTROL_POINT = "00002ad9-0000-1000-8000-00805f9b34fb"
SUPPORTED_POWER_RANGE = "00002ad8-0000-1000-8000-00805f9b34fb"

# Control point op codes
OP_REQUEST_CONTROL = 0x00
OP_RESET = 0x01
OP_SET_TARGET_POWER = 0x05
OP_START_RESUME = 0x07
OP_STOP_PAUSE = 0x08
OP_RESPONSE = 0x80  # trainer -> us: [0x80, op code it answers, result]

RESULT_SUCCESS = 0x01
RESULT_CONTROL_NOT_PERMITTED = 0x05
_RESULT_TEXT = {
    0x02: "not supported",
    0x03: "invalid value",
    0x04: "failed",
    RESULT_CONTROL_NOT_PERMITTED: "control not permitted",
}

RESPONSE_TIMEOUT_S = 2.0

# Trainers known to speak FTMS whose advertising may leave the service out.
_FTMS_NAME_PREFIXES = ("KICKR",)


class TrainerRefused(Exception):
    """The trainer answered a control command with something other than success."""

    def __init__(self, op: int, result: int) -> None:
        self.op, self.result = op, result
        super().__init__(f"command 0x{op:02x}: {_RESULT_TEXT.get(result, f'error 0x{result:02x}')}")


@dataclass
class BikeSample:
    """One Indoor Bike Data notification, decoded."""

    speed_kph: float | None = None
    cadence_rpm: float | None = None
    power_w: int | None = None


def _parse_indoor_bike_data(data: bytes) -> BikeSample:
    """Parse an Indoor Bike Data characteristic payload.

    Layout: uint16 flags, then a sequence of optional fields. The first field
    (Instantaneous Speed) is present unless flag bit 0 is set ("more data").
    """
    if len(data) < 2:
        return BikeSample()
    flags = int.from_bytes(data[0:2], "little")
    i = 2
    out = BikeSample()

    # Bit 0 is "More Data" — when 0, Instantaneous Speed (uint16, 0.01 km/h) IS present.
    if not (flags & 0x0001):
        if i + 2 <= len(data):
            out.speed_kph = int.from_bytes(data[i : i + 2], "little") / 100.0
        i += 2
    # Bit 1: Average Speed
    if flags & 0x0002:
        i += 2
    # Bit 2: Instantaneous Cadence (uint16, 0.5 rpm)
    if flags & 0x0004:
        if i + 2 <= len(data):
            out.cadence_rpm = int.from_bytes(data[i : i + 2], "little") / 2.0
        i += 2
    # Bit 3: Average Cadence
    if flags & 0x0008:
        i += 2
    # Bit 4: Total Distance (uint24)
    if flags & 0x0010:
        i += 3
    # Bit 5: Resistance Level (sint16)
    if flags & 0x0020:
        i += 2
    # Bit 6: Instantaneous Power (sint16, watts)
    if flags & 0x0040:
        if i + 2 <= len(data):
            out.power_w = int.from_bytes(data[i : i + 2], "little", signed=True)
        i += 2
    # Remaining fields are ignored (avg power, energy, HR, met. equiv., elapsed, remaining time)
    return out


class FtmsClient:
    """Async wrapper around a BleakClient bound to an FTMS trainer."""

    def __init__(self) -> None:
        self._client: BleakClient | None = None
        self._device: BLEDevice | None = None
        self._on_sample: Callable[[BikeSample], None] | None = None
        self._on_drop: Callable[[], None] | None = None
        self.min_w: int = 0
        self.max_w: int = 1000
        self.connected: bool = False
        # Control point commands go one at a time: each waits for its answer.
        self._cp_lock = asyncio.Lock()
        self._cp_waiting: tuple[int, asyncio.Future[int]] | None = None
        self._cp_answers = False

    @staticmethod
    async def scan(timeout: float = 6.0) -> list[BLEDevice]:
        """Find all advertising FTMS devices nearby."""
        log.info("Scanning for FTMS devices for %ss…", timeout)
        found = await BleakScanner.discover(timeout=timeout, return_adv=True)
        return [
            device
            for device, adv in found.values()
            if FTMS_SERVICE in adv.service_uuids
            or (adv.local_name or device.name or "").upper().startswith(_FTMS_NAME_PREFIXES)
        ]

    async def connect(
        self,
        device: BLEDevice,
        on_sample: Callable[[BikeSample], None],
        on_drop: Callable[[], None] | None = None,
    ) -> None:
        """Connect, subscribe to bike data and take ERG control. ``on_drop``
        fires when the link is lost unexpectedly — not on our own
        ``disconnect()``."""
        await self.disconnect()  # release any leftover link before reconnecting
        self._on_sample = on_sample
        self._on_drop = on_drop
        self._device = device
        client = BleakClient(device, disconnected_callback=self._handle_disconnected)
        self._client = client
        self._cp_lock = asyncio.Lock()
        self._cp_answers = False
        try:
            await client.connect()
            log.info("Connected to %s", device.name or device.address)

            # Read supported power range if available (uint16 min, max, increment).
            try:
                raw = await client.read_gatt_char(SUPPORTED_POWER_RANGE)
                if len(raw) >= 4:
                    lo, hi = struct.unpack_from("<hh", raw, 0)
                    if hi > max(lo, 0):  # an empty range would clamp every target to 0 W
                        self.min_w, self.max_w = int(lo), int(hi)
                    log.info("Trainer power range: %d–%d W", lo, hi)
            except Exception as exc:
                log.debug("Could not read supported power range: %s", exc)

            await client.start_notify(INDOOR_BIKE_DATA, self._on_indoor_bike_data)

            # FTMS wants us subscribed to the control point's answers before the first
            # command. The D500 doesn't care, but a trainer may refuse every write.
            try:
                await client.start_notify(FITNESS_MACHINE_CONTROL_POINT, self._on_cp_answer)
                self._cp_answers = True
            except Exception as exc:
                log.warning("Can't subscribe to control point answers: %s", exc)

            # Take control of the trainer and tell it the workout is starting.
            try:
                await self._command(bytes([OP_REQUEST_CONTROL]))
            except TrainerRefused as exc:
                raise RuntimeError(
                    "The trainer won't let this app control it. Close other apps that may be "
                    f"connected to it (Zwift, Wahoo, MyHomeTrainer) and try again.\n\n({exc})"
                ) from exc
            await asyncio.sleep(0.2)
            try:
                await self._command(bytes([OP_START_RESUME]))
            except TrainerRefused as exc:
                log.warning("Trainer refused start, carrying on: %s", exc)  # e.g. already started
        except Exception:
            self._client = None  # not ours any more: its disconnect isn't a drop
            try:
                await client.disconnect()
            except Exception:
                pass
            raise
        self.connected = True

    async def disconnect(self) -> None:
        # Detach first so the disconnect callback sees an intentional close.
        client, self._client = self._client, None
        self.connected = False
        self._fail_waiting()
        if client and client.is_connected:
            try:
                await self._write_cp(bytes([OP_STOP_PAUSE, 0x01]), client)  # 0x01 = stop
            except Exception:
                pass
            try:
                await client.stop_notify(INDOOR_BIKE_DATA)
            except Exception:
                pass
            await client.disconnect()

    def _handle_disconnected(self, client: BleakClient) -> None:
        if client is not self._client or not self.connected:
            return  # our own disconnect(), a replaced client, or a failed connect
        self._client = None
        self.connected = False
        self._fail_waiting()
        log.warning("Trainer disconnected")
        if self._on_drop:
            self._on_drop()

    async def set_target_power(self, watts: int) -> None:
        """Set the ERG-mode target power in whole watts. Raises ``TrainerRefused``
        if the trainer says no."""
        clamped = max(self.min_w, min(self.max_w, int(watts)))
        payload = bytes([OP_SET_TARGET_POWER]) + struct.pack("<h", clamped)
        try:
            await self._command(payload)
        except TrainerRefused as exc:
            if exc.result != RESULT_CONTROL_NOT_PERMITTED:
                raise
            log.warning("Trainer dropped our control, asking for it again")
            await self._command(bytes([OP_REQUEST_CONTROL]))
            await self._command(payload)

    async def _command(self, payload: bytes) -> None:
        """Write a control point command and wait for the trainer's answer."""
        async with self._cp_lock:
            if not self._cp_answers:
                await self._write_cp(payload)
                return
            op = payload[0]
            answer: asyncio.Future[int] = asyncio.get_running_loop().create_future()
            self._cp_waiting = (op, answer)
            try:
                await self._write_cp(payload)
                result = await asyncio.wait_for(answer, RESPONSE_TIMEOUT_S)
            except TimeoutError:
                # Waiting every time would delay each target, so go back to just writing.
                log.warning("No answer to command 0x%02x, no longer waiting for answers", op)
                self._cp_answers = False
                return
            finally:
                self._cp_waiting = None
        if result != RESULT_SUCCESS:
            raise TrainerRefused(op, result)

    def _on_cp_answer(self, _char, data: bytearray) -> None:
        if len(data) < 3 or data[0] != OP_RESPONSE or not self._cp_waiting:
            return
        op, answer = self._cp_waiting
        if data[1] == op and not answer.done():
            answer.set_result(data[2])

    def _fail_waiting(self) -> None:
        if self._cp_waiting and not self._cp_waiting[1].done():
            self._cp_waiting[1].set_exception(ConnectionError("Trainer disconnected"))

    async def _write_cp(self, payload: bytes, client: BleakClient | None = None) -> None:
        client = client or self._client
        if not client:
            raise RuntimeError("Not connected")
        await client.write_gatt_char(FITNESS_MACHINE_CONTROL_POINT, payload, response=True)

    def _on_indoor_bike_data(self, _char, data: bytearray) -> None:
        sample = _parse_indoor_bike_data(bytes(data))
        if self._on_sample:
            self._on_sample(sample)
