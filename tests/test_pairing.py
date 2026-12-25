"""Exercise the actual flow with simulated Home Assistant and BLE boundaries."""

import asyncio
import json
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "igrill_mini"
ADDRESS = "00:11:22:33:44:55"


class Flow:
    source = "user"
    hass = object()

    def __init_subclass__(cls, **kwargs):
        pass

    def async_show_form(self, **kwargs):
        return kwargs

    async_show_menu = async_create_entry = async_update_reload_and_abort = async_show_form

    def _abort_if_unique_id_configured(self):
        pass

    async def async_set_unique_id(self, address, **kwargs):
        self.unique = address

    def _async_current_ids(self):
        return set()


def load_flow():
    spec = spec_from_file_location("mini.config_flow", ROOT / "config_flow.py")
    flow = module_from_spec(spec)
    protocol_spec = spec_from_file_location("mini.protocol", ROOT / "protocol.py")
    protocol = module_from_spec(protocol_spec)
    protocol_spec.loader.exec_module(protocol)
    modules = {
        "mini": NS(DOMAIN="igrill_mini", ERRORS=(OSError, ValueError, NotImplementedError)),
        "mini.protocol": protocol,
        "mini.bluez_pairing": NS(pair_local=AsyncMock()),
        "homeassistant": NS(config_entries=NS(ConfigFlow=Flow, SOURCE_RECONFIGURE="reconfigure")),
        "homeassistant.components": NS(bluetooth=MagicMock()),
        "homeassistant.const": NS(CONF_ADDRESS="address"),
        "homeassistant.core": NS(callback=lambda f: f),
        "homeassistant.helpers": NS(selector=MagicMock()),
        "voluptuous": MagicMock(),
        "bleak": NS(BleakClient=object),
        "bleak_retry_connector": NS(establish_connection=AsyncMock()),
    }
    with patch.dict(sys.modules, modules):
        spec.loader.exec_module(flow)
    return flow


