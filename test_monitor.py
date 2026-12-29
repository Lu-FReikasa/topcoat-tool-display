import json
import os
import tempfile
import unittest

import monitor


class Bildschirm:
    """Simulated DDC link: drops commands the way a real monitor sometimes does."""

    def __init__(self, werte, verliert_schreiben=0, verliert_lesen=0, ignoriert=False):
        self.werte = dict(werte)
        self.verliert_schreiben = verliert_schreiben
        self.verliert_lesen = verliert_lesen
        self.ignoriert = ignoriert

    def get(self, code):
        if self.verliert_lesen:
            self.verliert_lesen -= 1
            return None
        return (self.werte[code], 100) if code in self.werte else None

    def set(self, code, wert):
        if self.verliert_schreiben:
            self.verliert_schreiben -= 1
            return False
        if not self.ignoriert:
            self.werte[code] = wert
        return True


def ohne_pause(_):
    pass


class Lesen(unittest.TestCase):
    def test_retries_a_dropped_read(self):
        b = Bildschirm({0x10: 70}, verliert_lesen=2)
        self.assertEqual(monitor.lies(b, 0x10, pause=ohne_pause), (70, 100))

    def test_reports_none_when_the_monitor_stays_silent(self):
        b = Bildschirm({0x10: 70}, verliert_lesen=99)
        self.assertIsNone(monitor.lies(b, 0x10, pause=ohne_pause))


class Schreiben(unittest.TestCase):
    def test_retries_a_dropped_write_and_confirms_it(self):
        b = Bildschirm({0x10: 100}, verliert_schreiben=2)
        self.assertTrue(monitor.schreibe(b, 0x10, 60, pause=ohne_pause))
        self.assertEqual(b.werte[0x10], 60)

    def test_a_write_the_monitor_ignores_is_not_confirmed(self):
        b = Bildschirm({0x10: 100}, ignoriert=True)
        self.assertFalse(monitor.schreibe(b, 0x10, 60, pause=ohne_pause))


class Namen(unittest.TestCase):
    def test_reads_the_model_name_from_edid(self):
        edid = bytearray(128)
        edid[72:90] = b"\x00\x00\x00\xfc\x00DEMO27\n      "
        self.assertEqual(monitor.edid_name(bytes(edid)), "DEMO27")

    def test_edid_without_name_gives_none(self):
        self.assertIsNone(monitor.edid_name(bytes(128)))


class Konfiguration(unittest.TestCase):
    def test_missing_file_has_no_device_data(self):
        k = monitor.lade_konfiguration("does-not-exist.json")
        self.assertEqual(k["lg"]["ip"], "")
        self.assertEqual(k["ddc_ausblenden"], [])

    def test_file_overrides_only_what_it_names(self):
        with tempfile.TemporaryDirectory() as d:
            pfad = os.path.join(d, "config.json")
            with open(pfad, "w", encoding="utf-8") as f:
                json.dump({"lg": {"ip": "192.0.2.1"}, "ddc_ausblenden": ["ABC0001"]}, f)
            k = monitor.lade_konfiguration(pfad)
        self.assertEqual(k["lg"]["ip"], "192.0.2.1")
        self.assertEqual(k["lg"]["geraet"], "Device1")
        self.assertEqual(k["ddc_ausblenden"], ["ABC0001"])


class Voreinstellungen(unittest.TestCase):
    def test_splits_tv_and_monitor_values(self):
        lg, ddc = monitor.teile_preset({"backlight": 40, "_ddc": {"*": {"16": 30}}})
        self.assertEqual(lg, {"backlight": 40})
        self.assertEqual(ddc, {"*": {"16": 30}})

    def test_values_for_one_monitor_prefer_its_own_entry_over_the_wildcard(self):
        ddc = {"*": {"16": 30}, "ABC0001": {"16": 55, "18": 70}}
        self.assertEqual(monitor.werte_fuer(ddc, "ABC0001"), {0x10: 55, 0x12: 70})
        self.assertEqual(monitor.werte_fuer(ddc, "XYZ0002"), {0x10: 30})


if __name__ == "__main__":
    unittest.main()
