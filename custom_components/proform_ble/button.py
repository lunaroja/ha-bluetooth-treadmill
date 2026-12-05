# SPDX-License-Identifier: GPL-3.0-only
from homeassistant.components.button import ButtonEntity
from .entity import ProFormEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([ProFormStop(entry.runtime_data), ProFormStart(entry.runtime_data)])


class ProFormStop(ProFormEntity, ButtonEntity):
    _attr_icon = "mdi:stop-circle"

    def __init__(self, monitor):
        super().__init__(monitor, "stop", "Stop")

    async def async_press(self):
        await self.coordinator.controls.set("speed", 0)
        await self.coordinator.stop()


class ProFormStart(ProFormEntity, ButtonEntity):
    _attr_icon = "mdi:play-circle"

    def __init__(self, monitor):
        super().__init__(monitor, "start", "Start at 1 mph")

    async def async_press(self):
        await self.coordinator.controls.set("start", 1.6)
