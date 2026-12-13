"""Verify the read-only comparison with BluPe's pinned native RGB-D decoder."""

import json
import time
import unittest

from remote_yam.api_depth import ApiDepth, StaleDepth

from blupe_gap.calibration_check import compare
from test_control_contract import FIXTURES, overhead_bundle


class CalibrationCheckTest(unittest.TestCase):
    def setUp(self):
        report = json.loads((FIXTURES / "roboharness-robohouse-calibration.json").read_text())
        self.camera = ApiDepth("https://camera.invalid", robot_id=report["robot_id"])
        self.addCleanup(self.camera.connection.close)
        captured = time.time() - .2
        self.snapshot = self.camera.decode(overhead_bundle(report, captured), report)
        self.spec = {
            "robot_id": report["robot_id"], "calibration_id": report["calibration_id"],
            "arm": "left", "references": {},
        }
        for label, pixel in (("grasp", (300, 210)), ("placement", (370, 220))):
            point = self.snapshot.measure(*pixel, arm="left")["point_base_m"]
            self.spec["references"][label] = {
                "pixel": list(pixel), "surveyed_base_m": point, "maximum_error_m": .005,
            }

    def test_reports_both_points_and_rejects_excess_error(self):
        self.assertTrue(compare(self.snapshot, self.spec)["within_tolerance"])
        self.spec["references"]["placement"]["surveyed_base_m"][0] += .012
        report = compare(self.snapshot, self.spec)
        self.assertFalse(report["within_tolerance"])
        self.assertTrue(report["references"]["grasp"]["within_tolerance"])
        self.assertAlmostEqual(report["references"]["placement"]["error_m"], .012)
        self.assertFalse(report["references"]["placement"]["within_tolerance"])

    def test_wrong_calibration_and_stale_frame_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "does not match"):
            compare(self.snapshot, {**self.spec, "calibration_id": "different"})
        self.snapshot.age_upper_s = 2.1
        with self.assertRaises(StaleDepth):
            compare(self.snapshot, self.spec)
