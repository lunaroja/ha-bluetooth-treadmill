#!/usr/bin/env python3
"""Check complete reported-setting decoding and reject partial target echoes."""
import importlib.util
from pathlib import Path
import sys
path=Path(__file__).resolve().parent.parent/'custom_components/proform_ble/protocol.py'
spec=importlib.util.spec_from_file_location('proform_protocol',path)
protocol=importlib.util.module_from_spec(spec);sys.modules[spec.name]=protocol;spec.loader.exec_module(protocol)

def response(current=161,target=200,incline=500,page=0x31,mode=0,elapsed=0xffffffff,distance=0xffffffff,calories=0xffffffff,average=0xffff):
    raw=bytearray(page+4)
    raw[:8]=bytes((1,4,2,page,4,page,2,2))
    raw[8:10]=target.to_bytes(2,'little')
    raw[10:12]=incline.to_bytes(2,'little')
    raw[14:18]=distance.to_bytes(4,'little')
    raw[22]=mode
    raw[27:31]=elapsed.to_bytes(4,'little')
    raw[31:35]=calories.to_bytes(4,'little')
    raw[37:39]=average.to_bytes(2,'little')
    raw[25:27]=current.to_bytes(2,'little')
    raw[-1]=sum(raw[4:-1])&255
    return bytes(raw)

def frames(raw):
    chunks=[bytes((254,2,len(raw),1+(len(raw)+17)//18))]
    for pos in range(0,len(raw),18):
        part=raw[pos:pos+18]
        chunks.append(bytes((255 if pos+18>=len(raw) else pos//18,len(part)))+part+bytes(18-len(part)))
    return chunks

for page in (0x31,0x34):
    raw=response(page=page)
    assert protocol.decode(raw)==protocol.Reading(2,5)
    assert protocol.decode(raw).speed == 2, 'Report the console setting, not unverified field 16'
    reader=protocol.ResponseReader()
    parts=frames(raw)
    for part in parts[:-1]: assert reader.feed(part) is None
    assert reader.feed(parts[-1])==protocol.Reading(2,5)
    for bad in [raw[:-1],raw+bytes(1),raw[:20],bytes(len(raw))]:assert protocol.decode(bad) is None
assert protocol.decode(response(current=0,target=0,incline=0))==protocol.Reading(0,0)
assert protocol.decode(response(target=1609)).speed==16.09
for raw in [response(target=1700),response(incline=1001),response(incline=65535)]:assert protocol.decode(raw) is None
bad=bytearray(response());bad[25]^=1;assert protocol.decode(bad) is None
r=protocol.ResponseReader();ps=frames(response());r.feed(ps[0]);r.feed(ps[2]);assert r.feed(ps[-1]) is None
r.feed(bytes((254,2,255,15)));assert r.remaining==0
# Every telemetry request must be a metadata request or a WRITE_AND_READ
# with an empty write bitmap. Authentication/reset belong outside this path.
for packets in (protocol.INIT,protocol.POLL):
    raw=bytearray()
    for packet in packets:
        if packet[0]==254: raw=bytearray()
        else:
            raw.extend(packet[2:2+packet[1]])
            if packet[0]==255:
                assert raw[6] in (0x81,0x80,0x88,0x82,0x84,2)
                if raw[6]==2:assert raw[7]==0,'State-changing telemetry request'
assert len(protocol.INIT)==13 and len(protocol.POLL)==6
start=protocol.START[-1][2:19]
assert len(start)==17 and start[-1]==sum(start[4:-1])&255
assert start[7:10]==bytes.fromhex('020310')
assert int.from_bytes(start[10:12],'little')==160 and int.from_bytes(start[12:14],'little')==0 and start[14]==2
print('PASS: complete framing/checksum, console-setting vs unverified field 16, partial/malformed/out-of-order rejection, read-only initialization, bounds and fixed low-speed Start')

assert protocol.STOP[-2:]==protocol.control_packets("speed",0)
for frame,mode in zip(protocol.STOP[1:-2:2],(3,4,1),strict=True):
    stop_mode=frame[2:15]
    assert stop_mode[7:10]==bytes.fromhex("020010") and stop_mode[10]==mode
    assert stop_mode[-1]==sum(stop_mode[4:-1])&255

print("PASS: complete QZ-derived Active Start and finalized Stop, reset commands restricted to explicit Start")

for mode, label in [(1,"Idle"),(2,"Active"),(8,"Missing safety key"),(255,"Unknown")]:
    reading=protocol.decode(response(mode=mode))
    assert reading.console_mode==mode
    assert protocol.CONSOLE_MODES.get(reading.console_mode,"Unknown")==label
print("PASS: checksummed console modes, missing safety key and unknown numeric mode")

# Synthetic counters cross byte/word boundaries; both response lengths share
# the fixed bitmap prefix. Missing one field must not erase other telemetry.
for page in (0x31, 0x34):
    value=protocol.decode(response(page=page,elapsed=3601,distance=12345,calories=12207031,average=425))
    assert value.elapsed_time==3601 and value.distance==12345
    assert abs(value.calories-125)<0.00001 and value.average_incline==4.25
    for field,limit in (("elapsed",86400),("distance",100000),("calories",976562500),("average",1000)):
        key={"elapsed":"elapsed_time","average":"average_incline"}.get(field,field)
        assert getattr(protocol.decode(response(page=page,**{field:limit})),key) is not None
        assert getattr(protocol.decode(response(page=page,**{field:limit+1})),key) is None
    # Reset is the console's authoritative value, never carry an old maximum.
    r=protocol.ResponseReader()
    for payload in (response(page=page,elapsed=7200,distance=5000), response(page=page,elapsed=0,distance=0)):
        for part in frames(payload): result=r.feed(part)
    assert result.elapsed_time==0 and result.distance==0
    assert result.calories is None and result.average_incline is None
    assert set(r.last_summary)=={"page","requested_speed_kmh","candidate_field_16_kmh","incline_setting_percent","console_mode"}
bad=bytearray(response());bad[5]-=1;bad[-1]=sum(bad[4:-1])&255
assert protocol.decode(bad) is None
print("PASS: synthetic 32-bit session counters, calorie scaling, field-level availability/bounds, reset without carryover, diagnostics privacy")

# Preserve bounded, allowlisted response metadata even when it is not telemetry.
r=protocol.ResponseReader()
short=bytes.fromhex('01040205040502030e')
for chunk in frames(short): assert r.feed(chunk) is None
assert list(r.response_events)==[{'sequence':1,'command':2,'status':3,'length':9,'telemetry':False}]
assert not r.last_summary
bad=bytearray(short);bad[-1]^=1
for chunk in frames(bad):r.feed(chunk)
assert r.response_sequence==1
identity=bytearray(short);identity[6]=0x95;identity[-1]=sum(identity[4:-1])&255
for chunk in frames(identity):r.feed(chunk)
assert r.response_sequence==1
for _ in range(40):
    for chunk in frames(response()):r.feed(chunk)
assert len(r.response_events)==32 and r.response_sequence==41
assert all(set(e)=={'sequence','command','status','length','telemetry'} for e in r.response_events)
print('PASS: non-telemetry response status, checksum/header allowlist, bounded metadata and no payload/identity capture')
