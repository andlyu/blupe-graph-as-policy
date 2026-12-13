# Offline command-contract preflight

On December 12, 2026, `bash tools/run.sh -m unittest discover -s tests -v`
passed nine tests in the standalone checkout. The test process took 6.300 s
and the full command took 6.94 s. The local run used the existing BluPe Python
3.14 environment with NumPy 2.5.2, SciPy 1.18.1 and MuJoCo 3.12.0. The [GitHub Actions
run](https://github.com/andlyu/blupe-graph-as-policy/actions/runs/49074541012)
passed on `cf6b7de1cebcce7aa1bce1ff6c8a19dd819c2e53` using the declared Python
3.12 environment. A release still needs station and deployed revision evidence.

The preflight used GaP `e572392cce48475d1ca4ba0f564d306e437a69cc` and BluPe
`5d8e056c47ea837a78dd8b9f6e05f08847b48e18`. The BluPe source export includes
the checked-in actuator retry opt-out. Packet generation uses
`RoboHarnessControl`. Canonical validation uses `_trajectory_waypoints`,
and serialization uses `HttpSessionAPI.submit_trajectory`. Transport is an
in-process wire spy for `offline.invalid`.

| Coverage | Evidence |
| --- | --- |
| Engine and workflow format | Real GaP loader, validator, executor and trace. Tested read-only workflow with a subgraph, output reference and conditional exit. |
| Gripper, each arm in both fixtures | Fractional measured starts, exact 0 and 1, partial and immediately interior values, first through final waypoints, untouched joints and gripper. |
| Relative Cartesian, each arm in both fixtures | Calibrated arm-base frames, ±0.10 m and ±0.5 rad, normal and immediately interior inputs, measured FK endpoint, contiguous degree-valued packets, pacing, untouched arm and grippers. |
| Local rejection | Just-outside ranges, malformed/nonfinite values, wrong arm, missing inputs, disallowed tools and untrusted scripts. Invalid command cases report local rejection with zero actuator submissions. |
| Readiness and control | Fresh settled measured initial Home, registered station and calibration, episode/lease/cursor match, correlated completion, Stop and gateway settle-timeout latch. |
| Ambiguous transport writes | Real runner controller dispatch and HTTP serializer issue one POST for each synthetic timeout and unreadable receipt. No graph continuation follows a latched trajectory failure. |

An initial run exposed two integration setup mismatches. Git skipped the retry
patch while inside the parent repository; the timeout fixture counted two HTTP
attempts. Export now uses `patch` on the pinned source and the adapter checks
for the switch before importing. The same timeout request now yields one
attempt. The baseline BluPe retry behavior remains its default elsewhere.

The historical Robo-house camera fixture also disagreed with the pinned
controller's encoder calibration ID and right-arm offsets. The suite now
exercises positive Robo-house cases with synthetic data bound to the matching
profile and continues to reject the unmodified historical report. The live
Robo-house calibration and gateway configuration still require verification.

This run used synthetic feedback and transport. It made zero robot or model
connections, joined zero queues, submitted zero physical motion requests and
did no camera capture. Physical task and simulation verification are pending.

The pinned FK/IK model disables contact for the arm meshes and end-effector
geometries. The adapter preserves BluPe's existing local check and canonical
gateway path. Physical predictive-contact rejection still requires evidence
from the selected station's deployed safety configuration before a task run.

## Standalone playground route check

The follow-up suite includes five in-process playground tests. It verifies
native browser setup and required identity fields, visitor and CSRF checks,
the handoff of a synthetic identity to the admission boundary, recorder
readiness, public history attribution and HTTP byte-range responses.
The local suite passed all 14 tests. The suite took 6.286 s and the full
command took 7.15 s. The native SQLite helpers emitted resource warnings
under local Python 3.14. The route checks completed successfully.

Tests keep the origin at `https://gap.invalid` inside ASGI, spy on outbound
HTTP, replace controller admission before it opens a session and use
synthetic replay bytes. They establish browser asset and API wiring.
Physical footage capture, playback, seeking and run timing await deployment.

The playground and control suite also passed in [GitHub Actions](https://github.com/andlyu/blupe-graph-as-policy/actions/runs/49075434336) at code revision `9686da249aa9b0d6cab6fd444351a7414381b688`.

## Read-only station calibration check

On December 12, 2026 at 10:13 p.m. Pacific, two read-only requests to the
public BluPe calibration API completed in 1.47 s total. The harness opened
no robot session and requested no images or motion.

| Candidate station | Published calibration ID | Adapter check against the pinned calibration fixture |
| --- | --- | --- |
| [YAM-1](https://yam-session-api.n5hthc3gj4cqy.us-east-1.cs.amazonlightsail.com/v1/robots/yam-1/calibration) | `9773d518c8d8a2334dd2c61f9e5bff29e3934d810f1fa43c90d411f00b243958` | Matched and loaded the native encoder profile. |
| [Robo-house](https://yam-session-api.n5hthc3gj4cqy.us-east-1.cs.amazonlightsail.com/v1/robots/robot-ba8413962083809c/calibration) | `40a9220259748447f0564404fbc0aa40e236786182992895cef9ee0e51f88f11` | The published ID differed from the configured fixture ID. The adapter rejected that binding. |

Both reports lacked a controller safety hash. The pinned workspace files
require swept collision checks. This public check left guard deployment
and predictive-contact rejection unverified at both stations.

The documented public [API contract](https://yam-session-api.n5hthc3gj4cqy.us-east-1.cs.amazonlightsail.com/v1/contracts)
and both public station observation routes returned HTTP 200 on
December 12, 2026 at 10:33 p.m. Pacific. The contract includes schemas for
trajectory submission, acknowledgement, progress, results and safety aborts.
Both observations identified their source as hardware and exposed the
readiness field names `homed` and `settled`. Their `safety` objects exposed
`ok`, `estop_engaged`, and `reason`. These responses did not include a guard
revision, safety configuration hash or predictive-contact attestation.

The public [controller source](https://github.com/andlyu/blupe-playground-robot-controller/blob/a358d7e4018919e46f4e23678e05dd07adefb102/src/blupe_controller/runtime/YAM_control/hardware_safety.py)
contains a swept collision guard. Before a physical test, match the selected
station's deployed controller and calibrated safety configuration to its
reviewed source. Verify the matching guard with existing station validation
evidence or a controller test with actuator dispatch disabled. Public
readiness telemetry alone cannot verify that binding. This read-only check
opened no session and requested no imagery or movement.

## Current Robo-house gateway preflight

On December 13, 2026, the public Robo-house calibration and observation
GETs returned HTTP 200. Report
`40a9220259748447f0564404fbc0aa40e236786182992895cef9ee0e51f88f11`
and model binding
`93c4db966dca49dbb831a2215f4dfc5fb83bf82eabfe99b3035a027aa7fc9275`
passed the exact pinned `station_control` constructor offline for both
arms. Its extrinsics still report `experimental_requires_fresh_validation`.
Public observation reported `DISABLED`, `hardware_not_initialized`,
`homed: false` and `settled: false`. The local operator also reported
`DISABLED`, drives disabled and torque-off verified.

On December 13, a follow-up observation returned `queue_ready: true` while
the controller was disabled, uninitialized and unhomed. The researcher
confirmed that the station starts work after queue admission. The
[shared runner's trial plan](https://github.com/andlyu/blupe-remote-bots/blob/5d8e056c47ea837a78dd8b9f6e05f08847b48e18/codex-runner/integrations/dream-brightness/evidence/TRIAL-PLAN.md)
documents that normal queue admission owns initialization and Home. Treat
this pre-queue state as idle. The live acceptance run must still verify
the admitted lease and matching settled Home before GaP sends motion.

The installed operator source statically loads the named safety configuration
and constructs a guard with forward-kinematics and collision callbacks.
The installed source and default configuration predated the listener's
start time. The listener was launched through a Python wrapper, and the
status endpoint supplied no runtime guard or configuration digest.
The installed files differed from the previously reviewed public controller
commit. The fingerprints below identify the files used for the local fixture.

| Installed artifact | SHA-256 |
| --- | --- |
| Operator source containing trajectory admission | `f51eb55f83327bf805b775ccaf27e718d8f7adf812606386619716fe523d5704` |
| Bimanual guard | `0248353c4dd4164462c69ff4400610d41a30109298c4901170802cf19dec2fbd` |
| Default safety configuration, collision checking required | `9fc84e224acd02ab5089050942a4497f986e899eb02a66202aa7aa86ce845311` |
| Trajectory parser | `1c640b6d144d8b55c2a77ae584e71a91cb50d036ddc5d548fe4d656dd5d74483` |
| Trajectory retimer | `e340ff8126631e41dfbaf1b7a0cc15e2efe0b79696e1021150ca6f97ebe4f285` |

The local fixture exercised the installed trajectory admission function,
position-fetch helper, parser, retimer and guard with the installed numerical
defaults. It supplied synthetic joint feedback, kinematics and swept-contact
results, and replaced actuator dispatch and thread launch with local stubs.
The clear case reached one launch stub after three swept samples. An injected
intermediate collision returned `predicted_collision`, an absent checker
returned `collision_checker_unavailable`, and disabled mode returned
`operator_not_authorized`. All three failures stopped before the launch stub.
The command took 1.46 s with zero actuator calls. Current live guard binding,
collision geometry, camera accuracy and physical station readiness still
need separate evidence.

At 14:20:43 UTC on December 13, the Robo-house operator's `/api/status`
returned HTTP 200 with mode `DISABLED`, `homed: false`, `settled: false`
and `safety.contact_count: 0`. Its `/api/capabilities` returned HTTP 404.
The public Session API observation returned HTTP 200, `queue_ready: true`
and `hardware_not_initialized` in the same window. The status responses
establish idle readiness for queue admission. They expose no active guard or
safety configuration fingerprint. The earlier actuator-disabled fixture
establishes rejection behavior in the installed source. The active runtime
binding remains unverified. The three GETs requested no images or motion.

### Normal queue admission and Home

On December 13, 2026, the researcher requested a 60-second setup lease and
confirmed clearance for both arms' standard Home. The public queue reported
Robo-house connected and `queue_ready: true` while the controller was
`DISABLED`. The normal Session API returned queue position 1 at 14:33:12 UTC.
The matching lifecycle granted a lease at 14:33:18 UTC. The first episode and
lease matched observation had cursor 0, `homed: true`, and `settled: true`.

The leased observation omitted `safety.ok`. The strict setup observer waited
to its deadline because that field was absent in the event. At 14:34:01 UTC,
the public station observation during the same lease reported hardware source,
mode `API_ACTIVE`, Home and settled flags true, safety OK and no E-stop. The
normal Stop returned `stopped`, and the matched session was absent from the
queue at 14:34:14 UTC. The station returned to idle `DISABLED` with
`queue_ready: true` by the 14:34:44 UTC readback.

This setup lease verified admission, Home feedback and release. The verifier
sent no actuator packets or camera requests. The generated task's physical
execution, onset timing, active predictive guard binding, and replay remain
open.

### Robo-house scene survey inputs

On December 13, 2026, the public calibration and observation routes and
the advertised overhead RGB-D route each returned HTTP 200. The pinned
BluPe decoder validated one paired 640 × 480 frame from
`/v1/robots/robot-ba8413962083809c/cameras/top.rgbd-native.zip`. Its
age after decoding was 1.654 s. Valid depth covered 85.9 percent of the
image. The bundle held 107,129 bytes, and the three-request command took
2.90 s. The check retained numeric diagnostics. The public overhead view
showed a keyboard, several loose objects, and a blue container. The task
block, receiving interior, and unobstructed arm path remain unconfirmed.

The report retained calibration ID
`40a9220259748447f0564404fbc0aa40e236786182992895cef9ee0e51f88f11`
and `extrinsics_provisional: true`. Its status was
`experimental_requires_fresh_validation`. The observation reported
`DISABLED`, `hardware_not_initialized`, `homed: false` and `settled: false`.
The frame confirms availability and identity of the measurement input.
Independent measurements at the grasp and placement locations are still
needed to establish depth and arm-base accuracy.

The calibration CLI accepts a reviewed task setup alongside the two survey
references. It checks the station, calibration and arm before reading the
camera. Its receipt includes the setup SHA-256 used by workflow binding. The
55-test offline suite passed in 12.009 s. The regression rejected each of
the three scope mismatches before camera access and retained the expected
fingerprint on a matched synthetic fixture.

For the [reviewed task setup](../README.md#supply-reviewed-pick-and-place-measurements),
use the intended block and stationary box on a clear surface. Record the
selected arm, exact calibration ID, independent physical reference near each
task location, measured box interior and reviewed tool clearances. Use the
independent measurements to choose placement and grasp tolerances. Confirm
the staged scene and route before installing the task file in the
command-enabled runner.

## Browser fixture verification

The linked shared harness README, checklist template and control contract
matched the copies in the pinned runner, based on their Git blob hashes.

A loopback Chromium test used the actual native playground, with synthetic
admission, synthetic identity and an FFmpeg test pattern. It confirmed
editable saved identity defaults, the Graph-as-Policy label, and visible
queue, Home, graph and motion-wait status messages. The browser submitted one
Run request, confirmed a Stop response, played the just-stopped fixture clip,
and sought a historical fixture clip to 2.25 s.

The browser check exposed an optional task-cloud view that tried to index
run history with an embedding model. The standalone application now opens the
runs table and leaves the model-indexing route unavailable. The offline
regression suite verifies that the route does not schedule indexing.

This evidence covers browser behavior on the synthetic loopback fixture.
Station admission, physical motion, recording and live-task replay remain
subject to the physical acceptance checklist.

## Run timing evidence

The run panel lists the browser form-submission time and server receipt
separately. It adds queue entry from the matched backend queue record, queue
admission from the lease event, and settled Home from the matched initial
hardware observation when those records are present. The private submission
journal retains the browser and server origin timestamps and the broker's
source time for matched lifecycle events. Settled Home is recorded in the
runner interaction trace with the original observation timestamp and cursor.
For a matched launch, the journal also retains a `gap_home_feedback` receipt
with the station's original observation timestamp, robot, episode, lease and
cursor. The receipt is attached to the same session and submission as the
launch and queue evidence. It remains available after the visitor expires.

The Chromium loopback fixture displayed all five separately labelled
timestamps and exercised Stop and replay again. Sixteen offline tests passed.
The timing regressions confirmed preservation of the browser timestamp, a
matched broker timestamp and the unmodified settled Home observation
timestamp. No physical motion timestamp or adjusted latency is inferred from
these events. The harness still requires a timed screen recording with the
actual Run click, visual confirmation of Home and first method-driven motion
before evaluating the two physical timing budgets.

The 54-test offline suite passed in 11.642 s. The Home receipt regression
used the native playground launch path and the real submission journal. A
synthetic matched Home observation retained its original timestamp and cursor
under the active submission and session. A receipt with a different lease
wrote no row. The fixture made no network or actuator requests.

## Overhead RGB-D fixture

On December 12, 2026, the pinned offline suite passed all 20 tests. The test
process ran in 6.878 s and the full command took 7.442 s. Four tests used
synthetic data with the pinned YAM-1 calibration and the real native RGB-D
encoder, capture-path validation, GaP executor, and projection code.

The fixtures cover the advertised native route, factory-aligned projection
into both arm bases, retention of the original settled timestamp across fresh
telemetry reads, and a retry of an image pair with an older color timestamp.
They reject a mismatched calibration, a changed lease, an aged frame handle,
reuse after a movement packet, out-of-bounds pixels, and missing depth. The
read-only cases produced zero actuator POSTs. The motion-invalidation case
sent its one gripper packet to the in-process actuator spy. The GaP trace held
measurement metadata and no raw frames.

All camera bytes came from the test process. The fixture did not verify either
station's live RGB-D service or physical projection accuracy. Scene detection,
task execution and public replay still require their own acceptance runs.

## Terminal failure regressions

On December 12, 2026, three focused tests failed against `5f075f6`. The
upstream call-count guard escaped the worker and the adapter raised
`PolicyComplete`. The denial and lease/cursor cases entered the graph's
`on_error` branch. Its test fallback requested a left gripper target of
`0.5` from `0.9992793312193716` at synthetic cursor `0`. The original code
produced a five-waypoint packet and posted it to the in-process actuator spy
in the denial/lease cases. Camera denial also entered the motion fallback.

The repaired adapter reports the call-count failure to the runner and requires
a successful end node before reporting completion. Session and RGB-D access
denials, Stop, latched trajectory failures, and invalidated native run state
prevent entry into graph recovery. The same three tests passed in the full
offline suite. It passed 23 tests in 7.388 s with a 7.931 s command runtime.
The failure fixtures used no live camera, session, or motion. Existing valid
motion, correlated completion, Stop and one-attempt dispatch checks also
passed. Deployed behavior is pending.

## Replay capture at admission

The GaP recorder now begins during preparation when the active attempt has a
valid episode and either its matched `jetson_leased` event or a lease ID from
a recovered snapshot. This makes it possible to retain startup Home footage.
The fixture exercised the pinned lifecycle handler and recorder. It confirmed
that a queued request and preparation without admission make zero camera
reads, a foreign episode's admission does not open capture, a cached frame
older than the capture window is omitted, and a response arriving after an
attempt change is discarded.

On December 12, 2026, the fresh pinned export and full offline suite passed.
The final suite ran 26 tests in 7.348 s with a 7.920 s command runtime. A
separate smoke test fed generated frames into the actual FFmpeg pipeline.
The output contained seven frames in a 640 × 520 H.264 clip lasting 3.5 s,
with camera reads during both admitted preparation and the running phase.
These fixtures verify capture and evidence retention. The physical acceptance
run still needs observed startup Home and first method-driven motion, an
actual Run/Start record, matched queue evidence and review on the public
website.

## Pre-queue launch check

The Run panel shows that the workflow and station calibration are being checked
while launch is pending. It keeps a launch rejection visible across status polls.
Successful requests retain the server launch-handler start and the time when
workflow and calibration validation finished. The latter precedes the native
queue handoff. The separate browser Run timestamp and broker queue entry and
admission still define the timing boundaries. Setup time before queue entry
remains part of the Run budget.

On December 12, 2026, the loopback Chromium fixture delayed calibration, sent
one mismatched calibration and one valid calibration, and observed the inline
setup and refusal states. The mismatch produced no queue handoff or recorder
start. The valid request displayed six source timestamps with the separately
labelled server launch start and validation completion. The browser test also
confirmed the later queue, Home, graph, and motion-wait stages, Stop, and fixture
replay playback and seek. All 27 offline tests passed. The check used generated
video and synthetic timestamps, identity, and queue events.

## Staged deployment startup

The launcher accepts `--read-only` for deployment checks. The native
playground displays a read-only notice and disables Run. The application
also rejects an authenticated Run request before admission. Command-enabled
startup checks for FFmpeg before starting the listener, and the Run route
checks recorder availability again. The playground links to the GaP
repository for its source.

On December 12, 2026, the full offline suite passed all 29 tests (7.505 s
test time, 8.069 s command time). A local HTTPS reverse-proxy fixture sent
Chromium through the actual launcher, with FFmpeg reported unavailable and
external networking blocked. The browser showed the source link and disabled
Run. Its direct Run request with a valid local session token returned HTTP 503
with the read-only explanation. The local browser command took 0.887 s. No
public origin, backend, camera, or robot was used in this check.

## Deployment-host camera fixture

The first preflight on the intended deployment host at revision `c4f164e`
ran 29 checks in 340.988 s. The positive paired-depth fixture failed with
`NoDepthImage` because its synthetic bundle aged past two seconds during
encoding and decode. Other checks passed. The affected fixture now controls
the source, feedback and retry clocks while still using the pinned native
bundle decoder and actual calibration projection. The negative stale-frame
case still exercises the two-second limit. Live timing and freshness code
remain in place.

After the fixture change, the full local suite passed 29 checks in 7.515 s
of test time. This was an offline verification with synthetic images and a
transport spy.

## Public read-only deployment

On December 12, 2026 at 11:32 p.m. Pacific, the public
[GaP playground](https://graph-as-policy.54.209.185.15.sslip.io/) served
[bd64c06d5486b85bbce7fa0d54f612428f696869](https://github.com/andlyu/blupe-graph-as-policy/commit/bd64c06d5486b85bbce7fa0d54f612428f696869)
via its own service and HTTPS route. The homepage and browser assets returned
HTTP 200 and linked to this repository. A fresh browser session reported
`read_only: true`. An authenticated, empty Run request returned HTTP 503
with the read-only explanation. The existing ER 2 homepage also returned
HTTP 200. The verification sent no identities, acquired no queue lease and
requested no camera frames.

The corrected source passed the
[29-test GitHub Actions check](https://github.com/andlyu/blupe-graph-as-policy/actions/runs/49082019150).
The deployment host passed the corrected camera fixture, then the kernel
terminated the full offline test process under memory pressure. The isolated
preview uses the read-only launcher. Before enabling commands, the complete
release preflight must pass in the deployment environment and the checklist's
model, station and run prerequisites must be verified.

## Bounded deployment-host preflight

The control fixture previously registered a cleanup callback for every policy
and retained their MuJoCo models until the test method ended. Each fixture
now closes the preceding policy and collects its tool bindings before
constructing the next. The same 29 tests ran both times. Local
peak process resident memory fell from 1,281.2 MiB to 283.7 MiB. Both runs
passed, with wall times of 8.003 s before and 9.363 s afterward.

At 11:38 p.m. Pacific on December 12, 2026, all 29 checks passed on the
deployment host at
[b46dc80ad20f4a0c287680525bce578d6c4494bd](https://github.com/andlyu/blupe-graph-as-policy/commit/b46dc80ad20f4a0c287680525bce578d6c4494bd).
The command was `bash tools/run.sh -m unittest discover -s tests -v` with the
deployed Python 3.12 environment and both deployed source pins. It ran in a
transient process with a 512 MiB memory limit. Peak process resident memory
was 288,184 KiB. The test process reported 23.764 s, the measured command
took 24.993 s, and it exited zero. The matching
[GitHub CI job](https://github.com/andlyu/blupe-graph-as-policy/actions/runs/49082722208)
also passed.

The runtime code and dependencies matched the public read-only release. The
GaP, ER 2 and reverse proxy services were active afterward. The host check
used synthetic inputs and a transport spy. Command-enabled deployment and
the physical task and replay still await the remaining checklist evidence.

## Reference perception bridge

The runner exposes `yam.locate_overhead_object` when the pinned reference
skill is configured. It loads the canonical `perceiving-objects` recipe from
[Open Robot Skills](https://github.com/graph-robots/open-robot-skills/commit/752dfbd96968d4d08379f8111765efbf6457800b).
The fixture exercised the recipe's DINO proposal, VLM crop comparison, SAM3
segmentation, and calibrated depth projection on synthetic Robo-house overhead
data. The three model replies and final box fitter were stubbed. The
back-projection used the pinned reference geometry implementation and the
result matched the right arm's calibrated frame. The graph received an
oriented box and capture metadata.

The runner checks stationary lease/cursor state before handing off the
current frame and again before returning the result to the workflow. An
offline fault fixture confirmed a tool failure or lease change aborts the
graph's fallback before an actuator packet. The complete local suite
passed all 31 tests in 9.246 s of test time. This verifies integration
wiring. Live Vertex access, GPU-hosted bundle startup and checkpoint
resolution, the agent-generated workflow, and physical task evidence are
still pending.

The first clean CI environment exposed an undeclared OpenCV import in the
reference crop-sheet code. The runtime requirements now include the pinned
headless OpenCV package used by the local fixture.

## Robo-house Observer playback

On December 13, 2026, the public read-only preview served the native four-camera
layout and the Robo-house HLS master and media playlists on the same origin.
The [Caddy fragment](../deploy/robohouse-observer.Caddyfile) forwards only the
relay's two playback cookies and allows the browser's MediaSource URL in the
playground page's media policy. The layout file comes from the pinned BluPe
runner. Its SHA-256 is
`3e961d34c9c77949aa8253d61a890ec659d54e4eb81224ec0ad5dd3c197c4ad4`.

Anonymous Chrome playback saw two successful media-playlist requests and
three presented frames in the 1920 × 1080 Observer tile from a 2560 × 1080
stream. The command finished in 3.21 s. Playback was muted and Run was
disabled. The check saved no video. Physical task and replay verification are
pending.

## Pose planning from calibrated targets

`yam.plan_pose_step` reads the settled arm pose through the native runner,
checks the absolute target against that arm's registered workspace, and
returns the next relative translation and rotation. GaP passes those values
to `yam.adjust_pose` through ordinary typed output references. The runner
still builds and validates the actuator packet through its existing path.

The Robo-house offline graph used synthetic overhead RGB-D and a fixture
object pose. It routed the perceived box center and quaternion through pose
planning into one native packet, then checked the measured endpoint in a
second planning step. The position and orientation residuals were within
2 mm and 0.01 rad. The fixture also checked clipping on both step limits and
zero sends for a target outside the workspace or a non-unit quaternion.

On December 13, 2026, the complete offline suite passed all 33 tests under
Python 3.12 with the declared runtime dependencies and the pinned source
exports. The test process took 27.810 s and the command took 29.52 s.
The transport was an in-process fixture. Live perception, grasp planning
for the station, and physical execution still require verification.

## Tool-only graph authoring

The authoring CLI sends the YAM tool schemas to the coordinator and
subgraph calls through GaP's provider client. Each role returns JSON.
The CLI assembles a v3 candidate and runs the same loader, registry
validation, and tool-only checks as the playground. The authoring
registry exposes signatures and has no live dispatch client.

On December 13, 2026, an offline test exercised the generation CLI with
two stubbed responses. It compared the authoring and runtime catalogs,
loaded the emitted artifact into the real GaP executor, and verified a
synthetic Robo-house state read with zero actuator dispatches. It also
checked that the validator rejected a simulator-only tool and an executable
script before either candidate was written. All 34 offline checks passed
in 8.996 s of test time under the declared Python 3.12 dependencies.
Live provider responses, model revisions, and task feasibility remain
unverified.

## Observed grasp and placement

The GaP runner now keeps each detection with its acquisition time, arm,
matched command cursor and measured pose. The grasp check compares
pre-close and post-lift evidence for the same object. On the verified
route, a later detection can check the gripper opening, hand withdrawal
and observed object envelope inside the reviewed box interior.

On December 13, 2026, the offline Robo-house fixture passed a close,
lift, transfer, release and withdrawal through the actual bounded
packet builder and the GaP executor. Synthetic RGB-D and fixture object
boxes supplied the observations. A stationary object stopped the graph
before transfer, a center inside the box with an envelope crossing the
boundary failed placement, and a movement invalidated the preceding
detection. All 35 offline tests passed in 9.459 s under Python 3.12.
The physical run still needs measured station geometry and task replay.

### Final placement requirement

The reviewed pick-and-place task now requires a measured placement at the final
settled command cursor. The grasp tool checks the reviewed object, arm and
tolerances. The placement tool checks the reviewed box and tolerances. The
runner records the successful placement cursor in the completion event.
Subsequent motion requires a new placement check.

On December 13, 2026, the pinned offline Robo-house fixture reproduced four
false acceptance paths on the previous adapter. It accepted a graph that routed
a failed placement to success, accepted motion after the only successful
placement check, accepted a looser box margin, and advanced past the grasp
check for a different object. The same fixture on the updated adapter accepted
the measured success case and rejected each invalid outcome. The tests used
synthetic RGB-D, synthetic object boxes and the real bounded packet path with
in-process transport.

### Reviewed task setup

On December 13, 2026, the pinned offline suite passed 40 tests in 9.708 s
with Python 3.12. The command took 10.30 s. In the Robo-house fixture, GaP
read the reviewed setup, planned a grasp from the detected center and
measured offset, and passed the setup's tolerances into the grasp and
placement routes. The authoring test matched the CLI schema to the runtime
and checked that the setup values were absent from the Vertex request.
The launch fixture rejected malformed geometry, a calibration mismatch
and an altered setup. A separate YAM-1 fixture rejected a command on the
unreviewed arm with zero packet dispatches. The tests used synthetic
measurements, local route and actuator stubs, and mocked model transport.
The actual Robo-house task measurements and physical verification are pending.

## Current read-only release

On December 13, 2026 at 10:02:07 UTC, the public
[GaP playground](https://graph-as-policy.54.209.185.15.sslip.io/) began
serving [a312ef54f63e30f569e362e05d7000334ad923c0](https://github.com/andlyu/blupe-graph-as-policy/commit/a312ef54f63e30f569e362e05d7000334ad923c0),
which includes the final placement requirement and the reference worker startup
check. The public service uses the read-only launcher. GaP, ER 2 and Caddy
reported active after the rollout.

The exact source passed [GitHub Actions](https://github.com/andlyu/blupe-graph-as-policy/actions/runs/49095529403)
and the production-host release gate. All 41 tests passed with the pinned
GaP, BluPe and Open Robot Skills exports and Python 3.12.3. The systemd
test unit had private networking and a 512 MiB memory limit. Test time
was 41.070 s, command time was 47.04 s, and peak resident memory was
409,220 KiB. The host log SHA-256 is
`9104a5ae000fb399981357c94718a4740b33dd628a2f27ca49a98a894276b878`.

The anonymous browser showed Graph-as-Policy as the approach and disabled
Run. All four Robo-house camera tiles were drawn from the muted 2560 × 1080
stream. The Observer frame counter advanced from 53 to 91 between checks.
The browser verification saved no footage. A separate readiness GET
returned `DISABLED`, `hardware_not_initialized`, `homed: false` and
`settled: false`. The physical task and replay remain pending.

### Read-only release with reviewed setup

On December 13, 2026 at 09:40:24 UTC, the public
[GaP playground](https://graph-as-policy.54.209.185.15.sslip.io/) started
serving [a90cf124be992f3a980ff10380284d4a527f1a3e](https://github.com/andlyu/blupe-graph-as-policy/commit/a90cf124be992f3a980ff10380284d4a527f1a3e)
with the reviewed task setup in the runtime. The GaP service reports that
release's source directory. The anonymous session returned `read_only: true`.
The GaP, ER 2 and Caddy services reported active after the promotion.

The exact revision passed [GitHub Actions](https://github.com/andlyu/blupe-graph-as-policy/actions/runs/49093442587)
and all 40 command-contract checks on the production host. The host command
`bash tools/run.sh -m unittest discover -s tests -v` used Python 3.12.3 and the
exact GaP, BluPe and Open Robot Skills pins. The transient unit had private
networking and a 512 MiB memory limit. Test time was 35.859 s, command time
was 39.59 s, and peak resident memory was 395,588 KiB. The host log SHA-256 is
`f11c8dfe724faf2c154f9a494885e81e0cdcdd3a509016c4e284082678091ad0`.

After promotion, anonymous Chrome playback displayed three advancing
frames in the 1920 × 1080 Robo-house Observer tile. The 2560 × 1080 HLS
stream was muted and Run was disabled. The check took 2.99 s and saved
no footage. Physical task and replay verification are pending.

### Earlier read-only release with grasp and placement evidence

On December 13, 2026 at 08:50:59 UTC, the public
[GaP playground](https://graph-as-policy.54.209.185.15.sslip.io/) started
serving [33178d2a5889e1aa0ea20baa1bd1148bddf9e892](https://github.com/andlyu/blupe-graph-as-policy/commit/33178d2a5889e1aa0ea20baa1bd1148bddf9e892).
The GaP service reported the new source directory and kept its read-only
launcher. The loopback anonymous session returned `read_only: true`.
The GaP, ER 2 and Caddy services were active after promotion.

Before promotion, `bash tools/run.sh -m unittest discover -s tests -v`
passed all 35 checks using the staged Python 3.12.3 environment and exact
GaP, BluPe and Open Robot Skills source pins. The transient systemd process
had private networking and a 512 MiB memory limit. Test time was 40.836 s,
command time was 45.36 s, and peak resident memory was 344,220 KiB. The first
transient unit exited before testing because its private temporary mount
hid the staged checkout under `/var/tmp`. The successful run used a
task-local temporary directory and retained the network and memory limits.
The host log SHA-256 is
`9956168c65d02467d1867563fa95cb02170ee9fd36eff63705e4b08c83d195ba`.
The [same source's GitHub check](https://github.com/andlyu/blupe-graph-as-policy/actions/runs/49088664986)
also passed.

After promotion, anonymous Chrome playback produced three advancing
frames in the 1920 × 1080 Robo-house Observer tile. The 2560 × 1080 HLS
stream was muted, Run was disabled and the check saved no footage. The
browser command took 3.10 s. Live model, command-enabled deployment and
physical task and replay verification are pending.

## Vertex provider preflight

On December 13, 2026, Google Cloud reported Vertex AI disabled on the existing
BluPe project. The researcher authorized enabling Vertex AI in that project
and verification with two synthetic requests. The API enablement completed,
and Service Usage confirmed Vertex AI enabled. The Generative Language API
continued to report disabled.

The diagnostic used the configured Google CLI identity and the official
global Vertex AI endpoint. It sent one short text prompt and one generated
64 × 64 solid-color PNG with a short prompt. Both responses reported the
requested model ID and returned the expected answer.

| Role | Requested and reported model | HTTP | Time |
| --- | --- | --- | --- |
| Graph generation | [`gemini-3.1-flash-lite`](https://docs.cloud.google.com/gemini/platform/models/gemini/3-1-flash-lite) | 200 | 0.966 s |
| Reference vision | [`gemini-3.1-pro-preview`](https://docs.cloud.google.com/gemini/platform/models/gemini/3-1-pro) | 200 | 3.101 s |

The command took 4.68 s. It used synthetic content only. The offline suite
passed all 38 checks in 9.486 s under Python 3.12. Those checks cover the
diagnostic's exact project endpoint, synthetic image and version receipts.

The authoring CLI accepts the same Google CLI credential source via
`generate --gcloud`. A local test used stubbed Vertex transport to exercise
the exact command, then ran the resulting read-only candidate through the
pinned GaP executor with synthetic Robo-house feedback. It verified the
coordinator and subgraph version receipts and checked that a different
reported model or a coordinator result above the subgraph limit stops
before the next request. The full 38-test offline suite passed in 9.575 s.

Live graph authoring with this credential path, authentication from the
deployed VLM service, vision tool bundle startup, and physical task
verification remain open.

## Reference checkpoint access

On December 13, 2026, two metadata requests to the checkpoint origin
returned download redirects and identified the exact model repository
revisions. The SAM3 request used the configured Hugging Face
credential. Grounding DINO was reachable anonymously. The requests stopped
at the origin and did not download files or run inference.

| Model | Resolved revision | Primary asset size |
| --- | --- | --- |
| [SAM3](https://huggingface.co/facebook/sam3/tree/3c879f39826c281e95690f02c7821c4de09afae7) | `3c879f39826c281e95690f02c7821c4de09afae7` | `sam3.pt`, 3,450,062,241 bytes |
| [Grounding DINO Base](https://huggingface.co/IDEA-Research/grounding-dino-base/tree/12bdfa3120f3e7ec7b434d90674b3396eccf88eb) | `12bdfa3120f3e7ec7b434d90674b3396eccf88eb` | `model.safetensors`, 933,400,872 bytes |

The deployment must still record the revisions actually loaded by the
tool bundles, confirm command-enabled Vertex authentication, and measure
perception startup and inference on the selected compute host.

### Reference worker startup

On December 13, 2026, `uv lock --check --offline` passed for Grounding DINO,
SAM3, VLM and geometry using full exports of the exact upstream checkouts
in the sibling layout expected by the four bundles. The locked bundle
checks used CPython 3.11.15. The adapter's full 41-test offline suite passed
under Python 3.12 in 9.856 s. The command took 10.67 s.

The startup regression ran GaP's tool dispatch with synthetic workers. It
checked that the command-enabled launcher waits for the Grounding DINO and
both SAM3 image calls, logs their times, and closes the workers without
opening its listener when a check fails. It also verified that the read-only
launcher skips worker startup. These tests made no cloud model calls or
hardware requests. Actual model loading and timing still need a host check.

A separate read-only inventory of Robo-house reported a GeForce RTX 2060
with 6,144 MiB of VRAM and 5,487 MiB free, 4,308,560 kB of available host
memory, and 5,236 MiB of available space on the temporary filesystem. The
two primary weights total about 4,180 MiB, leaving about 1 GiB for worker
environments and temporary installation files on that filesystem. The
station inventory was read-only.

### CPU perception preflight

On December 13, 2026, the two locked image-worker environments installed
on an Apple Silicon test machine. Grounding DINO Base loaded the pinned
`12bdfa3120f3e7ec7b434d90674b3396eccf88eb` weights and detected the
generated blue rectangle in all three 640 × 480 images through the real
GaP tool RPC. The cold tool call took 36.62 s. The two warm calls took
2.15 s and 2.19 s with four CPU threads. The command took 42.78 s. The
benchmark used no station images or Vertex AI requests.

The pinned SAM3 package (`b26a5f330e05d321afb39d01d3d4881f258f65ff`)
failed at import on macOS because the image import path requires Triton.
The pinned tool wrapper also creates its image processor with CUDA as
the default device. The [upstream CPU compatibility change](https://github.com/facebookresearch/sam3/pull/627)
remains open. The measured DINO result establishes CPU execution for
that worker. SAM3 CPU execution and whole-stack timing remain unverified.

The existing public web host reported two CPUs, 1,311,116 kB of
available RAM, and a 384 MiB memory cap for the public GaP service.
Full perception requires a compatible environment with headroom for the
model workers. The public site is still using its read-only launcher.

### Built-in Robo-house compute

A read-only inventory on December 13, 2026 found an RTX 2060 with compute
capability 7.5, driver `595.71.05` and 5,487 of 6,144 MiB VRAM free.
The host reported 12 online CPU threads and 4,260,872 kB of available RAM.
The root filesystem had 5,245 MiB available, and the separate home volume
had 23,585 MiB available. The default Python environment lacked Torch and
SAM3. An existing Torch virtual environment was not inventoried.

Splitting Grounding DINO onto the CPU and SAM3 onto the existing GPU is a
candidate deployment. The [pinned SAM3 tool](https://github.com/graph-robots/open-robot-skills/blob/752dfbd96968d4d08379f8111765efbf6457800b/tools/sam3/tools.py)
uses BF16 autocast on CUDA. PyTorch's
[device capability check](https://github.com/pytorch/pytorch/blob/v2.12.0/torch/cuda/__init__.py)
distinguishes native BF16 from the emulation probe below compute capability
8.0. Test the actual image tools, allocation and latency on the selected
host before promoting a command-enabled release. This inventory did not
install packages, run inference, join a robot queue or command motion.

## SAM3 runtime benchmark

On December 13, 2026, both tests used the selected SAM3 checkpoint
`3c879f39826c281e95690f02c7821c4de09afae7` and a generated 640 × 480 image.
The Apple Silicon test used the [upstream CPU compatibility candidate](https://github.com/facebookresearch/sam3/pull/627)
`c5a0282e37bfeaaa8ca10a5c4bb7b154830352d6`. The first GaP tool RPC
timed out at 180 s. A separate process loaded the CPU checkpoint in
13.33 s and ran the same box tool directly in 164.04 s with 0.9999 best
mask IoU. That process exited with status 139 during the text call, before
returning text-prompt masks. The peak resident memory after the CPU box
call was 7,723,827,200 bytes. This CPU build is experimental and was
kept out of the deployed runtime.

The researcher then authorized one temporary RunPod L4. The Secure Cloud
host reported driver `595.112.07`, 23,034 MiB visible GPU memory, and
PyTorch `2.12.0+cu130` with CUDA 13.0. It ran the exact pinned GaP engine
and Open Robot Skills worker, using the original SAM3 package revision
`b26a5f330e05d321afb39d01d3d4881f258f65ff`. The 3,450,062,241-byte checkpoint
download matched the checksum of the originally selected local artifact.

| GaP RPC | First call | Warm call | Best synthetic-mask IoU |
| --- | ---: | ---: | ---: |
| `sam3.segment_box` | 16.413 s | 0.183 s | 0.9999 |
| `sam3.segment_text` | 0.793 s | 0.270 s | 0.9988 |

The first box call included model startup. The successful command took
18.97 s. The GPU memory sampling peak was 4,862 MiB and the SAM3 process
peak RSS was 8,177,143,808 bytes. The first launch had stopped before
inference because the image lacked `/usr/bin/time`. Rerunning with Bash's
timer exercised the same installed worker and weights.

The quoted rate was `$0.69/hour`. The temporary pod was created at about
12:28:42 UTC and confirmed terminated at 12:36:17 UTC. Estimated compute
cost at that rate was about `$0.09`. The provider billing record was not
available at termination. The benchmark used no camera footage, robot
session, motion, or Vertex model call. The website continues to use its
read-only release while the command-enabled deployment and physical
task remain unverified.

## RunPod reference launch rehearsal

On December 13, 2026, one private Secure Cloud L4 ran the complete reference
launch with the local image workers and the locked VLM and geometry
environments installed. The rehearsal used source
[`3aa4ee70c138e6facc804e85aa3ec52cdf96538d`](https://github.com/andlyu/blupe-graph-as-policy/commit/3aa4ee70c138e6facc804e85aa3ec52cdf96538d),
[its passing GitHub check](https://github.com/andlyu/blupe-graph-as-policy/actions/runs/49111907751),
and the pinned GaP, BluPe and Open Robot Skills source. The Mac offline
release gate passed 42 tests in 28.808 s, with a 43.98 s command runtime.

The L4 installed and verified the selected DINO and SAM3 assets with
`tools/prepare-reference.sh`. The exact published revision then ran
`tools/serve.sh` with its full offline release gate. The private listener
returned HTTP 200 at `127.0.0.1:18512` after 33.057 s and reported both
verified checkpoint revisions in its session response. The generated-image
warmup in that launch took 4.877 s for DINO detection, 11.052 s for SAM3 box
segmentation and 0.371 s for SAM3 text segmentation. The loopback launch
used the fixture station and `https://queue.invalid`. Its worker-boot check
made zero camera or Vertex requests and zero actuator dispatches.

A separate direct read from the existing Robo-house backend returned
`queue_ready: true` while the station was idle. The current calibration
`40a9220259748447f0564404fbc0aa40e236786182992895cef9ee0e51f88f11`
still reported provisional camera-to-arm extrinsics. One aligned 640 × 480
overhead frame decoded at 1.653 s of age with 85.9 percent valid depth. The
image stayed local. The block and receiving box, arm path and independent
camera accuracy at both task locations still need on-site measurements.

The provider confirmed termination at 12:55:21 UTC. The temporary allocation
lasted about 9 min 57 s at the quoted `$0.69/hour`, or about `$0.11` in
estimated compute. The billing record was pending at teardown. The public
playground remains read-only pending its command deployment and physical
task and replay verification.

### Public Run gate and selected Robo-house calibration

On December 13, 2026, the deployed session endpoint returned HTTP 200 with
`read_only: true` and the task “Put the block in the box at Robo-house.”
That setting disables Run before queue admission. In the same check the
station returned `queue_ready: true` while idle.

Robo-house already has an overhead camera-to-arm calibration for both arms.
The live matrices for
`40a9220259748447f0564404fbc0aa40e236786182992895cef9ee0e51f88f11`
matched the saved October 1 camera-fit profile exactly. The report records
five within-session held-out folds per arm and no fit failures. It labels
the overhead transforms provisional and records a 17.13 mm / 1.65 degree
disagreement between the independent fit inputs. That number measures
agreement between fits. An independent check near the intended grasp and
placement is still needed to establish accuracy for this task.

## Private perception worker connection

The playground can connect to an operator-configured OpenSSH host for the
pinned DINO, SAM3 and geometry bundles. Its startup checks the worker's
source, locked environments, model weights and tool catalogs before warming
the image workers. Vertex authentication and BluPe session handling stay on
the playground side. See [private GPU host setup](../README.md#use-a-private-gpu-host).

The 47-test offline release suite passed in 10.981 s (11.47 s command
runtime). It covers actual pinned GaP RPC message serialization through
fixture processes, rejection of a mismatched worker revision, loader failure
with a missing tool and clean worker teardown. The regular launcher tests
also exercise warmup and failure with the remote option selected. An OpenSSH
loopback rehearsal took 1.093 s. It used ephemeral pinned keys and a forced
command, verified one synthetic SAM3 tool round trip through the real RPC
client, rejected an unsupported SSH command and closed every session. A
separate deployment check on the selected GPU host remains due. The public
playground continues to report read-only mode.

## Controller base spacing and task-point check

On December 13, 2026, a direct read of the Robo-house controller
`/api/calibration` returned `base_spacing_m: 0.62` and the selected
model binding `93c4db966dca49dbb831a2215f4dfc5fb83bf82eabfe99b3035a027aa7fc9275`.
The controller's `/api/status` identified station
`robot-ba8413962083809c`. The public camera-to-arm report and the pinned
BluPe workspace use the same 0.62 m. The user reported 0.60 m between
the physical bases. A fresh center-to-center measurement can reconcile
the 0.02 m difference. These reads verified the installed setting and
made no controller changes.

The [read-only task-point check](../README.md#supply-reviewed-pick-and-place-measurements)
compares measured overhead RGB-D against two independent physical reference
points in the selected arm frame. Synthetic tests used the pinned native
BluPe decoder and exercised both passing points, an out-of-tolerance placement
point, stale depth and a calibration mismatch. All 49 offline tests passed
in 11.577 s, with 12.89 s command wall time. The physical references and
task-point result remain pending.

## Playground host to RunPod A40 rehearsal

On December 13, 2026, the existing playground host started exact source
[`1fab1dfae9cbb4f84469f77f693e50bf40e5ec35`](https://github.com/andlyu/blupe-graph-as-policy/commit/1fab1dfae9cbb4f84469f77f693e50bf40e5ec35)
through `tools/serve.sh` in an isolated temporary service. The pilot
connected by OpenSSH to a Secure Cloud A40 with an ephemeral pinned host
key and a restricted worker account. The production site remained on its
existing read-only service.

The Ubuntu host's full offline gate passed all 47 tests in 34.280 s.
Grounding DINO, SAM3 and geometry passed the locked-environment checks
under the restricted SSH account, and the model checkpoints passed hash
verification. Preparing the same lock caches for the restricted account
resolved the initial worker readiness failure. The generated-image warmup
measured 8.846 s for DINO, 32.099 s for the first SAM3 box call and 0.805 s
for SAM3 text. The private listener returned HTTP 200 at
`127.0.0.1:18512` after 109.356 s including the release gate. Its session
reported both verified checkpoint revisions. The temporary service exited
successfully with peak memory 448 MiB.

The pilot used a fixture station and `https://queue.invalid`. It used no
Robo-house images, motion or Vertex requests. The host's temporary
files and pilot SSH identity were removed. RunPod confirmed the A40's
termination at 13:28:41 UTC. At the quoted `$0.59/hour`, the allocation
from about 13:15:57 to 13:28:41 UTC cost about `$0.13` in estimated
compute. The provider billing record was pending at teardown.

## Public release with private-worker and calibration support

On December 13, 2026, the public
[Graph-as-Policy playground](https://graph-as-policy.54.209.185.15.sslip.io/)
began serving
[`cad02ab056cda10a25c612da617ba599b6ef756b`](https://github.com/andlyu/blupe-graph-as-policy/commit/cad02ab056cda10a25c612da617ba599b6ef756b).
The operator configuration, replay storage and loopback port carry forward
on the existing read-only service. The new release includes the private
reference-worker connection, checkpoint verification and the read-only
calibration comparison at the grasp and placement positions.

The exact deployment host reused the verified GaP, BluPe and Open Robot
Skills exports and matching Python runtime. It passed all 49 tests in
34.796 s inside a transient network-isolated service capped at 600 MiB.
The service ran 37.963 s. Its log SHA-256 was
`dd0aa65096f287adaa6d164fd932166641fc89ef03b6d914f88566270113fce7`.
[GitHub Actions](https://github.com/andlyu/blupe-graph-as-policy/actions/runs/49115548420)
also passed on the deployed revision.

After promotion, the host reported the new release directory and an active
GaP service. The public HTTPS homepage, playground script and anonymous
session each returned HTTP 200. The session reported `read_only: true`,
identified Graph-as-Policy and showed the Robo-house block-in-box task.
Physical task acceptance, motion timing and replay remain pending.

## Disconnected perception worker admission check

A command-enabled GaP playground with an attached reference worker checks
the active SSH worker processes before queue admission. A closed process
makes the Run request return HTTP 503. This check is local to the playground
host and makes no inference call. The existing execution-time safeguards
continue to handle failures after admission.

The 50-test offline suite passed in 11.508 s, with a 12.38 s command
runtime. The native RPC fixture verified that the connections were reported
open during dispatch and closed after teardown. The normal Run route
returned 503 for the disconnected fixture and made zero queue calls.

The public playground promoted
[`bfeacc073a9c9912e7e29e99a7f56768eafbb7ef`](https://github.com/andlyu/blupe-graph-as-policy/commit/bfeacc073a9c9912e7e29e99a7f56768eafbb7ef)
on December 13, 2026. On the deployment host, all 50 tests passed in
38.205 s inside the network-isolated release gate. The transient service
ran 41.396 s. The release log SHA-256 was
`57fbcc8686599b17a0d035c9ba11634e6302212553f580497760a17a6418b18f`.
[GitHub Actions](https://github.com/andlyu/blupe-graph-as-policy/actions/runs/49116735711)
also passed for the deployed source. The public HTTPS homepage and
anonymous session returned HTTP 200, and the session still reported
`read_only: true`. Physical task and replay verification remain open.

## Generated Robo-house block-and-box workflow

The [unbound workflow](../workflows/robohouse-block-in-box/workflow.json)
was generated by the selected global Vertex Gemini 3.1 Flash-Lite model for
“Put the block in the box at Robo-house.” All five approved text requests
returned HTTP 200 and reported `gemini-3.1-flash-lite`. The accepted
coordinator, corrected subgraph and argument bindings came from requests 2,
4 and 5. The build removed redundant static edges leaving conditional nodes
and qualified the model's abbreviated frame and detection references using
the registered tool schemas. Both operations preserved the model's named
nodes, selected tools, reference sources and conditional targets.

The GaP loader validated the v3 candidate with SHA-256
`7bb03b768d4e37c774adcd40dc08526022b6b4b7ec7639591365b0d09ec8e6c7`.
The normal launch validator refused the unbound candidate when given a
fixture setup hash. After binding a synthetic setup, a fixture run took
24 tool calls through successful placement, 16 through grasp rejection and
24 through placement rejection. The grasp-rejection case issued no transfer
calls. The fixture required two adjustments before each planned pose could
pass and made zero real actuator dispatches. It did not use robot footage,
real geometry or a live perception worker.

The provider reported 27,182 input tokens and 8,776 output tokens across the
five requests. Estimated cost was `$0.020` at the
[standard global Gemini 3.1 Flash-Lite text rates](https://cloud.google.com/model-garden/pricing).
The physical scene, setup binding, production perception and normal UI run
with live footage and replay remain pending.

## Robo-house marker-on-keyboard workflow

The researcher selected the green marker and keyboard for the first GaP
demo. The [unbound marker workflow](../workflows/robohouse-marker-on-keyboard/workflow.json)
adapts the Gemini-authored pick-and-place sequence above. It reads a reviewed
placement surface, uses its center for release and withdrawal plans, and
checks the released marker's footprint and observed height relative to that
surface. The workflow records the original graph's SHA-256. The adaptation
made no additional authoring model requests.

The GaP loader validated the marker candidate SHA-256
`fccd00b522756d7bb800561fb166c92e62c843ae9dd989868c04c4b01761510d`.
The offline executor exercised successful placement, grasp rejection and
surface placement rejection. Rejected grasps reached the failure exit before
transfer. The real verifier rejected an overhang, a floating marker, a marker
below the surface, and a marker still close to the hand. All 57 tests passed
in 12.040 s. Fixture routes used synthetic inputs and no physical actuation.

The public overhead view at 16:06 UTC showed the green marker and the
keyboard. The selected-arm placement measurements, two survey points,
scene binding and physical run remain pending.

## Public preview of the generated workflow

On December 13, 2026, the [public playground](https://graph-as-policy.54.209.185.15.sslip.io/)
promoted [`abf250ab2e4a8515d11924ae0bdac7a83d772881`](https://github.com/andlyu/blupe-graph-as-policy/commit/abf250ab2e4a8515d11924ae0bdac7a83d772881)
in read-only mode. The release gate verified the generated block-in-box
workflow SHA-256. The playground's configuration points to that exact artifact. The
session reports that the workflow needs a reviewed setup for the robot arm,
block and box.

All 53 offline checks passed on the deployment host in 54.022 s in an
isolated service. The service ran for 59.378 s. The SHA-256 of its log was
`ac88e03bacf86c883d253a99fe508b95dbc8d7037731ca804e6475641f1600b7`.
[GitHub Actions](https://github.com/andlyu/blupe-graph-as-policy/actions/runs/49119176512)
passed for the same revision. The public HTTPS homepage, browser script and
anonymous session returned HTTP 200. The session named Graph-as-Policy and
the Robo-house block-in-box task and reported read-only mode and the reviewed
setup notice. The browser script uses that notice and disables Run in read-only
mode. The browser automation process failed to start, so this check used direct
HTTPS responses. Physical motion, run timing and replay remain unverified.

### Public release with Home timing retention

On December 13, 2026, the public GaP playground promoted
[`279a1a25a9ad51270fad364a50c05b164881dfc2`](https://github.com/andlyu/blupe-graph-as-policy/commit/279a1a25a9ad51270fad364a50c05b164881dfc2).
This revision carries the matched Home receipt into the private submission
journal for future physical-run review. The release gate verified the
published generated workflow fingerprint and reused the pinned GaP, BluPe
and Open Robot Skills exports.

All 54 tests passed on the production host in 59.222 s within an offline
service that ran for 63.108 s. The log SHA-256 was
`b0ea83452b88e6493a7e5bb1febe8326e90df23f798e85eb58da78d8d6010263`.
[GitHub Actions](https://github.com/andlyu/blupe-graph-as-policy/actions/runs/49122479422)
passed for the same commit. The public HTTPS home, browser script and anonymous
session returned HTTP 200 at 14:47:42 UTC. The playground identified
Graph-as-Policy and the Robo-house block-in-box task and reported read-only
mode and missing reviewed setup. This promotion made no robot queue requests.

## Public marker-on-keyboard preview

At 16:20 UTC on December 13, 2026, the public playground served
[`6e0adb5eb8b85f15aa2f38114a106fc690c27e33`](https://github.com/andlyu/blupe-graph-as-policy/commit/6e0adb5eb8b85f15aa2f38114a106fc690c27e33)
with the marker-on-keyboard task and its exact generated-sequence adaptation.
The offline deployment gate verified the published workflow fingerprint and
all 57 checks passed in 69.374 s. The isolated test service ran for 74.407 s.
The release log SHA-256 was
`09b2e701f1b44be55ad744839e81708de4cc976c1ddbe1dc954a019202199d32`.
[GitHub Actions](https://github.com/andlyu/blupe-graph-as-policy/actions/runs/49132747341)
passed on the same code revision.

The public HTTPS homepage, script and anonymous session returned HTTP 200.
The session identified the marker task and its read-only mode and reported
that the reviewed setup is pending. The physical marker run and replay
remain unverified.

## Green-marker RGB-D localization

The researcher chose programmatic depth-based marker localization for this
demo. The CPU detector segments green pixels in paired overhead RGB and
projects their depth using the camera calibration for the selected arm. GaP
uses the observed center to compute its pickup approach and the reviewed
keyboard surface to compute release and withdrawal. The graph now requires
initial detection before its first gripper command. Updated candidate SHA-256
`f55a16fea95749ab5430930e43091290be89b4299515673587e9d65dcc3c5e54`.

A fresh Robo-house frame captured at 16:35:32 UTC on December 13 contained
one elongated green region. The detector estimated its visible 3D envelope
at approximately 138 × 22 × 13 mm with center `[0.267, -0.160, 0.009]` m
in the left arm base. The CPU processing took 0.0049 s, and the complete
calibration, frame, and detection check took 2.366 s. This provisional
camera estimate is evidence of localization. The reviewed grasp, keyboard
surface, survey and physical verification are still pending.

The offline regression used the pinned native RGB-D decoder and real GaP
tool path. It rejected ambiguous and depthless detections and a square
green object. The exact workflow regression verified zero actuator
submissions when initial detection failed. The check made no model calls
and recorded no live footage.

### Public CPU RGB-D release

On December 13, 2026 the public playground promoted runtime
[`6dfecca45ab88366347fd9e2cc68fc06ed4045e5`](https://github.com/andlyu/blupe-graph-as-policy/commit/6dfecca45ab88366347fd9e2cc68fc06ed4045e5).
The deployment host passed all 60 checks in 57.884 s in a network-isolated
service that ran for 61.811 s. The log SHA-256 was
`a303c7f3a3d36e6f990fe68e685b0e1eff5b03b2dfa3bb66fce0b7cdff966eb4`.
[GitHub Actions](https://github.com/andlyu/blupe-graph-as-policy/actions/runs/49135358235)
passed on the same revision.

At 16:42:29 UTC the public homepage, script and anonymous session returned
HTTP 200. The session reported the marker task, CPU RGB-D perception, and
the reviewed setup message in read-only mode. The public check sent no
robot queue, motion, camera or model request. Physical execution and replay
remain pending.

## Keyboard landing area from the top camera

The researcher directed the integration to obtain both task locations from
Robo-house's top camera. In the `overhead_keyboard` placement mode the
marker workflow measures the landing patch at the start of each run. It
locates the long keyboard region to the right of the marker, checks the
depth coverage and fitted surface, and aligns the marker along the keyboard
for placement. The run trace retains the measured surface. The verified arm
and grasp settings still bind to the workflow.

A paired Robo-house frame captured at 17:19:33 UTC on December 13 located
the marker at approximately `[0.266, -0.160, 0.010]` m. It estimated a
keyboard landing area centered at `[0.350, -0.465, 0.027]` m with planar
half extents about 144 × 66 mm in the left-arm base. CPU processing for
both objects took 0.0158 s. The native camera report labels the extrinsics
provisional. This check retained numeric results and issued no motion.

The offline native RGB-D fixture measured the clear area and checked the
derived placement angle. The graph sent zero packets for a missing or
obstructed keyboard. The exact marker graph uses the resolved placement
orientation on release and withdrawal and checks placement after release.

### Public keyboard-camera release

On December 13, 2026, the public playground promoted
[`a4078541579aefd9514a4a76cab1c4d83234b568`](https://github.com/andlyu/blupe-graph-as-policy/commit/a4078541579aefd9514a4a76cab1c4d83234b568).
Exact workflow SHA-256
`3cf56e76a7e2fb234f0d33d389c596ab9e02ef7fb330cd6965b83a493e437080`.
The network-isolated host suite passed all 61 checks in 58.967 s.
Host test log SHA-256
`d2a48dabfbb9a0fe5afacd9ed9d0fef81883a03a3bf7bf14379542ab3e44a072`.
[GitHub Actions](https://github.com/andlyu/blupe-graph-as-policy/actions/runs/49140063884)
passed on the same source revision. The authoring CLI validated a binding
with synthetic reviewed arm parameters and the top-camera placement mode.

The homepage, client script, and anonymous session returned HTTP 200 at
17:25:47 UTC. The marker preview reports that the top camera can locate
the pen and keyboard and requires the reviewed arm and grasp setup before
Run. Public physical execution, timing and replay remain pending.

## Vertical grasp reach in the marker scene

At 17:30:33, 17:30:35 and 17:30:37 UTC on December 13, 2026, three fresh
Robo-house top RGB-D frames measured pen tops at 15.35, 15.12 and 15.86 mm
in each arm base. Both projections use the same provisional calibration
`40a9220259748447f0564404fbc0aa40e236786182992895cef9ee0e51f88f11`.
The [bounded runner](https://github.com/andlyu/blupe-remote-bots/blob/5d8e056c47ea837a78dd8b9f6e05f08847b48e18/codex-runner/src/remote_yam/roboharness_control.py)
sets a minimum tool Z of 30 mm. The
[linear 4310 reference](https://github.com/andlyu/blupe-remote-bots/blob/5d8e056c47ea837a78dd8b9f6e05f08847b48e18/codex-runner/src/remote_yam/yam_gripper_reference.py)
matched the model's grasp mount and places both vertical contact pads down
to about 20.5 mm. The estimated gap was 4.6–5.4 mm. This is a geometric
screen for straight-down pickup only. The installation and camera accuracy
still need independent physical validation.

The earlier release a407854 allowed the first gripper packet in offline
fixtures with a low pen, pads above the pen and an out-of-bounds release.
These are planning failures detected in a synthetic transport fixture.
No physical packet was sent. The regression in
[test_camera_keyboard_setup_resolves_before_the_first_packet](../tests/test_control_contract.py)
uses the fractional Home fixture, a 0.94 m camera origin, 925 mm pen depth
and 4 or 20 mm grasp offsets for the two low cases. The third case offsets
the keyboard release by −200 mm in Y. All three failed the new early rejection
expectation on the previous code. Each now produces zero actuator submissions.
The reachable synthetic case uses a single frame and still reaches the wire spy.
The graph checks workspace and nominal pad overlap before gripper opening.
The canonical IK, joint limits, collision checks, queue and Stop remain in place.

The website scene check uses a site-issued browser session and CSRF
validation. It accepts no user-supplied coordinates. It reports estimates
without a queue request or footage capture for replay. The task graph never
uses this preview as motion input.

### Public pen and keyboard check

On December 13, 2026 the [playground](https://graph-as-policy.54.209.185.15.sslip.io/)
promoted [d178446](https://github.com/andlyu/blupe-graph-as-policy/commit/d178446d4e6a80d473653b4b27391fe2ccf51016)
with the single-frame marker workflow SHA-256
`c7105357a95dd2dcb6bd4c4bf3f8a25515174502614d73312df2d25b87debeb2`.
The unbound candidate passed the [GaP authoring validator](../README.md#place-the-green-marker-onto-the-keyboard).
All 63 offline tests passed locally in 13.675 s and on the host in 56.512 s.
The isolated preflight service took 61.260 s. Its log SHA-256 was
`b6052c2b47d5c408637eb416b05e2365d5e62f236644c7f6583f6c7632953e57`.
[GitHub Actions](https://github.com/andlyu/blupe-graph-as-policy/actions/runs/49141453582)
also passed the required offline command contract. The release kept the
GaP, BluPe and reference skills pins and the existing read-only setting.

At 17:38:43 UTC, anonymous HTTPS checks of the homepage, client script, stylesheet,
browser session and scene action succeeded. Both arm frames placed the pen
and keyboard centers inside horizontal bounds. Pen top was 15.12 mm with
nominal straight-down pad reach to 20.50 mm. The 5.38 mm difference is an
estimate from provisional camera calibration. The reachable height needs
another check after staging.

At 17:39:39 UTC, a fresh Chromium visitor used **Check pen and keyboard**.
The control disabled during capture and showed the inline camera wait.
It then re-enabled and reported both objects and an estimated 5 mm reach
shortfall. The result and button fit 1360 and 390 pixel viewport widths.
Only the session and scene check POSTs were allowed in this test. No task
queue entry, motion, identity submission, video recording or external
inference occurred. Physical Run, task verification and replay remain open.

### Public camera-only Run

On December 13, 2026, the [website](https://graph-as-policy.54.209.185.15.sslip.io/)
activated [1618738](https://github.com/andlyu/blupe-graph-as-policy/commit/16187385cf7282ccf6556f35a6e3fa80cc9a8b3e)
with `--read-only --camera-runs`. The [64-test gate](https://github.com/andlyu/blupe-graph-as-policy/actions/runs/49142639069)
passed on GitHub, locally in 14.007 s and on the deployment host in 63.363 s.
The host preflight service ran for 67.001 s. Log SHA-256
`5b21928464726594a42690bd49e016bf65793305327bd0174b50c28b946bf0e3`.
The release retains GaP `e572392cce48475d1ca4ba0f564d306e437a69cc`,
BluPe `5d8e056c47ea837a78dd8b9f6e05f08847b48e18` and the same marker
workflow SHA-256 `c7105357a95dd2dcb6bd4c4bf3f8a25515174502614d73312df2d25b87debeb2`.

At 17:49 UTC a fresh Chromium session used the visible **Run** control,
entered the confirmed runner name and clicked **Run Graph-as-Policy**.
The browser displayed the live camera wait, then the grasp check stop
and a link to [the public run record](https://graph-as-policy.54.209.185.15.sslip.io/api/marker-runs/747ce173ae1442d2b5f5fc61ac229d83).
A separate logged-out browser context retrieved the same result. The button
was enabled and fit the page at 1360 and 390 pixel widths.

GaP's executor visited `pick_and_place.capture_initial` (2247.72 ms) and
`pick_and_place.setup` (285.98 ms). The live frame contained both objects.
The nominal reach check put the pen about 5 mm too low for a straight-down
grasp. The graph stopped during setup. The browser sent only session and
camera-run POSTs. No physical queue, arm movement, replay, email submission
or model service call occurred. This is an automated verification of the
live perception part of the workflow. It earns no physical acceptance or
timing credit.

In offline fixtures the same upstream graph stopped for missing depth, a
camera outage and a low pen. The raised pen reached the
missing-grasp stop. The camera-only client implements no actuators and cannot
continue to motion. The physical launch route remains locked until a separate
hardware release with the bound, verified setup. No mock placement is reported.

### Controller package and selected safety profile

On December 13, 2026, at 17:54–17:56 UTC, read-only inspection traced the
running Robo-house service to the controller package through two paths.
The active interpreter's editable installation and the recovery wrapper's
runtime directory resolved to the same operator. The launcher selected
`packaged-controller`. The operator, guard, parser and retimer hashes
matched the [offline fixture](#current-robo-house-gateway-preflight).
The source and selected files predated the service process.

The controller's calibration loader assigns the model and safety files
from the selected manifest before constructing the operator. The selected
safety file differs from the offline default in `rest_tip_m` only. It
requires collision checking. The backend reapplies a centerline crossing
limit and constructs the bimanual guard with forward kinematics and the
collision callback. The model loader enables contact on group 0 geometry.

| Selected file | Verified SHA-256 |
| --- | --- |
| Safety | `172afc8a82d2b04fb03404e20ae5342a9272bdaae520b77e7caaa1e0c57bd965` |
| Scene | `42d5f5b0213513e4bbda4645d4af513147ed492834fdb82ef5658ca3f05de18f` |
| Robot model | `22ed2648615c1e2fa8dfb0428e1b62d75a7a363374d6ce4b7bafe09ed5987edf` |

All three hashes matched the manifest and the
[pinned BluPe workspace](https://github.com/andlyu/blupe-remote-bots/blob/5d8e056c47ea837a78dd8b9f6e05f08847b48e18/codex-runner/src/remote_yam/controller_workspace.py).
The manifest, live status and live calibration agreed on joint calibration
`93c4db966dca49dbb831a2215f4dfc5fb83bf82eabfe99b3035a027aa7fc9275`.
Live status showed 0.62 m base spacing, 0.30 m centerline crossing and
idle mode. The model locates the arms at Y = ±0.31 m. The
[runner](https://github.com/andlyu/blupe-remote-bots/blob/5d8e056c47ea837a78dd8b9f6e05f08847b48e18/codex-runner/src/remote_yam/roboharness_control.py)
intersects its workspace with the profile, keeping a 30 mm lower bound on
tool-center height. The operator's wider reported limits do not change it.

These checks establish the selected files and startup path. Neither status
nor calibration reported the active safety digest. Runtime collision
rejection, the physical base spacing and camera accuracy remain open. No
controller changes, robot commands or test packets were sent to the station.

### Home feedback and Run availability

The [setup lease](#normal-queue-admission-and-home) delivered Home and
station safety separately. The [offline test](../tests/test_control_contract.py)
`test_leased_home_requires_independent_station_safety_before_gap_dispatch`
reproduces that event shape with synthetic feedback. It runs the pinned
`RunnerController` through GaP and the canonical serializer with an HTTP
transport spy. A matched lease and fresh safe station report yielded one
validated gripper packet at the spy, retaining the original Home timestamp.
Missing safety, a station observation older than Home, emergency stop,
reported contact and a changed lease each yielded zero packets.

The command `bash tools/run.sh -m unittest discover -s tests -v` passed
65 tests locally in 14.461 s on December 13, 2026. The new test changes
no production code. The fixture made no connection to the robot.

At 17:56:55 UTC, Chromium activated the visible **Run** button by mouse at
1360 × 820 and touch at 390 × 844. Both opened a dialog with an enabled
**Run Graph-as-Policy** button. Only anonymous session creation was allowed
as a POST. The [previous camera run](#public-camera-only-run) covers final
submission. A separate HTTPS check at 17:57 UTC verified `no-store` on the
page and scripts, exact GaP script and stylesheet bytes, and the public
stopped result. Tabs left open before the release need to reload.

At 17:53:52 UTC the live scene check found the pen and keyboard. Both
arms' projections put the pen top at approximately 14.6 mm and the lowest
shared vertical pad reach at 20.5 mm. These are provisional camera and
model estimates. No physical grasp, placement, or replay was verified.

## Tabletop marker reach and route checks

The researcher asked to resolve the [stopped tabletop run](https://graph-as-policy.54.209.185.15.sslip.io/api/marker-runs/ea97ffae0ad54272ba134bea80d244f1).
Its camera estimate put the top of the marker 12.913 mm above the left arm
base origin. The pinned runner admits tool centers at least 30 mm above that
origin. Its nominal linear 4310 pad faces extend about 9.498 mm along the
approach axis. A vertical grasp therefore leaves a gap of 20.502 − 12.913 =
7.589 mm even at the lower bound. The right arm's pickup center also exceeds
its horizontal workspace. A separate depth sample in 16 bands along the
marker found a maximum height of 16.4 mm within the sampled strip.

Tilting alone cannot establish a viable grasp in the linked frame. For a
pair of contact points, one on each opposing pad, the largest possible
distance of their midpoint from the tool origin is 15.731 mm. This upper
bound uses all pairs of corners of the pinned pad boxes at both ends of the
linear opening. The midpoint norm is convex in both contact positions and
opening. Even the most favorable rotation leaves one contact at least
14.269 mm above the base origin. This nominal geometric check does not
establish live contact geometry or the accuracy of the depth transform.

The [route regression](../tests/test_control_contract.py) exercises the
published v3 graph bound to synthetic setup data. The earlier adapter failed
the test for an unreachable keyboard center because the first gripper
command was allowed before checking the later path. The new check rejects
an out-of-range pickup, unreachable approach, release or withdrawal, an
overhanging release, insufficient hand clearance and a misaligned roll
before sending a packet. Stop during planning restores the measured model
pose. No runner bounds or feedback requirements changed.

With the synthetic marker center raised by 35 mm, a near-edge release with a
reviewed roll fixture reached the end of the actual graph. The test used
synthetic detections, fractional Home feedback and a transport spy. It
checked the pinned packet serializer, the idle arm, the gripper sequence
and the post-withdrawal outcome step. This is an offline test. Those setup
values were never installed on the station.

On December 13, 2026, [revision 3f6c8d6](https://github.com/andlyu/blupe-graph-as-policy/commit/3f6c8d6e67985673971eacc0832f0aeccc977148)
passed all 69 tests locally in 15.583 s and in
[GitHub Actions](https://github.com/andlyu/blupe-graph-as-policy/actions/runs/49149319991).
The test command was `bash tools/run.sh -m unittest discover -s tests -v`.
GaP, BluPe and Open Robot Skills remained at the [published pins](../README.md#run-the-offline-contract-check).

The deployment gate used an isolated service with no network. Its first
pass failed one of 69 tests in 140.021 s under host memory pressure. At
a synthetic left-arm translation just inside 0.10 m, the measured-state
validator rejected stale fixture feedback before dispatch. The release
was withheld. No robot command timed out or was retried.

After memory pressure subsided, the same host ran the same 69 tests in
69.540 s with exit status 0. Numerical library threads were limited to one
and allocator arenas to two. The feedback deadline and packet validator
were unchanged. The host recorded log SHA-256
`6be6368c1aca7cd1f2ac81544884ea60108a1e34b0de716e30bd37494f20b060`.
At 18:55 UTC the GaP service switched to the tested revision with
`--read-only --camera-runs`. The local health check returned HTTP 200.

At 18:55:34 UTC the [public browser run](https://graph-as-policy.54.209.185.15.sslip.io/api/marker-runs/531ec70c98764fbda7aa75a0313c06cb)
returned HTTP 200. The browser observed the waiting state, a successful
capture and a stop at the setup node. Run was enabled and in view at
1360 × 900 and 390 × 844. An independent logged-out browser session
retrieved the identical numeric receipt. The graph ran for 2.246 s.
This is camera processing time. Physical motion and replay timings remain open.

The new pickup center differed from the earlier one by about 206 mm in
the horizontal plane. Both arms now covered both centers horizontally.
The marker top measured 18.507 mm, leaving 1.994 mm of vertical shortfall
before even reaching the top. The estimated center was 10.820 mm, below
the 14.269 mm theoretical minimum midpoint for two opposing contacts.
These are different scenes. Neither the height difference nor the
detector's bounding box establishes a measured contact margin. The camera
calibration still reports `experimental_requires_fresh_validation`.
The site did not join the queue, move an arm, record footage or verify
a placement. Physical use requires independently checked calibration,
a reachable, reviewed grasp and route, and the existing station safety checks.

## Replay admission and camera gap recovery

On December 13, 2026, regression tests against `b7ca272` exposed two issues.
With physical transport replaced by a spy, a full replay directory, an
unwritable location and an unavailable encoder each produced a successful
launch response. After a capture with no camera frames, the recovery path
could publish the placeholder images as a playable episode.

[Revision efe8bd4](https://github.com/andlyu/blupe-graph-as-policy/commit/efe8bd46f87372195e2416c5b9c56f81d7eb4963)
checks replay storage and produces a disposable MP4 through the native
BluPe streaming encoder before queue entry. The check uses a generated
image in temporary storage. All three failures now return HTTP 503 before
any camera request, admission call or recording. The read-only camera mode
does not run the encoder check. A successful probe cannot guarantee
continuous storage, encoder or camera availability during a physical run.

The [new tests](../tests/test_playground.py) exercise the actual capture
loop with synthetic timestamps and generated color frames. They confirm
that recovery rejects a gap-only job and rejects invalid capture timestamps.
For both a normal encode and an interrupted publication, the tests
retrieved the clip by episode and model via the history routes, checked
runner attribution and the partial flag, verified the content digest and
a 512-byte HTTP range, and decoded the first and last colors with FFmpeg.
The browser status hook separately displayed capture, encoding, availability,
gaps and failure on fixture events. Camera-only mode hid that status.

The pinned engine, runner, controller limits, workflow and station remain
unchanged. The local suite passed 73 tests in 16.388 s. The
[CI check](https://github.com/andlyu/blupe-graph-as-policy/actions/runs/49150730260)
also passed. The release gate runs
`bash tools/run.sh -m unittest discover -s tests -v` without a network and
requires the full test count with no skipped tests.

The site host ran all 73 tests in 60.084 s with FFmpeg 6.1.1 and libx264.
The isolated service exited with status 0 and logged SHA-256
`b1eecaa06c726d5a11b64f8c663cb4936b348c6646380e665fe07bb59fb475c7`.
The site switched to the tested revision at 19:05 UTC. The loopback
health check returned HTTP 200. At 19:06 UTC a clean browser matched the
public script bytes, confirmed the camera-only notice and hidden recorder
status, and submitted only anonymous session creation and **Check pen and
keyboard**. The scene check returned HTTP 200. Both objects were detected.
Estimated marker top height was 18.4 mm against 20.5 mm nominal vertical
pad reach. The station calibration was still provisional.

This deployment retains both `--read-only` and `--camera-runs`. No identity,
queue request, motion, robot recording, physical replay or placement
verification occurred in this check. No generated test clip was published.

## Full marker workflow through the leased controller

On December 13, 2026, the [control test](../tests/test_control_contract.py)
`test_marker_route_checked_from_home_through_withdrawal_before_first_packet`
ran the bound marker fixture through the pinned BluPe `RunnerController`.
The test supplied synthetic queue, admission and Home events. Station
safety arrived separately from the lease observation, matching the shape
seen in the [Robo-house setup lease](#normal-queue-admission-and-home).
The real GaP executor and runner handled feedback reconciliation, packet
generation, serialization, progress, settled observations and completions.
The HTTP transport was a spy. All observations, detections, measured
positions and gateway events in this test were fixtures.

For the raised example the local test observed 14 packets and 203 waypoints
through the verified placement and normal policy completion request.
The controller did not proceed on a final observation alone. It required a
matching trajectory completion. A changed lease following the first packet
ended the graph before the second packet. The tabletop, clearance and
unreachable path cases produced zero outgoing commands. The complete local
suite passed 73 tests in 16.900 s with
`bash tools/run.sh -m unittest discover -s tests -v`.

At 19:31 UTC the anonymous **Check pen and keyboard** action measured a
marker top of 19.0 mm and a center of 9.2 mm in both bases. The nominal
vertical pad floor remained 20.5 mm. Both centers were in horizontal range.
The station reported a provisional camera transform. At 19:32 UTC the
normal Robo-house queue reported connected hardware, ready for admission,
with no queued entries. Idle mode was disabled. This inspection used no
queue entry, identity submission, arm command or physical recording.
At that time the website remained on the previously verified camera-only release.

## Bounded pitch for lower markers

The [December 13 release](https://github.com/andlyu/blupe-graph-as-policy/commit/ea288add44e795608c37b19a83a8f9c929a0d6f9)
adds a signed wrist pitch search to the overhead keyboard task. The
marker workflow digest and the GaP and BluPe pins at the top of this report
are unchanged. The reviewed setup digest covers the pitch direction,
limit, upper bound on pickup surface height and release roll. Existing
setups retain their previous orientation. The public camera graph has
no such binding and cannot send motion.

The geometry check uses the two nominal pad boxes from the pinned
linear_4310 reference. Their midpoint box slides by the mean of the two
jaw translations. The maximum norm occurs at a corner at one of the two
stroke endpoints. With the unchanged 30 mm tool minimum the resulting
optimistic center bound is 14.269 mm for any rotation. Restricting pitch
to 0.5 rad, allowing 0.01 rad initial alignment error and reserving at
least 2 mm for translation error raises this bound to 17.589 mm. Each
actual candidate also reserves the rotational error for the part radius,
checks both slide endpoints, support clearance, keyboard clearance and
the route. Neither number establishes actual contact or clearance. The
overhead center is the midpoint of visible depth extrema.

The initial six pitch cases failed on the previous schema at `1471d99`.
The new tests use synthetic left-arm observations, the full marker graph,
RunnerController, the canonical validator and an isolated transport.
Forward kinematics of the serialized closing waypoint produced these
heights relative to the arm base.

| Synthetic center | Selected pitch | Tool height | Left and right pad lower edges |
| --- | --- | --- | --- |
| 20.4 mm | −0.26 rad | 30.401 mm | 17.975 and 18.021 mm |
| 19.0 mm | −0.39 rad | 30.201 mm | 16.614 and 16.682 mm |

Both fixtures reached the end of the workflow with the other arm
unchanged. Reversing the first tilt failed release planning. Too little
tilt, a high support, a narrow barrel, axis misalignment, an 11 mm
center and an out-of-range tool target each failed before any packet.
These cases do not establish physical grasp or placement.

`bash tools/run.sh -m unittest discover -s tests -v` passed all 74 tests
locally in 18.233 s (exit 0). [GitHub Actions](https://github.com/andlyu/blupe-graph-as-policy/actions/runs/49155411620)
passed on the same revision.

The isolated host gate passed 74 tests in 119.743 s (exit 0) with the
network disabled. The SHA-256 of the preflight log is
`93b64b54e6831576f9d11284bf87f27fed621d300310308ee00b8aa3a7ef43ad`.
The service reported the expected working directory, HTTP 200 and an
active camera-only session. At 19:51 UTC the anonymous **Check pen and
keyboard** action on the [public playground](https://graph-as-policy.54.209.185.15.sslip.io/)
returned HTTP 200 and showed the same measured gap as the API. Both
arms covered both centers horizontally. In each base the estimated pen
top was 16.3 mm, the center 9.8 mm and the nominal vertical pad floor
20.5 mm. The center was 7.8 mm below even the optimistic pitch search
bound. The calibration status was `experimental_requires_fresh_validation`.
At 19:40 UTC, before deployment, the observed center was 11.0 mm.
A separate fresh longitudinal profile found no green section reaching the
vertical pad floor. The earlier stale frame was discarded.

No robot queue, identity submission, movement or recording occurred.
Physical execution still requires a reachable scene, checked calibration,
a bound setup and verified active collision guard. The physical outcome,
method timing and replay remain unverified.

## Replay simulated marker scenes through the BluPe packet validator

The two verified RoboSimStudio marker placements exercised the saved
GaP graph `c7105357a95dd2dcb6bd4c4bf3f8a25515174502614d73312df2d25b87debeb2`.
The rendered RGB-D was also encoded with BluPe's native JPEG/color and
16-bit depth bundle, then replayed through the production decoder, marker
detector, graph runner, trajectory generator and HTTP serializer. The
BluPe dependency remained at `5d8e056c47ea837a78dd8b9f6e05f08847b48e18`.

On the prior detector, JPEG fringes added underlying surface pixels to
the marker detection. One scene's inferred center moved from 34.70 mm
to 19.03 mm above the arm base. The workspace check rejected all four
fixture runs before handing any packet to the transport. The regression
test reproduced a 17.5 mm height error on a synthetic contour containing
a fringe at a separate height.

The detector now separates arm-frame height layers at 4 mm gaps.
It requires at least 30 samples and 75% of the valid points when the
contour spans multiple layers. Both clean and contaminated frames keep
the existing shape and gripper checks. Mixed heights with no dominant
layer produce a perception error. Joint, workspace, contact and
dispatch limits are unchanged.

The corrected graph verified grasp and placement in all four offline
replays. Across the two starting headings and two encoder fixtures,
the real serializer passed 13–15 trajectory packets with 173–242
waypoints per fixture. Packet capture confirmed exact gripper endpoints,
contiguous cursor IDs, joint pacing and preservation of the right arm.
The camera images were rendered and the settled feedback was synthetic.
All requests terminated in a local transport stub. The correction later
shipped in the [public simulation review release](#public-simulation-review-release).
Physical calibration, result, timing and replay remain open.

Both dynamics trials passed again with the corrected detector. The
[numeric evidence](evidence/robohouse-marker-packet-preflight.json) includes
the simulation settings, the failed and corrected packet replays, and
the local suite result. All 75 tests passed in 20.100 s.

The [public playground](https://graph-as-policy.54.209.185.15.sslip.io/)
returned a fresh read-only scene check at 22:37 UTC. The estimated
physical marker center was 10.8 mm above both bases, 6.8 mm below the
nominal pickup floor for the allowed pitch range. The response retained
the experimental calibration status. This action used zero queue
entries, identity submissions, motion commands and retained images.

## Public simulation review release

December 13, 2026, 22:44 UTC. The
[public playground](https://graph-as-policy.54.209.185.15.sslip.io/) serves
[cfc18c99](https://github.com/andlyu/blupe-graph-as-policy/commit/cfc18c99a406b7c1168a3fae073460e3737e306b)
in camera-only mode. [GitHub Actions](https://github.com/andlyu/blupe-graph-as-policy/actions/runs/49174019773)
and the host's network-isolated preflight passed all 76 tests. The host suite
took 68.655 s. Its log SHA-256 is
`b634c5eeef5df4fe3a04461785d86ebb908ce54677ec3ac7e4b1a8b560f8fadc`.

A logged-out browser followed **Review simulation runs** from the
playground. Both the [0° run](https://graph-as-policy.54.209.185.15.sslip.io/simulation/marker-on-keyboard/nominal)
and the [−16.68° run](https://graph-as-policy.54.209.185.15.sslip.io/simulation/marker-on-keyboard/angled)
rendered with their individual outcome, command count, duration and runner.
All eight WebP frames and the [machine-readable results](https://graph-as-policy.54.209.185.15.sslip.io/simulation/marker-on-keyboard/results.json)
matched the tested source bytes. Desktop and narrow mobile views fit
their viewports. The anonymous session endpoint confirmed camera-only mode.

A subsequent camera-only scene check on that deployment measured the
marker center at 10.49 mm above both arm bases, 7.10 mm below the
17.59 mm nominal pickup floor. The report still lists experimental
calibration. The live check used only an overhead read and retained numeric
results. No physical session or movement was initiated.

## Raised marker fixture margin

The separate 35 mm supports increased the two simulated grasp tool
heights from 32.2–32.7 mm to 42.4–42.5 mm above the arm base. Both
simulator trials verified placement with the same saved graph and
keyboard translation. The 30 mm software tool-height minimum stayed
fixed.

The [staging evidence](evidence/robohouse-marker-staging-evidence.json)
covers nominal camera height and synthetic ±4 mm vertical extrinsic
bias. Each 35 mm condition passed both headings with both encoder
fixtures. The 25 mm scene with −4 mm bias stopped all four replays
before any packet. These are fixture sensitivity checks.

The 35 mm replays passed the parser matching the previously observed
station parser digest and the archived Robo-house swept collision model.
That model required collision checking and approved 165 packets across
5,580 swept samples. The model, selected scene and safety configuration
digests match the archived station profile. The guard implementation is
the archived Kinex snapshot. Active guard binding and physical fixture
clearances remain separate live checks.

## Public raised-fixture review

On December 13, 2026 at 23:00 UTC, the camera-only playground moved to
[2acc92bd](https://github.com/andlyu/blupe-graph-as-policy/commit/2acc92bd676aaeb3c373acafffa88ff34117f641).
[GitHub Actions](https://github.com/andlyu/blupe-graph-as-policy/actions/runs/49175694598)
and the host's isolated preflight both passed all 76 tests. The host suite
took 68.622 s.

The [public review](https://graph-as-policy.54.209.185.15.sslip.io/simulation/marker-on-keyboard)
opens on the nominal 35 mm run. All four views rendered in a logged-out
browser. Their 16 stage frames and both machine-readable results
matched the staged source bytes. The 25 mm review links still work.

The camera-only scene check initially returned HTTP 503. The service log
recorded `NoDepthImage`. One retry returned a fresh overhead estimate at
23:00:50 UTC. It put the marker at 8.89 mm above the arm base, 8.70 mm
below the 17.59 mm nominal pitch floor, with experimental calibration.
The browser and camera checks used zero queue entries or physical motion.
