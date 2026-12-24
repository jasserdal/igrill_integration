# Weber iGrill Mini for Home Assistant

This experimental integration reads the probe temperature and battery level of an iGrill Mini or Mini V2 over Bluetooth. It works locally through Home Assistant's Bluetooth integration. No MQTT broker is required.

**Test status** — Version 0.1.1 has been tested with simulated Bluetooth responses. Real hardware, Home Assistant and ESPHome proxy connections remain unverified. Some devices may require application authentication after Bluetooth pairing. The optional key mode uses an unverified protocol and requires a valid application key. No key is included.

## Install with HACS

1. Open **Settings → Devices & services → Bluetooth** and check that Home Assistant can see your Bluetooth adapter.
2. In HACS, open **⋮ → Custom repositories**. Add `https://github.com/jasserdal/igrill_integration` and select **Integration**.
3. Download **Weber iGrill Mini** and restart Home Assistant.
4. Insert the probe, turn on the thermometer near the adapter and disconnect the Weber app. If your phone reconnects automatically, temporarily turn off Bluetooth on the phone.
5. Under **Settings → Devices & services**, confirm the discovered device or choose **Add integration → Weber iGrill Mini**. Select or enter the thermometer's Bluetooth address.
6. Start with the default settings. Home Assistant saves the configuration before attempting to connect. Check that the temperature appears and compare it with a known reading.

For manual installation, copy the entire `custom_components/igrill_mini` folder to `/config/custom_components/igrill_mini`, restart Home Assistant and continue from step 4.

## Readings and troubleshooting

- The integration reads temperature every 10 seconds and converts it to °C. It reads battery level on connection and every five minutes when supported.
- Unplugging the probe makes the temperature unavailable. After the thermometer powers off, both sensors become unavailable on the next failed read. The integration retries automatically.
- If the connection fails, search **Settings → System → Logs** for `igrill_mini`. For pairing or encryption errors, select **Reconfigure** on the integration entry and enable Bluetooth pairing. Pairing support depends on the adapter.
- If application authentication is required, enter a valid 16-byte application key as 32 hexadecimal characters in the masked field. Home Assistant stores it in its configuration and may include it in backups. Leaving the field blank during reconfiguration clears the saved key.
- When [reporting a problem](https://github.com/jasserdal/igrill_integration/issues), include your Mini model, Home Assistant version, adapter type and a redacted error message. Never share your application key.

## Bluetooth proxy

Set up an [ESPHome Bluetooth proxy](https://esphome.io/components/bluetooth_proxy/) with `bluetooth_proxy.active` set to `true` and a free connection slot. Add it to Home Assistant and keep your existing iGrill entry. Home Assistant selects an available Bluetooth route on the next connection. An active session occupies one slot. Switching adapters may require pairing again.

## Development

Run `python -m unittest discover -s tests -v` with Python 3.12 or later and the `cryptography` package installed. The tests cover protocol data and metadata without starting Home Assistant.

Service identifiers and reading formats are based on [ESPHome iGrill](https://github.com/bendikwa/esphome-igrill) and [iGrill BLE](https://github.com/sanjay900/igrill). Connection management uses the [Home Assistant Bluetooth API](https://developers.home-assistant.io/docs/core/bluetooth/api/).
