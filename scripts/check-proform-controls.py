#!/usr/bin/env python3
"""Verify command bytes, bounds, no implicit starts, acknowledgements and no replay."""
import asyncio
import importlib
from pathlib import Path
import sys
from time import monotonic
from types import ModuleType, SimpleNamespace

class HAError(Exception):
    pass
for name in ("homeassistant", "homeassistant.exceptions", "proform_control_test"):
    sys.modules[name] = ModuleType(name)
sys.modules["homeassistant.exceptions"].HomeAssistantError = HAError
sys.modules["proform_control_test"].__path__ = [str(Path(__file__).resolve().parent.parent / "custom_components/proform_ble")]
protocol = importlib.import_module("proform_control_test.protocol")
Controls = importlib.import_module("proform_control_test.control").Controls

async def rejected(coro, text):
    try:
        await coro
    except HAError as error:
        assert text in str(error), str(error)
    else:
        raise AssertionError("Command should have been rejected")

async def main():
    assert protocol.control_packets("speed", 4.82)[1].hex() == "ff0d020402090409020101e20100f40000000000"
    assert protocol.control_packets("incline", 6)[1].hex() == "ff0d0204020904090201025802006c0000000000"
    assert protocol.control_packets("speed", 0)[1][14] == 0x11
    for key, value in [("speed", -1), ("speed",16.1), ("incline",10.1), ("incline",float('nan')), ("speed",float('inf')), ("start",1)]:
        try:
            protocol.control_packets(key,value)
            raise AssertionError("Out-of-range accepted")
        except ValueError:
            pass
    writes=[]
    async def write(uuid, payload, response):
        writes.append(payload)
    reader=SimpleNamespace(client=SimpleNamespace(is_connected=True,write_gatt_char=write),
        write_uuid=protocol.WRITE,last_packet=monotonic(),data=protocol.Reading(0,6),async_update_listeners=lambda:None)
    c=Controls(reader)
    def report(reading):
        # Mirror the monitor notification path: each report refreshes live data.
        reader.last_packet=monotonic()
        reader.data=reading
        c.report(reading)
    await rejected(c.set("incline",5.5),"Enable controls")
    c.enable(True)
    reader.data=protocol.Reading(0,0,8)
    await rejected(c.set("start",1.6),"missing safety key")
    await rejected(c.set("speed",1.6),"missing safety key")
    await rejected(c.set("incline",0.5),"missing safety key")
    c.validate("speed",0)  # Stop stays allowed; this check sends no writes.
    reader.data=protocol.Reading(0,6)
    await rejected(c.set("speed",1.6),"Use Start")
    reader.data=protocol.Reading(3.22,6)
    reader.last_packet=monotonic()-6
    await rejected(c.set("speed",3.38),"Fresh")
    reader.last_packet=monotonic()
    task=asyncio.create_task(c.set("incline",5.5));await asyncio.sleep(0)
    await rejected(c.set("speed",3.38),"Another command")
    report(protocol.Reading(3.22,5.5))
    assert not task.done(), "Old data must not acknowledge an unsent command"
    await c.dispatch()
    assert writes == list(protocol.AUTH) + list(protocol.control_packets("incline",5.5)) and not task.done()
    report(protocol.Reading(3.22,6));assert not task.done()
    report(protocol.Reading(3.22,5.5));assert not task.done()
    report(protocol.Reading(3.22,6));assert c.matched_since is None
    report(protocol.Reading(3.22,5.5));c.matched_since=monotonic()-3.1
    report(protocol.Reading(3.22,5.5));await task
    task=asyncio.create_task(c.set("speed",3.38));await asyncio.sleep(0)
    c.reset();await rejected(task,"disabled")
    before=len(writes);await c.dispatch();assert len(writes)==before
    c.enable(True)
    task=asyncio.create_task(c.set("incline",5));await asyncio.sleep(0)
    c.until=0
    await c.dispatch();await rejected(task,"Enable controls")
    # Stop bypasses the enable switch and supersedes a pending adjustment.
    c.enable(True)
    old=asyncio.create_task(c.set("incline",5));await asyncio.sleep(0)
    stop=asyncio.create_task(c.set("speed",0));await asyncio.sleep(0)
    await rejected(old,"Superseded")
    await c.dispatch();report(protocol.Reading(0,5.5));c.matched_since=monotonic()-3.1
    report(protocol.Reading(0,5.5));await stop
    # A canceled request is never sent later.
    task=asyncio.create_task(c.set("incline",5));await asyncio.sleep(0)
    task.cancel()
    try: await task
    except asyncio.CancelledError: pass
    before=len(writes);await c.dispatch();assert len(writes)==before
    # Start is explicit, fixed speed/zero incline, enabled and stopped only.
    reader.data=protocol.Reading(0,0)
    start=asyncio.create_task(c.set("start",1.6));await asyncio.sleep(0)
    before=len(writes);await c.dispatch();assert writes[before:]==list(protocol.CONTROL_RESET+protocol.START)
    report(protocol.Reading(1.6,1));assert c.matched_since is None
    report(protocol.Reading(1.6,0));c.matched_since=monotonic()-3.1
    report(protocol.Reading(1.6,0));await start
    reader.last_packet=monotonic()
    reader.data=protocol.Reading(1.6,0)
    await rejected(c.set("start",1.6),"stopped belt")
    # Named transitions acknowledge mode AND zero speed, never speed alone.
    report(protocol.Reading(1.6,0,2))
    task=asyncio.create_task(c.set("pause",3));await asyncio.sleep(0)
    before=len(writes);await c.dispatch();assert writes[before:]==list(protocol.PAUSE)
    report(protocol.Reading(0,0,2));assert c.matched_since is None
    report(protocol.Reading(1.6,0,3));assert c.matched_since is None
    report(protocol.Reading(0,0,3));c.matched_since=monotonic()-3.1
    report(protocol.Reading(0,0,3));await task
    task=asyncio.create_task(c.set("summary",4));await asyncio.sleep(0)
    before=len(writes);await c.dispatch();assert writes[before:]==list(protocol.SUMMARY)
    report(protocol.Reading(0,0,3));assert c.matched_since is None
    report(protocol.Reading(0,0,4));c.matched_since=monotonic()-3.1
    report(protocol.Reading(0,0,4));await task
    report(protocol.Reading(0,0,1))
    await rejected(c.set("summary",4),"paused workout")
    await rejected(c.set("pause",3),"active or paused")
    report(protocol.Reading(0,0,8))
    await rejected(c.set("pause",3),"missing safety key")
    await rejected(c.set("summary",4),"missing safety key")
    await rejected(c.set("quick_speed",1.6),"missing safety key")
    # Speed-only test is fixed, stopped-only and sends no mode/reset frames.
    for invalid in (0,1,3.2,float('nan'),float('inf')):
        try:
            c.validate('quick_speed',invalid)
        except ValueError:
            pass
        else:
            raise AssertionError('Unbounded Quick Speed target accepted')
    for mode in (1,3,4):
        report(protocol.Reading(0,7,mode))
        task=asyncio.create_task(c.set("quick_speed",1.6));await asyncio.sleep(0)
        before=len(writes);await c.dispatch()
        assert writes[before:]==list(protocol.control_packets("speed",1.6))
        report(protocol.Reading(0,7,mode));assert c.matched_since is None
        report(protocol.Reading(1.6,7,mode));c.matched_since=monotonic()-3.1
        report(protocol.Reading(1.6,7,mode));await task
        await rejected(c.set("quick_speed",1.6),"requires stopped")
    report(protocol.Reading(0,0,7))
    await rejected(c.set("quick_speed",1.6),"requires stopped")
    report(protocol.Reading(1.6,0,2))
    # A transport failure fails the caller without leaving a replayable request.
    async def fail_write(*args, **kwargs):
        raise RuntimeError("Lost BLE transport")
    reader.client.write_gatt_char=fail_write
    task=asyncio.create_task(c.set("incline",5));await asyncio.sleep(0)
    try:
        await c.dispatch()
    except RuntimeError:
        pass
    await rejected(task,"write failed")
    # Stop can supersede a Start while the console is still activating.
    c.reset()
    c.enable(True)
    report(protocol.Reading(0, 0, 1))
    activating = asyncio.Event()
    finish_activation = asyncio.Event()
    activation_writes = []

    async def pause_activation(uuid, payload, response):
        activation_writes.append(payload)
        if len(activation_writes) == 1:
            activating.set()
            await finish_activation.wait()

    reader.client.write_gatt_char = pause_activation
    start = asyncio.create_task(c.set("start", 1.6))
    await asyncio.sleep(0)
    sender = asyncio.create_task(c.dispatch())
    await activating.wait()
    stop = asyncio.create_task(c.set("speed", 0))
    await asyncio.sleep(0)
    await rejected(start, "Superseded by Stop")
    finish_activation.set()
    await sender
    assert activation_writes == list(protocol.AUTH)
    await c.dispatch()
    assert activation_writes == list(protocol.AUTH + protocol.STOP)
    report(protocol.Reading(0, 0, 1))
    c.matched_since = monotonic() - 3.1
    report(protocol.Reading(0, 0, 1))
    await stop

    # Unloading during a split write fails the waiter immediately.
    writing=asyncio.Event()
    async def blocking_write(*args, **kwargs):
        writing.set()
        await asyncio.Event().wait()
    reader.client.write_gatt_char=blocking_write
    task=asyncio.create_task(c.set("incline",5));await asyncio.sleep(0)
    sender=asyncio.create_task(c.dispatch());await writing.wait()
    sender.cancel()
    try: await sender
    except asyncio.CancelledError: pass
    await rejected(task,"Connection ended")
    c.reset()
    assert not c.enabled and c.pending is None and c.active is None
    print("PASS: exact QZ packets/checksums, bounds/nonfinite values, enable expiry, stale data, no implicit starts, serialized writes, steady reported-setting acknowledgement/opposite cancellation, Stop priority and no replay")

asyncio.run(main())
