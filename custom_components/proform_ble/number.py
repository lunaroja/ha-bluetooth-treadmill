# SPDX-License-Identifier: GPL-3.0-only
"""Measured settings, written only on explicit user action."""
from homeassistant.components.number import NumberEntity, NumberMode
from .entity import ProFormEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([ProFormNumber(entry.runtime_data, "speed"),
                        ProFormNumber(entry.runtime_data, "incline")])


class ProFormNumber(ProFormEntity, NumberEntity):
    _attr_mode = NumberMode.BOX
    _attr_native_min_value = 0

    def __init__(self, monitor, key):
        super().__init__(monitor, f"{key}_control", f"{key.title()} control")
        self.key = key
        self._attr_native_max_value = 10
        self._attr_native_step = 0.1 if key == "speed" else 0.5
        self._attr_native_unit_of_measurement = "mph" if key == "speed" else "%"
        self._attr_icon = "mdi:speedometer" if key == "speed" else "mdi:angle-acute"

    @property
    def native_value(self):
        reading = self.coordinator.data
        if reading is None:
            return None
        return round(reading.speed / 1.609344, 1) if self.key == "speed" else reading.incline

    async def async_set_native_value(self, value):
        await self.coordinator.controls.set(self.key, value * 1.609344 if self.key == "speed" else value)
