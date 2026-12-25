"""GATT operations for the single-probe iGrill Mini."""

from dataclasses import dataclass
from secrets import compare_digest, token_bytes

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

SERVICES = {
    "63c70000-4a82-4261-95ff-92cf32477861",
    "9d610c43-ae1d-41a9-9b09-3c7ecd5c6035",
}
UNIT = "06ef0001-2e06-4b79-9e33-fce2c42805ec"
PROBE = "06ef0002-2e06-4b79-9e33-fce2c42805ec"
BATTERY = "00002a19-0000-1000-8000-00805f9b34fb"
CHALLENGE = "64ac0002-4a4b-4b58-9f37-94d3c52ffdf7"
REPLY = "64ac0003-4a4b-4b58-9f37-94d3c52ffdf7"
RESPONSE = "64ac0004-4a4b-4b58-9f37-94d3c52ffdf7"


@dataclass(frozen=True)
class Reading:
    temperature: float | None
    battery: int | None


def normalize_unit(unit: bytes) -> bytes:
    """Accept 0/1 as one byte or a zero-extended little-endian word."""
    if len(unit) not in (1, 2) or int.from_bytes(unit, "little") not in (0, 1):
        raise ValueError("Invalid temperature unit")
    return bytes(unit[:1])


def decode_temperature(data: bytes, unit: bytes) -> float | None:
    unit = normalize_unit(unit)
    if len(data) < 2:
        raise ValueError("Incomplete probe data")
    value = int.from_bytes(data[:2], "little", signed=True)
    if value == -2000:
        return None
    celsius = value if unit[0] else (value - 32) / 1.8
    if not -100 <= celsius <= 500:
        raise ValueError("Probe reading out of range")
    return round(celsius, 1)


async def initialize(client, key: str, pair: bool):
    if not any(client.services.get_service(uuid) for uuid in SERVICES):
        raise ValueError("Mini service missing")
    if pair:
        await client.pair()
    if not key:
        return
    # Experimental keyed authentication. Verify the device before responding.
    nonce = token_bytes(8)
    await client.write_gatt_char(CHALLENGE, nonce + bytes(8), response=True)
    block = await client.read_gatt_char(REPLY)
    if len(block) != 16:
        raise ValueError("Invalid authentication reply")
    cipher = Cipher(algorithms.AES(bytes.fromhex(key)), modes.ECB())
    decrypt = cipher.decryptor()
    plain = decrypt.update(block) + decrypt.finalize()
    if not compare_digest(plain[:8], nonce):
        raise ValueError("Device authentication failed")
    encrypt = cipher.encryptor()
    answer = encrypt.update(bytes(8) + plain[8:]) + encrypt.finalize()
    await client.write_gatt_char(RESPONSE, answer, response=True)


async def read_unit(client, setting="auto"):
    """Manual settings describe the thermometer's output, not HA display units."""
    if setting == "auto":
        return await client.read_gatt_char(UNIT)
    if setting not in ("celsius", "fahrenheit"):
        raise ValueError("Invalid thermometer unit setting")
    return bytes([int(setting == "celsius")])


async def read_probe(client, setting="auto"):
    unit = await read_unit(client, setting)
    return decode_temperature(await client.read_gatt_char(PROBE), unit)


async def read_battery(client):
    if client.services.get_characteristic(BATTERY):
        data = await client.read_gatt_char(BATTERY)
        if len(data) == 1 and data[0] <= 100:
            return data[0]
    return None
