"""Connect to the pinned reference tool bundles on a private GPU host."""

import argparse
from contextlib import contextmanager, ExitStack
import json
import os
from pathlib import Path
import re
import subprocess

from .reference_weights import checkpoint_revisions, worker_environment


GAP_REVISION = "e572392cce48475d1ca4ba0f564d306e437a69cc"
SKILLS_REVISION = "752dfbd96968d4d08379f8111765efbf6457800b"
GPU_BUNDLES = {
    "grounding-dino": {"grounding-dino.detect"},
    "sam3": {"sam3.segment_box", "sam3.segment_text"},
    "geometry": {"geometry.mask_to_world_points", "geometry.filter_and_compute_obb",
                 "geometry.exclude_robot_points"},
}


def require_git_revision(checkout: Path, revision: str) -> None:
    def git(*args: str) -> str:
        return subprocess.check_output(["git", "-C", str(checkout), *args],
                                       text=True, stderr=subprocess.PIPE).strip()

    try:
        current = git("rev-parse", "HEAD")
        dirty = git("status", "--porcelain", "--untracked-files=no")
    except subprocess.CalledProcessError as exc:
        raise ValueError(f"Reference perception needs a readable Git checkout at {checkout}") from exc
    if current != revision or dirty:
        raise ValueError(f"Reference perception needs the unmodified revision {revision} at {checkout}")


def _receipt() -> dict:
    return {
        "gap_revision": GAP_REVISION,
        "skills_revision": SKILLS_REVISION,
        "checkpoint_revisions": checkpoint_revisions(),
    }


def _ssh_arguments(host: str) -> list[str]:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,252}", host):
        raise ValueError("Reference worker must be a configured OpenSSH host alias")
    return [
        "ssh", "-T", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
        "-o", "ControlPath=none", "-o", "ClearAllForwardings=yes",
        "-o", "ForwardAgent=no", "-o", "ForwardX11=no", "-o", "IdentitiesOnly=yes",
        "-o", "ConnectTimeout=8", "-o", "ServerAliveInterval=5",
        "-o", "ServerAliveCountMax=2", host,
    ]


@contextmanager
def open_remote_reference_tools(host: str, checkout: Path, tools):
    from gap_core.rpc.client import ToolClient

    ssh = _ssh_arguments(host)
    try:
        result = subprocess.run([*ssh, "verify"], stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, text=True, timeout=90, check=True)
        verified = json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise RuntimeError("Could not verify the private reference worker. Check its SSH configuration and logs.") from exc
    if verified != _receipt():
        raise ValueError("The private reference worker reported unexpected source or checkpoint revisions")

    with ExitStack() as workers:
        clients = []
        registrations = []
        for bundle, required in GPU_BUNDLES.items():
            client = ToolClient(bundle, checkout / "tools" / bundle, command=[*ssh, bundle],
                                call_timeout_s=60, use_uv=False)
            workers.callback(client.close)
            clients.append(client)
            catalog = {entry.name: entry for entry in client.catalog}
            missing = required - catalog.keys()
            if missing:
                raise ValueError("Reference worker catalog is missing " + ", ".join(sorted(missing)))
            registrations.extend((catalog[name], client) for name in sorted(required))
        for entry, client in registrations:
            tools.register_rpc(entry.name, client, summary=entry.summary, tags=tuple(entry.tags))

        def connected() -> bool:
            # The pinned GaP client owns the SSH subprocess. Checking it is
            # local and bounded even when a worker is busy on another call.
            return all(client._proc.poll() is None and not client._proc.stdin.closed
                       for client in clients)

        yield connected


def main() -> None:
    """Serve one approved command from a restricted OpenSSH key."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("skills", type=Path, help="Prepared Open Robot Skills checkout")
    parser.add_argument("cache", type=Path, help="Prepared reference checkpoint cache")
    args = parser.parse_args()
    command = os.environ.get("SSH_ORIGINAL_COMMAND")
    if command != "verify" and command not in GPU_BUNDLES:
        parser.error("Unknown reference worker request")
    checkout = args.skills.resolve()
    try:
        require_git_revision(checkout, SKILLS_REVISION)
        require_git_revision(checkout.parent / "graph-as-policy", GAP_REVISION)
        if command == "verify":
            for bundle in GPU_BUNDLES:
                bundle_dir = checkout / "tools" / bundle
                try:
                    subprocess.run(["uv", "sync", "--check", "--locked", "--offline",
                                    "--python", "3.11", "--project", str(bundle_dir)],
                                   env={**os.environ, "UV_PROJECT_ENVIRONMENT": ".venv"},
                                   stdout=subprocess.DEVNULL, check=True, timeout=15)
                except (OSError, subprocess.SubprocessError) as exc:
                    raise ValueError(f"Prepare the locked {bundle} environment on the reference worker") from exc
            worker_environment(args.cache)
            print(json.dumps(_receipt()), flush=True)
            return
        bundle_dir = checkout / "tools" / command
        python = bundle_dir / ".venv/bin/python"
        environment = os.environ.copy()
        if command in ("grounding-dino", "sam3"):
            environment.update(worker_environment(args.cache),
                               GAP_DINO_DEVICE="cuda", GAP_SAM3_DEVICE="cuda")
        os.chdir(bundle_dir)
        os.execve(python, [str(python), "-m", "gap_core.rpc.server", "--bundle", command], environment)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
