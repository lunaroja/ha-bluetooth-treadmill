# SPDX-License-Identifier: GPL-3.0-only
"""Reported console settings, not independent belt/deck feedback."""
from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from .entity import ProFormEntity

MEASUREMENTS = {
    "speed": ("Speed setting", "km/h", SensorDeviceClass.SPEED),
    "belt_speed": ("Belt speed", "km/h", SensorDeviceClass.SPEED),
    "incline": ("Incline setting", "%", None),
    "elapsed_time": ("Workout elapsed time", "s", SensorDeviceClass.DURATION),
    "distance": ("Workout distance", "m", SensorDeviceClass.DISTANCE),
    "calories": ("Workout console calories", "kcal", None),
    "average_incline": ("Workout average incline", "%", None),
    "steps": ("Workout steps", None, None),
}
WORKOUT_KEYS = {"elapsed_time", "distance", "calories", "average_incline", "steps"}


async def async_setup_entry(hass, entry, async_add_entities):
    monitor = entry.runtime_data
    entities = []
    for key in monitor.driver.sensors:
        if key == "console_mode":
            entities.append(ProFormConsoleMode(monitor))
        else:
            entity_type = ProFormWorkoutSensor if key in WORKOUT_KEYS else ProFormSensor
            entities.append(entity_type(monitor, key, *MEASUREMENTS[key]))
    async_add_entities(entities)


class ProFormSensor(ProFormEntity, SensorEntity):
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, monitor, key, name, unit, device_class):
        super().__init__(monitor, key, name)
        self.key = key
        self._attr_native_unit_of_measurement = unit
        self._attr_device_class = device_class

    @property
    def native_value(self):
        return getattr(self.coordinator.data, self.key) if self.coordinator.data else None


class ProFormConsoleMode(ProFormEntity, SensorEntity):
    """A fresh console report; unavailable outside an explicit BLE session."""
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_icon = "mdi:state-machine"

    def __init__(self, monitor):
        super().__init__(monitor, "console_mode", "Console mode")
        self._attr_options = list(monitor.driver.modes.values())

    @property
    def native_value(self):
        reading = self.coordinator.data
        return self.coordinator.driver.modes.get(reading.console_mode, "Unknown") if reading else None

    @property
    def extra_state_attributes(self):
        reading = self.coordinator.data
        return {"mode_code": reading.console_mode} if self.available and reading else {}


class ProFormWorkoutSensor(ProFormSensor):
    """Console session counters; no estimated totals or persistence across loss."""

    def __init__(self, monitor, key, name, unit, device_class):
        super().__init__(monitor, key, name, unit, device_class)
        self._attr_state_class = (
            SensorStateClass.MEASUREMENT if key == "average_incline"
            else SensorStateClass.TOTAL_INCREASING
        )
        self._attr_suggested_display_precision = 2 if key == "calories" else 0

    @property
    def available(self):
        return super().available and self.native_value is not None
