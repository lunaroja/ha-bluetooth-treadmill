#!/usr/bin/env python3
"""Synthetic sensor metadata and availability checks without a BLE connection."""
import importlib
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace


def module(name, **members):
    obj = ModuleType(name)
    obj.__dict__.update(members)
    sys.modules[name] = obj
    return obj


class CoordinatorEntity:
    def __init__(self, monitor):
        self.coordinator = monitor

    @property
    def available(self):
        return self.coordinator.last_update_success


module("homeassistant")
module("homeassistant.components")
module("homeassistant.components.sensor", SensorEntity=type("SensorEntity", (), {}),
       SensorDeviceClass=SimpleNamespace(SPEED="speed", DURATION="duration", DISTANCE="distance", ENUM="enum"),
       SensorStateClass=SimpleNamespace(MEASUREMENT="measurement", TOTAL_INCREASING="total_increasing"))
module("homeassistant.helpers")
module("homeassistant.helpers.entity", DeviceInfo=dict)
module("homeassistant.helpers.update_coordinator", CoordinatorEntity=CoordinatorEntity)
package=module("workout_test")
package.__path__=[str(Path(__file__).resolve().parent.parent / "custom_components/proform_ble")]
sensor=importlib.import_module("workout_test.sensor")
protocol=importlib.import_module("workout_test.protocol")
driver = SimpleNamespace(name="ProForm 505 CST", manufacturer="ProForm", model="PFTL60916")
monitor=SimpleNamespace(address="SYNTHETIC", data=protocol.Reading(0,0), last_update_success=True, driver=driver)
for key,unit,kind in (("elapsed_time","s","duration"),("distance","m","distance"),("calories","kcal",None),("average_incline","%",None)):
    entity=sensor.ProFormWorkoutSensor(monitor,key,key,unit,kind)
    assert not entity.available
    monitor.data=protocol.Reading(0,0,elapsed_time=0,distance=0,calories=0,average_incline=0)
    assert entity.available and entity.native_value==0
    assert entity._attr_state_class==("measurement" if key=="average_incline" else "total_increasing")
    assert entity._attr_native_unit_of_measurement==unit and entity._attr_device_class==kind
    assert entity._attr_unique_id == f"SYNTHETIC_{key}"
    assert entity._attr_device_info["identifiers"]=={("proform_ble","SYNTHETIC")}
    monitor.last_update_success=False
    assert not entity.available
    monitor.last_update_success=True
    monitor.data=protocol.Reading(0,0)
print("PASS: resettable session metadata, stable device identifiers, zero is valid, per-field/disconnect availability")
