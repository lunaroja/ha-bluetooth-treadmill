# SPDX-License-Identifier: GPL-3.0-only
"""Bluetooth connection and session lifecycle shared by treadmill drivers."""
import asyncio
import contextlib
import logging
from time import monotonic

from bleak_retry_connector import BleakClientWithServiceCache, establish_connection
from homeassistant.components import bluetooth
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .drivers import ProForm

_LOGGER = logging.getLogger(__name__)


class Monitor(DataUpdateCoordinator):
    """Own one explicit session and one transport for a configured treadmill."""

    def __init__(self, hass, address, source=None, driver=ProForm):
        super().__init__(hass, _LOGGER, name=driver.name)
        self.last_update_success = False
        self.address = address
        self.source = source
        self.ready = asyncio.Event()
        self.task = None
        self.client = None
        self.last_packet = 0
        self.transport = None
        self.failed = None
        self.stage = "connecting"
        self.end_reason = None
        self.driver = driver(self)

    @property
    def controls(self):
        return self.driver.controls

    def _resolve_device(self):
        if self.source:
            return next((candidate.ble_device for candidate in
                bluetooth.async_scanner_devices_by_address(self.hass, self.address, connectable=True)
                if candidate.scanner.source == self.source), None)
        return bluetooth.async_ble_device_from_address(self.hass, self.address, connectable=True)

    async def start(self):
        if self.task and not self.task.done():
            return
        self.ready.clear()
        self.failed = None
        self.last_packet = 0
        self.driver.reset()
        self.end_reason = None
        self.task = self.hass.async_create_background_task(
            self._run(), f"{self.driver.name} telemetry", eager_start=False)
        self.task.add_done_callback(self._session_finished)
        try:
            await asyncio.wait_for(self.ready.wait(), 50)
            if self.failed:
                raise self.failed
        except BaseException:
            await self.stop()
            raise

    def _session_finished(self, task):
        if self.task is task:
            self.task = None
            self.async_update_listeners()

    async def stop(self):
        self.end_reason = self.end_reason or "user_disconnect"
        self.driver.stop()
        task = self.task
        if task:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
            if self.task is task:
                self.task = None
        self.async_update_listeners()

    def _notification(self, characteristic, payload):
        reading = self.driver.receive(payload)
        if reading is not None:
            self.last_packet = monotonic()
            self.async_set_updated_data(reading)
            self.driver.report(reading)
            self.ready.set()

    async def _run(self):
        try:
            self.stage = "connecting"
            device = self._resolve_device()
            if device is None:
                raise UpdateFailed("Treadmill is not connectable")
            self.client = await establish_connection(
                BleakClientWithServiceCache, device, f"{self.driver.name} telemetry",
                pair=False, max_attempts=1, timeout=20,
                ble_device_callback=self._resolve_device,
            )
            self.transport = type(self.client._backend).__name__
            if not self.client.services.get_service(self.driver.service):
                raise UpdateFailed("Expected treadmill service is absent")
            self.stage = "subscribing"
            await self.client.start_notify(self.driver.notify, self._notification)
            await self.driver.initialize(asyncio.sleep)
            started = monotonic()
            while self.client.is_connected:
                await self.driver.poll(asyncio.sleep)
                if monotonic() - max(self.last_packet, started) > 15:
                    raise UpdateFailed("No valid treadmill telemetry received")
            raise UpdateFailed("Treadmill disconnected")
        except asyncio.CancelledError:
            raise
        except Exception as error:
            self.end_reason = "connection_lost" if self.ready.is_set() else "connection_failed"
            self.async_set_update_error(UpdateFailed(type(error).__name__))
            if not self.ready.is_set():
                self.failed = UpdateFailed(
                    f"{type(error).__name__}; stage: {self.stage}; "
                    f"transport: {self.transport or 'unavailable'}"
                )
                self.ready.set()
        finally:
            self.driver.stop()
            try:
                if self.client:
                    await asyncio.wait_for(self.client.disconnect(), timeout=15)
            finally:
                self.client = None
                self.last_update_success = False
                self.async_update_listeners()
