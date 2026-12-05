# Changelog

## 2.0 (2026-12-05)

Fixes found on a Mi Air Purifier Pro (`zhimi.airpurifier.v7`) after 10 days of history.

### Fixed

- **Boost loop during cooking.** The built-in PM2.5 sensor reads much higher right after the fan slows down (87 → 157 µg/m³ within 40 s). Version 1 treated that jump as a new spike and boosted again, so the fan cycled between boost and zone speed every ~4 minutes for the whole cooking episode (19 level changes in 38 minutes). New **sensor settle time**: for a few minutes after any fan speed change, PM2.5 jumps do not count as spikes.
- **Preset names.** Version 1 sent `favorite` in lower case. Xiaomi Miot Auto lists presets as `Favorite`, `Auto`, `Sleep`, so switching back from Sleep or Auto failed. The blueprint now uses the device's own spelling.
- **Window reaction.** A window or door opening was noticed only by the next minute tick. It now has its own trigger (after 30 s).

### Changed

- **Boost** lasts at least the hold time and as long as PM2.5 stays at or above the high threshold. Maximum hold time raised from 10 to 30 minutes.
- **Step-down**: when PM2.5 falls, the fan goes down one speed at a time and stays at each speed for at least *Minimum time before stepping down* (default 3 minutes).
- **Triggers**: the every-minute tick is gone. PM2.5 changes, window, presence and night start/end trigger the automation directly; a 5-minute tick handles boost end, step-downs and the fallback sensor. On the test installation this cut runs from ~1,900 to ~500 per day; the automation had produced 45% of all logbook entries.
- **Presence** also accepts a zone, e.g. `zone.home` (0 people = away), so a household with several people works.
- Modern syntax (`triggers` / `conditions` / `actions`) and a native state condition for "purifier is on". Requires Home Assistant 2024.10.
- Descriptions no longer say that level 0 stops the fan. On the Pro it is the slowest speed and the fan keeps running.

### Added

- *Sensor settle time* (default 3 min).
- *Minimum time before stepping down* (default 3 min).
- *Hand over to purifier Auto mode above* (default off): above this PM2.5 level the purifier's own Auto mode takes over.
- Tests: the blueprint runs in a real Home Assistant (`pytest-homeassistant-custom-component`) against a simulated purifier, including a closed-loop cooking episode that reproduces the version 1 boost loop.

### Compatibility

All version 1 inputs keep their names and meaning. Existing automations work unchanged; the new inputs have defaults. Optional entity inputs now default to an empty list instead of an empty string.

## 1.x (2026-04)

Initial versions: reactive zones with hysteresis, spike boost with hold, night cap, window and presence modes, fallback sensor.
