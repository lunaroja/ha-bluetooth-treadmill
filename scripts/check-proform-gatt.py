#!/usr/bin/env python3
"""Exercise inspection boundaries and disconnect cleanup without Bluetooth."""
import asyncio
import importlib.util
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace


def module(name, **members):
    value = ModuleType(name)
    value.__dict__.update(members)
    sys.modules[name] = value
    return value


class Flow:
    def __init_subclass__(cls, **kwargs):
        pass


device = object()
connect_calls = []
client = None


async def establish(*args, **kwargs):
    connect_calls.append((args, kwargs))
    return client


module("voluptuous")
module("homeassistant")
package = module("inspection")
package.__path__ = [str(Path(__file__).resolve().parent.parent / "custom_components/proform_ble")]
module("inspection.drivers", detect_driver=lambda info: None)
bluetooth = SimpleNamespace(async_ble_device_from_address=lambda *a, **k: device)
module("homeassistant.components", bluetooth=bluetooth)
module("homeassistant.config_entries", ConfigFlow=Flow)
module("bleak_retry_connector", BleakClientWithServiceCache=object,
       establish_connection=establish)
path = Path(__file__).resolve().parent.parent / "custom_components/proform_ble/config_flow.py"
spec = importlib.util.spec_from_file_location("inspection.config_flow", path)
inspection = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inspection)


class Client:
    def __init__(self, fail=False):
        self.fail = fail
        self.reads = []
        self.disconnected = 0
        self.services = [SimpleNamespace(uuid="00001533-1412-efde-1523-785feabcd123", characteristics=[
            SimpleNamespace(uuid=next(iter(inspection.IDENTITY)), properties=["read"]),
            SimpleNamespace(uuid="00002a25-0000-1000-8000-00805f9b34fb", properties=["read"]),
            SimpleNamespace(uuid="00001534-1412-efde-1523-785feabcd123", properties=["write"]),
        ])]

    async def read_gatt_char(self, characteristic):
        self.reads.append(characteristic.uuid)
        if self.fail:
            raise RuntimeError("Read failed")
        return b"ProForm\x00"

    async def disconnect(self):
        self.disconnected += 1


async def main():
    global client, device
    client = Client()
    result = await inspection.inspect_device(None, "test-address")
    assert result["identity"] == {"manufacturer": "ProForm"}
    assert client.reads == [next(iter(inspection.IDENTITY))]
    assert client.disconnected == 1
    assert connect_calls[0][1]["pair"] is False
    assert connect_calls[0][1]["ble_device_callback"]() is device
    client = Client(fail=True)
    try:
        await inspection.inspect_device(None, "test-address")
        raise AssertionError("Expected read failure")
    except RuntimeError:
        assert client.disconnected == 1
    device = None
    before = len(connect_calls)
    try:
        await inspection.inspect_device(None, "test-address")
        raise AssertionError("Expected unavailable failure")
    except ValueError:
        assert len(connect_calls) == before
    print("PASS: native resolution, no pairing, identity allowlist, read-failure disconnect and unavailable handling")


asyncio.run(main())
