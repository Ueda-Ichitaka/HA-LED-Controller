"""
test_ha_led_controller.py - Tests for esphome/ha-led-controller.yaml, the
ESPHome firmware config of the HA-LED-Controller (LOLIN D1 mini V4).
Exists to prove the config validates with the installed ESPHome, that every
GPIO matches the KiCad schematic nets (PCBs/ha-led-controller), and that the
sensors, presence logic and IR parts are configured as agreed.
Validation runs `esphome config` on a temporary copy of the YAML together with
secrets.yaml.example, so no real secrets are needed and the repo stays clean.
Run: python3 -I esphome/tests/test_ha_led_controller.py -v  (from repo root)
Env: ESPHOME_COMPILE=1 additionally runs a full `esphome compile`.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
ESPHOME_DIR = os.path.dirname(HERE)
DEVICE_YAML = os.path.join(ESPHOME_DIR, "ha-led-controller.yaml")
SECRETS_EXAMPLE = os.path.join(ESPHOME_DIR, "secrets.yaml.example")

# GPIO per schematic net (D1 mini label -> ESP8266 GPIO)
SCHEMATIC_GPIO = {
    "pir_out": 16,      # D0
    "i2c_scl": 5,       # D1
    "i2c_sda": 4,       # D2
    "ds18b20_dq": 0,    # D3
    "dht22_data": 2,    # D4
    "ir_rx_out": 14,    # D5
    "ir_tx_dat": 12,    # D6
    "ld2420_ot1_tx": 13,  # D7 -> ESP RX
    "ld2420_rx": 15,    # D8 <- ESP TX
    "ld2420_ot2": 17,   # A0
}


class _TagLoader(yaml.SafeLoader):
    """SafeLoader that turns ESPHome tags (!secret, !lambda, ...) into plain values."""


def _any_tag(loader, _suffix, node):
    if isinstance(node, yaml.ScalarNode):
        return loader.construct_scalar(node)
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node)
    return loader.construct_mapping(node)


_TagLoader.add_multi_constructor("!", _any_tag)


def pin_number(pin):
    if isinstance(pin, dict):
        pin = pin["number"]
    if isinstance(pin, int):
        return pin
    text = str(pin).upper()
    if text == "A0":
        return 17
    return int(text.replace("GPIO", ""))


def as_list(value):
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def platform_entries(cfg, domain, platform):
    return [e for e in as_list(cfg.get(domain)) if e.get("platform") == platform]


def prepare_copy(tmp):
    shutil.copy(DEVICE_YAML, os.path.join(tmp, "ha-led-controller.yaml"))
    shutil.copy(SECRETS_EXAMPLE, os.path.join(tmp, "secrets.yaml"))
    return os.path.join(tmp, "ha-led-controller.yaml")


class ConfigTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="esphome-test-")
        cls.config_path = prepare_copy(cls.tmp)
        cls.result = subprocess.run(["esphome", "config", cls.config_path],
                                    capture_output=True, text=True, timeout=300)
        cls.cfg = None
        if cls.result.returncode == 0:
            cls.cfg = yaml.load(cls.result.stdout, Loader=_TagLoader)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        self.assertEqual(self.result.returncode, 0,
                         f"esphome config failed:\n{self.result.stdout[-3000:]}\n{self.result.stderr[-3000:]}")

    # board and infrastructure

    def test_board_is_d1_mini(self):
        self.assertEqual(self.cfg["esp8266"]["board"], "d1_mini")

    def test_api_and_ota_are_encrypted(self):
        self.assertIn("key", self.cfg["api"]["encryption"])
        ota = platform_entries(self.cfg, "ota", "esphome")
        self.assertEqual(len(ota), 1)
        self.assertIn("encryption", ota[0])

    def test_wifi_uses_secrets_and_has_fallback_ap(self):
        with open(DEVICE_YAML, encoding="utf-8") as f:
            raw = f.read()
        self.assertIn("!secret wifi_ssid", raw)
        self.assertIn("!secret wifi_password", raw)
        self.assertIn("ap", self.cfg["wifi"])
        self.assertIn("captive_portal", self.cfg)

    def test_logger_leaves_uart0_to_the_radar(self):
        self.assertEqual(self.cfg["logger"]["baud_rate"], 0)

    # pins against the schematic

    def test_i2c_bus_pins(self):
        i2c = as_list(self.cfg["i2c"])[0]
        self.assertEqual(pin_number(i2c["sda"]), SCHEMATIC_GPIO["i2c_sda"])
        self.assertEqual(pin_number(i2c["scl"]), SCHEMATIC_GPIO["i2c_scl"])

    def test_ld2420_uart_on_swapped_uart0(self):
        uart = as_list(self.cfg["uart"])[0]
        self.assertEqual(pin_number(uart["rx_pin"]), SCHEMATIC_GPIO["ld2420_ot1_tx"])
        self.assertEqual(pin_number(uart["tx_pin"]), SCHEMATIC_GPIO["ld2420_rx"])
        self.assertEqual(uart["baud_rate"], 115200)

    def test_one_wire_pin(self):
        bus = platform_entries(self.cfg, "one_wire", "gpio")
        self.assertEqual(len(bus), 1)
        self.assertEqual(pin_number(bus[0]["pin"]), SCHEMATIC_GPIO["ds18b20_dq"])

    def test_dht22_pin_and_model(self):
        dht = platform_entries(self.cfg, "sensor", "dht")
        self.assertEqual(len(dht), 1)
        self.assertEqual(pin_number(dht[0]["pin"]), SCHEMATIC_GPIO["dht22_data"])
        self.assertEqual(dht[0]["model"], "DHT22")
        self.assertIn("temperature", dht[0])
        self.assertIn("humidity", dht[0])

    def test_pir_pin(self):
        pir = platform_entries(self.cfg, "binary_sensor", "gpio")
        self.assertEqual(len(pir), 1)
        self.assertEqual(pin_number(pir[0]["pin"]), SCHEMATIC_GPIO["pir_out"])
        self.assertEqual(pir[0]["device_class"], "motion")

    def test_ir_receiver_and_transmitter_pins(self):
        rx = as_list(self.cfg["remote_receiver"])[0]
        tx = as_list(self.cfg["remote_transmitter"])[0]
        self.assertEqual(pin_number(rx["pin"]), SCHEMATIC_GPIO["ir_rx_out"])
        self.assertTrue(rx["pin"]["inverted"])
        dumped = set()
        for d in as_list(rx["dump"]):
            dumped |= set(d) if isinstance(d, dict) else {str(d).lower()}
        self.assertTrue("all" in dumped or {"nec", "raw"} <= dumped, f"dump: {dumped}")
        self.assertEqual(pin_number(tx["pin"]), SCHEMATIC_GPIO["ir_tx_dat"])
        self.assertEqual(float(str(tx["carrier_duty_percent"]).rstrip("%")), 50.0)

    def test_radar_ot2_on_a0(self):
        adc = platform_entries(self.cfg, "sensor", "adc")
        self.assertEqual(len(adc), 1)
        self.assertEqual(pin_number(adc[0]["pin"]), SCHEMATIC_GPIO["ld2420_ot2"])
        thr = platform_entries(self.cfg, "binary_sensor", "analog_threshold")
        self.assertEqual(len(thr), 1)
        self.assertEqual(thr[0]["sensor_id"], adc[0]["id"])

    # sensors

    def test_bmp280_on_address_0x76(self):
        bmp = platform_entries(self.cfg, "sensor", "bmp280_i2c")
        self.assertEqual(len(bmp), 1)
        self.assertEqual(bmp[0]["address"], 0x76)
        self.assertIn("temperature", bmp[0])
        self.assertIn("pressure", bmp[0])

    def test_htu21d_present(self):
        htu = platform_entries(self.cfg, "sensor", "htu21d")
        self.assertEqual(len(htu), 1)
        self.assertIn("temperature", htu[0])
        self.assertIn("humidity", htu[0])

    def test_ds18b20_present(self):
        self.assertEqual(len(platform_entries(self.cfg, "sensor", "dallas_temp")), 1)

    # radar and presence

    def test_ld2420_full_tuning_entities(self):
        self.assertIn("ld2420", self.cfg)
        self.assertIn("has_target", platform_entries(self.cfg, "binary_sensor", "ld2420")[0])
        self.assertIn("moving_distance", platform_entries(self.cfg, "sensor", "ld2420")[0])
        self.assertIn("fw_version", platform_entries(self.cfg, "text_sensor", "ld2420")[0])
        self.assertIn("operating_mode", platform_entries(self.cfg, "select", "ld2420")[0])
        number = platform_entries(self.cfg, "number", "ld2420")[0]
        for key in ("presence_timeout", "min_gate_distance", "max_gate_distance",
                    "gate_select", "still_threshold", "move_threshold"):
            self.assertIn(key, number)
        button = platform_entries(self.cfg, "button", "ld2420")[0]
        for key in ("apply_config", "revert_config", "restart_module", "factory_reset"):
            self.assertIn(key, button)

    def test_room_occupied_combines_pir_and_radar(self):
        pir_id = platform_entries(self.cfg, "binary_sensor", "gpio")[0]["id"]
        radar_id = platform_entries(self.cfg, "binary_sensor", "ld2420")[0]["has_target"]["id"]
        combined = platform_entries(self.cfg, "binary_sensor", "template")
        self.assertEqual(len(combined), 1)
        self.assertEqual(combined[0]["device_class"], "occupancy")
        lam = str(combined[0]["lambda"])
        self.assertIn(f"id({pir_id})", lam)
        self.assertIn(f"id({radar_id})", lam)

    def test_no_gpio_used_twice(self):
        used = []
        for domain in ("binary_sensor", "sensor"):
            for e in as_list(self.cfg.get(domain)):
                if "pin" in e:
                    used.append(pin_number(e["pin"]))
        used += [pin_number(b["pin"]) for b in as_list(self.cfg.get("one_wire"))]
        used += [pin_number(as_list(self.cfg["remote_receiver"])[0]["pin"]),
                 pin_number(as_list(self.cfg["remote_transmitter"])[0]["pin"])]
        uart = as_list(self.cfg["uart"])[0]
        i2c = as_list(self.cfg["i2c"])[0]
        used += [pin_number(uart["rx_pin"]), pin_number(uart["tx_pin"]),
                 pin_number(i2c["sda"]), pin_number(i2c["scl"])]
        self.assertEqual(sorted(used), sorted(set(used)))
        self.assertEqual(sorted(used), sorted(SCHEMATIC_GPIO.values()))


@unittest.skipUnless(os.environ.get("ESPHOME_COMPILE") == "1", "set ESPHOME_COMPILE=1 to compile")
class CompileTest(unittest.TestCase):
    def test_compiles(self):
        with tempfile.TemporaryDirectory(prefix="esphome-compile-") as tmp:
            result = subprocess.run(["esphome", "compile", prepare_copy(tmp)],
                                    capture_output=True, text=True, timeout=1800)
            self.assertEqual(result.returncode, 0, result.stdout[-4000:] + result.stderr[-4000:])


if __name__ == "__main__":
    unittest.main()
