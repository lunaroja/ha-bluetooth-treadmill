# SPDX-License-Identifier: GPL-3.0-only
"""Session-scoped controls: no persistence, automatic starts or replay."""
import asyncio
from time import monotonic
from homeassistant.exceptions import HomeAssistantError
from .protocol import AUTH, CONTROL_RESET, START, STOP, PAUSE, SUMMARY, control_packets


class Controls:
    def __init__(self, monitor):
        self.monitor = monitor
        self.authorized = False
        self.until = 0
        self.timer = None
        self.pending = None
        self.active = None
        self.sending = None
        self.matched_since = None

    @property
    def enabled(self):
        return monotonic() < self.until

    def enable(self, enabled):
        self.until = monotonic() + 300 if enabled else 0
        if self.timer:
            self.timer.cancel()
            self.timer = None
        if enabled:
            self.timer = asyncio.get_running_loop().call_later(300, self.enable, False)
        else:
            self.fail("Controls disabled")
        self.monitor.async_update_listeners()

    def fail(self, reason):
        for command in (self.pending, self.active, self.sending):
            if command and not command[2].done():
                command[2].set_exception(HomeAssistantError(reason))
        self.pending = self.active = None
        self.matched_since = None

    def reset(self):
        self.authorized = False
        self.enable(False)

    def validate(self, key, value):
        if key in ("start", "quick_speed"):
            if value != 1.6:
                raise ValueError("Start and Quick Speed test targets are fixed at 1.6 km/h")
        elif key in ("pause", "summary"):
            if value != {"pause": 3, "summary": 4}[key]:
                raise ValueError("Only fixed workout transitions are supported")
        else:
            control_packets(key, value)
        reader = self.monitor
        if not reader.client or not reader.client.is_connected or monotonic() - reader.last_packet > 5:
            raise HomeAssistantError("Fresh treadmill connection required")
        stop = key == "speed" and value == 0
        if not stop and reader.data and reader.data.console_mode == 8:
            raise HomeAssistantError("Treadmill reports missing safety key; reinsert the key first")
        if not stop and not self.enabled:
            raise HomeAssistantError("Enable controls while beside the treadmill first")
        if key == "start" and (not reader.data or reader.data.speed != 0):
            raise HomeAssistantError("Start requires a stopped belt")
        if key == "quick_speed" and (not reader.data or reader.data.speed != 0 or reader.data.console_mode not in (1, 3, 4)):
            raise HomeAssistantError("Quick Speed test requires stopped Idle, Paused or Summary")
        if key == "pause" and (not reader.data or reader.data.console_mode not in (2, 3, 10)):
            raise HomeAssistantError("Pause requires an active or paused workout")
        if key == "summary" and (not reader.data or reader.data.speed != 0 or reader.data.console_mode not in (3, 4)):
            raise HomeAssistantError("Summary requires a stopped, paused workout")
        if key == "speed" and value > 0 and (not reader.data or reader.data.speed <= 0):
            raise HomeAssistantError("Use Start at 1 mph first")

    async def set(self, key, value):
        self.validate(key, value)
        stop = key == "speed" and value == 0
        if stop:
            self.fail("Superseded by Stop")
        elif self.pending or self.active or self.sending:
            raise HomeAssistantError("Another command is awaiting treadmill acknowledgement")
        future = asyncio.get_running_loop().create_future()
        command = (key, value, future)
        self.pending = command
        try:
            # Timeout cancels the future; the writer skips canceled requests.
            return await asyncio.wait_for(future, 30)
        except TimeoutError as error:
            raise HomeAssistantError("Treadmill did not confirm the requested setting; check the console") from error
        finally:
            if self.pending is command:
                self.pending = None
            if self.active is command:
                self.active = None

    async def dispatch(self):
        """Only called by the single poll writer, between complete poll cycles."""
        command, self.pending = self.pending, None
        if not command or command[2].done():
            return
        key, value, future = command
        try:
            self.validate(key, value)  # Recheck freshness, enable timer and belt state at dispatch.
        except (ValueError, HomeAssistantError) as error:
            future.set_exception(error)
            return
        # Acknowledgement is allowed only after both command frames complete.
        self.sending = command
        try:
            if not self.authorized:
                for packet in AUTH:
                    await self.monitor.client.write_gatt_char(self.monitor.write_uuid, packet, response=True)
                    await asyncio.sleep(0.4)
                self.authorized = True
                if future.done():
                    return
                self.validate(key, value)
            packets = (CONTROL_RESET + START if key == "start" else
                       control_packets("speed", 1.6) if key == "quick_speed" else
                       PAUSE if key == "pause" else SUMMARY if key == "summary" else
                       STOP if key == "speed" and value == 0 else control_packets(key, value))
            for packet in packets:
                await self.monitor.client.write_gatt_char(self.monitor.write_uuid, packet, response=True)
                await asyncio.sleep(0.2)
            if not future.done():
                self.active = command
                self.matched_since = None
        except asyncio.CancelledError:
            if not future.done():
                future.set_exception(HomeAssistantError("Connection ended during control write"))
            raise
        except Exception as error:
            if not future.done():
                future.set_exception(HomeAssistantError("Control write failed; check the console"))
            raise error
        finally:
            self.sending = None

    def report(self, reading):
        if not self.active:
            return
        key, target, future = self.active
        actual = reading.console_mode if key in ("pause", "summary") else reading.speed if key in ("start", "quick_speed") else getattr(reading, key)
        tolerance = 0.08 if key in ("speed", "start", "quick_speed") else 0.1
        if (abs(actual - target) > tolerance or (key == "start" and reading.incline != 0)
                or (key in ("pause", "summary") and reading.speed != 0)):
            self.matched_since = None
            return
        if self.matched_since is None:
            self.matched_since = monotonic()
            return
        if monotonic() - self.matched_since >= 3:
            if not future.done():
                future.set_result(None)
            self.active = None
            self.matched_since = None
