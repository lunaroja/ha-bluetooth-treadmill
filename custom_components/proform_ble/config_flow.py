"""Inspect iFit GATT through HA's Bluetooth adapters and ESPHome proxies."""

# SPDX-License-Identifier: GPL-3.0-only
import asyncio
import json

from bleak_retry_connector import BleakClientWithServiceCache, establish_connection
import voluptuous as vol

from homeassistant.components import bluetooth
from homeassistant.config_entries import ConfigFlow

from .drivers import detect_driver

DOMAIN = "proform_ble"
IDENTITY = {
    "00002a29-0000-1000-8000-00805f9b34fb": "manufacturer",
    "00002a24-0000-1000-8000-00805f9b34fb": "model",
    "00002a26-0000-1000-8000-00805f9b34fb": "firmware",
    "00002a27-0000-1000-8000-00805f9b34fb": "hardware",
}


async def inspect_device(hass, address):
    """Service discovery and standard identity reads only; never pair or write."""
    device = bluetooth.async_ble_device_from_address(hass, address, connectable=True)
    if device is None:
        raise ValueError("Device not currently connectable")
    client = None
    try:
        async with asyncio.timeout(45):
            client = await establish_connection(
                BleakClientWithServiceCache, device, "ProForm inspection",
                max_attempts=1, pair=False, timeout=20,
                ble_device_callback=lambda: bluetooth.async_ble_device_from_address(
                    hass, address, connectable=True),
            )
            details = {"address": address, "identity": {}, "services": []}
            for service in client.services:
                details["services"].append({
                    "uuid": service.uuid,
                    "characteristics": [{"uuid": c.uuid, "properties": c.properties}
                                        for c in service.characteristics],
                })
                for characteristic in service.characteristics:
                    if characteristic.uuid in IDENTITY and "read" in characteristic.properties:
                        value = await client.read_gatt_char(characteristic)
                        details["identity"][IDENTITY[characteristic.uuid]] = (
                            bytes(value).decode("utf-8", errors="replace").rstrip("\x00")[:100]
                        )
            return details
    finally:
        if client is not None:
            await asyncio.wait_for(client.disconnect(), timeout=15)


class ProFormConfigFlow(ConfigFlow, domain=DOMAIN):
    """Inspect first, or validate telemetry before creating a monitoring entry."""

    VERSION = 1

    async def async_step_user(self, user_input=None):
        errors = {}
        detail = ""
        receivers = {"auto": "Automatic receiver"}
        receivers.update({scanner.source: scanner.name
                          for scanner in bluetooth.async_current_scanners(self.hass)})
        candidates = {}
        profiles = {}
        for info in bluetooth.async_discovered_service_info(self.hass, connectable=True):
            driver = detect_driver(info)
            if driver:
                candidates[info.address] = f"{info.name} ({info.address}) — {driver.name}"
                profiles[info.address] = driver
        if not candidates:
            return self.async_abort(reason="no_devices_found")
        if user_input is not None:
            address = user_input.get("address")
            source = user_input.get("receiver", "auto")
            if source not in receivers:
                return self.async_abort(reason="no_devices_found")
            driver = profiles.get(address)
            mode = user_input.get("mode", "inspect")
            if driver is None:
                errors["base"] = "not_available"
            elif mode == "monitor" and user_input.get("model", "").strip().upper() != driver.confirmation:
                errors["base"] = "model_mismatch"
            else:
                if mode == "monitor":
                    await self.async_set_unique_id(address)
                    self._abort_if_unique_id_configured()
                try:
                    if mode == "monitor":
                        from .monitor import Monitor

                        receiver = None if source == "auto" else source
                        monitor = Monitor(self.hass, address, receiver, driver)
                        try:
                            await monitor.start()
                        finally:
                            await monitor.stop()
                        return self.async_create_entry(
                            title=driver.name,
                            data={"address": address, "profile": driver.profile, "receiver": receiver},
                        )
                    details = await inspect_device(self.hass, address)
                except Exception as error:
                    errors["base"] = "cannot_connect"
                    detail = str(error) if type(error).__name__ == "UpdateFailed" else type(error).__name__
                else:
                    return self.async_abort(
                        reason="inspection_complete",
                        description_placeholders={"details": json.dumps(details)},
                    )
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({
                vol.Required("address"): vol.In(candidates),
                vol.Required("mode", default="inspect"): vol.In(["inspect", "monitor"]),
                vol.Required("receiver", default="auto"): vol.In(receivers),
                vol.Optional("model"): str,
            }),
            errors=errors,
            description_placeholders={"detail": detail},
        )
