"""Use real D-Bus messages and a simulated BlueZ service."""

import asyncio
from pathlib import Path
import sys
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components/igrill_mini"))
import bluez_pairing as bp
from dbus_fast import Message, MessageType, Variant

ADDRESS = "00:11:22:33:44:55"
PATH = "/org/bluez/hci0/dev_00_11_22_33_44_55"


class BlueZTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.bus = MagicMock()
        self.bus.connect = AsyncMock()
        self.bus.call = AsyncMock(side_effect=self.reply)
        self.calls = []
        self.paired = False
        self.failure = None
        factory = patch.object(bp, "MessageBus", return_value=self.bus)
        factory.start()
        self.addCleanup(factory.stop)

    async def reply(self, msg):
        self.calls.append(msg.member)
        msg.serial = 1
        if msg.member == "GetAll":
            props = {"Address": Variant("s", ADDRESS), "Connected": Variant("b", True),
                     "Paired": Variant("b", self.paired)}
            return Message(message_type=MessageType.METHOD_RETURN, reply_serial=1,
                           sender=":1.42", signature="a{sv}", body=[props])
        if msg.member == "Pair":
            if self.failure:
                raise self.failure
            handler = self.bus.add_message_handler.call_args.args[0]
            for name, path, sender, accepted in [
                ("RequestAuthorization", PATH, ":1.42", True),
                ("RequestAuthorization", PATH + "A", ":1.42", False),
                ("RequestAuthorization", PATH, ":1.99", False),
                ("RequestConfirmation", PATH, ":1.42", False),
            ]:
                request = Message(path=bp.AGENT, interface="org.bluez.Agent1", member=name,
                                  sender=sender, serial=2, signature="o", body=[path])
                expected = MessageType.METHOD_RETURN if accepted else MessageType.ERROR
                self.assertEqual(handler(request).message_type, expected)
        return Message.new_method_return(msg)

    async def test_scoped_pair(self):
        self.assertTrue(await bp.pair_local(PATH, ADDRESS))
        self.assertEqual(self.calls, ["GetAll", "RegisterAgent", "Pair", "UnregisterAgent"])
        self.bus.disconnect.assert_called_once()

    async def test_existing_bond(self):
        self.paired = True
        self.assertTrue(await bp.pair_local(PATH, ADDRESS))
        self.assertEqual(self.calls, ["GetAll"])

    async def test_wrong_address(self):
        with self.assertRaises(bp.BleakDBusError):
            await bp.pair_local(PATH, "11:22:33:44:55:66")
        self.assertEqual(self.calls, ["GetAll"])

    async def test_failure_cleanup(self):
        for error in (OSError(), asyncio.CancelledError()):
            self.failure = error
            with self.assertRaises(type(error)):
                await bp.pair_local(PATH, ADDRESS)
            self.assertEqual(self.calls[-1], "UnregisterAgent")
        self.assertEqual(self.bus.disconnect.call_count, 2)
