"""Behaviour of the blueprint inside Home Assistant."""

from __future__ import annotations

from datetime import datetime

from conftest import (
    AUTOMATION,
    PM_FALLBACK,
    PRODUCTION,
    V1,
    V2,
    WINDOW,
    Purifier,
    advance,
    cooking_pm,
    setup_blueprint,
    simulate,
)
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util


def boosts(device: Purifier, boost: int = 17) -> int:
    """How many times the level went up to the boost speed."""
    count, previous = 0, None
    for _, level in device.levels:
        if level == boost and previous != boost:
            count += 1
        previous = level
    return count


def ups_after_first_down(device: Purifier) -> int:
    """Increases after the first decrease: a measure of oscillation."""
    levels = [level for _, level in device.levels]
    first_down = next((i for i in range(1, len(levels)) if levels[i] < levels[i - 1]), None)
    if first_down is None:
        return 0
    return sum(1 for i in range(first_down + 1, len(levels)) if levels[i] > levels[i - 1])


# ----- the problem and the fix ------------------------------------------------


async def test_v1_reproduces_the_oscillation_seen_on_2026_12_05(
    hass: HomeAssistant, freezer, purifier: Purifier
) -> None:
    """The old blueprint boosts again after every slowdown (closed loop)."""
    await setup_blueprint(hass, V1, **PRODUCTION)

    await simulate(hass, freezer, purifier, 45, cooking_pm)

    # On 2026-12-05 there were 19 level changes in 38 minutes.
    assert len(purifier.levels) >= 12
    assert boosts(purifier) >= 4
    assert ups_after_first_down(purifier) >= 4


async def test_v2_steps_down_without_reboosting(
    hass: HomeAssistant, freezer, purifier: Purifier
) -> None:
    """Same episode, same settings: one boost, then a calm staircase."""
    await setup_blueprint(hass, V2, **PRODUCTION)

    await simulate(hass, freezer, purifier, 45, cooking_pm)

    levels = [level for _, level in purifier.levels]
    assert boosts(purifier) == 1, levels
    assert ups_after_first_down(purifier) <= 1, levels
    assert len(levels) <= 8, levels
    assert levels[-1] == 0, levels
    # Never more than one speed at a time on the way down.
    tiers = [0, 5, 8, 12, 17]
    for before, after in zip(levels, levels[1:], strict=False):
        if after < before:
            assert tiers.index(before) - tiers.index(after) == 1, levels


async def test_v2_steps_down_one_speed_every_step_down_minutes(
    hass: HomeAssistant, freezer, purifier: Purifier
) -> None:
    await setup_blueprint(hass, V2, **PRODUCTION)
    purifier.set_level(17)
    await advance(hass, freezer, 240)

    purifier.set_pm(5)
    await advance(hass, freezer, 17 * 60)

    levels = [level for _, level in purifier.levels]
    assert levels == [12, 8, 5, 0]
    gaps = [
        (b - a).total_seconds()
        for (a, _), (b, _) in zip(purifier.levels, purifier.levels[1:], strict=False)
    ]
    assert all(gap >= 180 for gap in gaps), gaps


async def test_v2_boost_lasts_while_pm_stays_high(
    hass: HomeAssistant, freezer, purifier: Purifier
) -> None:
    await setup_blueprint(hass, V2, **PRODUCTION)
    await advance(hass, freezer, 240)

    purifier.set_pm(40)  # spike from 4
    await advance(hass, freezer, 60)
    assert purifier.level == 17
    purifier.set_pm(60)  # above the high threshold
    await advance(hass, freezer, 12 * 60)

    assert purifier.level == 17
    assert len(purifier.levels) == 1


# ----- spikes ---------------------------------------------------------------


async def test_v2_spike_from_clean_air_boosts_at_once(
    hass: HomeAssistant, freezer, purifier: Purifier
) -> None:
    await setup_blueprint(hass, V2, **PRODUCTION)
    await advance(hass, freezer, 240)

    purifier.set_pm(30)
    await hass.async_block_till_done()

    assert purifier.level == 17


async def test_v2_ignores_spikes_right_after_a_speed_change(
    hass: HomeAssistant, freezer, purifier: Purifier
) -> None:
    purifier.set_pm(27)  # moderate zone
    await setup_blueprint(hass, V2, **PRODUCTION)
    purifier.set_level(5)  # the speed changed just now
    await advance(hass, freezer, 30)

    purifier.set_pm(45)  # +18 within the settle time: not a spike, still moderate
    await hass.async_block_till_done()
    assert purifier.level == 5
    assert purifier.levels == []

    await advance(hass, freezer, 4 * 60)
    purifier.set_pm(63)  # +18 after the settle time: a spike
    await hass.async_block_till_done()
    assert purifier.level == 17


# ----- night, window, presence ----------------------------------------------


async def test_v2_night_caps_the_speed(
    hass: HomeAssistant, freezer, purifier: Purifier
) -> None:
    freezer.move_to(datetime(2026, 12, 5, 22, 0, 0, tzinfo=dt_util.UTC))  # 23:00
    await setup_blueprint(hass, V2, **PRODUCTION)
    await advance(hass, freezer, 240)

    purifier.set_pm(120)
    await advance(hass, freezer, 60)

    assert purifier.level == 3


