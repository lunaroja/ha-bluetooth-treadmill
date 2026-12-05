# SPDX-License-Identifier: GPL-3.0-only
"""PitPat-T01 / Superun BA06-B1 push telemetry.

Telemetry offsets and GATT layout adapted from sirfergy/HomeAssistantWalkingPad
(GPL-3.0), protocol.py blob bf300407f936219f485f7153742f1d5c846dd80d.
"""
from dataclasses import dataclass

SERVICE = "0000fba0-0000-1000-8000-00805f9b34fb"
NOTIFY = "0000fba2-0000-1000-8000-00805f9b34fb"
MODES = {0: "Stopped", 8: "Running", 16: "Paused", 24: "Countdown"}


@dataclass(frozen=True)
class Reading:
    belt_speed: float
    speed: float
    distance: float
    steps: int
    calories: int
    elapsed_time: int
    console_mode: int


class PitPat:
    profile = "pitpat_ba06_b1"
    name = "PitPat / Superun"
    manufacturer = "Superun"
    model = "BA06-B1"
    confirmation = "BA06-B1"
    service = SERVICE
    notify = NOTIFY
    platforms = ("sensor", "switch")
    modes = MODES
    sensors = ("belt_speed", "speed", "console_mode", "elapsed_time", "distance", "calories", "steps")
    transitions = {}

    @staticmethod
    def matches(info):
        name = (info.name or "").lower()
        return name.startswith(("pitpat", "superun")) or SERVICE in {
            uuid.lower() for uuid in info.service_uuids
        }

    def __init__(self, monitor):
        pass

    def reset(self):
        pass

    def receive(self, payload):
        if len(payload) < 31:
            return None
        belt_speed = int.from_bytes(payload[3:5], "big")
        target_speed = int.from_bytes(payload[5:7], "big")
        # Reject implausible reports and keep zero valid for stopped sessions.
        if max(belt_speed, target_speed) > 16000:
            return None
        return Reading(
            belt_speed / 1000,
            target_speed / 1000,
            int.from_bytes(payload[7:11], "big"),
            int.from_bytes(payload[14:18], "big"),
            int.from_bytes(payload[18:20], "big"),
            int.from_bytes(payload[20:24], "big") // 1000,
            payload[26] & 0x18,
        )

    def report(self, reading):
        pass

    def stop(self):
        pass

    async def initialize(self, sleep):
        pass

    async def poll(self, sleep):
        await sleep(0.5)

    def diagnostics(self):
        return {}
