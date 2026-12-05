# Bluetooth Treadmill

A custom Home Assistant integration for local Bluetooth treadmills. It uses Home
Assistant’s Bluetooth adapters and connectable ESPHome Bluetooth proxies.

| Model | Telemetry | Controls | Verification |
| --- | --- | --- | --- |
| ProForm 505 CST (PFTL60916) | Speed and incline settings, console mode, elapsed time, distance, console calories, average incline | Start, Stop, speed and incline | Existing hardware-tested profile |
| PitPat-T01 / Superun BA06-B1 | Belt speed, target speed, console mode, elapsed time, distance, calories, steps | Bluetooth session | Experimental. Synthetic protocol and integration tests |

## Install

[![Open the repository in Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=lunaroja&repository=ha-bluetooth-treadmill&category=integration)

Open the link, add the custom repository, and install **Bluetooth Treadmill**.
On installations with HACS, [open it in HACS](https://my.home-assistant.io/redirect/hacs_repository/?owner=lunaroja&repository=ha-bluetooth-treadmill&category=integration).
For a manual install, open the [latest release](https://github.com/lunaroja/ha-bluetooth-treadmill/releases/latest),
download its source archive, then copy `custom_components/proform_ble` into your
Home Assistant configuration directory under `custom_components` and restart.

## Setup

Wake the treadmill and release any other app's Bluetooth connection. In
**Settings → Devices & services → Add integration**, choose **Bluetooth
Treadmill**, select the device and receiver, choose **monitor**, and enter the
model number printed on the console. **Inspect** shows Bluetooth service
information without creating an entry. Turn on **Bluetooth session** to receive
telemetry. Sessions start disconnected after Home Assistant restarts. Turn the
session off to release the Bluetooth link.

The integration retains the `proform_ble` domain for existing devices,
automations and ProForm actions. The legacy Pause workout, Show workout summary,
and Quick Speed test actions select the sole compatible entry by default.
Specify **Treadmill** when more than one compatible ProForm is loaded.

## ProForm controls

Use motion controls while beside the console with the area clear and access to
the physical Stop button and safety key. Start, speed, and incline require
fresh telemetry and the separate five-minute enable switch. Stop also requires
a working connection and releases Bluetooth after the console confirms the
requested setting. Turning off Bluetooth leaves belt motion under console
control. A timeout leaves physical state uncertain. Check the console directly.

## Adding support

Add a module in `custom_components/proform_ble/drivers/` and register its class
in that package. A driver identifies its model and Bluetooth service, declares
its sensors and platforms, and owns its wire-format parsing and command
semantics. The shared monitor owns receiver selection, connection, session
lifecycle, and Home Assistant updates. Each configured treadmill has its own
driver instance and connection.

Include the model and hardware revision, synthetic valid and invalid packet
tests, and hardware observations when available. Start with telemetry for a new
model and submit motion controls with hardware verification and tests for stale
telemetry, explicit Start, Stop priority and disconnect. Share synthetic data in
fixtures and omit device identifiers and workout history from reports.

```sh
for check in scripts/check-proform-*.py; do
  python3 "$check" || exit 1
done
```

## License and credits

[GPL-3.0-only](LICENSE). The ProForm profile adapts the
[QDomyos-Zwift ProForm driver](https://github.com/cagnulein/qdomyos-zwift/blob/14ae0d0a309f92c46d1e73d8262f321a8169422a/src/devices/proformtreadmill/proformtreadmill.cpp).
The [iFit BLE client](https://github.com/ianchi/ifit) was used as a protocol
reference. The BA06-B1 telemetry layout is adapted from
[Home Assistant WalkingPad](https://github.com/sirfergy/HomeAssistantWalkingPad),
which credits [pacekeeper](https://github.com/peteh/pacekeeper).
