#!/usr/bin/env python3
"""Check motor-command exclusion and connection cleanup with a fake client."""
import asyncio
import importlib
import importlib.util
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace


def module(name, **members):
    value = ModuleType(name)
    value.__dict__.update(members)
    sys.modules[name] = value
    return value


class Coordinator:
    def __init__(self, hass, *args, **kwargs):
        self.hass = hass
        self.data = None

    def async_update_listeners(self):
        pass

    def async_set_updated_data(self, reading):
        self.data = reading

    def async_set_update_error(self, error):
        self.error = error


class UpdateFailed(Exception):
    pass


class Hass:
    def async_create_background_task(self, coroutine, name, **kwargs):
        return asyncio.create_task(coroutine, name=name)


module("homeassistant")
module("voluptuous", Schema=lambda value: value, Optional=lambda value: value)
module("homeassistant.exceptions", HomeAssistantError=UpdateFailed)
module("homeassistant.components", bluetooth=SimpleNamespace(
    async_ble_device_from_address=lambda *args, **kwargs: object()))
module("homeassistant.helpers")
module("homeassistant.helpers.update_coordinator", DataUpdateCoordinator=Coordinator,
       UpdateFailed=UpdateFailed)
client = None
establish_calls = 0


async def establish(*args, **kwargs):
    global establish_calls
    establish_calls += 1
    assert kwargs["pair"] is False
    return client


module("bleak_retry_connector", BleakClientWithServiceCache=object, establish_connection=establish)
package = module("proform_test")
package.__path__ = [str(Path(__file__).resolve().parent.parent / "custom_components/proform_ble")]
monitor = importlib.import_module("proform_test.monitor")
protocol = importlib.import_module("proform_test.protocol")
pitpat = importlib.import_module("proform_test.drivers.pitpat")


async def fast_sleep(delay):
    await asyncio.sleep(0)


monitor.asyncio = SimpleNamespace(Event=asyncio.Event, wait_for=asyncio.wait_for,
    CancelledError=asyncio.CancelledError, sleep=fast_sleep)


