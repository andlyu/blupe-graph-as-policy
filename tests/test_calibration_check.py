"""Verify the read-only comparison with BluPe's pinned native RGB-D decoder."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

from remote_yam.api_depth import ApiDepth, StaleDepth

from blupe_gap.calibration_check import compare, main
from blupe_gap.task_setup import task_setup_snapshot
from test_control_contract import FIXTURES, overhead_bundle, reviewed_setup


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

    def test_cli_rejects_mismatches_and_records_the_matched_setup_hash(self):
        setup = reviewed_setup(self.spec["robot_id"], self.spec["calibration_id"], arm=self.spec["arm"])
        with TemporaryDirectory() as temporary:
            references_path = Path(temporary) / "references.json"
            setup_path = Path(temporary) / "task-setup.json"
            references_path.write_text(json.dumps(self.spec))
            args = ["calibration_check", str(references_path), "--task-setup", str(setup_path)]
            mismatches = {"robot_id": "yam-1", "calibration_id": "other-calibration", "arm": "right"}
            with (patch("sys.argv", args), patch("blupe_gap.calibration_check.ApiDepth") as camera):
                for field, bad in mismatches.items():
                    with self.subTest(field=field):
                        setup_path.write_text(json.dumps({**setup, field: bad}))
                        error = StringIO()
                        with redirect_stderr(error), self.assertRaises(SystemExit) as failure:
                            main()
                        self.assertEqual(failure.exception.code, 2)
                        self.assertIn(f"disagree on {field}", error.getvalue())
                        camera.assert_not_called()

                bytes_on_disk, expected_digest = task_setup_snapshot(setup)
                setup_path.write_bytes(bytes_on_disk)
                camera.return_value.read.return_value = json.dumps(self.snapshot.calibration)
                camera.return_value.capture.return_value = self.snapshot
                output = StringIO()
                with redirect_stdout(output):
                    self.assertEqual(main(), 0)
                receipt = json.loads(output.getvalue())
                self.assertEqual(receipt["task_setup_sha256"], expected_digest)
                self.assertTrue(receipt["within_tolerance"])
                camera.assert_called_once()
                camera.return_value.connection.close.assert_called_once()
