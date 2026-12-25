"""Short-lived BlueZ pairing session for a user-selected, displayless Mini."""

import asyncio
from contextlib import suppress
import re

from bleak.exc import BleakDBusError
from dbus_fast import BusType, Message, MessageType
from dbus_fast.aio import MessageBus

AGENT = "/org/igrill_mini/agent"
MANAGER = "org.bluez.AgentManager1"
DEVICE = "org.bluez.Device1"


async def call(bus, path, interface, member, signature="", body=None):
    reply = await bus.call(Message(
        destination="org.bluez", path=path, interface=interface,
        member=member, signature=signature, body=body or [],
    ))
    if reply.message_type == MessageType.ERROR:
        raise BleakDBusError(reply.error_name, reply.body)
    return reply


async def pair_local(path, address):
    """Keep RegisterAgent and Pair on the same unique bus connection."""
    if not re.fullmatch(r"/org/bluez/hci[0-9]+/dev_[0-9A-Fa-f_]+", path):
        raise ValueError("Invalid BlueZ path")
    bus = MessageBus(bus_type=BusType.SYSTEM)
    try:
        await bus.connect()
        reply = await call(bus, path, "org.freedesktop.DBus.Properties",
                           "GetAll", "s", [DEVICE])
        props = {key: value.value for key, value in reply.body[0].items()}
        if props.get("Address", "").upper() != address.upper() or not props.get("Connected"):
            raise BleakDBusError("org.bluez.Error.ConnectionAttemptFailed", [])
        if props.get("Paired"):
            return True
        owner = reply.sender

        def handle(message):
            if (message.message_type != MessageType.METHOD_CALL
                    or message.path != AGENT or message.interface != "org.bluez.Agent1"):
                return None
            if message.sender == owner:
                if message.member in ("Cancel", "Release"):
                    return Message.new_method_return(message)
                # The user selected this Mini and explicitly requested pairing.
                if message.member == "RequestAuthorization" and message.body == [path]:
                    return Message.new_method_return(message)
            # Never confirm a numeric code or authorize other devices or services.
            return Message.new_error(message, "org.bluez.Error.Rejected", "Not authorized")

        bus.add_message_handler(handle)
        await call(bus, "/org/bluez", MANAGER, "RegisterAgent",
                   "os", [AGENT, "NoInputNoOutput"])
        try:
            await call(bus, path, DEVICE, "Pair")
            return True
        finally:
            with suppress(BleakDBusError, OSError):
                async with asyncio.timeout(2):
                    await call(bus, "/org/bluez", MANAGER, "UnregisterAgent", "o", [AGENT])
    finally:
        bus.disconnect()
