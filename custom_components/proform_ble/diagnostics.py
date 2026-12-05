# SPDX-License-Identifier: GPL-3.0-only
"""Allowlisted session and protocol diagnostics."""
from time import monotonic


async def async_get_config_entry_diagnostics(hass, entry):
    reader = entry.runtime_data
    return {
        "profile": reader.driver.profile,
        "session_requested": bool(reader.task and not reader.task.done()),
        "connected": bool(reader.client and reader.client.is_connected),
        "stage": reader.stage,
        "session_end_reason": reader.end_reason,
        "telemetry_age_seconds": round(monotonic() - reader.last_packet, 2) if reader.last_packet else None,
        **reader.driver.diagnostics(),
    }