class TestPairing(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.mod = load_flow()
        self.flow = self.mod.MiniFlow()
        self.flow.address = ADDRESS
        self.bt = self.mod.bluetooth
        self.client = MagicMock()
        self.client.pair = AsyncMock(return_value=None)
        self.client.disconnect = AsyncMock()
        self.client.read_gatt_char = AsyncMock(side_effect=[bytes([1]), bytes([22, 0])])
        self.mod.establish_connection.return_value = self.client

    async def test_search_filters(self):
        def info(address, name, services=()):
            return NS(address=address, name=name, service_uuids=services)

        self.bt.async_discovered_service_info.return_value = [
            info(ADDRESS, "iGrill_mini"), info("2", "iGrill 3"),
            info("3", "iGrill Mini"), info("4", None, list(self.mod.SERVICES)),
        ]
        with patch.object(asyncio, "sleep", new=AsyncMock()):
            found = await self.mod.search(None, {"3"})
        self.assertEqual(set(found), {ADDRESS, "4"})
        self.bt.async_register_callback.return_value.assert_called_once()

    async def test_connect_menu_with_cached_address_form(self):
        result = await self.flow.async_step_user()
        old_steps = {"user": {"description": "Bluetooth address: {address}"}}
        self.assertNotIn(result["step_id"], old_steps)
        self.assertEqual(result["menu_options"], {
            "search": "Search for iGrill Mini", "manual": "Enter Bluetooth address"
        })
        steps = json.loads((ROOT / "translations/en.json").read_text("utf-8"))["config"]["step"]
        self.assertNotIn("{address}", steps[result["step_id"]]["description"])
        self.assertEqual(result["menu_options"], steps[result["step_id"]]["menu_options"])

    async def test_empty_retry(self):
        with patch.object(self.mod, "search", return_value={}):
            result = await self.flow.async_step_search()
        self.assertEqual(result["menu_options"], {
            "search": "Search again", "manual": "Enter Bluetooth address"
        })

    async def test_select_then_pair(self):
        result = await self.flow.async_step_search({"address": ADDRESS})
        self.assertEqual(result["step_id"], "pair")
        self.client.pair.assert_not_awaited()
        result = await self.flow.async_step_pair({"pair": True})
        self.assertEqual(result["data"], {"address": ADDRESS, "key": "", "pair": False, "unit": "auto"})
        self.client.pair.assert_awaited_once()
        self.client.disconnect.assert_awaited_once()

    async def test_wrong_device(self):
        self.client.services.get_service.return_value = None
        result = await self.flow.async_step_pair({"pair": True})
        self.assertEqual(result["errors"]["base"], "wrong_model")
        self.client.pair.assert_not_awaited()
        self.mod.pair_local.assert_not_awaited()
        self.client.disconnect.assert_awaited_once()

    async def test_local_pairing_uses_scoped_agent(self):
        path = "/org/bluez/hci0/dev_00_11_22_33_44_55"
        self.bt.async_ble_device_from_address.return_value = NS(details={"path": path})
        result = await self.flow.async_step_pair({"pair": True})
        self.mod.pair_local.assert_awaited_once_with(path, ADDRESS)
        self.client.pair.assert_not_awaited()
        self.assertFalse(result["data"]["pair"])

    async def test_not_visible(self):
        self.bt.async_ble_device_from_address.return_value = None
        result = await self.flow.async_step_pair({"pair": True})
        self.assertEqual(result["errors"]["base"], "not_found")
        self.mod.establish_connection.assert_not_awaited()

    async def test_pairing_failure(self):
        self.client.pair.side_effect = NotImplementedError()
        result = await self.flow.async_step_pair({"pair": True})
        self.assertEqual(result["errors"]["base"], "pair_unsupported")
        self.client.read_gatt_char.assert_not_awaited()
        self.client.disconnect.assert_awaited_once()

    async def test_direct_connection_default(self):
        await self.flow.async_step_pair()
        self.mod.vol.Required.assert_called_with("pair", default=False)
        result = await self.flow.async_step_pair({"pair": False})
        self.client.pair.assert_not_awaited()
        self.assertEqual(result["data"]["address"], ADDRESS)
        self.assertEqual(self.client.read_gatt_char.await_count, 2)

    async def test_pair_timeout(self):
        self.client.pair.side_effect = TimeoutError()
        result = await self.flow.async_step_pair({"pair": True})
        self.assertEqual(result["errors"]["base"], "pair_timeout")
        self.client.read_gatt_char.assert_not_awaited()

    async def test_pair_error_labels(self):
        errors = json.loads((ROOT / "translations/en.json").read_text("utf-8"))["config"]["error"]
        for code, label in self.mod.PAIR_ERRORS.items():
            exc = OSError("private details")
            exc.dbus_error = code if code.startswith("org.") else "org.bluez.Error." + code
            with self.assertLogs("mini.config_flow") as logs:
                self.assertEqual(self.mod.connection_error("pair_failed", exc), label)
            self.assertNotIn("private details", str(logs.output))
            self.assertIn(label, errors)

    async def test_dbus_diagnostic_in_form(self):
        for name, message, label, expected in [
            ("AuthenticationFailed", "", "pair_auth_failed", "AuthenticationFailed"),
            ("ConnectionAttemptFailed", "", "pair_connection_failed", "ConnectionAttemptFailed"),
            ("Failed", "No agent available", "pair_no_agent", "NoAgent"),
            ("OtherFailure", "", "pair_failed", "OtherFailure"),
        ]:
            exc = OSError()
            exc.dbus_error = "org.bluez.Error." + name
            exc.dbus_error_details = message + " private details"
            self.client.pair.side_effect = exc
            with self.assertLogs("mini.config_flow") as logs:
                result = await self.flow.async_step_pair({"pair": True})
            self.assertEqual(result["errors"]["base"], label)
            diagnostic = result["description_placeholders"]["diagnostic"]
            self.assertIn(expected, diagnostic)
            self.assertNotIn("private details", diagnostic + str(logs.output))
        self.client.read_gatt_char.assert_not_awaited()

    async def test_failed_probe_not_saved(self):
        self.client.read_gatt_char.side_effect = OSError()
        result = await self.flow.async_step_pair({"pair": False})
        self.assertEqual(result["errors"]["base"], "unit_read")
        self.client.pair.assert_not_awaited()
        self.client.disconnect.assert_awaited_once()

    async def test_read_diagnostics(self):
        exc = OSError("private details")
        exc.code = 5
        for replies, expected, message in [
            ([bytes([2])], "unit_format", "unit_format"),
            ([bytes([1]), exc], "access_required", "probe_read / OSError / ATT 0x05"),
            ([bytes([1]), b""], "probe_format", "probe_format"),
            ([TimeoutError()], "read_timeout", "unit_read"),
            ([bytes([1]), OSError()], "probe_read", "probe_read"),
        ]:
            with self.subTest(expected=expected):
                self.client.read_gatt_char.side_effect = replies
                result = await self.flow.async_step_pair({"pair": False})
                self.assertEqual(result["errors"]["base"], expected)
                diagnostic = result["description_placeholders"]["diagnostic"]
                self.assertIn(message, diagnostic)
                self.assertNotIn("private details", diagnostic)

    async def test_extended_unit(self):
        self.client.read_gatt_char.side_effect = [bytes([1, 0]), bytes([22, 0])]
        result = await self.flow.async_step_pair({"pair": False})
        self.assertEqual(result["data"]["address"], ADDRESS)

    async def test_unit_denied_checks_probe_without_assuming_scale(self):
        denied = OSError()
        denied.code = 2
        for reply, error in [(bytes([72, 0]), "unit_denied"), (denied, "probe_denied")]:
            self.client.read_gatt_char.side_effect = [denied, reply]
            result = await self.flow.async_step_pair({"pair": False})
            self.assertEqual(result["errors"]["base"], error)
            self.client.read_gatt_char.assert_awaited_with(self.mod.PROBE)
            self.assertNotIn("data", result)

    async def test_manual_unit_saved_after_probe_check(self):
        self.client.read_gatt_char.side_effect = [bytes([72, 0])]
        result = await self.flow.async_step_pair({"pair": False, "unit": "celsius"})
        self.client.read_gatt_char.assert_awaited_once_with(self.mod.PROBE)
        self.assertEqual(result["data"]["unit"], "celsius")

    async def test_existing_entry(self):
        coordinator = NS(closed=False, lock=asyncio.Lock(), disconnect=AsyncMock())
        entry = NS(data={"address": ADDRESS, "key": "ab" * 16}, runtime_data=coordinator)
        self.flow.source = "reconfigure"
        self.flow._get_reconfigure_entry = lambda: entry
        self.flow.async_update_reload_and_abort = MagicMock()
        with patch.object(self.mod, "verify", return_value=None) as verify:
            await self.flow.async_step_reconfigure({"pair": True})
        coordinator.disconnect.assert_awaited_once()
        verify.assert_awaited_once_with(self.flow.hass, ADDRESS, True, "ab" * 16, {"diagnostic": ""}, "auto")
        self.flow.async_update_reload_and_abort.assert_called_once()
