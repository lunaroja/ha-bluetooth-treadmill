# SPDX-License-Identifier: GPL-3.0-only
"""505 CST telemetry profile, adapted from QZ's proformtreadmill driver.

Source: cagnulein/qdomyos-zwift, commit
14ae0d0a309f92c46d1e73d8262f321a8169422a.
Includes read-only discovery/polling and bounded explicit control commands.
Session-reset writes are restricted to explicit stopped-belt Start. No calibration.
"""
from dataclasses import dataclass
from collections import deque
import math

SERVICE = "00001533-1412-efde-1523-785feabcd123"
WRITE = "00001534-1412-efde-1523-785feabcd123"
NOTIFY = "00001535-1412-efde-1523-785feabcd123"

# Metadata and read-only limits query. The original captured initialization also
# writes undocumented fields 108 and 95; those writes stopped an active workout
# during testing and must never be sent by the monitoring path.
INIT = tuple(bytes.fromhex(value) for value in (
    "fe020802",
    "ff08020402040204818700000000000000000000",
    "fe020802",
    "ff08020402040404808800000000000000000000",
    "fe020802",
    "ff08020402040404889000000000000000000000",
    "fe020a02",
    "ff0a0204020602068200008a0000000000000000",
    "fe020a02",
    "ff0a0204020602068400008c0000000000000000",
    "fe021703",
    "001202040213041302000d001000d81c480000e0",
    "ff05000000106200000000000000000000000000",
))

# Activation is separate and sent only for an explicitly enabled control session.
AUTH = tuple(bytes.fromhex(value) for value in (
    "fe022c04",
    "0012020402280428900400e1d8ddd0d1d0d5e8e1",
    "0112f80d00112055486198bdd0f110354861b8cd",
    "ff08e0314080020000f500000000000000000000",
))

# The legacy console needs QZ's complete control-session setup. It is allowed
# only for an explicit stopped-belt Start, never for monitoring/reconnection.
CONTROL_RESET = tuple(bytes.fromhex(value) for value in (
    "fe021903",
    "0012020402150415020e00000000000000000000",
    "ff070000001001003a0000000000000000000000",
    "fe021703",
    "0012020402130413020c00000000000000000000",
    "ff0500800000a500000000000000000000000000",
))

# Complete QZ 505 CST Start sequence. Final write fixes target speed at
# 1.60 km/h, incline at zero and documented Active console mode (2).
START = tuple(bytes.fromhex(value) for value in (
    "fe022003",
    "00120204021c041c020900004002184000008030",
    "ff0e2a0000ef1a580200b4005802001000000000",
    "fe021102",
    "ff110204020d040d02020310a00000000200ca00",
))

# End the workout through documented Pause -> Summary -> Idle transitions,
# then request speed zero. Speed-zero alone is ignored in warmup mode (10).
STOP = tuple(bytes.fromhex(value) for value in (
    "fe020d02",
    "ff0d020402090409020200100300240000000000",
    "fe020d02",
    "ff0d020402090409020200100400250000000000",
    "fe020d02",
    "ff0d020402090409020200100100220000000000",
    "fe020d02",
    "ff0d020402090409020101000000110000000000",
))

POLL = tuple(bytes.fromhex(value) for value in (
    "fe021703",
    "001202040213041302000d800a40000000000000",
    "ff05000000807000000000000000000000000000",
    "fe021703",
    "001202040213041302000d1b9431000040500080",
    "ff05180000012f00000000000000000000000000",
))

# Fixed diagnostic workout transitions, reusing the reviewed Stop frames.
# These are mode requests, not emulated physical key presses.
PAUSE = STOP[:2] + STOP[6:]
SUMMARY = STOP[2:4]


# Mode characteristic (ID 12); names cross-checked against ianchi/ifit Mode.
CONSOLE_MODES = {
    0: "Unknown", 1: "Idle", 2: "Active", 3: "Paused", 4: "Summary",
    7: "Settings", 8: "Missing safety key", 10: "Warmup",
}


@dataclass(frozen=True)
class Reading:
    speed: float
    incline: float
    console_mode: int = 0
    elapsed_time: int | None = None
    distance: int | None = None
    calories: float | None = None
    average_incline: float | None = None


def _counter(data: bytes, offset: int, size: int, maximum: int):
    """Reject the unavailable all-ones sentinel and implausible session values."""
    raw = int.from_bytes(data[offset:offset + size], "little")
    return raw if raw != (1 << (8 * size)) - 1 and raw <= maximum else None


