# Graph-as-Policy on BluPe

[Run Graph-as-Policy on the live Robo-house camera](https://graph-as-policy.54.209.185.15.sslip.io/)

Reload any tab opened before camera runs launched. Click **Run**, enter your public name if prompted, then select **Run Graph-as-Policy**. The graph reads the overhead color and depth frame and checks the green marker and keyboard. The current deployment stops before arm movement. [See a recorded camera result](https://graph-as-policy.54.209.185.15.sslip.io/api/marker-runs/747ce173ae1442d2b5f5fc61ac229d83).

The adapter runs [Graph-as-Policy](https://github.com/graph-robots/graph-as-policy) v3 workflow artifacts through the upstream Python executor. It connects GaP's tool registry to the existing BluPe YAM trajectory builder, packet bridge and session controller. See the [integration checklist](docs/COMPLETION-CHECKLIST.md) for acceptance status.

## Check the provisional RoboSimStudio scene

The local scene check uses the Robo-house camera-only reach report to place an
i2rt YAM pair, marker and keyboard in [RoboSimStudio](https://github.com/robosimstudio/robosimstudio/tree/c418751a39d524c67cb117af9ba20bb1f27c5efb).
It lets the marker settle under gravity and checks its final height. Run it
from this checkout with RoboSimStudio's separate environment.

```sh
/path/to/robosimstudio/.venv/bin/python -m blupe_gap.sim_scene \
  /path/to/reach-report.json --marker-length-m 0.135 \
  --marker-yaw-deg 0 --keyboard-yaw-deg 0 --out scene-check.json
```

The example marker length and both headings are assumptions. The report's
geometry remains provisional. This check has no graph, camera or robot
connection and produces a numeric simulation result.

To exercise the saved GaP graph with one rendered overhead RGB-D frame, first
set up the pinned BluPe runtime below. Keep its environment and RoboSimStudio's
environment separate. Set `BLUPE_GAP_PYTHON` if the BluPe runtime uses a path
other than this checkout's `.venv/bin/python`.

```sh
ROBOSIMSTUDIO_PYTHON=/path/to/robosimstudio/.venv/bin/python \
  bash tools/run-sim.sh /path/to/reach-report.json \
    --runner '<confirmed runner name>' --output sim-marker-bench
```

Repeat with `--support-height-m 0.025 --output sim-marker-supported` to compare
a raised marker. Each output directory contains the exact workflow and GaP
trace, the simulated color and optical-depth frame, and the geometry stop
receipt. The setup check reports nominal reach before commanding motion.

To run the complete graph in RoboSimStudio, use the `rollout` subcommand.
It applies the graph's Cartesian and gripper commands to the virtual YAM.
The same RGB-D detector and verification tools measure the simulated grasp
and placement. This example uses the marker fixture and keyboard position
that completed the graph in the provisional Robo-house reconstruction.

```sh
ROBOSIMSTUDIO_PYTHON=/path/to/robosimstudio/.venv/bin/python \
  bash tools/run-sim.sh rollout /path/to/reach-report.json \
    --runner '<confirmed runner name>' --output sim-marker-rollout \
    --camera-report /path/to/calibration.json --split-support \
    --support-height-m 0.025 --pickup-offset-m 0.015 \
    --keyboard-x-offset-m -0.095 --keyboard-y-offset-m 0.075 \
    --release-height-m 0.035 --withdraw-height-m 0.067 \
    --withdraw-retraction-m 0.054
```

Inspect `receipt.json`, the bound workflow, the GaP node trace, and the
overhead RGB and optical depth for each observation. The receipt includes
measured hand and simulated marker poses after each command. The command
exits zero when the graph verifies placement. Run it against a new output
directory for each trial. These task parameters and the camera calibration
belong to the provisional simulation scene.

Use `--camera-report /path/to/calibration.json` to render with the reported
Robo-house optical transform and RGB-D intrinsics. The station and calibration
ID must match the reach report. Use `--arm`, `--marker-yaw-deg`, and
the body and fixture dimensions to test alternative setups. The workflow
reloads the camera observations and computes motion from measured arm state
on each trial. The original candidate remains reusable.

**Review simulation runs** opens the captured Robo-house marker rollouts.
The review defaults to the 35 mm staging candidate and links to the 25 mm
trials for comparison. Each run shows the observed stages, outcome, runner,
command count and simulated duration. The 35 mm runs also link to the
staging and archived controller collision checks.

## Run the offline contract check

Use Python 3.12+, Git, Bash and `patch`.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-runtime.txt
bash tools/dependencies.sh
bash tools/run.sh -m unittest discover -s tests -v
```

To export from local Git objects without fetching, set `GAP_SOURCE_CHECKOUT`, `BLUPE_SOURCE_CHECKOUT`, and `SKILLS_SOURCE_CHECKOUT` to checkouts holding the pinned commits. The export uses Git objects, so edits in the working trees have no effect. The bootstrap applies a small patch to the BluPe export so the GaP session client attempts actuator POSTs once. The upstream source and ordinary retry default stay available to other clients. The offline CI workflow repeats the same check from fresh exports. Run it again with the deployment's environment and resolved dependencies before enabling hardware.

| Dependency | Revision |
| --- | --- |
| [Graph-as-Policy](https://github.com/graph-robots/graph-as-policy/commit/e572392cce48475d1ca4ba0f564d306e437a69cc) | `e572392cce48475d1ca4ba0f564d306e437a69cc` |
| [BluPe runner](https://github.com/andlyu/blupe-remote-bots/commit/5d8e056c47ea837a78dd8b9f6e05f08847b48e18) | `5d8e056c47ea837a78dd8b9f6e05f08847b48e18` |
| [Open Robot Skills](https://github.com/graph-robots/open-robot-skills/commit/752dfbd96968d4d08379f8111765efbf6457800b) | `752dfbd96968d4d08379f8111765efbf6457800b` |

## Adapter tools

| GaP node tool | Inputs and result |
| --- | --- |
| `yam.read_state` | Reads fresh, settled feedback for both arms. Returns positions in metres and rotation matrices in each arm's calibrated base frame, gripper fractions, and the matched cursor. |
| `yam.read_task_setup` | With a reviewed task setup installed, reads typed station measurements for one arm and one pick-and-place scene. |
| `yam.read_surface_setup` | Reads reviewed pickup geometry and the measured placement surface for a surface task. |
| `yam.capture_overhead_rgbd` | Reads the fixed overhead camera's calibrated, aligned RGB and optical depth pair. Returns an opaque frame ID, source timestamp in Unix seconds, calibration ID, and image dimensions in pixels. |
| `yam.project_overhead_pixel` | Requires the current `frame_id`, integer pixel coordinates `u`, `v` measured from the upper left, and `arm` (`left` or `right`). Returns a measured surface point in the selected arm's base frame in metres, along with optical depth and patch quality. |
| `yam.locate_overhead_object` | With the reference stack enabled, takes the current `frame_id`, `arm` and a named `object_name`. Returns a detection ID, an oriented 3D box in the selected arm's base frame, and the capture timestamp. The box contains metre-valued center and half-extents and a scalar-first quaternion. |
| `yam.plan_pose_step` | Takes `arm`, an absolute `target_position_m` as `{x, y, z}` in that arm's base frame, an optional three-component `offset_m`, and an optional `target_orientation` as a scalar-first unit quaternion. Returns a bounded translation and rotation vector from fresh settled feedback, the current position and angular errors, and `at_target` within 2 mm and 0.01 rad. |
| `yam.adjust_pose` | Requires `arm` (`left` or `right`), a 3-vector `delta_m` with norm no greater than 0.10 m, and a 3-vector `rotation_vector_rad` with norm no greater than 0.5 rad. The trajectory also has to satisfy the registered workspace, IK, joint pacing and predictive-contact checks. |
| `yam.set_gripper` | Requires `arm` and `fraction` in [0, 1], with 0 closed and 1 open. Preserves all joints and the other gripper. |
| `yam.verify_grasp` | With reference perception enabled, compares `before_detection_id` and `lifted_detection_id` across a close and lift. Uses reviewed `minimum_lift_m`, `maximum_tracking_error_m`, `maximum_hand_distance_m`, and `maximum_closed_fraction` to check measured hand and object motion. |
| `yam.verify_surface_placement` | Checks the released detection after withdrawal. Uses the reviewed footprint, support height, gripper threshold and minimum hand separation. |
| `yam.verify_placement` | With reference perception enabled, compares a verified `grasp_detection_id` with a fresh `released_detection_id`. Uses the reviewed `box_interior` as an oriented 3D volume in the same arm base, plus `minimum_margin_m`, `minimum_open_fraction`, and `minimum_hand_distance_m`. Checks the observed envelope, opening and hand withdrawal. |

Motion tools return the measured state after correlated settled completion. BluPe sends degree-valued joints with contiguous step IDs at 10 Hz. The adapter has no direct session capability. BluPe owns queue, lease, Home, hardware validation, Stop, and normal release. Motion failure aborts the graph. Trace files record graph execution and measured tool results.

Workflows with an independent source of calibrated target coordinates can omit the camera tools. When a workflow uses overhead projection, the pair must be newer than matched Home or motion feedback and less than two seconds old at use. The runner checks the active lease and command cursor around acquisition. A new capture or motion invalidates the previous handle. GaP traces contain the handle and measurements. The paired RGB and depth stay in runner memory for a configured perception adapter. Surface measurements still require a grasp or placement plan and physical calibration verification.

A tool-only graph can reference a perceived box's center as an input to `yam.plan_pose_step`. Supply the task's TCP offset and tool orientation for each approach, grasp, or placement stage. Feed each planned delta directly into `yam.adjust_pose` if needed, then plan again from measured completion before commanding another step. The planner computes a local pose step. The native motion tool validates and builds the packet.

Both evidence checks are read-only. Route on their `verified` or `not_verified` result and bind detections of the same object and arm within the current run. Detect the object at the grasp pose before closing, again after lifting and a third time after release and withdrawal. The placement measurement covers the observed geometry. Use the physical replay to confirm the final task outcome.

## Author a workflow candidate

The authoring command makes a coordinator call and one call per subgraph. It supplies a JSON contract built from the same tool signatures registered by the YAM runner. The command validates the result through the pinned GaP loader and the runner's launch validator before writing the candidate file. The authoring process has schema-only tool descriptors and runs separately from the playground.

```sh
bash tools/run.sh -m blupe_gap.author catalog
bash tools/run.sh -m blupe_gap.author validate /path/to/workflow.json
```

For generation, install the [Vertex dependencies](requirements-codegen.txt) in the Python environment and configure Google Application Default Credentials for an authorized Vertex-enabled project. Both authoring roles default to Gemini 3.1 Flash-Lite in the global location. The task file describes the reviewed station, scene and intended task. Supply optional measured pick-and-place geometry through `--task-setup` as described below.

```sh
python -m pip install -r requirements-codegen.txt
bash tools/run.sh -m blupe_gap.author generate \
  --project-id "$BLUPE_GAP_VERTEX_PROJECT" \
  --task-file /path/to/reviewed-task.txt \
  --output /path/to/candidate/workflow.json
```

The default path uses GaP's Vertex completion client with Application Default Credentials. Pass `--gcloud` to use the configured Google CLI identity for authoring. This path records the provider-reported model version for the coordinator and every subgraph. Use `--max-subgraphs` to limit how many subgraphs the coordinator can delegate. With `--gcloud`, the author makes one attempt for the coordinator and one for each approved subgraph. The command prints the resulting artifact's SHA-256. Review the candidate against the actual task and station before installing it as the playground's configured workflow.

### Generate before the scene is measured

Use `generate --unbound-task-setup` to give the authoring model the
`yam.read_task_setup` schema before measured task data is available. The
result is an unbound v3 candidate. Confirm its structure with
`validate --unbound-task-setup`.

The [generated Robo-house candidate](workflows/robohouse-block-in-box/workflow.json)
uses this format. After a reviewer checks the candidate and measures the
scene, bind the candidate to that setup:

```sh
bash tools/run.sh -m blupe_gap.author bind /path/to/unbound/workflow.json \
  --task-setup /path/to/task-setup.json --output /path/to/bound/workflow.json
```

Binding records the reviewed setup hash and the original candidate hash
while preserving the generated graph. The playground launcher requires the
bound artifact and the same reviewed setup.

### Supply reviewed pick-and-place measurements

Pass `--task-setup /path/to/task-setup.json` to the authoring `catalog`, `generate` and `validate` commands when the graph uses the measured pick-and-place setup. Set `task_setup_path` in the playground configuration to the same file. Generation supplies typed references to the authoring model and keeps the values in the runner. The hash of the setup travels with the candidate. The runner checks the hash and station calibration before queue entry and records a copy in the run artifact. Motion is restricted to the arm specified in the setup. Successful completion also requires a verified placement at the final settled command cursor using the reviewed object, box, and tolerances.

Use these fields in one JSON object. Measure geometry in the selected arm's calibrated base frame.

| Fields | What to record |
| --- | --- |
| `robot_id`, `calibration_id`, `arm`, `object_name` | Registered station, exact calibration identifier, `left` or `right`, and a visual description of the block. |
| `approach_offset_m`, `grasp_offset_m`, `lift_offset_m` | Three-component offsets in metres from the initial detected block center to the desired tool position at each stage. |
| `tool_orientation` | One reviewed `{w,x,y,z}` unit quaternion for the commanded tool pose throughout the task. |
| `box_interior` | The stationary receiving box's usable volume. Supply `center` and positive half-`extent` as `{x,y,z}` in metres, and `orientation` as a unit quaternion. |
| `release_offset_m`, `withdraw_offset_m` | Three-component offsets in metres from the interior center to the tool position for release and withdrawal. |
| `closed_fraction`, `open_fraction`, `maximum_closed_fraction`, `minimum_open_fraction` | Commands and corresponding observation thresholds on the gripper's [0, 1] normalized scale. |
| `minimum_lift_m`, `maximum_tracking_error_m`, `maximum_grasp_hand_distance_m` | Minimum measured lift, maximum difference between hand and block translation, and maximum separation of the hand and the grasped block in metres. |
| `minimum_margin_m`, `minimum_placement_hand_distance_m` | Minimum clearance from the observed block envelope to the interior boundary and minimum distance from the hand after withdrawal, in metres. |

To check the existing overhead calibration at the task, place visible
reference marks near the grasp and placement. Measure each point
independently in the selected arm's base frame. Record the corresponding
integer `[u, v]` in the native overhead RGB-D image while the marks stay fixed.
Choose the maximum error for each point based on the task's measured
clearances. Pass a JSON file with `robot_id`, `calibration_id`, `arm`, and a
`references` object keyed by `grasp` and `placement`. Each reference has a
`pixel`, a three-coordinate `surveyed_base_m`, and `maximum_error_m`.

```sh
bash tools/run.sh -m blupe_gap.calibration_check /path/to/surveyed-references.json \
  --task-setup /path/to/task-setup.json
```

For a task preflight, `--task-setup` checks the station, calibration and arm
against the reviewed setup before the camera read. The receipt includes the
same setup fingerprint recorded when the workflow is bound. The flag can be
omitted for a standalone calibration survey.

The check reads one fresh overhead RGB-D frame. Its JSON receipt reports the
measured point, the distance from the surveyed point and the tolerance result
for both locations. It exits with status 1 if either reference misses the
tolerance. Queue admission, motion, images on disk and model calls are outside
this check. Verify the box geometry and clear arm path separately.

### Place the green marker onto the keyboard

Choose **Run** at the task prompt and enter your public name if asked.
In camera-only mode, GaP starts the marker task using the live top camera.
The graph stops at capture if the frame is unavailable or at setup before
motion. **View run details** opens a public record of the visited graph
nodes, measurements and reason for stopping. This mode cannot send actuator
commands or claim placement success. It does not join the queue or submit
an email address.

Choose **Check pen and keyboard** below the task prompt to inspect a fresh
overhead RGB-D frame. No file or queue entry is needed. This check estimates
the pen center and compares both centers with each arm's horizontal limits.
It reports straight-down pad reach, the most optimistic center height for
the tilt planner and the absolute midpoint bound for any wrist angle. All
heights use the selected arm base as zero. An estimated center above a
bound still needs a feasible grasp, release and withdrawal.
It sends no robot commands and saves no images. It cannot validate the camera
alignment, force, contact or clearance of a moving arm. A physical run takes
a fresh observation after admission and Home.

The [marker workflow](workflows/robohouse-marker-on-keyboard/workflow.json)
uses the generated pick-and-place sequence with a surface placement check.
Select `"perception_mode": "green_marker_rgbd"` in the playground configuration
to run the marker detector on the host CPU. The detector segments a single green
marker in the overhead RGB image and projects its aligned depth into the selected
arm base. The graph detects the marker before sending its first command and
calculates the pickup approach from that observation. This setting uses no
perception model or GPU. Omit the reference-worker arguments for this mode.

Set `"placement_surface": "overhead_keyboard"` in the reviewed arm and grasp
configuration to measure the destination from the top camera. The graph finds
the keyboard to the right of the marker, checks that the selected patch has
consistent depth, and measures its position and extent before sending a packet.
The initial pickup and placement use the same frame. Before the first command
the graph checks all five target positions against the selected arm's limits.
It rejects a grasp when the nominal pad heights cannot overlap the observed pen.
It uses the keyboard's long edge to calculate placement yaw while preserving the
reviewed grasp orientation for pickup. The run trace retains the measured target.
The arm, calibration and grasp settings remain part of the workflow binding.

A reviewed overhead keyboard setup may include `placement_roll_rad` between
−0.5 and 0.5. It defaults to zero. A nonzero roll requires the tool X axis
to align with the observed pen. The setting changes the setup digest.
Before opening the gripper the adapter checks the projected pen footprint
at the actual release offset, nominal gripper clearance above the keys,
and inverse kinematics from the measured pose through withdrawal. Stop
interrupts the check. This geometric screen cannot certify physical contact
or the route. The runner still validates each packet against fresh feedback.

For a lower marker, the overhead keyboard setup can opt into a bounded
search for a tilted grip. Supply all three settings in the bound setup.

- `pickup_pitch_limit_rad` specifies one reviewed direction and endpoint
  from −0.5 to 0.5 rad about tool Y. The graph starts straight down and
  checks pitches at intervals of at most 0.01 rad, including the endpoint.
- `pickup_surface_max_z_m` is the surveyed upper bound on the surface
  under the entire gripper in the chosen arm base, including uncertainty.
  The observed bottom of the marker can only raise that clearance plane.
- `placement_roll_rad` sets the reviewed placement roll, including explicit
  zero for no roll.

This option requires a vertical starting orientation with tool X aligned
to the pen and a centered XY grasp offset. It chooses the first pitch
whose two pads span the measured center height across the stroke. It
checks opening width, pad length and nominal clearance of the whole gripper
at pickup and release. It applies the same pitch to both tool orientations
so the pen retains its planned rotation. A failed check or route stops
before the first command. The search never moves a target to fit a limit.
Changes require rebinding the workflow. The camera-only website accepts
no pitch or support overrides from visitors.

Alternatively, a reviewed fixed placement surface can be supplied as an object.
Its `center` is the center of the keyboard area on the support plane. The
workflow calculates release and withdrawal relative to that area each run.
`half_extents_m` gives the two planar half extents. `orientation` gives
the planar axes and upward normal as a `{w,x,y,z}` unit quaternion.
`contact_tolerance_m` gives the reviewed error allowance for the bottom
of the marker relative to that plane. Supply all the common grasp, release,
withdrawal and evidence fields in the chosen arm's base frame.

```sh
bash tools/run.sh -m blupe_gap.author validate \
  workflows/robohouse-marker-on-keyboard/workflow.json --unbound-surface-setup
bash tools/run.sh -m blupe_gap.author bind \
  workflows/robohouse-marker-on-keyboard/workflow.json \
  --task-setup /path/to/reviewed-marker-task-setup.json --output /path/to/bound/workflow.json
```

Survey two independent references around the marker pickup and the keyboard
placement area before binding. The graph accepts placement only when the
marker footprint fits the reviewed surface, its measured bottom is within
the contact tolerance, and the open gripper is clear at the final cursor.

Use the Vertex diagnostic to verify both configured model roles on an authorized project. It sends one short text request and one generated color image. Its receipts record the provider-reported model version and the result of each check. Pass `--gcloud` to use the configured Google CLI identity for the diagnostic, or use Application Default Credentials.

```sh
bash tools/run.sh -m blupe_gap.vertex_preflight --project-id "$BLUPE_GAP_VERTEX_PROJECT"
```

## Run the standalone playground

The launcher uses the native BluPe queue, live viewer, Run, Stop and replay controls. The runs table makes replay browsing available without an embedding model. The launcher runs the offline suite before starting Uvicorn on loopback. The public deployment needs an HTTPS reverse proxy. Command-enabled startup requires FFmpeg on the runner host.

For the Robo-house Observer tile, use the [Observer reverse proxy configuration](deploy/robohouse-observer.Caddyfile) on the BluPe video host. Put the pinned BluPe `codex-runner/config/robohouse-observer-viewer.json` at `/var/www/blupe-graph-as-policy/robohouse-observer-viewer.json`. The viewer uses that layout to crop the Observer tile from the public Robo-house HLS stream.

Before queue entry, the command-enabled website writes and encodes a disposable
test image with the BluPe recorder in the configured replay directory. This
checks the storage limit, write access and FFmpeg H.264 output. It reads no
camera and creates no run record. A failed check leaves the robot queue untouched.

The overhead replay starts after BluPe admits the run and can include the Home preparation period. It retains camera-source timestamps for comparison with the run timing panel.
The run panel reports recording, encoding, playback availability and failures.
Clips with missing frames are marked partial. Recovery cannot publish a
gap-only clip as a camera replay. With FFmpeg installed, the offline suite
also encodes and decodes generated color frames through the browser video
routes, including interrupted capture recovery. These tests use no robot footage.

```sh
bash tools/serve.sh --config /path/to/operator-config.json --port 8080 --read-only
```

With `--read-only` alone, Run is disabled. For the exact unbound Robo-house
marker graph with `green_marker_rgbd`, the following command enables live
camera runs and keeps physical commands off.

```sh
bash tools/serve.sh --config /path/to/operator-config.json --port 8080 --read-only --camera-runs
```

The camera runner accepts the pinned marker graph digest only, validates the
v3 graph and runs it with GaP's WorkflowExecutor. It supplies camera capture
and the surface setup check. Any attempt to call a motion tool terminates
execution. The public JSON receipts under `/api/marker-runs/<run_id>` are
separate from physical replays. The displayed marker top and nominal pad
height are relative to one eligible arm base. Their difference estimates a
reach gap, not the thickness of the marker or a safe grasp depth.
In both read-only modes the server rejects
physical launches. For physical runs, bind the reviewed profile and meet the
station requirements below before starting without either flag.

For reference perception, use a Linux CUDA runner and clean checkouts of
Open Robot Skills and GaP at the pins above in the same parent directory.
Name the GaP checkout `graph-as-policy` because the upstream bundle locks
resolve `graph-as-policy-core` from that sibling directory. Use Python 3.11
and uv to prepare the four locked bundle environments and the exact
Grounding DINO Base and SAM3 checkpoints. The latter requires Hugging Face
access to the gated artifact. Keep the checkpoint cache in an
operator-controlled directory dedicated to this deployment. Supply any
download credentials only in the preparation environment.

```sh
export BLUPE_GAP_REFERENCE_CACHE=/path/to/private/reference-cache
bash tools/prepare-reference.sh /path/to/open-robot-skills "$BLUPE_GAP_REFERENCE_CACHE"
```

The command-enabled launcher takes `--reference-skills /path/to/open-robot-skills`.
It verifies both checkpoint checksums and runs the image workers with offline
Hugging Face access. The displayed runtime provenance includes the verified
checkpoint revisions. Set `GAP_VLM_PROVIDER=vertex`,
`GAP_VLM_MODEL=gemini-3.1-pro-preview`, `GAP_VLM_REGION=global`, and
`GAP_VLM_PROJECT_ID` for the supported project. Use the runner's authorized
Vertex credentials for the vision tool.

At command-enabled startup, the launcher passes a generated image to Grounding DINO and both SAM3 image paths and logs their durations before opening its HTTP listener. A failed worker keeps that launch from admitting runs. This startup check uses no camera or Vertex request. Verify deployment credentials for the separately hosted VLM before a physical run. The model processes use the upstream serving protocol and receive no robot session or actuator interface.

### Use a private GPU host

Add `--reference-worker gpu-perception` when the playground and GPU run on
separate machines. Prepare the pinned skills and checkpoint cache on the GPU
host as above. On the playground host, keep the pinned Open Robot Skills
checkout and install only its VLM bundle from the locked environment.

```sh
uv sync --locked --python 3.11 --project /path/to/open-robot-skills/tools/vlm
bash tools/serve.sh --config /path/to/operator-config.json \
  --reference-skills /path/to/open-robot-skills --reference-worker gpu-perception
```

Set up an OpenSSH host alias named `gpu-perception` for the playground's service
account. Pin the GPU host key in that account's known-hosts file and use a
dedicated identity key. On the GPU host, add the corresponding public key to
the dedicated worker account's `authorized_keys` with a forced command. Replace
the paths and key below with the worker's values.

```text
restrict,command="/bin/bash /srv/blupe-gap/tools/reference-ssh-worker.sh /srv/reference/open-robot-skills /srv/reference/cache" ssh-ed25519 PUBLIC_KEY
```

The playground verifies the worker's source and checkpoint revisions before
opening its HTTP listener. The worker accepts only the readiness check and
the three pinned perception bundles. A Run request checks the active worker
processes before queue entry. If an SSH worker has disconnected, the site
reports the failure beside Run. The worker receives image and geometry inputs
through SSH and GaP's stdio RPC. Vertex requests originate from the playground
host with its existing credentials. The playground continues handling queue
admission, runner identity, motion, and replay through BluPe.

The reference tool uses the upstream `perceiving-objects` recipe with a single rectified overhead frame. It uses factory-aligned pinhole intrinsics and the calibrated camera-to-arm-base transform. For this shared runner it disables the upstream disk cache and process-wide static-container anchor so observations stay scoped to the current run. The operator-supplied graph can call the named tool through GaP's ordinary typed tool nodes.

| Configuration field | Value |
| --- | --- |
| `public_origin` | The public HTTPS origin, including the port if needed. The reverse proxy must preserve this Host. |
| `session_api` | The authorized HTTPS BluPe queue and run backend origin. |
| `robot_id`, `calibration_id` | The selected, registered YAM station and its reviewed calibration identifier. |
| `task`, `workflow_path` | The reviewed prompt and path to its tool-only GaP `workflow.json`. |
| `task_setup_path` | Optional path to the station measurements bound to the candidate. |
| `perception_mode` | Optional `green_marker_rgbd` for CPU-based green-marker localization. |
| `state_root` | A persistent, private directory for metadata and captured replay files. The browser sees public replay results through the native routes. |
| `underlying_models` | Public provenance for graph generation and perception. Include selected and resolved model or checkpoint identifiers and relevant inference settings. Keep credentials out of this object. |

Paths can be relative to the operator configuration file. Verify the preflight and station requirements in the [integration checklist](docs/COMPLETION-CHECKLIST.md) before allowing a physical launch. Vertex probes for Gemini 3.1 Flash-Lite and the reference stack's Gemini 3.1 Pro Preview vision model passed. The generated workflow awaits binding to a surveyed station setup. Production perception and physical verification are pending.
