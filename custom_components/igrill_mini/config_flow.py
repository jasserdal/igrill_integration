"""Search, pair and verify Mini thermometers through Home Assistant."""

import asyncio
from contextlib import suppress
import logging
import re

from bleak import BleakClient
from bleak_retry_connector import establish_connection
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.components import bluetooth
from homeassistant.const import CONF_ADDRESS
from homeassistant.core import callback
from homeassistant.helpers import selector

from . import DOMAIN, ERRORS
from .bluez_pairing import pair_local
from .protocol import PROBE, SERVICES, decode_temperature, initialize, normalize_unit, read_unit

LOGGER = logging.getLogger(__name__)
PAIR_ERRORS = {
    "AuthenticationFailed": "pair_auth_failed",
    "ConnectionAttemptFailed": "pair_connection_failed",
    "InvalidArguments": "pair_invalid",
    "NotReady": "pair_not_ready",
    "NotAuthorized": "pair_permission",
    "NotPermitted": "pair_permission",
    "org.freedesktop.DBus.Error.AccessDenied": "pair_permission",
    "org.freedesktop.DBus.Error.NoReply": "pair_timeout",
    "org.freedesktop.DBus.Error.UnknownObject": "pair_connection_failed",
    "AlreadyExists": "pair_exists",
    "NotSupported": "pair_unsupported",
    "AuthenticationTimeout": "pair_timeout",
    "AuthenticationRejected": "pair_rejected",
    "AuthenticationCanceled": "pair_canceled",
    "InProgress": "pair_busy",
}


def att_code(err):
    code = getattr(err, "code", None)
    value = getattr(code, "value", code)
    return value if isinstance(value, int) else None


def connection_error(stage, err, details=None):
    """Report known Bluetooth errors without exposing raw exception contents."""
    code = getattr(err, "dbus_error", None) or ""
    reason = code.removeprefix("org.bluez.Error.")
    att = att_code(err)
    diagnostic = f"{stage} / {type(err).__name__}"
    if att is not None:
        diagnostic += f" / ATT 0x{att:02X}"
    if reason in PAIR_ERRORS or re.fullmatch(
        r"org\.(?:bluez|freedesktop\.DBus)\.Error\.[A-Za-z][A-Za-z0-9_]{0,62}", code
    ):
        diagnostic += f" / {reason}"
    elif code:
        diagnostic += " / unclassified D-Bus error"
    # Avoid logging arbitrary backend text, which can include device identifiers.
    if stage == "pair_failed" and reason == "Failed":
        message = (getattr(err, "dbus_error_details", None) or "").lower()
        if "no agent available" in message or "no default agent" in message:
            reason = "NoAgent"
            diagnostic += " / NoAgent"
    if details is not None:
        details["diagnostic"] = diagnostic
    LOGGER.warning("iGrill Mini setup: %s", diagnostic)
    if stage in ("unit_read", "probe_read"):
        if att == 2:
            return "unit_denied" if stage == "unit_read" else "probe_denied"
        if att in (5, 8, 12, 15) or reason == "NotAuthorized":
            return "access_required"
        if isinstance(err, TimeoutError):
            return "read_timeout"
        if type(err).__name__ == "BleakCharacteristicNotFoundError":
            return "missing_characteristic"
    if stage != "pair_failed":
        return stage
    if reason == "NoAgent":
        return "pair_no_agent"
    if isinstance(err, NotImplementedError):
        return "pair_unsupported"
    if isinstance(err, TimeoutError):
        return "pair_timeout"
    return PAIR_ERRORS.get(reason, stage)


async def search(hass, configured):
    """Use the shared scanner so local adapters and active proxies participate."""
    devices = {}

    @callback
    def collect(info, change=None):
        address = info.address.upper()
        name = info.name or ""
        normalized = re.sub(r"[^a-z0-9]", "", name.lower())
        if address in configured or not (
            "igrillmini" in normalized
            or SERVICES.intersection(uuid.lower() for uuid in info.service_uuids)
        ):
            return
        devices[address] = f"{name or 'iGrill Mini'} ({address})"

    cancel = bluetooth.async_register_callback(
        hass, collect, {"connectable": True}, bluetooth.BluetoothScanningMode.ACTIVE
    )
    try:
        await asyncio.sleep(4)
        for info in bluetooth.async_discovered_service_info(hass, connectable=True):
            collect(info)
    finally:
        cancel()
    return devices


async def verify(hass, address, pair, key, details=None, unit_setting="auto"):
    """Check the model before bonding and require a readable probe packet."""
    device = bluetooth.async_ble_device_from_address(hass, address, connectable=True)
    if device is None:
        return "not_found"
    client = None
    stage = "cannot_connect"
    try:
        async with asyncio.timeout(35):
            client = await establish_connection(BleakClient, device, address, max_attempts=2)
            if not any(client.services.get_service(uuid) for uuid in SERVICES):
                return "wrong_model"
            if pair:
                stage = "pair_failed"
                info = getattr(device, "details", None)
                path = info.get("path") if isinstance(info, dict) else None
                if isinstance(path, str) and path.startswith("/org/bluez/"):
                    await pair_local(path, address)
                elif await client.pair() is False:
                    return stage
            stage = "auth_failed" if key else "read_failed"
            await initialize(client, key, False)
            stage = "unit_read"
            try:
                unit = await read_unit(client, unit_setting)
            except ERRORS as err:
                if att_code(err) != 2:
                    raise
                # The probe is a separate characteristic. Never guess its scale.
                stage = "probe_read"
                await client.read_gatt_char(PROBE)
                return connection_error("unit_read", err, details)
            stage = "unit_format"
            unit = normalize_unit(unit)
            stage = "probe_read"
            packet = await client.read_gatt_char(PROBE)
            stage = "probe_format"
            decode_temperature(packet, unit)
    except ERRORS as err:
        return connection_error(stage, err, details)
    finally:
        if client is not None:
            with suppress(*ERRORS):
                async with asyncio.timeout(5):
                    await client.disconnect()
    return None


class MiniFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        # Older frontends may still cache the address form under "user".
        return self.async_show_menu(
            step_id="connect",
            menu_options={"search": "Search for iGrill Mini", "manual": "Enter Bluetooth address"},
        )

    async def async_step_search(self, user_input=None):
        if user_input and user_input[CONF_ADDRESS] != "refresh":
            return await self.select_device(user_input[CONF_ADDRESS])
        devices = await search(self.hass, self._async_current_ids())
        if not devices:
            return self.async_show_menu(
                step_id="empty",
                menu_options={"search": "Search again", "manual": "Enter Bluetooth address"},
            )
        options = [{"label": label, "value": addr} for addr, label in sorted(devices.items())]
        options.append({"label": "Search again", "value": "refresh"})
        return self.async_show_form(
            step_id="search",
            data_schema=vol.Schema({
                vol.Required(CONF_ADDRESS): selector.SelectSelector(
                    selector.SelectSelectorConfig(options=options, mode=selector.SelectSelectorMode.LIST)
                )
            }),
        )

    async def async_step_manual(self, user_input=None):
        errors = {}
        if user_input:
            address = user_input[CONF_ADDRESS].strip().upper()
            if re.fullmatch(r"(?:[0-9A-F]{2}:){5}[0-9A-F]{2}", address):
                return await self.select_device(address)
            errors[CONF_ADDRESS] = "invalid_address"
        return self.async_show_form(
            step_id="manual", data_schema=vol.Schema({vol.Required(CONF_ADDRESS): str}),
            errors=errors,
        )

    async def select_device(self, address):
        self.address = address
        # A pending automatic discovery may already exist for this device.
        await self.async_set_unique_id(address, raise_on_progress=False)
        self._abort_if_unique_id_configured()
        return await self.async_step_pair()

    async def async_step_bluetooth(self, discovery_info):
        self.address = discovery_info.address.upper()
        await self.async_set_unique_id(self.address)
        self._abort_if_unique_id_configured()
        self.context["title_placeholders"] = {"name": discovery_info.name}
        return await self.async_step_pair()

    async def async_step_reconfigure(self, user_input=None):
        self.address = self._get_reconfigure_entry().data[CONF_ADDRESS]
        return await self.async_step_pair(user_input)

    async def async_step_pair(self, user_input=None):
        entry = (self._get_reconfigure_entry()
                 if self.source == config_entries.SOURCE_RECONFIGURE else None)
        errors = {}
        pair = False
        unit = entry.data.get("unit", "auto") if entry else "auto"
        details = {"diagnostic": ""}
        if user_input is not None:
            pair = user_input["pair"]
            unit = user_input.get("unit", unit)
            key = user_input.get("key", "").strip()
            if entry and not key and not user_input.get("clear_key"):
                key = entry.data.get("key", "")
            if key and not re.fullmatch(r"[a-fA-F0-9]{32}", key):
                errors["key"] = "invalid_key"
            else:
                if not entry:
                    self._abort_if_unique_id_configured()
                coordinator = getattr(entry, "runtime_data", None)
                if coordinator and not coordinator.closed:
                    async with coordinator.lock:
                        await coordinator.disconnect()
                        error = await verify(self.hass, self.address, pair, key, details, unit)
                else:
                    error = await verify(self.hass, self.address, pair, key, details, unit)
                if not error:
                    # The adapter retains the bond. Do not pair on every reconnect.
                    data = {CONF_ADDRESS: self.address, "key": key, "pair": False, "unit": unit}
                    if entry:
                        return self.async_update_reload_and_abort(entry, data_updates=data)
                    self._abort_if_unique_id_configured()
                    return self.async_create_entry(
                        title=f"iGrill Mini {self.address.replace(':', '')[-4:]}", data=data
                    )
                errors["base"] = error

        fields = {
            vol.Required("unit", default=unit): selector.SelectSelector(
                selector.SelectSelectorConfig(options=[
                    {"value": "auto", "label": "Automatic"},
                    {"value": "celsius", "label": "Celsius (°C)"},
                    {"value": "fahrenheit", "label": "Fahrenheit (°F)"},
                ], mode=selector.SelectSelectorMode.DROPDOWN)
            ),
            vol.Required("pair", default=pair): bool,
            vol.Optional("key"): selector.TextSelector(
                selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
            ),
        }
        if entry and entry.data.get("key"):
            fields[vol.Optional("clear_key", default=False)] = bool
        return self.async_show_form(
            step_id="pair", data_schema=vol.Schema(fields), errors=errors,
            description_placeholders={"address": self.address, **details},
        )
