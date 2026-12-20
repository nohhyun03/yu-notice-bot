import shutil
import unittest

from alerts import disk_low, transition


class AlertsTest(unittest.TestCase):
    def test_fires_once_per_outage_and_once_on_recovery(self):
        active = set()
        self.assertEqual(transition(active, "crawl", True), "down")
        self.assertIsNone(transition(active, "crawl", True))
        self.assertEqual(transition(active, "crawl", False), "up")
        self.assertIsNone(transition(active, "crawl", False))

    def test_keys_are_independent(self):
        active = set()
        transition(active, "crawl", True)
        self.assertEqual(transition(active, "disk", True), "down")
        self.assertEqual(active, {"crawl", "disk"})

    def test_disk_low_below_ten_percent(self):
        usage = shutil._ntuple_diskusage
        self.assertTrue(disk_low(usage(total=100, used=91, free=9)))
        self.assertFalse(disk_low(usage(total=100, used=90, free=10)))
