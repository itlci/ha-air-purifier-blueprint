# Xiaomi Air Purifier - Reactive PM2.5 Control

[![Home Assistant Blueprint](https://img.shields.io/badge/Home%20Assistant-Blueprint-blue?logo=home-assistant)](https://www.home-assistant.io/docs/automation/using_blueprints/)

A Home Assistant automation blueprint that provides **reactive, real-time fan speed control** for Xiaomi Air Purifiers based on PM2.5 readings. Designed as a smarter, faster replacement for the built-in Auto mode.

## Why?

The stock Auto mode on Xiaomi Air Purifier Pro reacts slowly to pollution spikes. This blueprint:

- **Reacts instantly** to PM2.5 sensor changes (state trigger, not polling)
- **Detects rapid spikes** and boosts the fan while pollution lasts
- **Ignores its own reading jumps**: the built-in sensor reads higher right after the fan slows down; those jumps do not trigger a new boost
- **Steps down one speed at a time** with a minimum time at each speed
- **Applies hysteresis** to prevent fan oscillation near thresholds
- **Optionally hands over to Auto mode** at high PM2.5, if you prefer the purifier's own logic there
- **Enforces night mode** with configurable quiet hours and speed cap
- **Reacts to open windows** - boost to fight smog or go minimum to save the filter
- **Away mode** - reduce speed or turn off when nobody is home
- **Falls back gracefully** to a secondary sensor if the primary becomes unavailable

## Requirements

- **Home Assistant** 2024.10.0 or newer
- **Xiaomi Air Purifier** integrated via [Xiaomi Miot Auto](https://github.com/al-one/hass-xiaomi-miot) (HACS)
- A `fan` entity and a `number` entity (Favorite Level) exposed by the integration

## Installation

### Option 1: Import via URL

[![Open your Home Assistant instance and show the blueprint import dialog](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fitlci%2Fha-air-purifier-blueprint%2Fblob%2Fmain%2Fblueprint.yaml)

### Option 2: Manual

1. Copy `blueprint.yaml` to your HA config directory:
   ```
   config/blueprints/automation/ITLCI/xiaomi_air_purifier_reactive.yaml
   ```
2. Reload automations or restart Home Assistant.

## Configuration

| Parameter | Default | Description |
|---|---|---|
| **Air Purifier** | *(required)* | The `fan` entity of your purifier |
| **Favorite Level** | *(required)* | The `number` entity for favorite level (range depends on model, e.g. 0-17 for Pro) |
| **PM2.5 Sensor** | *(required)* | Primary PM2.5 sensor (triggers instant reaction) |
| **PM2.5 Fallback** | *(empty)* | Secondary sensor, used when primary is unavailable |
| **Threshold: Moderate** | 25 ug/m3 | PM2.5 level to enter moderate zone (must be < High) |
| **Threshold: High** | 50 ug/m3 | PM2.5 level to enter high zone (must be < Very High) |
| **Threshold: Very High** | 75 ug/m3 | PM2.5 level to enter very high zone |
| **Hysteresis** | 7 ug/m3 | PM2.5 must drop this far below threshold to downshift |
| **Speed: Clean** | 1 | Fan level for clean air (below moderate) |
| **Speed: Moderate** | 5 | Fan level for moderate zone |
| **Speed: High** | 8 | Fan level for high zone |
| **Speed: Very High** | 12 | Fan level for very high zone |
| **Minimum time before stepping down** | 3 min | When PM2.5 falls, go down one speed at a time and stay this long at each (0 = drop straight to target) |
| **Spike threshold** | 15 ug/m3 | Single-update PM2.5 jump that triggers boost (0 = disabled) |
| **Speed: Boost** | 17 | Fan speed during spike boost |
| **Boost hold time** | 3 min | Minimum boost duration; the boost also lasts while PM2.5 ≥ High threshold |
| **Sensor settle time** | 3 min | After any fan speed change, PM2.5 jumps are not spikes (0 = disabled) |
| **Hand over to Auto mode above** | 0 (off) | At or above this PM2.5 the purifier runs its own Auto mode; favorite control resumes below this minus hysteresis |
| **Window sensor** | *(empty)* | Binary sensor for window/door (optional) |
| **Window action** | boost | What to do when window is open: `boost` or `minimum` |
| **Window minimum speed** | 1 | Fan level when window open + action is minimum (0 = slowest speed, not off) |
| **Presence** | *(empty)* | Person, binary_sensor or zone (e.g. `zone.home`, 0 people = away) (optional) |
| **Away speed** | 1 | Fan level when nobody is home (0 = slowest speed, not off) |
| **Night mode** | enabled | Whether to enforce speed cap at night |
| **Night start** | 22:30 | Quiet hours start |
| **Night end** | 07:00 | Quiet hours end |
| **Max speed at night** | 3 | Hard speed cap during night hours |

## How It Works

```
        PM2.5 sensor changes (or periodic tick)
                 │
                 ▼
         ┌───────────────┐  yes  ┌────────────────┐
         │  Away mode?   │──────▶│ Use away speed │──┐
         └───────┬───────┘       └────────────────┘  │
                 │ no                                │
                 ▼                                   │
         ┌───────────────┐  yes  ┌────────────────┐  │
         │ Window open?  │──────▶│ Boost/minimum  │──┤
         └───────┬───────┘       └────────────────┘  │
                 │ no                                │
                 ▼                                   │
         ┌───────────────┐  yes  ┌────────────────┐  │
         │ Spike + hold? │──────▶│  Boost speed   │──┤
         └───────┬───────┘       └────────────────┘  │
                 │ no                                │
                 ▼                                   │
         ┌───────────────┐                           │
         │  Zone logic   │───────────────────────────┤
         │ + hysteresis  │                           │
         └───────┬───────┘                           │
                 ├───────────────────────────────────┘
                 ▼
         ┌───────────────┐
         │   Night cap   │
         │ skip if away  │
         └───────┬───────┘
                 ▼
         ┌───────────────┐
         │ Clamp to dev. │
         │ min/max range │
         └───────┬───────┘
                 ▼
         ┌───────────────┐
         │  Apply speed  │
         └───────────────┘
```

### Trigger Strategy

1. **State trigger** on the primary PM2.5 sensor - reacts within seconds of a reading change
2. **Window** (after 30 s) and **presence** (after 2 min) state triggers
3. **Time triggers** at night start and night end
4. **Time pattern trigger** every 5 minutes - ends boosts, continues step-downs, covers the fallback sensor

Version 1 ran every minute. On the test installation that was ~1,900 runs and 45% of all logbook entries per day.

### Sensor Settle Time

A purifier's built-in sensor sits in its own airflow. On a Mi Air Purifier Pro the reading roughly doubled within 40 seconds after the fan slowed from level 17 to 12, and dropped again after it sped up. Version 1 read each of those jumps as a new spike, boosted again and slowed down again after the hold time: the fan cycled every ~4 minutes for a whole cooking episode. For the settle time after any fan speed change, jumps are not treated as spikes. Zone logic keeps working, so real pollution still raises the speed.

### Step-down

After a boost or when PM2.5 falls, the fan goes down one configured speed at a time (e.g. 17 → 12 → 8 → 5 → clean) and stays at each speed for at least the step-down time.

### Auto Mode Hand-over

With *Hand over to Auto mode above* set, the purifier runs in its own Auto mode at high PM2.5 and returns to favorite control when the air is clean again. Night, window and away modes keep favorite control. Off by default: favorite control with boost and step-down is usually the better choice.

Do not judge fan speed by the `motor_speed` sensor alone. On a Mi Air Purifier Pro it reported only ~330 rpm at level 0 and ~500 rpm at level 17, while the difference between the two was clearly audible.

### Hysteresis

When PM2.5 drops, the fan won't immediately downshift. It holds the current zone until PM2.5 drops below `threshold - hysteresis`. This prevents the fan from cycling up and down near zone boundaries.

### Spike Detection

If PM2.5 jumps by more than the spike delta in a single sensor update (e.g., someone starts cooking), the fan immediately goes to boost speed. It stays there for at least the hold time (default: 3 minutes) and as long as PM2.5 stays at or above the High threshold. This prevents rapid cycling when the pollution source is intermittent (vaping, cooking, incense).

## Room Size Presets

The default settings work well for medium-sized rooms (15-30 m2). For smaller or larger rooms, use these presets as a starting point:

| Setting | Small (< 15 m2) | Medium (15-30 m2) | Large (> 30 m2) |
|---|---|---|---|
| Threshold: Moderate | 20 | 25 | 20 |
| Threshold: High | 40 | 50 | 40 |
| Threshold: Very High | 60 | 75 | 60 |
| Speed: Clean | 1 | 1 | 3 |
| Speed: Moderate | 3 | 5 | 7 |
| Speed: High | 5 | 8 | 12 |
| Speed: Very High | 8 | 12 | 17 |
| Hysteresis | 5 | 7 | 5 |

Larger rooms need higher speeds and lower thresholds because the purifier has to work harder to maintain the same air quality. Smaller rooms can use gentler settings to save filter life and reduce noise.

These are suggestions - adjust based on your specific setup, purifier model, and comfort level.

## Tests

The tests run the blueprint in a real Home Assistant against a simulated purifier whose services update its own states, so the blueprint sees the effect of its actions. One test replays a cooking episode with the sensor behaviour measured on a Mi Air Purifier Pro and checks that version 1 cycles while version 2 steps down calmly.

```
pip install pytest-homeassistant-custom-component
pytest
```

See [CHANGELOG.md](CHANGELOG.md) for what changed in version 2.

## License

MIT
