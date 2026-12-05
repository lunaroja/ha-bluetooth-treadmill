# SPDX-License-Identifier: GPL-3.0-only
"""Supported Bluetooth treadmill profiles."""
from .pitpat import PitPat
from .proform import ProForm

DRIVERS = {driver.profile: driver for driver in (ProForm, PitPat)}


def detect_driver(info):
    """Return the single matching driver, or require the user to disambiguate."""
    matches = [driver for driver in DRIVERS.values() if driver.matches(info)]
    return matches[0] if len(matches) == 1 else None
