"""Standard BLE Heart Rate Service client.

Works with any device broadcasting the HR profile, including Garmin watches
in "Broadcast HR" mode and chest straps.
"""
from __future__ import annotations

import logging
from typing import Callable

from bleak import BleakClient, BleakScanner
from bleak.backends.device import BLEDevice

log = logging.getLogger(__name__)

HR_SERVICE = "0000180d-0000-1000-8000-00805f9b34fb"
HR_MEASUREMENT = "00002a37-0000-1000-8000-00805f9b34fb"


def _parse_hr(data: bytes) -> int | None:
    """Decode an HR Measurement notification → BPM."""
    if not data:
        return None
    flags = data[0]
    if flags & 0x01:
        # 16-bit value
        if len(data) >= 3:
            return int.from_bytes(data[1:3], "little")
        return None
    # 8-bit value
    if len(data) >= 2:
        return data[1]
    return None


class HrmClient:
    def __init__(self) -> None:
        self._client: BleakClient | None = None
        self._on_hr: Callable[[int], None] | None = None
        self._on_drop: Callable[[], None] | None = None
        self.connected: bool = False

    @staticmethod
    async def scan(timeout: float = 6.0) -> list[BLEDevice]:
        log.info("Scanning for HR devices for %ss…", timeout)
        devices = await BleakScanner.discover(
            timeout=timeout, service_uuids=[HR_SERVICE]
        )
        return list(devices)

    async def connect(
        self,
        device: BLEDevice,
        on_hr: Callable[[int], None],
        on_drop: Callable[[], None] | None = None,
    ) -> None:
        """Connect and subscribe to HR. ``on_drop`` fires when the link is lost
        unexpectedly (watch out of range, broadcast stopped) — not on our own
        ``disconnect()``."""
        await self.disconnect()  # release any leftover link before reconnecting
        self._on_hr = on_hr
        self._on_drop = on_drop
        client = BleakClient(device, disconnected_callback=self._handle_disconnected)
        self._client = client
        try:
            await client.connect()
            await client.start_notify(HR_MEASUREMENT, self._on_notify)
        except Exception:
            self._client = None  # not ours any more: its disconnect isn't a drop
            try:
                await client.disconnect()
            except Exception:  # noqa: BLE001
                pass
            raise
        self.connected = True
        log.info("HR connected to %s", device.name or device.address)

    async def disconnect(self) -> None:
        # Detach first so the disconnect callback sees an intentional close.
        client, self._client = self._client, None
        self.connected = False
        if client and client.is_connected:
            try:
                await client.stop_notify(HR_MEASUREMENT)
            except Exception:  # noqa: BLE001
                pass
            await client.disconnect()

    def _handle_disconnected(self, client: BleakClient) -> None:
        if client is not self._client or not self.connected:
            return  # our own disconnect(), a replaced client, or a failed connect
        self._client = None
        self.connected = False
        log.warning("HR sensor disconnected")
        if self._on_drop:
            self._on_drop()

    def _on_notify(self, _char, data: bytearray) -> None:
        bpm = _parse_hr(bytes(data))
        if bpm is not None and self._on_hr:
            self._on_hr(bpm)
