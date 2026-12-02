# ESPHome firmware

`ha-led-controller.yaml` is the ESPHome config of the HA-LED-Controller
(LOLIN D1 mini V4). It reads all sensors of the board, reports motion and
presence, and dumps received IR codes to the log.

## Files

| File | Purpose |
|---|---|
| `ha-led-controller.yaml` | Device config, pin map in its header |
| `secrets.yaml.example` | Template for `secrets.yaml` (not in git) |
| `tests/test_ha_led_controller.py` | Validates the config and checks pins against the schematic |

## Deploy with Home Assistant

1. In the ESPHome Device Builder add-on, open "Secrets" and add the keys from
   `secrets.yaml.example` with real values (`openssl rand -base64 32` for the
   API key).
2. Create a new device, replace its YAML with `ha-led-controller.yaml`.
3. First flash over USB ("Install" - "Plug into this computer"), later
   flashes go over the air.
4. Home Assistant discovers the device; enter the API key when asked.

## Deploy with the ESPHome CLI

```sh
cp secrets.yaml.example secrets.yaml   # then fill in real values
esphome run ha-led-controller.yaml
esphome logs ha-led-controller.yaml    # logs over WiFi
```

## Breadboard notes

- Serial logging is off: UART0 is swapped to D7/D8 for the LD2420. Logs come
  over WiFi only. If WiFi fails, the device opens the hotspot
  "HA-LED-Controller Fallback" with a captive portal.
- The LD2420 config assumes firmware v1.5.3 or newer (115200 baud, OT1 = TX).
  Check the "Radar Firmware" entity. Older firmware needs 256000 baud and has
  TX on OT2.
- "Radar OT2 Pin" (diagnostic) reads the radar presence pin on A0 and must
  follow "Radar Presence". If only the pin reacts, the UART link is the problem.
- IR codes: point the remote at the receiver and watch the log for lines from
  `remote.nec`, `remote.raw` and the other decoders. If only garbled raw codes
  or none appear, set `inverted: false` on the D5 pin and test again.
- DHT22 and HTU21D are both active. On the final board, comment out the block
  of the sensor that is not mounted.

## Tests

```sh
python3 -I esphome/tests/test_ha_led_controller.py -v                     # validate
ESPHOME_COMPILE=1 python3 -I esphome/tests/test_ha_led_controller.py -v   # + compile
```
