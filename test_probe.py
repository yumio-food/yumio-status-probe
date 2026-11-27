"""Tests of the external probe's pure logic: python3 -m unittest test_probe."""
import unittest
from datetime import datetime, timezone
from unittest import mock

import probe

NOW = datetime(2026, 11, 27, 12, 0, tzinfo=timezone.utc)
TARGETS = [{"key": "core", "url": "https://yumio.food", "kind": "service"}]


class MergeTest(unittest.TestCase):
    def test_records_url_and_counts(self):
        out = probe.merge(None, TARGETS, {"core": {"ok": True, "code": 200, "ms": 900}}, NOW)
        self.assertEqual(out["source"], "external")
        self.assertEqual(out["targets"]["core"]["url"], "https://yumio.food")
        self.assertEqual(out["targets"]["core"]["days"], [["2026-11-27", 1, 1, 0, 900]])

    def test_slow_threshold(self):
        self.assertEqual(probe.state_of({"ok": True, "code": 200, "ms": 9000}), "slow")
        self.assertEqual(probe.state_of({"ok": True, "code": 200, "ms": 7000}), "up")


class TargetsTest(unittest.TestCase):
    def test_falls_back_to_previous_list_when_the_vps_is_down(self):
        previous = {"version": 1, "targets": {"core": {"url": "https://yumio.food", "kind": "service", "days": []}}}
        with mock.patch("urllib.request.urlopen", side_effect=OSError("down")):
            self.assertEqual(probe.load_targets("https://status.yumio.food/targets.json", previous), [{"key": "core", "url": "https://yumio.food", "kind": "service"}])


if __name__ == "__main__":
    unittest.main()
