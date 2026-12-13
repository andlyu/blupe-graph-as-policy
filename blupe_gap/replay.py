"""GaP replay checks on the pinned BluPe streaming and recovery paths."""

import io
import math
from pathlib import Path
import tempfile
import time

from remote_yam.roboharness_replay import (
    MAX_STORAGE_BYTES, MAX_VIDEO_BYTES, PublicCameraReplay, StreamingCameraEncoder,
)


class GaPCameraReplay(PublicCameraReplay):
    def check_recording(self):
        """Exercise the actual output directory and encoder before queue entry."""
        self.root.mkdir(parents=True, exist_ok=True)
        if self._storage_size() >= MAX_STORAGE_BYTES:
            raise RuntimeError("Replay storage is full")
        # This disposable image has no camera, session, episode or publication.
        # Never use the native .pending- prefix watched by automatic recovery.
        with tempfile.TemporaryDirectory(prefix=".encoder-check-", dir=self.root) as temp:
            work = Path(temp)
            buffer = io.BytesIO()
            self.draw(None, time.time()).save(buffer, format="JPEG", quality=85)
            encoder = StreamingCameraEncoder(work)
            try:
                encoder.write(buffer.getvalue())
                encoder.finish()
            finally:
                encoder.abort()
            output = work / "clip.partial"
            with output.open("rb") as stream:
                if stream.read(8)[4:] != b"ftyp" or not 8 < output.stat().st_size <= MAX_VIDEO_BYTES:
                    raise RuntimeError("Encoder did not produce a bounded MP4")

    def publish(self, work, episode, frames, *, partial, started_at, ended_at, encoded=False):
        # BluPe checks for actual camera images during capture. A later maintenance
        # pass also calls publish() directly for any interrupted or failed jobs.
        actual = 0
        for frame in frames:
            if frame.get("actual_image") is not True:
                continue
            stamp = frame.get("source_captured_at")
            received = frame.get("received_at")
            if (any(type(t) not in (int, float) or not math.isfinite(t) for t in (stamp, received))
                    or not 0 <= received - stamp <= 2):
                raise ValueError("Replay frame lacks a fresh camera timestamp")
            actual += 1
        if not actual:
            raise ValueError("No camera images for this episode")
        return super().publish(work, episode, frames, partial=partial or actual != len(frames),
                               started_at=started_at, ended_at=ended_at, encoded=encoded)
