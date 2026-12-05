"""The coordinator against Home Assistant, driving a real CreativeDevice and a fake bar."""

import creative_coordinator as c
import creative_device as d
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from test_device import make_device


@pytest.fixture
async def setup(hass, monkeypatch):
    monkeypatch.setattr(d, "REPLY_TIMEOUT", 0.01)
    device, bar, _ = make_device()
    entry = MockConfigEntry(domain="creative_ble")
    entry.add_to_hass(hass)
    coordinator = c.CreativeCoordinator(hass, entry, device)
    yield coordinator, bar
    device._cancel_idle_timer()
    await coordinator.async_shutdown()


async def test_device_stays_unavailable_while_unreachable(setup):
    coordinator, bar = setup
    available = []  # what entities were last told, as they only look when notified
    coordinator.async_add_listener(lambda: available.append(coordinator.last_update_success))
    await coordinator.async_refresh()
    assert available[-1]

    bar.silent = True
    for _ in range(3):  # it used to come back as available from the second failed poll on
        await coordinator.async_refresh()
        assert not available[-1]

    bar.silent = False
    await coordinator.async_refresh()
    assert available[-1]


async def test_change_announced_by_the_bar_is_published(setup):
    coordinator, bar = setup
    await coordinator.async_refresh()
    seen = []
    coordinator.async_add_listener(lambda: seen.append(coordinator.data.led_brightness))

    bar.reply(0x3A, bytes([0x28, 42]))  # brightness changed from the Creative app
    assert seen == [42]
