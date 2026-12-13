"""Exercise the native capture lifecycle with synthetic admission and camera frames."""

import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from PIL import Image
from remote_yam.cameras import CameraFrame
from remote_yam.controller import RunnerController
from remote_yam.roboharness_replay import PublicCameraReplay
from remote_yam.session import SCHEMA_VERSION

from blupe_gap import APPROACH
from blupe_gap.transport import GaPSessionAPI


EPISODE = "ep_offline_replay"
ATTEMPT = "offline_attempt"


class ReplayAdmission(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.replay = PublicCameraReplay(
            Path(directory.name), robot_id="yam-1", model=APPROACH, capture_preparation=True,
        )
        self.now = 1000.
        self.clock = lambda: self.now
        self.sleep = lambda seconds: setattr(self, "now", self.now + seconds)

    def lease_event(self):
        api = GaPSessionAPI("https://offline.invalid", robot_id="yam-1", supports_trajectories=True)
        runner = RunnerController(api, robot_id="yam-1")
        runner._session_id = "offline"
        runner._handle_event({
            "schema_version": SCHEMA_VERSION, "session_id": "offline", "episode_id": EPISODE,
            "type": "lifecycle", "timestamp": 1001.,
            "payload": {"state": "preparing", "reason": "jetson_leased"},
        })
        return runner.status()["run_summary"]["events"][-1]

    def test_records_preparation_after_matching_admission_and_discards_earlier_frame(self):
        admission = self.lease_event()
        foreign_admission = {**admission, "episode_id": "ep_other"}
        jpeg = io.BytesIO()
        Image.new("RGB", (64, 48), "blue").save(jpeg, format="JPEG")
        for recover_lease in (False, True):
            with self.subTest(recover_lease=recover_lease):
                self.now = 1000.
                camera_reads = []

                def status():
                    if self.now < 1000.4:
                        phase = "queued"
                    elif self.now < 1002.4:
                        phase = "preparing"
                    elif self.now < 1003.4:
                        phase = "running"
                    else:
                        phase = "stopped"
                    admitted = self.now >= 1001.
                    return {
                        "attempt_id": ATTEMPT, "episode_id": EPISODE, "status": phase,
                        "lease_id": "offline" if admitted and recover_lease else None,
                        "run_summary": {"events": [
                            admission if admitted and not recover_lease else foreign_admission,
                        ]},
                    }

                def capture(*_args):
                    camera_reads.append((self.now, status()["status"]))
                    self.now += .02
                    captured_at = self.now - (.3 if len(camera_reads) == 1 else .01)
                    return CameraFrame("top", jpeg.getvalue(), self.now, source_captured_at=captured_at)

                controller = Mock()
                controller.status.side_effect = status
                self.replay.source.fetch = Mock(side_effect=capture)
                with (patch.object(self.replay, "ready", return_value=True),
                      patch("remote_yam.roboharness_replay.StreamingCameraEncoder"),
                      patch.object(self.replay, "publish", return_value={"preview": {"sha256": "fixture"}}) as publish):
                    self.replay.follow(controller, ATTEMPT, clock=self.clock, sleep=self.sleep)
                publish.assert_called_once()
                self.assertEqual(admission["episode_id"], EPISODE)
                self.assertEqual(publish.call_args.args[1], EPISODE)
                self.assertTrue(publish.call_args.kwargs["partial"])
                frames = publish.call_args.args[2]
                self.assertFalse(frames[0]["actual_image"])
                self.assertIsNone(frames[0]["source_captured_at"])
                self.assertTrue(any(frame["actual_image"] and frame["source_captured_at"] < 1002.4
                                    for frame in frames))
                self.assertGreaterEqual(camera_reads[0][0], 1001.)
                self.assertEqual(camera_reads[0][1], "preparing")
                self.assertEqual(camera_reads[-1][1], "running")

    def test_queued_and_unadmitted_preparation_cannot_fetch_or_publish(self):
        controller = Mock()

        def status():
            phase = "queued" if self.now < 1000.4 else "preparing" if self.now < 1001. else "stopped"
            return {"attempt_id": ATTEMPT, "episode_id": EPISODE, "status": phase}

        controller.status.side_effect = status
        with (patch.object(self.replay, "ready", return_value=True),
              patch.object(self.replay.source, "fetch") as fetch,
              patch.object(self.replay, "publish") as publish):
            self.replay.follow(controller, ATTEMPT, clock=self.clock, sleep=self.sleep)
        fetch.assert_not_called()
        publish.assert_not_called()

    def test_discards_camera_response_if_attempt_changes_while_fetching(self):
        jpeg = io.BytesIO()
        Image.new("RGB", (64, 48), "blue").save(jpeg, format="JPEG")
        current = {"attempt_id": ATTEMPT, "episode_id": EPISODE, "status": "running"}
        controller = Mock()
        controller.status.side_effect = lambda: current.copy()

        def capture(*_args):
            self.now += .02
            current["attempt_id"] = "next_run"
            return CameraFrame("top", jpeg.getvalue(), self.now, source_captured_at=self.now)

        self.replay.source.fetch = Mock(side_effect=capture)
        with (patch.object(self.replay, "ready", return_value=True),
              patch("remote_yam.roboharness_replay.StreamingCameraEncoder"),
              patch.object(self.replay, "publish") as publish):
            self.replay.follow(controller, ATTEMPT, clock=self.clock, sleep=self.sleep)
        self.replay.source.fetch.assert_called_once()
        publish.assert_not_called()