class Client:
    is_connected = True
    _backend = object()

    def __init__(self, fail=False):
        self.fail = fail
        self.writes = []
        self.disconnects = 0
        self.services = SimpleNamespace(get_service=lambda uuid: uuid == protocol.SERVICE)

    async def start_notify(self, uuid, callback):
        assert uuid == protocol.NOTIFY
        self.callback = callback

    async def write_gatt_char(self, uuid, payload, response):
        assert uuid == protocol.WRITE and response is True
        if self.fail:
            raise RuntimeError("Transport failed")
        self.writes.append(payload)
        if len(self.writes) >= len(protocol.INIT) + 3:
            raw=bytearray(53)
            raw[:8]=bytes.fromhex("0104023104310202")
            raw[8:12]=bytes.fromhex("e2015802")
            raw[25:27]=(482).to_bytes(2,"little")
            raw[-1]=sum(raw[4:-1])&255
            self.callback(None,bytes((254,2,len(raw),4)))
            for pos in range(0,len(raw),18):
                part=raw[pos:pos+18]
                self.callback(None,bytes((255 if pos+18>=len(raw) else pos//18,len(part)))+part+bytes(18-len(part)))

    async def disconnect(self):
        self.disconnects += 1


async def main():
    global client
    client = Client()
    reader = monitor.Monitor(Hass(), "test-address")
    await reader.start()
    assert reader.data.speed == 4.82 and reader.data.incline == 6
    try:
        await reader.driver._write(b"arbitrary control bytes")
        raise AssertionError("Expected command rejection")
    except ValueError:
        pass
    await reader.stop()
    assert client.disconnects == 1
    # Losing a valid session must release controls and publish Session off;
    # never retry and retake the console after a physical iFit disconnect.
    client = Client()
    before = establish_calls
    await reader.start()
    reader.controls.enable(True)
    task = reader.task
    client.is_connected = False
    await asyncio.wait_for(task, 1)
    await asyncio.sleep(0)
    assert reader.task is None and client.disconnects == 1
    assert not reader.controls.enabled and reader.end_reason == "connection_lost"
    assert establish_calls == before + 1
    # A new connection is allowed only after another explicit start.
    client = Client()
    await reader.start()
    assert establish_calls == before + 2 and reader.end_reason is None
    await reader.stop()
    assert all(packet in protocol.INIT or packet in protocol.POLL for packet in client.writes)
    # A deliberate second session must await fresh telemetry, not reuse ready/data.
    client = Client()
    await reader.start()
    assert reader.data.speed == 4.82
    await reader.stop()
    assert client.disconnects == 1
    spec=importlib.util.spec_from_file_location("proform_test.entry_setup", Path(__file__).resolve().parent.parent / "custom_components/proform_ble/__init__.py")
    setup=importlib.util.module_from_spec(spec);setup.__package__="proform_test";spec.loader.exec_module(setup)
    async def forward(entry, platforms):
        expected = {"sensor", "switch", "number", "button"} if entry.entry_id != "pitpat" else {"sensor", "switch"}
        assert set(platforms) == expected
    hass=Hass();hass.config_entries=SimpleNamespace(async_forward_entry_setups=forward)
    entry=SimpleNamespace(data={"address":"test-address"}, entry_id="proform")
    await setup.async_setup_entry(hass,entry)
    assert entry.runtime_data.task is None and not entry.runtime_data.last_update_success
    registered={}
    hass.services=SimpleNamespace(async_register=lambda domain,name,handler,**kwargs: registered.setdefault(name,handler))
    second = SimpleNamespace(data={"address": "other", "profile": pitpat.PitPat.profile}, entry_id="pitpat")
    await setup.async_setup_entry(hass, second)
    hass.config_entries.async_entries=lambda domain: [entry, second]
    await setup.async_setup(hass,{})
    assert set(registered)=={"pause_workout","show_workout_summary","quick_speed_at_1_mph"}
    calls=[]
    async def set_control(key,value): calls.append((key,value))
    entry.runtime_data.controls.set=set_control
    for service in registered:
        await registered[service](SimpleNamespace(service=service, data={}))
    assert calls==[("pause",3),("summary",4),("quick_speed",1.6)]
    try:
        await registered["pause_workout"](SimpleNamespace(service="pause_workout", data={"config_entry_id": "pitpat"}))
        raise AssertionError("PitPat may not receive a ProForm action")
    except UpdateFailed as error:
        assert "exactly one" in str(error)
    await registered["pause_workout"](SimpleNamespace(service="pause_workout", data={"config_entry_id": "proform"}))
    assert calls[-1] == ("pause", 3)

    class PushClient(Client):
        def __init__(self):
            super().__init__()
            self.services = SimpleNamespace(get_service=lambda uuid: uuid == pitpat.SERVICE)

        async def start_notify(self, uuid, callback):
            assert uuid == pitpat.NOTIFY
            packet = bytearray(31)
            packet[3:5] = (1600).to_bytes(2, "big")
            packet[5:7] = (2000).to_bytes(2, "big")
            packet[7:11] = (125).to_bytes(4, "big")
            packet[26] = 8
            callback(None, packet)

    client = PushClient()
    await second.runtime_data.start()
    assert second.runtime_data.data.belt_speed == 1.6
    assert second.runtime_data.data.speed == 2
    assert second.runtime_data.data.distance == 125
    assert entry.runtime_data.data is None
    await second.runtime_data.stop()
    assert client.disconnects == 1 and client.writes == []


    client = Client(fail=True)
    reader = monitor.Monitor(Hass(), "test-address")
    try:
        await reader.start()
        raise AssertionError("Expected validation failure")
    except UpdateFailed:
        assert client.disconnects == 1 and reader.task is None
        assert reader.end_reason == "connection_failed"
        assert not reader.driver.responses.last_summary
    print("PASS: telemetry validation, fixed request allowlist, no pairing, stop/failure cleanup, session-off publication and no automatic reconnect")


asyncio.run(main())
