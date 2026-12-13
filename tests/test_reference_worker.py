"""Verify pinned GaP stdio dispatch across the private-worker process boundary."""

import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
from gap_core.tools import ToolRegistry

from blupe_gap.reference_worker import GPU_BUNDLES, _receipt, _ssh_arguments, open_remote_reference_tools


WORKER_FIXTURE = """
import json
from pathlib import Path
import sys
from gap_core.rpc.codec import decode_frame, write_frame

root = Path(sys.argv[1])
bundle = sys.argv[2]
if bundle == "verify":
    print((root / "receipt.json").read_text())
    raise SystemExit(0)
names = json.loads((root / "catalog.json").read_text())[bundle]
write_frame(sys.stdout.buffer, {"kind": "catalog", "id": "hs-0",
            "tools": [{"name": name, "schema": {}} for name in names]})
try:
    while request := decode_frame(sys.stdin.buffer):
        image = request["args"]["image"]
        write_frame(sys.stdout.buffer, {"kind": "result", "id": request["id"],
                    "result": {"bundle": bundle, "first_pixel": int(image[0, 0, 0])}})
finally:
    (root / ("closed-" + bundle)).touch()
"""


class ReferenceWorkerTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.worker = self.root / "fixture.py"
        self.worker.write_text(WORKER_FIXTURE)
        (self.root / "receipt.json").write_text(json.dumps(_receipt()))
        self.catalog = {bundle: sorted(names) for bundle, names in GPU_BUNDLES.items()}
        self.catalog["sam3"].append("sam3.non_runner_tool")
        (self.root / "catalog.json").write_text(json.dumps(self.catalog))
        for bundle in GPU_BUNDLES:
            (self.root / "tools" / bundle).mkdir(parents=True)
        self.arguments = patch("blupe_gap.reference_worker._ssh_arguments",
                               return_value=[sys.executable, str(self.worker), str(self.root)])
        self.arguments.start()
        self.addCleanup(self.arguments.stop)
        self.tools = ToolRegistry()

    def test_worker_verification_and_actual_gap_rpc(self):
        with open_remote_reference_tools("fixture-host", self.root, self.tools) as connected:
            self.assertTrue(connected())
            image = np.full((4, 8, 3), 175, dtype=np.uint8)
            for bundle, names in GPU_BUNDLES.items():
                for name in sorted(names):
                    self.assertEqual(self.tools.invoke(name, image=image),
                                     {"bundle": bundle, "first_pixel": 175})
            self.assertNotIn("sam3.non_runner_tool", self.tools)
        self.assertFalse(connected())
        self.assertTrue(all((self.root / ("closed-" + bundle)).exists()
                            for bundle in GPU_BUNDLES))

    def test_stale_worker_revision_prevents_registration(self):
        (self.root / "receipt.json").write_text(json.dumps({**_receipt(), "gap_revision": "old"}))
        with self.assertRaisesRegex(ValueError, "unexpected source or checkpoint revisions"):
            with open_remote_reference_tools("fixture-host", self.root, self.tools):
                self.fail("Worker with mismatched source was admitted")
        self.assertFalse(self.tools.runtime_tools())

    def test_incomplete_catalog_closes_started_workers(self):
        self.catalog["sam3"].remove("sam3.segment_text")
        (self.root / "catalog.json").write_text(json.dumps(self.catalog))
        with self.assertRaisesRegex(ValueError, "missing sam3.segment_text"):
            with open_remote_reference_tools("fixture-host", self.root, self.tools):
                self.fail("Worker with a missing tool was admitted")
        self.assertFalse(self.tools.runtime_tools())
        self.assertTrue((self.root / "closed-grounding-dino").exists())
        self.assertTrue((self.root / "closed-sam3").exists())


class WorkerEntryTest(unittest.TestCase):
    def test_alias_uses_verified_noninteractive_ssh(self):
        argv = _ssh_arguments("fixture-host")
        self.assertEqual(argv[-1], "fixture-host")
        self.assertIn("StrictHostKeyChecking=yes", argv)
        self.assertIn("ClearAllForwardings=yes", argv)
        with self.assertRaisesRegex(ValueError, "host alias"):
            _ssh_arguments("-oProxyCommand=misconfigured")

    def test_forced_command_denies_unknown_requests_without_starting_worker(self):
        result = subprocess.run(
            [sys.executable, "-m", "blupe_gap.reference_worker", "/unused", "/unused"],
            env={**os.environ, "SSH_ORIGINAL_COMMAND": "bash -i"},
            capture_output=True, text=True, check=False, timeout=5,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("Unknown reference worker request", result.stderr)
