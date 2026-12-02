"""Configure a local Swann recorder once, through the UI."""

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import CannotConnect, InvalidAuth, SwannApi
from .const import (
    CONF_HTTP_PORT,
    CONF_RTSP_PORT,
    CONF_STREAM,
    DEFAULT_HTTP_PORT,
    DEFAULT_STREAM,
    DOMAIN,
)


def schema(defaults: dict) -> vol.Schema:
    return vol.Schema({
        vol.Required(CONF_HOST, default=defaults.get(CONF_HOST, "")): str,
        vol.Required(CONF_HTTP_PORT, default=defaults.get(CONF_HTTP_PORT, DEFAULT_HTTP_PORT)):
            vol.All(vol.Coerce(int), vol.Range(min=1, max=65535)),
        vol.Required(CONF_USERNAME, default=defaults.get(CONF_USERNAME, "admin")): str,
        vol.Required(CONF_PASSWORD): selector.TextSelector(
            selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)),
    })


class SwannConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Validate credentials and discover a stable recorder identity."""

    VERSION = 1

    async def _validate(self, data):
        host = data[CONF_HOST].strip().strip("[]")
        if not host or "/" in host or "@" in host or "://" in host:
            raise CannotConnect
        data[CONF_HOST] = host
        api = SwannApi(host, data[CONF_HTTP_PORT], data[CONF_USERNAME],
                       data[CONF_PASSWORD], async_get_clientsession(self.hass))
        return await api.fetch()

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            try:
                recorder = await self._validate(user_input)
            except InvalidAuth:
                errors["base"] = "invalid_auth"
            except CannotConnect:
                errors["base"] = "cannot_connect"
            else:
                await self.async_set_unique_id(recorder.identifier)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title=recorder.name, data=user_input)
        return self.async_show_form(step_id="user", data_schema=schema(user_input or {}), errors=errors)

    async def async_step_reauth(self, entry_data):
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input=None):
        entry = self._get_reauth_entry()
        errors = {}
        if user_input is not None:
            data = dict(entry.data) | user_input
            try:
                await self._validate(data)
            except InvalidAuth:
                errors["base"] = "invalid_auth"
            except CannotConnect:
                errors["base"] = "cannot_connect"
            else:
                return self.async_update_reload_and_abort(entry, data_updates=data)
        return self.async_show_form(step_id="reauth_confirm", data_schema=vol.Schema({
            vol.Required(CONF_PASSWORD): selector.TextSelector(
                selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)),
        }), errors=errors)

    async def async_step_reconfigure(self, user_input=None):
        entry = self._get_reconfigure_entry()
        errors = {}
        if user_input is not None:
            try:
                recorder = await self._validate(user_input)
            except InvalidAuth:
                errors["base"] = "invalid_auth"
            except CannotConnect:
                errors["base"] = "cannot_connect"
            else:
                if entry.unique_id not in {recorder.identifier, entry.data[CONF_HOST].casefold()}:
                    return self.async_abort(reason="different_recorder")
                return self.async_update_reload_and_abort(entry, data_updates=user_input,
                                                          reason="reconfigure_successful")
        return self.async_show_form(step_id="reconfigure", data_schema=schema(user_input or entry.data), errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return SwannOptionsFlow()


class SwannOptionsFlow(config_entries.OptionsFlow):
    """Choose the stream quality for all discovered cameras."""

    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)
        options = self.config_entry.options
        return self.async_show_form(step_id="init", data_schema=vol.Schema({
            vol.Required(CONF_STREAM, default=options.get(CONF_STREAM, DEFAULT_STREAM)):
                vol.In(["main", "sub"]),
            vol.Optional(CONF_RTSP_PORT, description={"suggested_value": options.get(CONF_RTSP_PORT)}):
                vol.All(vol.Coerce(int), vol.Range(min=1, max=65535)),
        }))
