# SPDX-License-Identifier: GPL-3.0-only
from homeassistant.components.switch import SwitchEntity
from .entity import ProFormEntity


async def async_setup_entry(hass, entry, async_add_entities):
    monitor = entry.runtime_data
    entities = [ProFormSession(monitor)]
    if "button" in monitor.driver.platforms:
        entities.append(ProFormControlEnable(monitor))
    async_add_entities(entities)


class ProFormControlEnable(ProFormEntity, SwitchEntity):
    _attr_icon = "mdi:gesture-tap-button"

    def __init__(self, monitor):
        super().__init__(monitor, "enable_controls", "Enable controls for 5 minutes")

    @property
    def is_on(self):
        return self.coordinator.controls.enabled

    async def async_turn_on(self, **kwargs):
        self.coordinator.controls.enable(True)

    async def async_turn_off(self, **kwargs):
        self.coordinator.controls.enable(False)


class ProFormSession(ProFormEntity, SwitchEntity):
    _attr_icon = "mdi:bluetooth-connect"

    def __init__(self, monitor):
        super().__init__(monitor, "bluetooth_session", "Bluetooth session")
        self._attr_extra_state_attributes = {
            "instructions": "Connect for monitoring or control; disconnect to release the console. Off after Home Assistant restart.",
        }

    @property
    def available(self):
        return True

    @property
    def is_on(self):
        return bool(self.coordinator.task and not self.coordinator.task.done())

    async def async_turn_on(self, **kwargs):
        await self.coordinator.start()
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs):
        await self.coordinator.stop()
        self.async_write_ha_state()
