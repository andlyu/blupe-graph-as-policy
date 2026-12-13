"""Keep canonical serialization and the hosted session lifecycle."""

from playground import HostedSessionAPI
from remote_yam.session import SessionAPIError


if not hasattr(HostedSessionAPI, "retry_actuator_submissions"):
    raise ImportError("Export the patched BluPe dependency with tools/dependencies.sh")


class GaPSessionAPI(HostedSessionAPI):
    retry_actuator_submissions = False

    def submit_trajectory(self, *args, **kwargs):
        try:
            return super().submit_trajectory(*args, **kwargs)
        except SessionAPIError:
            raise
        except Exception as exc:
            # RunnerController retries generic exceptions from session adapters.
            # The result of a trajectory POST with a malformed reply is unknown.
            raise SessionAPIError(
                "Trajectory submission did not return a usable receipt. Review the run.",
                code="trajectory_submission_unconfirmed",
            ) from exc