async def test_v2_open_window_drops_to_minimum_after_30_s(
    hass: HomeAssistant, freezer, purifier: Purifier
) -> None:
    hass.states.async_set(WINDOW, "off")
    await setup_blueprint(hass, V2, **{**PRODUCTION, "window_sensor": WINDOW, "speed_clean": 5})
    await advance(hass, freezer, 240)
    purifier.set_pm(5)
    await advance(hass, freezer, 60)
    assert purifier.level == 5

    hass.states.async_set(WINDOW, "on")
    await advance(hass, freezer, 20)
    assert purifier.level == 5
    await advance(hass, freezer, 20)
    assert purifier.level == 0

    hass.states.async_set(WINDOW, "off")
    await advance(hass, freezer, 40)
    assert purifier.level == 5


async def test_v2_zone_presence_switches_to_away_speed(
    hass: HomeAssistant, freezer, purifier: Purifier
) -> None:
    hass.states.async_set("zone.home", "2")
    await setup_blueprint(
        hass, V2, **{**PRODUCTION, "presence_entity": "zone.home", "away_speed": 0, "speed_clean": 3}
    )
    await advance(hass, freezer, 60)
    purifier.set_pm(5)
    await advance(hass, freezer, 60)
    assert purifier.level == 3

    hass.states.async_set("zone.home", "0")
    await advance(hass, freezer, 100)
    assert purifier.level == 3
    await advance(hass, freezer, 30)
    assert purifier.level == 0

    hass.states.async_set("zone.home", "1")
    await advance(hass, freezer, 130)
    assert purifier.level == 3


# ----- presets ----------------------------------------------------------------


async def test_v2_hands_over_to_auto_and_back(
    hass: HomeAssistant, freezer, purifier: Purifier
) -> None:
    await setup_blueprint(hass, V2, **PRODUCTION, auto_mode_threshold=80)
    await advance(hass, freezer, 240)

    purifier.set_pm(90)
    await advance(hass, freezer, 30)
    assert purifier.preset == "Auto"
    levels_in_auto = len(purifier.levels)

    purifier.set_pm(70)  # above 80 - 15
    await advance(hass, freezer, 60)
    assert purifier.preset == "Auto"
    assert len(purifier.levels) == levels_in_auto

    purifier.set_pm(60)  # below 80 - 15
    await advance(hass, freezer, 30)
    assert purifier.preset == "Favorite"
    assert purifier.errors == []


async def test_v2_uses_the_device_spelling_of_presets(
    hass: HomeAssistant, freezer, purifier: Purifier
) -> None:
    purifier.set_fan(preset="Sleep")
    await setup_blueprint(hass, V2, **PRODUCTION)

    await advance(hass, freezer, 300)

    assert purifier.preset == "Favorite"
    assert purifier.errors == []


async def test_v1_fails_on_capitalised_presets(
    hass: HomeAssistant, freezer, purifier: Purifier
) -> None:
    """The old blueprint sends 'favorite', which the device list does not contain."""
    purifier.set_fan(preset="Sleep")
    await setup_blueprint(hass, V1, **PRODUCTION)

    await advance(hass, freezer, 120)

    assert purifier.errors
    assert purifier.preset == "Sleep"


# ----- robustness ---------------------------------------------------------


async def test_v2_works_without_optional_inputs(
    hass: HomeAssistant, freezer, purifier: Purifier
) -> None:
    await setup_blueprint(hass, V2)  # all defaults, no window, presence, fallback
    await advance(hass, freezer, 240)

    purifier.set_pm(30)
    await advance(hass, freezer, 30)

    assert purifier.level == 17


async def test_v2_does_nothing_when_the_purifier_is_off(
    hass: HomeAssistant, freezer, purifier: Purifier
) -> None:
    purifier.set_fan(state="off")
    await setup_blueprint(hass, V2, **PRODUCTION)

    purifier.set_pm(150)
    await advance(hass, freezer, 600)

    assert purifier.levels == []
    assert purifier.presets == []


async def test_v2_uses_the_fallback_sensor(
    hass: HomeAssistant, freezer, purifier: Purifier
) -> None:
    purifier.set_pm(80, PM_FALLBACK)
    await setup_blueprint(hass, V2, **PRODUCTION, pm25_sensor_fallback=PM_FALLBACK)
    purifier.set_pm("unavailable")

    await advance(hass, freezer, 6 * 60)

    assert purifier.level == 12  # very high zone from the fallback reading


async def test_v2_runs_far_less_often(
    hass: HomeAssistant, freezer, purifier: Purifier
) -> None:
    """Without sensor changes the automation runs every 5 minutes, not every minute."""
    freezer.tick(30)  # not exactly on a 5-minute boundary
    await setup_blueprint(hass, V2, **PRODUCTION)
    before = hass.states.get(AUTOMATION).attributes.get("last_triggered")

    runs = 0
    for _ in range(60):
        await advance(hass, freezer, 60, step=60)
        last = hass.states.get(AUTOMATION).attributes.get("last_triggered")
        if last != before:
            runs += 1
            before = last

    assert runs == 12
