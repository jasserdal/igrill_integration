"""Set up a Mini by discovery or Bluetooth address."""

import re

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.components import bluetooth
from homeassistant.const import CONF_ADDRESS
from homeassistant.helpers import selector

from . import DOMAIN


class MiniFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1
    address = None

    async def async_step_bluetooth(self, discovery_info):
        self.address = discovery_info.address.upper()
        await self.async_set_unique_id(self.address)
        self._abort_if_unique_id_configured()
        self.context["title_placeholders"] = {"name": discovery_info.name}
        return await self.async_step_user()

    async def async_step_reconfigure(self, user_input=None):
        self.address = self._get_reconfigure_entry().data[CONF_ADDRESS]
        return await self.async_step_user(user_input)

    async def async_step_user(self, user_input=None):
        errors = {}
        edit = self.source == config_entries.SOURCE_RECONFIGURE
        if user_input is not None:
            address = self.address or user_input[CONF_ADDRESS].strip().upper()
            key = user_input.get("key", "").strip()
            if not re.fullmatch(r"(?:[0-9A-F]{2}:){5}[0-9A-F]{2}", address):
                errors[CONF_ADDRESS] = "invalid_address"
            elif key and not re.fullmatch(r"[a-fA-F0-9]{32}", key):
                errors["key"] = "invalid_key"
            else:
                data = {CONF_ADDRESS: address, "key": key, "pair": user_input["pair"]}
                if edit:
                    return self.async_update_reload_and_abort(
                        self._get_reconfigure_entry(), data_updates=data
                    )
                await self.async_set_unique_id(address)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"iGrill Mini {address.replace(':', '')[-4:]}", data=data
                )

        fields = {}
        if not self.address:
            devices = sorted({
                info.address.upper()
                for info in bluetooth.async_discovered_service_info(self.hass, connectable=True)
                if "igrill" in (info.name or "").lower()
            })
            fields[vol.Required(CONF_ADDRESS)] = selector.SelectSelector(
                selector.SelectSelectorConfig(options=devices, custom_value=True,
                                              mode=selector.SelectSelectorMode.DROPDOWN)
            ) if devices else str
        pair = self._get_reconfigure_entry().data["pair"] if edit else False
        fields[vol.Required("pair", default=pair)] = bool
        fields[vol.Optional("key")] = selector.TextSelector(
            selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
        )
        return self.async_show_form(
            step_id="user", data_schema=vol.Schema(fields), errors=errors,
            description_placeholders={"address": self.address or "AA:BB:CC:DD:EE:FF"},
        )
