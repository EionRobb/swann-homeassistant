"""Automatically discovered Swann recorder camera channels."""

from homeassistant.components.camera import Camera, CameraEntityFeature
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import Channel, detection_settings, stream_url
from .const import CONF_RTSP_PORT, CONF_STREAM, DEFAULT_STREAM, DOMAIN
from .coordinator import SwannCoordinator


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry,
                           async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    coordinator = entry.runtime_data
    known: set[int] = set()

    @callback
    def discover_channels() -> None:
        new = [channel for channel in coordinator.data.channels if channel.number not in known]
        known.update(channel.number for channel in new)
        async_add_entities(SwannCamera(coordinator, entry, channel) for channel in new)

    discover_channels()
    entry.async_on_unload(coordinator.async_add_listener(discover_channels))


class SwannCamera(CoordinatorEntity[SwannCoordinator], Camera):
    """One stable camera entity per recorder channel."""

    _attr_has_entity_name = True
    _attr_name = None
    _attr_supported_features = CameraEntityFeature.STREAM

    def __init__(self, coordinator: SwannCoordinator, entry: ConfigEntry,
                 channel: Channel) -> None:
        Camera.__init__(self)
        CoordinatorEntity.__init__(self, coordinator)
        self._entry = entry
        self._number = channel.number
        self._channel_name = channel.name
        recorder_id = entry.unique_id or coordinator.data.identifier
        self._attr_unique_id = f"{recorder_id}_channel_{channel.number}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, self._attr_unique_id)},
            name=channel.name, manufacturer="Swann",
            model=f"{coordinator.data.model} channel {channel.number}",
            via_device_id=coordinator.recorder_device_id,
        )

    @property
    def channel(self) -> Channel | None:
        return next((item for item in self.coordinator.data.channels
                     if item.number == self._number), None)

    @property
    def available(self) -> bool:
        channel = self.channel
        return super().available and channel is not None and channel.online

    @property
    def use_stream_for_stills(self) -> bool:
        return True

    async def async_camera_image(self, width: int | None = None,
                                 height: int | None = None) -> bytes | None:
        # Home Assistant obtains stills through the stream integration.
        return None

    async def stream_source(self) -> str | None:
        channel = self.channel
        if channel is None or not self.available:
            return None
        return stream_url(
            self._entry.data[CONF_HOST], self._entry.data[CONF_USERNAME],
            self._entry.data[CONF_PASSWORD], channel,
            self._entry.options.get(CONF_STREAM, DEFAULT_STREAM),
            self._entry.options.get(CONF_RTSP_PORT, self.coordinator.data.rtsp_port),
        )

    @property
    def extra_state_attributes(self) -> dict:
        channel = self.channel
        return {"channel": self._number,
                "main_stream": channel.main_description if channel else None,
                "sub_stream": channel.sub_description if channel else None,
                "detection_settings": detection_settings(self.coordinator.data, self._number)}
