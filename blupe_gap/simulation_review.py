"""Public review of the two saved RoboSimStudio marker rollouts."""

from hashlib import sha256
from html import escape
import json
from pathlib import Path
import re

from .camera_run import MARKER_GRAPH, MARKER_SHA256


REVIEW_PATH = "/simulation/marker-on-keyboard"
RESULTS = MARKER_GRAPH.parents[2] / "docs/evidence/robohouse-marker-packet-preflight.json"
FRAMES = Path(__file__).with_name("simulation_assets")
ROLLOUTS = {
    "nominal": "0° starting heading",
    "angled": "−16.68° starting heading",
}
STAGES = ("Starting scene", "Before the gripper closes", "Grasp verified after lift", "Placement verified after withdrawal")


def matches_marker_workflow(path, robot_id, task):
    if robot_id != "robot-ba8413962083809c":
        return False
    reference = json.loads(MARKER_GRAPH.read_bytes())
    if reference["meta"]["description"] != task:
        return False
    try:
        data = path.read_bytes()
        if sha256(data).hexdigest() == MARKER_SHA256:
            return True
        candidate = json.loads(data)
        meta = candidate["meta"]
        if meta.pop("authoring_candidate_sha256", None) != MARKER_SHA256:
            return False
        meta["task_setup_sha256"] = reference["meta"]["task_setup_sha256"]
        return candidate == reference
    except (OSError, ValueError, AttributeError, KeyError, TypeError):
        return False


def review_asset(path):
    if path == f"{REVIEW_PATH}/results.json":
        return RESULTS.read_bytes(), "application/json; charset=utf-8"
    relative = path.removeprefix(REVIEW_PATH + "/")
    if re.fullmatch(r"(nominal|angled)-[1-4]\.webp", relative):
        return (FRAMES / relative).read_bytes(), "image/webp"
    slug = "nominal" if path == REVIEW_PATH else relative
    if slug in ROLLOUTS:
        return _review_html(slug), "text/html; charset=utf-8"
    return None


def _review_html(slug):
    evidence = json.loads(RESULTS.read_bytes())
    rollout = next(run for run in evidence["simulated_rollouts"] if run["simulation_id"] == slug)
    if rollout["candidate_workflow_sha256"] != MARKER_SHA256 or not rollout["verified_placement"]:
        raise ValueError("Invalid marker simulation result")
    tabs = []
    for key, label in ROLLOUTS.items():
        current = ' aria-current="page"' if key == slug else ""
        tabs.append(f'<a href="{REVIEW_PATH}/{key}"{current}>{label}</a>')
    frames = "".join(
        f'<figure><img src="{REVIEW_PATH}/{slug}-{index}.webp" alt="" width="640" height="480">'
        f'<figcaption>{stage}</figcaption></figure>'
        for index, stage in enumerate(STAGES, start=1)
    )
    runner = escape(rollout["runner_name"])
    commands = int(rollout["simulated_commands"])
    duration = float(rollout["simulated_seconds"])
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Marker placement simulation | BluPe</title>
<link rel="stylesheet" href="/static/graph-as-policy.css">
</head><body class="gap-sim-review"><main>
<a class="gap-sim-back" href="/">← Robo-house playground</a>
<header><p>Graph-as-Policy · RoboSimStudio</p><h1>Marker placement simulation</h1></header>
<nav aria-label="Simulation runs">{"".join(tabs)}</nav>
<dl>
  <div><dt>Outcome</dt><dd>Placement verified</dd></div>
  <div><dt>Simulated time</dt><dd>{duration:.2f} s</dd></div>
  <div><dt>Motion commands</dt><dd>{commands}</dd></div>
  <div><dt>Runner</dt><dd>{runner}</dd></div>
</dl>
<p>The virtual left arm placed a green marker from two 25 mm supports onto the keyboard.</p>
<div class="gap-sim-frames">{frames}</div>
<footer><a href="{REVIEW_PATH}/results.json">Simulation settings and offline packet results</a></footer>
</main></body></html>
""".encode()
