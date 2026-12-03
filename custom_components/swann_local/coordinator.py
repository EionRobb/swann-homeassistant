"""Share recorder metadata and the separate event connection."""

import asyncio
import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import CannotConnect, InvalidAuth, Recorder, SwannApi
from .events import SwannEvents

_LOGGER = logging.getLogger(__name__)


class SwannCoordinator(DataUpdateCoordinator[Recorder]):
    """Share one discovery refresh across all camera entities."""

    recorder_device_id: str
    events: SwannEvents
    event_task: asyncio.Task[None]

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, api: SwannApi) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name="Swann Local",
                         update_interval=timedelta(minutes=1), always_update=False)
        self.api = api

    async def _async_update_data(self) -> Recorder:
        try:
            return await self.api.fetch()
        except InvalidAuth as error:
            raise ConfigEntryAuthFailed("Recorder authentication failed") from error
        except CannotConnect as error:
            raise UpdateFailed("Cannot read the local Swann recorder") from error
