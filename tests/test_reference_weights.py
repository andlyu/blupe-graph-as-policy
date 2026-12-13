"""Keep deployed perception assets on the selected revisions."""

import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from blupe_gap.reference_weights import Checkpoint, worker_environment


class ReferenceWeightsTest(unittest.TestCase):
    def test_worker_requires_exact_offline_checkpoints(self):
        payload = b"fixture checkpoint"
        digest = hashlib.sha256(payload).hexdigest()
        detector = Checkpoint("fixture/detector", "a" * 40, "weights", digest, ("weights",))
        segmenter = Checkpoint("fixture/segmenter", "b" * 40, "weights", digest, ("weights",))
        with TemporaryDirectory() as directory:
            cache = Path(directory).resolve()
            ref = segmenter.cache_repo(cache) / "refs" / "main"
            ref.parent.mkdir(parents=True)
            ref.write_text("c" * 40)
            with self.assertRaisesRegex(ValueError, "does not resolve to the selected checkpoint"):
                worker_environment(cache, dino=detector, sam3=segmenter)

            ref.write_text(segmenter.revision)
            with self.assertRaisesRegex(ValueError, "Missing weights"):
                worker_environment(cache, dino=detector, sam3=segmenter)

            for checkpoint in (detector, segmenter):
                checkpoint.snapshot(cache).mkdir(parents=True)
                (checkpoint.snapshot(cache) / checkpoint.weight).write_bytes(payload)

            env = worker_environment(cache, dino=detector, sam3=segmenter)
            self.assertEqual(env["HF_HUB_CACHE"], str(cache))
            self.assertEqual(env["HF_HUB_OFFLINE"], "1")
            self.assertEqual(env["GAP_DINO_MODEL"], str(detector.snapshot(cache)))

            (segmenter.snapshot(cache) / segmenter.weight).write_bytes(payload[::-1])
            with self.assertRaisesRegex(ValueError, "Checkpoint checksum did not match"):
                worker_environment(cache, dino=detector, sam3=segmenter)
