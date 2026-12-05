# SPDX-License-Identifier: GPL-3.0-only
"""Bluetooth Treadmill setup, including legacy ProForm actions."""
import voluptuous as vol
from homeassistant.exceptions import HomeAssistantError

from .drivers import DRIVERS, ProForm
from .monitor import Monitor

DOMAIN = "proform_ble"


async def async_setup(hass, config):
    """Register model-specific actions under their existing service names."""
    async def transition(call):
        target_id = call.data.get("config_entry_id")
        entries = [
            entry.runtime_data
            for entry in hass.config_entries.async_entries(DOMAIN)
            if (target_id is None or entry.entry_id == target_id)
            and getattr(entry, "runtime_data", None) is not None
            and call.service in entry.runtime_data.driver.transitions
        ]
        if len(entries) != 1:
            raise HomeAssistantError("Select exactly one loaded ProForm treadmill")
        key, target = entries[0].driver.transitions[call.service]
        await entries[0].controls.set(key, target)

    schema = vol.Schema({vol.Optional("config_entry_id"): str})
    for service in ProForm.transitions:
        hass.services.async_register(DOMAIN, service, transition, schema=schema)
    return True


async def async_setup_entry(hass, entry):
    profile = entry.data.get("profile", ProForm.profile)
    driver = DRIVERS.get(profile)
    if driver is None:
        raise HomeAssistantError("This treadmill profile is no longer supported")
    monitor = Monitor(hass, entry.data["address"], entry.data.get("receiver"), driver)
    entry.runtime_data = monitor
    await hass.config_entries.async_forward_entry_setups(entry, driver.platforms)
    return True


async def async_unload_entry(hass, entry):
    monitor = entry.runtime_data
    await monitor.stop()
    return await hass.config_entries.async_unload_platforms(entry, monitor.driver.platforms)
