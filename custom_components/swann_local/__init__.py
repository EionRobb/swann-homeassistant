"""UI-configured local Swann camera discovery and alarms."""

import asyncio
from contextlib import suppress

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from swann.http import SwannHttpClient

from .api import SwannApi
from .const import CONF_HTTP_PORT, DEFAULT_HTTP_PORT, DOMAIN
from .coordinator import SwannCoordinator
from .events import SwannEvents

PLATFORMS = [Platform.CAMERA, Platform.BINARY_SENSOR, Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    api = SwannApi(entry.data[CONF_HOST], entry.data.get(CONF_HTTP_PORT, DEFAULT_HTTP_PORT),
                   entry.data[CONF_USERNAME], entry.data[CONF_PASSWORD],
                   async_get_clientsession(hass))
    coordinator = SwannCoordinator(hass, entry, api)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    recorder = coordinator.data
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, entry.unique_id or recorder.identifier)},
        name=recorder.name, manufacturer="Swann", model=recorder.model,
        sw_version=recorder.firmware, hw_version=recorder.hardware,
        configuration_url=f"http://{api.host}:{api.port}",
    )
    coordinator.recorder_device_id = device.id
    coordinator.events = SwannEvents(lambda: SwannHttpClient(
        api.host, port=api.port, username=entry.data[CONF_USERNAME],
        password=entry.data[CONF_PASSWORD], timeout=40,
        websession=async_get_clientsession(hass),
    ))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    coordinator.event_task = entry.async_create_background_task(
        hass, coordinator.events.run(), "Swann local events")
    entry.async_on_unload(entry.add_update_listener(async_reload_entry))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        entry.runtime_data.event_task.cancel()
        with suppress(asyncio.CancelledError):
            await entry.runtime_data.event_task
    return unloaded


async def async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
