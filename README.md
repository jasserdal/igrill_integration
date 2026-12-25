# Weber iGrill Mini for Home Assistant

This experimental integration reads the probe temperature and battery level of an iGrill Mini or Mini V2 over Bluetooth. It works locally through Home Assistant's Bluetooth integration. No MQTT broker is required.

**Test status** — Version 0.2.6 has been tested with simulated Bluetooth responses. Real hardware, Home Assistant and ESPHome proxy connections remain unverified. Some devices may require application authentication after Bluetooth pairing. The optional key mode uses an unverified protocol and requires a valid application key. No key is included.

## Install with HACS

1. Open **Settings → Devices & services → Bluetooth** and check that Home Assistant can see your Bluetooth adapter.
2. In HACS, open **⋮ → Custom repositories**. Add `https://github.com/jasserdal/igrill_integration` and select **Integration**.
3. Download **Weber iGrill Mini** and restart Home Assistant.
4. Insert the probe, turn on the thermometer near the adapter and disconnect the Weber app. If your phone reconnects automatically, temporarily turn off Bluetooth on the phone.
5. Under **Settings → Devices & services**, confirm the discovered device or choose **Add integration → Weber iGrill Mini**. Choose **Search for iGrill Mini** and select your thermometer by name and address. You can also enter its Bluetooth address manually. Automatically discovered devices go straight to the pairing screen.
6. On **Pair and connect**, leave **Pair via Bluetooth** unchecked and submit to test the connection first. If the thermometer requires pairing, enable the checkbox and retry. An explicit pairing failure stops that attempt before the probe is read. The integration saves the entry only after reading a valid probe packet. An unplugged probe can still return a valid packet.
7. Leave **Thermometer unit** on **Automatic** unless the Mini denies access to its unit. If the probe responds separately, select the actual unit configured on the thermometer and submit again. Choosing the wrong scale will give incorrect temperatures. Compare the result with a known reading. Reconfigure if the thermometer setting changes. If the probe itself returns ATT 0x02, a manual unit cannot resolve the access error.

**Already installed?** Update the integration in HACS, restart Home Assistant, then open the existing Weber iGrill Mini entry and choose **Reconfigure** to pair again. The search list hides configured devices. Reconfiguration briefly disconnects the thermometer. If verification fails, the previous settings remain in place.

Search listens for four seconds and includes devices recently seen by Home Assistant. Choose **Search again** to refresh the list. A recently seen thermometer may have gone offline. Pairing can create a Bluetooth bond even if the subsequent probe check fails.

For manual installation, copy the entire `custom_components/igrill_mini` folder to `/config/custom_components/igrill_mini`, restart Home Assistant and continue from step 4.

## Readings and troubleshooting

- The integration reads temperature every 10 seconds and converts it to °C. It reads battery level on connection and every five minutes when supported.
- Unplugging the probe makes the temperature unavailable. After the thermometer powers off, both sensors become unavailable on the next failed read. The integration retries automatically.
- If the connection fails, search **Settings → System → Logs** for `igrill_mini`. For pairing or encryption errors, select **Reconfigure** on the integration entry and enable Bluetooth pairing. Pairing support depends on the adapter.
- If application authentication is required, enter a valid 16-byte application key as 32 hexadecimal characters in the masked field. Home Assistant stores it in its configuration and may include it in backups. A blank field keeps the saved key. To remove it, leave the field blank and select **Remove saved key if the field is blank**.
- If setup fails, note the diagnostic line above the error. A pair_failed result occurs before application authentication. AuthenticationFailed indicates Bluetooth authentication failed, while ConnectionAttemptFailed points to the connection attempt. Neither confirms that an application key is required. The unit_read and probe_read stages indicate Bluetooth reads. The unit_format and probe_format stages indicate unexpected data. When [reporting a problem](https://github.com/jasserdal/igrill_integration/issues), include your Mini model, Home Assistant version, adapter type and a redacted error message. Never share your application key.

## Local Bluetooth pairing on Home Assistant OS

If the host log shows **No agent available for request type 2**, verify the address of your Mini, disconnect the Weber app and select **Pair via Bluetooth**. This only applies to the selected local BlueZ device. The integration checks the Mini service and connected address before pairing. Existing bonds are reused.

The integration registers a temporary displayless agent and requests pairing on the same D-Bus connection. BlueZ may temporarily use the first agent as its default. This agent rejects authorization for other devices and never confirms numeric codes. It unregisters after the attempt and closes the bus connection. Avoid pairing other devices at the same time. Remote proxies retain their own pairing behavior.

Pairing does not guarantee application-level access. If the diagnostic changes from pair_failed to probe_read, report the new stage and error code.

## Bluetooth proxy

Set up an [ESPHome Bluetooth proxy](https://esphome.io/components/bluetooth_proxy/) with `bluetooth_proxy.active` set to `true` and a free connection slot. Add it to Home Assistant and keep your existing iGrill entry. Home Assistant selects an available Bluetooth route on the next connection. An active session occupies one slot. Switching adapters may require pairing again.

## Development

Run `python -m unittest discover -s tests -v` with Python 3.12 or later and `cryptography`, `bleak` and `dbus-fast` installed. The tests cover discovery, pairing, protocol data and metadata without starting Home Assistant.

Service identifiers and reading formats are based on [ESPHome iGrill](https://github.com/bendikwa/esphome-igrill) and [iGrill BLE](https://github.com/sanjay900/igrill). Connection management uses the [Home Assistant Bluetooth API](https://developers.home-assistant.io/docs/core/bluetooth/api/).
