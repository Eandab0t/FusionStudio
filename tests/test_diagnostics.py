import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from scripts import diagnostics


class LinuxDiagnostics(unittest.TestCase):
    def test_charger_and_battery_counters_and_absent_sensors(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            proc, sys = root / "proc", root / "sys"
            proc.mkdir()
            with patch.object(diagnostics, "PROC", proc), patch.object(diagnostics, "SYS", sys):
                sample, _ = diagnostics.system_sample({}, 0)
                self.assertIsNone(sample["power"]["ac_online"])
                self.assertIsNone(sample["temperatures_c"])
                battery = sys / "class/power_supply/BAT0"
                battery.mkdir(parents=True)
                for name, value in {"type": "Battery", "status": "Discharging", "capacity": "62",
                                    "energy_full": "32000000", "energy_full_design": "40000000",
                                    "voltage_now": "8000000", "current_now": "1000000"}.items():
                    (battery / name).write_text(value)
                charger = battery.parent / "AC"
                charger.mkdir()
                (charger / "type").write_text("Mains")
                (charger / "online").write_text("0")
                (proc / "stat").write_text("cpu0 10 0 0 10 0 0 0 0\n")
                before, previous = diagnostics.system_sample({}, 0)
                self.assertFalse(before["power"]["ac_online"])
                self.assertEqual(before["power"]["batteries"][0]["health_pct"], 80)
                self.assertEqual(before["power"]["batteries"][0]["watts"], 8)
                (charger / "online").write_text("1")
                (proc / "stat").write_text("cpu0 14 0 0 16 0 0 0 0\n")
                after, _ = diagnostics.system_sample(previous, 1)
                self.assertTrue(after["power"]["ac_online"])
                self.assertEqual(after["cores"]["cpu0"]["util_pct"], 40)
