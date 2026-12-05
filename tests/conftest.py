"""Test setup: a simulated purifier inside a real Home Assistant.

Needs pytest-homeassistant-custom-component. The fake services update the
entity states the way Xiaomi Miot Auto does, so the blueprint sees the result
of its own actions (closed loop).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
import inspect
from pathlib import Path
import shutil
import sys
from typing import Any

import pytest

# Two workarounds for running the Home Assistant test harness locally.
if sys.platform == "win32":
    try:
        import pytest_socket
    except ImportError:
        pass
    else:
        # The Windows event loop needs a local socket pair.
        pytest_socket.disable_socket = lambda *args, **kwargs: None

if sys.version_info >= (3, 14):
    import annotationlib

    # unittest.mock autospec evaluates annotations; Home Assistant has names
    # that exist only for type checking.
    _strict_signature = inspect.signature

    def _lenient_signature(obj: Any, **kwargs: Any) -> inspect.Signature:
        kwargs.setdefault("annotation_format", annotationlib.Format.FORWARDREF)
        return _strict_signature(obj, **kwargs)

    inspect.signature = _lenient_signature

from homeassistant.core import HomeAssistant, ServiceCall  # noqa: E402
from homeassistant.exceptions import ServiceValidationError  # noqa: E402
from homeassistant.setup import async_setup_component  # noqa: E402
from homeassistant.util import dt as dt_util  # noqa: E402
from pytest_homeassistant_custom_component.common import async_fire_time_changed  # noqa: E402

V2 = Path(__file__).parents[1] / "blueprint.yaml"
V1 = Path(__file__).parent / "fixtures" / "blueprint_v1.yaml"

FAN = "fan.purifier"
LEVEL = "number.purifier_favorite_level"
PM = "sensor.purifier_pm25"
PM_FALLBACK = "sensor.external_pm25"
WINDOW = "binary_sensor.balcony_door"
AUTOMATION = "automation.purifier"
PRESETS = ["Auto", "Sleep", "Favorite"]


@dataclass
class Purifier:
    """Simulated Xiaomi purifier: fan, favorite level and PM2.5 sensor."""

    hass: HomeAssistant
    levels: list[tuple[datetime, int]] = field(default_factory=list)
    presets: list[tuple[datetime, str]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def set_fan(self, state: str = "on", preset: str = "Favorite") -> None:
        self.hass.states.async_set(
            FAN, state, {"preset_mode": preset, "preset_modes": PRESETS}
        )

    def set_level(self, level: int) -> None:
        self.hass.states.async_set(LEVEL, str(level), {"min": 0, "max": 17, "step": 1})

    def set_pm(self, value: float | str, entity_id: str = PM) -> None:
        self.hass.states.async_set(
            entity_id, str(value), {"device_class": "pm25", "unit_of_measurement": "µg/m³"}
        )

    @property
    def level(self) -> int:
        return int(self.hass.states.get(LEVEL).state)

    @property
    def preset(self) -> str:
        return self.hass.states.get(FAN).attributes["preset_mode"]

    def last_decrease(self) -> datetime | None:
        """When the blueprint last lowered the favorite level."""
        previous = None
        found = None
        for moment, level in self.levels:
            if previous is not None and level < previous:
                found = moment
            previous = level
        return found


@pytest.fixture
def expected_lingering_timers() -> bool:
    """The automation's time triggers stay scheduled when a test ends."""
    return True


@pytest.fixture
async def purifier(hass: HomeAssistant, tmp_path: Path, freezer) -> Purifier:
    """Home Assistant with a simulated purifier, Polish timezone, fixed clock."""
    hass.config.config_dir = str(tmp_path)
    await hass.config.async_set_time_zone("Europe/Warsaw")
    # 5 December 2026, 15:00 in Warsaw.
    freezer.move_to(datetime(2026, 12, 5, 14, 0, 0, tzinfo=dt_util.UTC))

    device = Purifier(hass)
    device.set_fan()
    device.set_level(0)
    device.set_pm(4)

    async def set_value(call: ServiceCall) -> None:
        value = int(float(call.data["value"]))
        device.levels.append((dt_util.utcnow(), value))
        device.set_level(value)

    async def set_preset_mode(call: ServiceCall) -> None:
        preset = call.data["preset_mode"]
        # Like Home Assistant: the preset must match the list exactly.
        if preset not in PRESETS:
            device.errors.append(preset)
            raise ServiceValidationError(f"Invalid preset {preset}")
        device.presets.append((dt_util.utcnow(), preset))
        state = hass.states.get(FAN)
        hass.states.async_set(FAN, state.state, {**state.attributes, "preset_mode": preset})

    hass.services.async_register("number", "set_value", set_value)
    hass.services.async_register("fan", "set_preset_mode", set_preset_mode)
    return device


# Production configuration of the owner's automation (2026-12-05).
PRODUCTION = {
    "hysteresis": 15,
    "threshold_medium": 25,
    "speed_clean": 0,
    "boost_hold_minutes": 3,
    "window_action": "minimum",
    "window_minimum_speed": 0,
}


async def setup_blueprint(hass: HomeAssistant, blueprint: Path, **inputs: Any) -> None:
    """Load the blueprint file and create one automation from it."""
    dest = Path(hass.config.config_dir) / "blueprints" / "automation" / "test" / "purifier.yaml"
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(blueprint, dest)
    config = {"fan_entity": FAN, "favorite_level_entity": LEVEL, "pm25_sensor": PM, **inputs}
    assert await async_setup_component(
        hass,
        "automation",
        {
            "automation": [
                {
                    "id": "purifier",
                    "alias": "Purifier",
                    "use_blueprint": {"path": "test/purifier.yaml", "input": config},
                }
            ]
        },
    )
    await hass.async_block_till_done()
    state = hass.states.get(AUTOMATION)
    assert state is not None and state.state == "on", "automation did not load"


async def advance(hass: HomeAssistant, freezer, seconds: int, step: int = 10) -> None:
    """Move the clock forward in small steps so time triggers fire."""
    for _ in range(0, seconds, step):
        freezer.tick(timedelta(seconds=step))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()


def cooking_pm(minute: float) -> float:
    """Kitchen PM2.5 during frying, shaped after the episode of 2026-12-05."""
    if minute < 3:
        return 4
    if minute < 8:
        return 4 + 91 * (minute - 3) / 5
    if minute < 28:
        return 95 + (7 if int(minute) % 2 else -7)
    return max(5.0, 95 * 0.82 ** (minute - 28))


async def simulate(
    hass: HomeAssistant,
    freezer,
    device: Purifier,
    minutes: int,
    pm_at: Callable[[float], float],
    artifact: bool = True,
) -> None:
    """Feed one PM2.5 reading per minute for `minutes` minutes.

    With `artifact`, a reading taken within 60 s after the purifier slowed
    down is doubled, as the built-in sensor did on 2026-12-05.
    """
    start = dt_util.utcnow()
    for minute in range(minutes):
        value = pm_at(minute)
        decreased = device.last_decrease()
        if artifact and decreased and (dt_util.utcnow() - decreased).total_seconds() <= 60:
            value *= 2
        device.set_pm(round(value))
        await hass.async_block_till_done()
        await advance(hass, freezer, 60)
    assert (dt_util.utcnow() - start).total_seconds() == minutes * 60
