"""Offline GATT tests without a Home Assistant installation."""

import json
from pathlib import Path
import sys
import unittest
from unittest.mock import AsyncMock, MagicMock

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components" / "igrill_mini"
sys.path.insert(0, str(COMPONENT))
import protocol as p


class MiniTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.client = MagicMock()
        self.client.read_gatt_char = AsyncMock()
        self.client.write_gatt_char = AsyncMock()
        self.client.pair = AsyncMock()

    async def test_temperature(self):
        self.client.read_gatt_char.side_effect = [bytearray([1]), bytearray([72, 0])]
        self.assertEqual(await p.read_probe(self.client), 72)
        self.assertEqual(p.decode_temperature(bytes([212, 0]), bytes([0])), 100)
        self.assertEqual(p.decode_temperature(bytes([251, 255]), bytes([1])), -5)

    async def test_manual_units_during_polling(self):
        self.client.read_gatt_char.side_effect = [bytes([68, 0]), bytes([68, 0])]
        self.assertEqual(await p.read_probe(self.client, "fahrenheit"), 20)
        self.assertEqual(await p.read_probe(self.client, "celsius"), 68)
        for call in self.client.read_gatt_char.await_args_list:
            self.assertEqual(call.args, (p.PROBE,))

    def test_missing_probe(self):
        self.assertIsNone(p.decode_temperature(bytes([48, 248]), bytes([1])))

    def test_invalid(self):
        for data, unit in [(b"", 1), (bytes(2), 3), (bytes([255, 127]), 1)]:
            with self.assertRaises(ValueError):
                p.decode_temperature(data, bytes([unit]))

    async def test_battery(self):
        self.client.read_gatt_char.side_effect = [bytes([95]), bytes([255])]
        self.assertEqual(await p.read_battery(self.client), 95)
        self.assertIsNone(await p.read_battery(self.client))
        self.client.services.get_characteristic.return_value = None
        self.assertIsNone(await p.read_battery(self.client))

    async def test_pair_only(self):
        await p.initialize(self.client, "", True)
        self.client.pair.assert_awaited_once()
        self.client.write_gatt_char.assert_not_awaited()

    async def test_wrong_device(self):
        self.client.services.get_service.return_value = None
        with self.assertRaises(ValueError):
            await p.initialize(self.client, "", True)
        self.client.pair.assert_not_awaited()

    async def test_bad_reply(self):
        self.client.read_gatt_char.return_value = bytes(15)
        with self.assertRaises(ValueError):
            await p.initialize(self.client, "ab" * 16, False)
        self.assertEqual(self.client.write_gatt_char.await_count, 1)

    async def test_simulated_keyed_session(self):
        key = bytes(range(16))
        cipher = p.Cipher(p.algorithms.AES(key), p.modes.ECB())

        async def device_reply(uuid):
            self.assertEqual(uuid, p.REPLY)
            nonce = self.client.write_gatt_char.await_args.args[1][:8]
            return cipher.encryptor().update(nonce + b"testdata")

        self.client.read_gatt_char.side_effect = device_reply
        await p.initialize(self.client, key.hex(), False)
        uuid, response = self.client.write_gatt_char.await_args.args
        self.assertEqual(uuid, p.RESPONSE)
        self.assertEqual(cipher.decryptor().update(response), bytes(8) + b"testdata")

    def test_metadata(self):
        def load(path):
            return json.loads(path.read_text(encoding="utf-8"))

        self.assertEqual(load(COMPONENT / "manifest.json")["domain"], COMPONENT.name)
        self.assertEqual(load(COMPONENT / "strings.json"), load(COMPONENT / "translations/en.json"))
        self.assertIn("config", load(COMPONENT / "translations/en.json"))
        self.assertIn("name", load(ROOT / "hacs.json"))
