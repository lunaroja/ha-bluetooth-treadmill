# SPDX-License-Identifier: GPL-3.0-only
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity


class ProFormEntity(CoordinatorEntity):
    _attr_has_entity_name = True

    def __init__(self, monitor, key, name):
        super().__init__(monitor)
        self._attr_name = name
        self._attr_unique_id = f"{monitor.address}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={("proform_ble", monitor.address)},
            name=monitor.driver.name, manufacturer=monitor.driver.manufacturer, model=monitor.driver.model,
        )
