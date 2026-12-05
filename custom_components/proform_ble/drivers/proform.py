# SPDX-License-Identifier: GPL-3.0-only
"""ProForm 505 CST (PFTL60916) iFit polling and control."""
from ..control import Controls
from ..protocol import CONSOLE_MODES, INIT, NOTIFY, POLL, SERVICE, WRITE, ResponseReader


class ProForm:
    profile = "505_cst"
    name = "ProForm 505 CST"
    manufacturer = "ProForm"
    model = "PFTL60916"
    confirmation = "PFTL60916"
    service = SERVICE
    notify = NOTIFY
    platforms = ("sensor", "number", "switch", "button")
    modes = CONSOLE_MODES
    sensors = ("speed", "incline", "console_mode", "elapsed_time", "distance", "calories", "average_incline")
    transitions = {"pause_workout": ("pause", 3), "show_workout_summary": ("summary", 4),
                   "quick_speed_at_1_mph": ("quick_speed", 1.6)}

    @staticmethod
    def matches(info):
        return SERVICE in {uuid.lower() for uuid in info.service_uuids}

    def __init__(self, monitor):
        self.monitor = monitor
        self.controls = Controls(monitor)
        self.responses = ResponseReader()
        monitor.write_uuid = WRITE

    def reset(self):
        self.responses.reset()
        self.responses.last_summary = {}
        self.responses.response_events.clear()
        self.responses.response_sequence = 0

    def receive(self, payload):
        return self.responses.feed(payload)

    def report(self, reading):
        self.controls.report(reading)

    def stop(self):
        self.controls.reset()

    async def _write(self, packet):
        if packet not in INIT and packet not in POLL:
            raise ValueError("Not a telemetry-profile packet")
        await self.monitor.client.write_gatt_char(WRITE, packet, response=True)

    async def initialize(self, sleep):
        for index, packet in enumerate(INIT, 1):
            self.monitor.stage = f"initialization packet {index}"
            await self._write(packet)
            await sleep(0.4)

    async def poll(self, sleep):
        for index, packet in enumerate(POLL, 1):
            self.monitor.stage = f"telemetry packet {index}"
            await self._write(packet)
            await sleep(0.2)
        await self.controls.dispatch()

    def diagnostics(self):
        return {
            "controls_enabled": self.controls.enabled,
            "last_report": dict(self.responses.last_summary),
            "response_sequence": self.responses.response_sequence,
            "response_headers": list(self.responses.response_events),
        }