def decode(data: bytes) -> Reading | None:
    """Decode reported speed/incline settings, matching QZ's 505 CST profile.

    Generic CurrentKph (ID 16) stayed zero under motor load in live tests.
    Do not present that unverified field as measured belt speed on this model.
    """
    if len(data) not in (53, 56) or data[:3] != bytes.fromhex("010402"):
        return None
    if data[3] not in (0x31, 0x34) or len(data) != data[3] + 4:
        return None
    if data[4] != 4 or data[5] != data[3] or data[6:8] != bytes((2, 2)):
        return None
    if data[-1] != sum(data[4:-1]) & 255:
        return None
    speed = int.from_bytes(data[8:10], "little") / 100
    incline = int.from_bytes(data[10:12], "little", signed=True) / 100
    if not 0 <= speed <= 16.2 or not 0 <= incline <= 10:
        return None
    # Fixed second POLL bitmap, ascending IDs: 0(2),1(2),3(2),4(4),
    # 10(4),12(1),15(2),16(2),20(4),21(4),46(2),52(2),...
    # ianchi/ifit characteristic widths/converters; never decode the other
    # poll's unknown fields with this layout. Both validated response lengths
    # share this prefix. No new requests, estimated accumulation or reset writes.
    calories = _counter(data, 31, 4, 976562500)  # <= 10,000 kcal
    average = _counter(data, 37, 2, 1000)
    return Reading(
        speed, incline, data[22],
        elapsed_time=_counter(data, 27, 4, 86400),
        distance=_counter(data, 14, 4, 100000),
        calories=calories * 1024 / 100000000 if calories is not None else None,
        average_incline=average / 100 if average is not None else None,
    )


class ResponseReader:
    """Assemble bounded ordered BLE chunks; never use a partial target echo."""
    def __init__(self):
        self.last_summary = {}
        self.response_events = deque(maxlen=32)
        self.response_sequence = 0
        self.reset()

    def reset(self):
        self.length = 0
        self.remaining = 0
        self.index = 0
        self.buffer = bytearray()

    def feed(self, packet):
        packet = bytes(packet)
        if packet[:2] == bytes((254, 2)):
            self.reset()
            if len(packet) >= 4 and 8 <= packet[2] <= 128 and packet[3] == 1 + (packet[2] + 17) // 18:
                self.length, self.remaining = packet[2], packet[3] - 1
            return None
        if not self.remaining or len(packet) < 2:
            return None
        final = self.remaining == 1
        expected = 255 if final else self.index
        count = min(18, self.length - len(self.buffer))
        if packet[0] != expected or packet[1] != count or len(packet) < count + 2:
            self.reset()
            return None
        self.buffer.extend(packet[2:2 + count])
        self.remaining -= 1
        self.index += 1
        if final:
            data = bytes(self.buffer)
            self.reset()
            reading = decode(data)
            # Record only header metadata, never payload/identity/auth bytes.
            # These are replies in a time window, not correlated command ACKs.
            if (len(data) >= 9 and data[:3] == bytes.fromhex("010402")
                    and len(data) == data[3] + 4 and data[4] == 4
                    and data[6] in (2, 0x90)
                    and data[-1] == sum(data[4:-1]) & 255):
                self.response_sequence += 1
                self.response_events.append({"sequence": self.response_sequence,
                    "command": data[6], "status": data[7], "length": len(data),
                    "telemetry": reading is not None})
            if reading is not None:
                self.last_summary = {
                    "page": data[3],
                    "requested_speed_kmh": int.from_bytes(data[8:10], "little") / 100,
                    "candidate_field_16_kmh": int.from_bytes(data[25:27], "little") / 100,
                    "incline_setting_percent": reading.incline,
                    "console_mode": data[22],
                }
            return reading
        return None


def control_packets(key: str, value: float) -> tuple[bytes, bytes]:
    """Encode QZ forceSpeed/forceIncline for the 505 CST profile only."""
    if key not in ("speed", "incline") or not math.isfinite(value):
        raise ValueError("Invalid control")
    if not 0 <= value <= (16.09344 if key == "speed" else 10):
        raise ValueError("Outside PFTL60916 limits")
    hundredths = round(value * 100)
    payload = bytearray.fromhex("ff0d020402090409020101000000000000000000")
    payload[10] = 1 if key == "speed" else 2
    payload[11:13] = hundredths.to_bytes(2, "little")
    payload[14] = (payload[11] + payload[12] + (0x11 if key == "speed" else 0x12)) & 255
    return bytes.fromhex("fe020d02"), bytes(payload)
