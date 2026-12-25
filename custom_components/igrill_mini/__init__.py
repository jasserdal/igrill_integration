"""Weber iGrill Mini over Home Assistant Bluetooth."""

import asyncio
from contextlib import suppress
from datetime import timedelta
import logging
from time import monotonic

from bleak import BleakClient, BleakError
from bleak_retry_connector import establish_connection
from homeassistant.components import bluetooth
from homeassistant.const import CONF_ADDRESS, Platform
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .protocol import Reading, initialize, read_battery, read_probe

DOMAIN = "igrill_mini"
LOGGER = logging.getLogger(__name__)
ERRORS = (BleakError, OSError, ValueError, NotImplementedError)


class MiniCoordinator(DataUpdateCoordinator[Reading]):
    def __init__(self, hass, entry):
        super().__init__(hass, LOGGER, name=DOMAIN, config_entry=entry,
                         update_interval=timedelta(seconds=10), always_update=False)
        self.address = entry.data[CONF_ADDRESS]
        self.client = None
        self.battery = None
        self.next_battery = 0
        self.lock = asyncio.Lock()
        self.closed = False

    async def disconnect(self):
        client, self.client = self.client, None
        if client:
            with suppress(*ERRORS):
                async with asyncio.timeout(8):
                    await client.disconnect()

    async def close(self, event=None):
        self.closed = True
        async with self.lock:
            await self.disconnect()

    async def _async_update_data(self):
        async with self.lock:
            if self.closed:
                raise UpdateFailed("Stopped")
            try:
                async with asyncio.timeout(35):
                    return await self.poll()
            except ERRORS as err:
                await self.disconnect()
                raise UpdateFailed(f"iGrill Mini: {err}") from err
            except BaseException:
                await self.disconnect()
                raise

    async def poll(self):
        if not self.client or not self.client.is_connected:
            await self.disconnect()
            device = bluetooth.async_ble_device_from_address(
                self.hass, self.address, connectable=True
            )
            if device is None:
                raise UpdateFailed("No connectable Bluetooth path to iGrill Mini")
            self.client = await establish_connection(
                BleakClient, device, self.address, max_attempts=2
            )
            data = self.config_entry.data
            await initialize(self.client, data.get("key", ""), data.get("pair", False))
            self.next_battery = 0
        temperature = await read_probe(self.client, self.config_entry.data.get("unit", "auto"))
        if monotonic() >= self.next_battery:
            try:
                self.battery = await read_battery(self.client)
            except (BleakError, OSError):
                LOGGER.debug("Battery read failed", exc_info=True)
                self.battery = None
            self.next_battery = monotonic() + 300
        return Reading(temperature, self.battery)


async def async_setup_entry(hass, entry):
    coordinator = entry.runtime_data = MiniCoordinator(hass, entry)
    entry.async_on_unload(hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, coordinator.close))
    try:
        # Keep the entities registered even when the grill is powered off.
        await coordinator.async_refresh()
        await hass.config_entries.async_forward_entry_setups(entry, [Platform.SENSOR])
    except BaseException:
        await coordinator.close()
        raise
    return True


async def async_unload_entry(hass, entry):
    if await hass.config_entries.async_unload_platforms(entry, [Platform.SENSOR]):
        await entry.runtime_data.close()
        return True
    return False
