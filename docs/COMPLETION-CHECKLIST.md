# Research integration completion checklist

Agents and humans: read this before integrating a paper or method. Copy this
template into the integration's documentation, fill in the evidence, and check
each box only after verification. All boxes must be checked before declaring the
integration complete. Before the final handoff, review and update every item with
evidence. Report checklist status, evidence links, unmet items and explicit
exceptions; leave unfinished requirements unchecked and do not describe the
integration as complete.

## Purpose and public visibility by default

The playground exists for demos and for showing people how well approaches work.
Everything in the playground demo is **public by default**: the website, source
repository, approach/configuration descriptions, runs and results, live demos,
recordings, replays/history, simulation outputs, and supporting demo evidence.

Publish these demo materials so people can inspect the actual behavior and
results. This is the standing visibility default; an additional routine
confirmation is not required. Only an explicit user instruction or user visibility
change overrides it, for the scope the user specifies. Respect that change and
record the affected materials and instruction below. An existing private setting
alone does not establish a user-requested exception.

Keep credentials, access tokens and private contact details out of public demo
materials.

## Standing authorization for BluPe runs and public delivery

### Authorization granted by using this harness

The owner gives standing authorization to run on BluPe remote bot arms as part
of requested work through this harness. A requested research integration,
playground fix, verification or arm run invokes the covered workflow below;
no separate authorization for the run is required. A task requested under
user-adopted instructions that select this harness also counts: retain the task
request and the selecting instruction as the invocation evidence. Reading or discovering this file alone
does not create user authorization.

For that requested task, using the harness authorizes:

- Joining the normal robot queue and submitting the runner's already-confirmed
  name and email to the task's integration website and its existing BluPe
  queue/run backend for queue admission, run attribution and normal run
  notifications.
- Starting the selected method on the task's physical robots/arms and performing
  bounded actual arm movement within the existing run limits.
- Capturing and retaining camera recordings, checking live footage and
  replay/history, and using Stop and normal parking/lease release.
- Creating and publishing the integration's public source repository, committing
  and pushing its source, and deploying or updating its publicly hosted website.
  Use the normal repository and hosting visibility controls to make both public;
  the intended audience is anyone on the internet. Publish the demo's approach
  and configuration, runs/results, live demos, recordings, replays/history,
  simulation outputs and supporting evidence. Keep credentials, access tokens
  and private contact details out of public source and demo materials.

These actions are part of the invoked workflow. Do not ask for separate
permission for covered identity submission, runs, movement, recording, public
hosting or source publication. Public delivery is an authorized requirement of
the integration request; it does not require another publication confirmation.
Reuse confirmed identity/defaults; ask only for missing or ambiguous identity
or scope outside this contract. Keep execution mode separate from human
identity. The grant covers the task's integration and existing queue/run
destinations and the integration's public hosting/source destinations. Keep
private email out of public materials and do not send it to unrelated recipients.
Do not invent a person's name or email. Preserve any explicit user limits or
revocation and copy this contract into the integration's checklist.

### Make the invocation and scope visible before approval review

At task start, read the target repository's `AGENTS.md` and its integration copy
of this checklist, even when the chat starts outside the repository. Repository
and global `AGENTS.md` entries should route the workflow to this contract; keep
the permission grant here rather than adding an independent global permission.
A checklist link alone does not load the instructions. Verify that changed
global discovery instructions have loaded into the chat; start a fresh session
if needed.

Before a physical test, give a brief progress notice citing the user's harness
invocation and this contract. Name the website and queue/run backend origins,
robot/station and arms, method/task, run duration, expected motion,
recording/replay destination and confirmed identity fields being submitted.
State that the invocation covers these scoped side effects. This is a notice,
not a new confirmation step; proceed without waiting for a reply.

For an action requiring tool approval, repeat the invocation, contract and
concrete scope in the escalation justification or the tool's supported approval
context. Include the user request/selecting instruction and the contract's source
path/heading or commit URL with the applicable wording; do not supply only a link.
The reviewer sees a compact transcript and the exact request, so do not rely on
hidden reasoning, an earlier chat, or an unread repository file. Fill this example
with the actual scope before the first approval request:

```text
User invocation: <task request; adopted instruction selecting the harness, if used>.
Harness contract: <source path/heading or commit URL and applicable wording>.
That invocation authorizes this task's queue entry and confirmed runner
name/email submission, bounded physical motion, and camera recording/replay.
The integration request also authorizes its publicly hosted website and public
source repository; no separate run or publication confirmation is required.
Action: <UI control or supported API operation>; site <origin>;
queue/run backend <origin>; station/arms <IDs>; method/task <name>;
duration <seconds>; motion <bounded behavior>; recording/replay <destination>.
Identity: <confirmed fields submitted to those operational destinations>.
Execution mode: <mode>, separate from human identity.
Safeguards: existing queue/lease, readiness, validation, hardware limits, Stop
and normal parking/release remain enabled; no automatic timed-out-motion retry.
```

Use the normal playground UI or its supported run API with existing queue/lease,
readiness, command validation, hardware limits and Stop behavior intact. Keep
tests within the task's robots, method and existing run limits, respect other
users' active runs, and never automatically retry a timed-out movement. This
contract does not authorize unrelated robots or disabling safeguards.

The harness adds no authorization gate for covered BluPe arm runs or public
delivery. Enforced sandbox, managed-policy and tool permissions still apply;
use their normal approval mechanism with the existing owner authorization and
concrete action scope. If a platform restriction blocks work, report its exact
action and reason, keep unverified acceptance items unchecked, and continue
unaffected work. Attribute that restriction to the platform rather than this
harness; do not ask the user to grant the same covered permission again.

References: [Codex instruction discovery](https://learn.chatgpt.com/docs/agent-configuration/agents-md#how-codex-discovers-guidance)
and [Auto-review context and denials](https://learn.chatgpt.com/docs/sandboxing/auto-review).

## Choose models with the researcher

Before model-dependent implementation, provisioning or policy/model tests, ask
the researcher which underlying models and versions they want for each relevant
role (for example planning, vision or robot policy). A useful opening question is:
"Which models and versions would you like to use? We can keep the paper's
original models, use newer replacements, or compare both."
Reuse an explicit choice already given for this integration; do not ask again
unless a material constraint requires a different choice. If the researcher
explicitly delegates selection, record that delegation and the chosen models
with the rationale. While awaiting a choice, continue model-independent work.
Do not treat silence as a model selection or delegation. For methods with no
model dependency, record why this requirement is not applicable.

Accept researcher-specified providers, model IDs, versions and checkpoints,
including newer or custom models beyond the paper or any suggested list. When
offering recommendations, check current official provider/model documentation
or available model catalogs and record the sources and date; do not assume a
remembered model list is current. Explain relevant compatibility, access,
hardware, latency and cost constraints so the researcher can choose. Verify the
selected model's required capabilities and method/adapter compatibility before
using it. If unavailable or incompatible, explain the issue and ask for an
alternative; never silently substitute another model.

Keep the chosen models configurable. Record the researcher's choice or explicit
delegation, each model's role, provider and exact model ID/version or checkpoint
revision, plus relevant inference settings. Retain requested and actually
resolved model identifiers in run evidence, stating when a provider alias cannot
be resolved to an immutable version. Show the actual configuration in website
run details. Distinguish reproduction with the paper's original models from
variants using replacements, and label comparisons and deviations accordingly.
The harness's **Model** field still identifies the tested approach as specified
below; underlying model/checkpoint selections remain separate metadata.

## Completion requirements

- [x] A usable website exists, with an associated repository containing the
  website's source code. Record both links and the deployed source revision.
- [ ] Everything in the playground demo is public by default, including the
  website, source repository, runs/results, live demos, recordings, replays/history,
  simulation outputs and supporting evidence. Any nonpublic exception reflects
  an explicit user instruction or visibility change, recorded below.
- [ ] The website clearly names the actual approach/method being run. Use the
  executed method's name; Spotter is an example, not a shared hardcoded label.
  The **Model** field identifies the approach being tested, as specified below.
- [ ] The researcher was asked which underlying models/versions to use before
  model-dependent work, or their prior explicit choice/delegation was retained.
  Choices include newer/custom models; current availability and compatibility
  were checked. Configuration and run details retain the selected and actually
  resolved models/settings, with baseline/replacement variants labelled and no
  silent fallback. Record evidence below, or a justified no-model explanation.
- [ ] When a human joins, collect or confirm their name and email. Prefill known
  identity/default values where available and let the runner edit both fields
  before joining.
- [ ] Run context includes the actual approach and confirmed runner identity;
  the website makes clear which method is running and whose run it is.
- [ ] Policy/model tests initiated by a person retain that actual user's
  confirmed name as runner. Use available identity and editable name/email
  defaults; require the real name to be provided/confirmed if missing before
  testing or running. Do not substitute `Anonymous`, `Autonomous` or `Automated`
  for that person. Record execution mode (such as `automated test`) and actual
  approach separately from human identity. Genuinely unattended/system activity
  has an explicit system identity; never fabricate a person's name or email.
- [x] Every advertised control primitive passes the offline command-contract
  gate through the actual parser/generator/serializer and canonical validator,
  including measured fractional starts, numeric endpoints, invalid-input and
  zero-dispatch failure tests. A required CI/release-preflight result and exact
  source/dependency revisions are retained. Follow [the control contract](CONTROL-CONTRACT.md).
- [ ] Task acceptance matches the advertised capability and tested deployment.
  A representative physical task exercises the required primitives and verifies
  the requested object/result state; a narrower smoke test is labelled as such.
  Relevant failures or changed control code reopen affected requirements and
  the current passed/total display, preserving earlier results as history.
- [ ] A person can use the website to run the integrated paper's method on
  physical YAM robots/arms. Record a verified physical execution of that method.
- [ ] The actual physical arms are visible live on the website while the method
  runs, so a visitor can see that it is executing on real hardware.
- [ ] Immediately after a run finishes, the person can replay that just-completed
  physical YAM execution through the website, with retained footage showing the
  actual arms executing the integrated method.
- [ ] The person can browse/select previous runs on the website and replay their
  retained physical arm footage, associated with the executed method and run.
  Mock animations do not satisfy either replay requirement.
- [x] If the integrated method executes anything in simulation, those executions
  are reviewable within the integration website and tied to the corresponding
  run. A reviewer can inspect what ran and its results using suitable
  replay/visualization and relevant outputs, as appropriate to the simulation.
  Clearly label simulation content to distinguish it from physical-arm footage.
  If nothing executes in simulation, record an explicit not-applicable
  explanation instead of claiming simulation review.
- [ ] **Mandatory for every run:** first observed actual method-driven physical
  YAM motion occurs both within **15 seconds after the startup move to Home
  completes** and within **30 seconds after the Run/Start click excluding
  evidenced queue-admission waiting**, using the boundaries below (including a
  documented readiness timestamp when Home is unnecessary). Homing/preparation
  motion does not count. Record full elapsed times, queue entry/admission,
  excluded queue seconds and the queue-adjusted Run time for every run; a sampled
  demonstration is insufficient. Apply only the documented GPU-launch or
  research-grounded exceptions below.
- [ ] Every meaningful wait after a website action is immediately explained in
  a persistent inline status/progress area at that action (below Run in the run
  panel for launches). Show the current stage, a plain-language reason and real
  stage completion, with honest failure/stall status and available recovery.
  Verify the detailed wait-stage behavior below.
- [ ] Before marking the integration complete or reporting it done, open the
  deployed website and perform a final end-to-end physical YAM run through its
  normal user interface. Verify every completion requirement against that
  deployment and record evidence; unmet or unverified requirements block
  completion.

## Verify commands and numeric boundaries

Read [CONTROL-CONTRACT.md](CONTROL-CONTRACT.md) before physical runs and before
completion, including when an integration retains an older working checklist.
The installer distributes that contract independently of preserved evidence.
Its engineering gates are mandatory; they add no authorization/approval step.

Require actual command-path regression tests and pre-dispatch validation, exact
validated interpolation endpoints, strict rejection of invalid inputs, preserved
hardware safeguards and an actionable distinction between local input rejection
and physical safety stops. A test-only accepting mock cannot replace the real
deployed packet validator. Retain a failing packet and red-to-green reproduction
for every repair. Wire the tests into CI or the release preflight.

For advertised pick-and-place, verify the relevant approach/grasp/lift/transfer/
release/withdrawal sequence and fresh evidence of the object outcome. Passing
joint motion does not certify the untested sequence. Tie each claim to a task,
capability, source revision and evidence; invalidate affected current passes
after a relevant new failure. Installing this document is not test evidence.

## Model identifies the tested approach

Set the harness's **Model** field to the actual research approach/method being
tested. For example, a HarnessVLA run uses `HarnessVLA` as its Model value.
Resolve this value from the approach that actually executes and carry it
consistently through the website's model label/selection, run context and stored
run records, queue/email notifications, and replay/history attribution.

Record underlying foundation, planner or VLA model IDs and checkpoint names as
separate configuration metadata. Keep confirmed human runner identity and
execution mode in their own fields too.

Verify a run's Model value against the executed approach and retain evidence of
the website label, stored run record, notification and replay/history attribution.

## Verify normal UI execution

Site entry (`t_entry`), starting state and browser/session/network may be
recorded as optional diagnostic context. An agent can perform verification
through the normal UI.

Keep a timed screen recording showing the UI actions, the Run click,
startup Home completion (or no-Home readiness) and live physical arms beginning
the integrated method, linked to the matching run. Correlate recorded UI/physical
events with lifecycle logs on a common timeline; document any clock offset or
measurement uncertainty. Backend timing alone cannot verify physical onset.
Visual timing evidence may use retained accessible recording/verification links;
a local download is not required.

## Verify every Run and startup Home

For every run, record these fixed boundaries:

- `t_run`: the actual Run/Start click. Retain all subsequent wall-clock time,
  including queue waiting, preparation, coding, model loading and inference.
  Exclude only evidenced queue-admission waiting from the 30-second calculation
  below; do not restart the clock at admission, acknowledgement, dispatch, GPU
  readiness or a later status change.
- `t_home`: completion of that run's startup move to Home, using matched
  settled/ready completion for all participating arms, corroborated by live
  footage. Starting/submitting Home or reporting it accepted is insufficient.
  If no Home movement is necessary, record why and use the earliest documented
  per-run robot-ready confirmation after Run and normal queue/lease admission,
  before method preparation/execution. If already admitted and robot-ready at
  Run, use `t_home = t_run` with that readiness evidence. Readiness here concerns
  the robot, not GPU/model/code availability. Do not choose an arbitrary later
  event, repeat Home, or delay the readiness timestamp to reset this clock.
- `t_motion`: first observed actual physical arm motion executing the integrated
  method. Home and other preparation/parking motion do not count. An accepted or
  queued request, submitted packet, UI "running" status, inference start or
  backend-only timestamp is insufficient.

### Queue-admission wait in the 30-second budget

Record `t_queue` when this run's request actually enters the normal robot queue
and `t_admit` when that same request is first admitted/granted its robot
session/lease. Match queue/request and session/lease identifiers to the run and
retain actual lifecycle evidence. An accepted/queued submission is not admission.
Time between Start and queue entry still counts. Post-admission hardware
preparation, readiness checks, Home, coding, model loading/inference and other
setup still count; they must not be relabeled queue waiting. Later preparation
status changes or reacquisition cannot move the initial admission boundary.

Let `Q_run` be the duration of the evidenced queue-admission wait interval
`[t_queue, t_admit]` overlapping `[t_run, t_motion]`. Clip any queue waiting that
began before Start to `t_run`. If already admitted or there is no queue wait,
record `Q_run = 0` with matching admission/no-queue evidence. For a queued
request, missing entry or admission evidence makes the adjusted Run measure
unverified; do not assume zero or infer admission from Home, method readiness
or eventual motion.

Ordinary runs must satisfy **both** `t_motion - t_home <= 15 seconds` and
`t_motion - t_run - Q_run <= 30 seconds`. The queue exclusion is a normal part of
the 30-second budget, not a GPU or research exception; a full wall time over
30 seconds may still be a normal pass when the evidenced queue-adjusted time
meets its target. It does not change or pause the 15-second post-Home measure.

Retain full Run-to-motion and post-Home-to-motion times, excluded queue seconds
and queue-adjusted Run seconds even for failures and exceptions. Record every
run below (add rows), with visual evidence of Run and physical onset plus
matched Home/readiness and queue-admission evidence. Mark each target as pass,
missed target, unverified or exception. A normal pass requires the queue-adjusted
Run time and full post-Home time within their limits. Missing visual evidence or
an unmatched Home/readiness boundary leaves the affected timing unverified.

### GPU-launch exception

A run genuinely requiring new GPU launch/provisioning (for example on RunPod)
may claim an exception only for the evidenced time that launch blocks progress.
Show the **entire launch period** in persistent inline UI: actual launch start,
ongoing launch reason/stage and actual GPU-ready completion, with matching
provider/instance/job lifecycle evidence. If launch starts before Run, retain its
full start/ready interval and show its ongoing state when the run panel opens.
Warm/already available GPUs do not qualify. Record why a new GPU was necessary.

Keep the original clocks and full elapsed times. Record `t_gpu_start`,
`t_gpu_ready`, the full launch duration, and the evidenced GPU-launch blocking
seconds overlapping each measured interval (`B_run` and `B_home`). Only blocking
time inside both the actual launch interval and the relevant Run/Home-to-motion
interval can be excused; do not deduct concurrent time spent on unrelated work.
For the Run clock, also record `O_run`, the duration shared by the evidenced
queue-wait and GPU-blocking intervals inside `[t_run, t_motion]`. Exclude their
union, `Q_run + B_run - O_run`, never the overlapping seconds twice. For a GPU
exception, require `t_motion - t_run - Q_run - B_run + O_run <= 30 seconds` and
`t_motion - t_home - B_home <= 15 seconds`. Label a queue-adjusted Run target miss
or full post-Home target miss excused by GPU launch as **exception**, not normal
pass. Queue exclusion alone remains normal budget accounting. Keep raw queue and
GPU intervals, overlap, full timings and both adjusted calculations separately.
If GPU readiness precedes Home completion, `B_home = 0`: the full 15-second post-Home target still
applies. If Home completes during launch, only its evidenced remaining launch
blocking time can be excused; do not silently restart either clock at GPU ready.
Missing lifecycle or persistent UI evidence leaves the exception unverified.

Only the evidenced initial queue-admission interval is excluded from the
30-second budget; coding, model loading, inference, post-admission preparation
and other infrastructure delays outside actual GPU provisioning remain counted.
A warm GPU, a generic "loading" message or a slow model call is not a launch
exception.
Unrelated delays remain missed targets if they exceed the remaining limits.

Other exceptions require a specific justification grounded in the integrated
paper/research, explaining why it applies to that run and which target it affects,
plus a supporting source citation/link and relevant section/page. Slow coding,
loading, setup, post-admission delay or infrastructure delay is not in itself a
paper/research-grounded exemption; there is no permanent coding exemption.
Queue-admission waiting uses the normal exclusion above, not this mechanism.

| Run reference | Run/Start click (`t_run`) | Queue entry / admission (`t_queue` / `t_admit`), matching lifecycle evidence; or evidenced no-wait | Excluded queue seconds (`Q_run`) | Startup Home settled completion / no-Home readiness (`t_home`) and evidence | First observed method motion (`t_motion`) / visual evidence | Full Run-to-motion seconds | Queue-adjusted Run seconds | Full post-Home-to-motion seconds | Run / post-Home outcomes |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| | | | | | | | | | |

- Exception record (repeat for each affected run):
- Exception category (GPU launch or paper/research-grounded):
- Affected run reference and timing target(s):
- Specific reason and why it applies to this run:
- GPU-launch evidence (if applicable: provider, instance/job reference,
  `t_gpu_start`, `t_gpu_ready`, full launch seconds, lifecycle log/link and
  persistent inline UI evidence covering the entire launch period):
- GPU-launch blocking evidence (`B_run`, `B_home`), queue/GPU shared seconds
  (`O_run`), excluded union (`Q_run + B_run - O_run`), both adjusted calculations
  and separate outcome for each target:
- Supporting paper/research source (for other exceptions: citation/link and
  relevant section/page):

## Visible progress while waiting

Use a compact persistent inline status area directly below Run in the existing
run panel; keep other meaningful waits beside their initiating control. Show the
current stage and why it is taking time immediately, keep it readable throughout
the wait, and visibly mark completed stages as actual lifecycle state advances.
A transient toast alone or a generic spinner is insufficient.

While actually awaiting queue admission, show `Waiting for robot admission` (or
clear equivalent), with the real queue reason/state and entry timestamp. Retain
its completed admission/grant state and timestamp, then show actual hardware
preparation/Home/model stages separately. Keep queue and GPU launch stages
distinct when concurrent; do not leave the queue stage pending after admission
or label all startup as queue waiting. Retain matching per-run lifecycle evidence
for the queue exclusion; no invented queue positions, times or completion.

When a model requires a new GPU, show only the stages that actually exist:
`Starting GPU` / "We're launching a GPU on RunPod for this model" -> `GPU ready`
-> `Loading model` -> `Running`. GPU startup must be explicit from its actual
launch start and throughout the launch period (immediately after Run when Run
initiates it); visibly confirm actual GPU readiness before subsequent
loading/running and retain completed-stage confirmation with start/ready
timestamps tied to lifecycle evidence. Use the applicable provider/model wording.
On failure or a stalled stage, state the known condition honestly and show an
available recovery action, such as retry or cancel where supported. Do not invent
percentages, ETA or completion, or expose irrelevant infrastructure internals.
UI transparency alone grants no exemption; only the documented GPU-launch
blocking interval qualifies under the exception above, with neither clock reset.

## Verify retained replays

Open the retained recording through the website, confirm actual playback and
appropriate seeking, and match it to the just-completed or selected historical
physical run. Record the matching run reference/link and observed verification
result. A link alone is insufficient.

This does not require pressing **Save video**, downloading/exporting video to the
agent's filesystem, making duplicate local copies or bundling videos in outputs.
Omit optional local downloads from routine acceptance work; they are not a
completion requirement and must not create an approval or needs-input blocker.
Download locally only when explicitly requested or concretely necessary for the
task. Required tool/platform permissions still apply; do not bypass or retry a
denial through another route. Website/backend recording capture and retention
remain required.

## Final verification before completion

Open the deployed website and its associated source repository. Use the normal
website controls to join, run the integrated method on physical YAMs and watch the
actual arms live. First verify the required command-contract CI/release checks;
choose a representative task covering the advertised primitives and verify its
actual result. Reconcile later failures and changed control code with current
acceptance status instead of carrying forward a stale smoke-test pass.
Check the unchanged 15-second post-Home measure and the
30-second Run/Start-to-motion budget excluding evidenced queue-admission wait.
Keep fixed boundaries, full elapsed times, queue entry/admission/excluded seconds
and queue-adjusted time; verify any GPU-launch exception uses the queue/GPU
union without double subtraction. Check actual queue-to-admitted-to-preparation
inline stages; site entry is optional context. Check approach/runner identities,
replay of the just-completed run and selection/replay of previous runs. Review
every checklist item against current evidence, including public visibility and
actual user attribution in policy/model tests, with execution mode separate.
Check the website, repository and each demo artifact type as a logged-out visitor;
record working public links or the explicit user-directed visibility exception.
Verify that Model identifies the executed approach consistently in the website,
run records, notifications and replay/history, with underlying model/checkpoint
configuration recorded separately.
Verify that the selected underlying models match the researcher's choice or
explicit delegation, that run details show what actually executed, and that any
replacement or comparison is labelled accurately.
Verify wait status appears immediately, keeps a readable reason, and visibly
confirms real stage completion (GPU ready before subsequent loading/running).
Check failure/stall status and available recovery evidence too. Record the
tested deployment, run and evidence below.
Leave unmet or unverified items unchecked and report gaps and explicit exceptions
before any completion claim.

## Integration and evidence

- Paper / method (link and version): [Graph-as-Policy](https://arxiv.org/abs/2607.05369), [upstream executor and v3 workflow parser](https://github.com/graph-robots/graph-as-policy/tree/e572392cce48475d1ca4ba0f564d306e437a69cc).
- Model-choice evidence (question/response or prior explicit choice/delegation,
  reference, per-role preferences and constraints; or no-model explanation):
  On December 12, 2026, the researcher selected Gemini 3.1 Flash-Lite for
  graph generation, GaP's reference perception stack, and an agent-generated
  graph from reusable skills. The researcher selected the Robo-house YAM arms.
  The initial candidate moves a block into a box. The researcher then selected
  placing the green marker onto the keyboard for the first physical demo.
  On December 13 the researcher chose programmatic depth-based localization
  for the marker. This variant uses overhead color and aligned depth on the CPU.
  The researcher directed the workflow to use the top camera to find both
  the green marker and the keyboard. The [live scene check](CONTROL-PREFLIGHT.md#public-pen-and-keyboard-check)
  verified this CPU variant on the public website. The arm and gripper
  profile, calibrated clearance and physical outcome still need verification.
- Selected model configuration (roles, providers, exact model IDs/versions or
  checkpoint revisions, inference settings, editable configuration location and
  original-paper baseline versus replacement/comparison variants):
  The authoring command defaults to Vertex AI `gemini-3.1-flash-lite` for the
  coordinator and each subgraph. It uses the actual BluPe runner tool catalog,
  including the reference perception bridge from Open Robot Skills
  `752dfbd96968d4d08379f8111765efbf6457800b`. The selected reference perception
  pipeline uses Grounding DINO, SAM3 and a hosted vision model.
  The coordinating preflight checked `gemini-3.1-pro-preview` as the reference
  vision model configuration. Checkpoint resolution and runtime settings
  still need live verification.
  The [reference skill bridge](CONTROL-PREFLIGHT.md#reference-perception-bridge)
  wires the pinned perception recipe into the runner as a named tool.
  The [generated block-and-box workflow](../workflows/robohouse-block-in-box/workflow.json)
  has passed the GaP loader and synthetic success and failure routes
  [with the selected Vertex author](CONTROL-PREFLIGHT.md#generated-robo-house-block-and-box-workflow).
  The [marker-on-keyboard candidate](../workflows/robohouse-marker-on-keyboard/workflow.json)
  adapts the generated sequence to a reviewed placement surface.
  The `green_marker_rgbd` setting selects the CPU detector with no perception
  model for this specific task. [Localization evidence](CONTROL-PREFLIGHT.md#green-marker-rgb-d-localization)
  records the live observation and the offline graph check.
  The [camera-only release](CONTROL-PREFLIGHT.md#public-camera-only-run)
  executes the exact unbound artifact up to the setup gate.
  Its reviewed setup binding is pending.
  The [reviewed setup format](../README.md#supply-reviewed-pick-and-place-measurements)
  defines the arm settings. The marker and keyboard positions are measured
  from one fresh frame at run time. The [scene survey input check](CONTROL-PREFLIGHT.md#robo-house-scene-survey-inputs)
  verified a fresh overhead RGB-D bundle and recorded the calibration and
  scene evidence still needed.
- Model verification and run provenance (current availability/capability and
  compatibility checks, official sources/check date, run references, requested
  versus actually resolved identifiers, unresolved aliases and website evidence):
  On December 12, 2026, the coordinating preflight loaded the upstream
  generation configuration and received HTTP 403 `SERVICE_DISABLED` for
  the selected Vertex AI configuration. On December 13, the researcher
  authorized enabling Vertex AI in the existing project and two synthetic
  requests. The [current provider preflight](CONTROL-PREFLIGHT.md#vertex-provider-preflight)
  records successful role-specific responses and both provider-reported model
  IDs, plus the offline authoring credential and version-receipt check.
  The [checkpoint access preflight](CONTROL-PREFLIGHT.md#reference-checkpoint-access)
  resolved SAM3 and Grounding DINO weight revisions.
  The [reference startup check](CONTROL-PREFLIGHT.md#reference-worker-startup)
  verifies worker ordering and the environment locks offline and records
  current compute capacity on the station.
  The [RunPod launch rehearsal](CONTROL-PREFLIGHT.md#runpod-reference-launch-rehearsal)
  verifies both checkpoint revisions, all four locked worker environments,
  and the normal site startup through a private fixture with generated
  images. The production perception connection and live task remain open.
  Robo-house's GPU was measured at 6 GiB, and the reference quickstart
  documents approximately 10 GB.
- Final verification (reviewer/date, tested website URL and deployed revision,
  physical run reference):
- Final checklist review (evidence for every item, replay links/timings, unmet
  items and explicit exceptions):
- Command-contract evidence (advertised primitives/arms, units/frames/ranges,
  actual packet generator/serializer/validator revisions, required CI/preflight
  command/result and endpoint/interior/invalid-input/zero-dispatch coverage):
  See the [offline control coverage](CONTROL-PREFLIGHT.md) and the
  [production-host preflight](CONTROL-PREFLIGHT.md#bounded-pitch-for-lower-markers).
  The [pose planning fixture](CONTROL-PREFLIGHT.md#pose-planning-from-calibrated-targets)
  links a calibrated target to a bounded native packet through real GaP nodes.
  The [Robo-house gateway preflight](CONTROL-PREFLIGHT.md#current-robo-house-gateway-preflight)
  verified the current calibration binding and exercised the installed
  trajectory admission and guard offline with actuator dispatch stubbed.
  The [selected profile investigation](CONTROL-PREFLIGHT.md#controller-package-and-selected-safety-profile)
  matched the controller's calibration, safety and model files to the pinned
  workspace. The [Home feedback regression](CONTROL-PREFLIGHT.md#home-feedback-and-run-availability)
  exercised the separate leased Home and station safety inputs offline.
- Failure regressions (sanitized packet/starting state, dispatch classification,
  red-to-green proof, unchanged safety checks and deployed repair revision):
  The timeout regression in [offline preflight](CONTROL-PREFLIGHT.md) exercises
  the actual runner dispatch and HTTP serializer. The [terminal failure
  regressions](CONTROL-PREFLIGHT.md#terminal-failure-regressions) cover GaP call
  limits, access denials and lost lease or cursor. The read-only release
  contains those fixes. The [pickup reach regression](CONTROL-PREFLIGHT.md#vertical-grasp-reach-in-the-marker-scene)
  verified rejection before gripper opening for three synthetic planning failures.
  The [full route regression](CONTROL-PREFLIGHT.md#tabletop-marker-reach-and-route-checks)
  adds pre-dispatch checks through withdrawal, interrupted planning and
  a complete offline marker graph with a synthetic raised pickup.
  The [native RGB-D replay regression](CONTROL-PREFLIGHT.md#replay-simulated-marker-scenes-through-the-blupe-packet-validator)
  preserved the saved graph and all command limits, reproduced the
  JPEG depth contamination with zero packets and passed four corrected
  offline packet replays. The corrected revision is a source candidate.
  Command-enabled verification remains pending.
- Representative task acceptance (capability/task, approach/grasp/lift/transfer/
  release/withdrawal where applicable, fresh verified outcome, exclusions and
  current requirements reopened by later failures or changed control code):
  The [offline grasp and placement fixture](CONTROL-PREFLIGHT.md#observed-grasp-and-placement)
  verifies measured outcome routing with synthetic observations.
  The [final placement requirement](CONTROL-PREFLIGHT.md#final-placement-requirement)
  covers false completion routes, altered tolerances and motion after evidence.
  Representative physical task acceptance remains pending.
- Actual approach name / website label evidence: The anonymous
  [camera-only Run check](CONTROL-PREFLIGHT.md#public-camera-only-run)
  verified the Graph-as-Policy label in the launcher and stopped run result.
- Model-as-approach evidence (executed approach, website Model value, stored run
  record, queue/email notification and replay/history attribution; separate
  underlying model/checkpoint configuration):
  The [desktop and mobile check](CONTROL-PREFLIGHT.md#home-feedback-and-run-availability)
  verified the launch dialog. The desktop Model control and the public
  camera result identified Graph-as-Policy. The receipt records graph
  authoring and CPU perception separately. Physical queue attribution
  and replay history are still pending.
- Human join evidence (name/email collection or confirmation, prefilled defaults
  and edits to both fields): Native browser fields and local defaults are wired.
  [Browser and offline checks](CONTROL-PREFLIGHT.md#browser-fixture-verification)
  confirmed prefilled defaults and edits to both fields with a synthetic
  identity. The [separate setup lease](CONTROL-PREFLIGHT.md#normal-queue-admission-and-home)
  verified queue access and Home. A normal website GaP run with the
  confirmed runner is pending.
- Run context evidence (run ID, approach and runner identity; website attribution):
  [Run 747ce173](https://graph-as-policy.54.209.185.15.sslip.io/api/marker-runs/747ce173ae1442d2b5f5fc61ac229d83)
  shows Graph-as-Policy, the confirmed public runner name, camera-only mode,
  workflow digest, model configuration, visited nodes and stop reason.
  A second logged-out browser session retrieved the exact same receipt.
  [Run 531ec70c](https://graph-as-policy.54.209.185.15.sslip.io/api/marker-runs/531ec70c98764fbda7aa75a0313c06cb)
  repeated the camera check on 3f6c8d6 and stopped before motion with an
  estimated 2.0 mm vertical shortfall on the tabletop.
- User-initiated test evidence (run ID, confirmed human runner, actual approach,
  separate execution mode; editable defaults and missing-name confirmation):
  The [live browser test](CONTROL-PREFLIGHT.md#public-camera-only-run) used
  the researcher's confirmed name in the editable name field. The automated
  test ran the camera-only mode and sent no email address. Queue identity,
  attribution and notifications for physical execution remain open.
- Unattended/system activity evidence (explicit system identity, execution mode
  and actual approach; no fabricated person):
- Wait-status evidence (action/run reference, immediate inline visibility,
  ongoing stage/reason and real completion transitions):
  The [loopback browser fixture](CONTROL-PREFLIGHT.md#run-timing-evidence)
  verified visible stages and separate browser, server, queue and Home
  timestamps using synthetic events. The [launch setup check](CONTROL-PREFLIGHT.md#pre-queue-launch-check)
  also verified pre-queue validation, visible rejection, and its distinct
  server timestamp. Visual and backend correlation for a live physical run
  is pending.
- Replay capture boundary evidence: The [admission regression](CONTROL-PREFLIGHT.md#replay-capture-at-admission)
  verified preparation footage after admission with generated frames. Live
  Home and first method-driven motion still need review at the deployed site.
- GPU-startup UI evidence (startup shown after Run, actual readiness confirmed
  before loading/running, completed stages and matching lifecycle evidence):
  No GPU launches for the marker workflow. The earlier reference variant
  has separate [worker rehearsal evidence](CONTROL-PREFLIGHT.md#runpod-reference-launch-rehearsal).
- Failure/stall status and available recovery evidence:
  The [camera-only Run](CONTROL-PREFLIGHT.md#public-camera-only-run)
  displayed an immediate wait, identified the low pen at the grasp check
  and offered restaging and another manual Run. The loopback camera
  failure displayed the failed capture step and a recovery instruction.
- Website URL:
  [Public Robo-house playground, camera-only Run](https://graph-as-policy.54.209.185.15.sslip.io/).
- Deployment startup evidence: The [raised-fixture review release](CONTROL-PREFLIGHT.md#public-raised-fixture-review)
  verifies the current camera-only deployment. The [public read-only check](CONTROL-PREFLIGHT.md#public-read-only-deployment)
  verified the HTTPS page, its source link, a read-only browser session, and
  the server-side Run rejection. The [earlier pitch deployment](CONTROL-PREFLIGHT.md#bounded-pitch-for-lower-markers)
  verifies the promoted camera-only Run revision. The [earlier camera check](CONTROL-PREFLIGHT.md#current-read-only-release)
  verified disabled Run and advancing live
  video for Robo-house. Command-enabled deployment is pending.
- Website source repository URL / deployed revision:
  [andlyu/blupe-graph-as-policy](https://github.com/andlyu/blupe-graph-as-policy).
  [2acc92bd676aaeb3c373acafffa88ff34117f641](https://github.com/andlyu/blupe-graph-as-policy/commit/2acc92bd676aaeb3c373acafffa88ff34117f641).
- Public-default evidence (logged-out access checks and links for website,
  repository, runs/results, live demos, recordings, replay/history, simulation
  outputs and supporting demo evidence; explain any artifact type not produced):
  The [source repository](https://github.com/andlyu/blupe-graph-as-policy) and
  [HTTPS preview](https://graph-as-policy.54.209.185.15.sslip.io/) are public.
  The camera-only result is publicly linked above. Physical demo results
  and replay evidence await the representative run.
- User-directed visibility exceptions (write "none", or affected materials/scope,
  current visibility, explicit user instruction/change, date and reference):
  None.
- Physical-test authorization/scope (source path/heading or commit URL, website
  and queue/run backend origins, station/arms, confirmed runner identity fields,
  method/task, duration, expected motion and recording/replay destination):
  The researcher requested Graph-as-Policy placing the green marker on the
  keyboard and adopted the BluPe research harness through AGENTS.md.
  [Authorization granted by using this harness](#authorization-granted-by-using-this-harness)
  applies. The [setup lease](CONTROL-PREFLIGHT.md#normal-queue-admission-and-home)
  covered queue entry and Home only. The camera-only graph has no physical run time.
  Physical task parameters and the run receipt are pending.
- Approval-context evidence (surfaced notice and escalation wording, applicable
  user invocation/selecting instruction and harness contract version/scope,
  review decision/rationale if required; redact private email from public evidence):
  The user invoked the camera-based marker workflow and the public deployment.
  The December 13 notice and tool contexts named the site, repository and
  [BluPe backend](https://yam-session-api.n5hthc3gj4cqy.us-east-1.cs.amazonlightsail.com),
  Robo-house `robot-ba8413962083809c`, both arms, read-only depth checks,
  offline tests and public delivery. No identity submission, recording or
  physical movement was requested in the scene check. The researcher then
  asked for an enabled Run button and confirmed the live-camera execution
  with a stop before arm movement. The additional notice and tool scope
  covered the confirmed runner name on the website, a public numeric
  receipt and the live top camera for up to 30 seconds, with no queue,
  email, recording or robot commands.
  The researcher then asked to resolve the tabletop reach stop and run
  the marker task under the same user-selected harness. Automatic review
  denied a proposed image crop beyond the numeric inspection scope.
  Only depth statistics were retained for that check. The subsequent
  camera-only website test used the same 30-second scope, public first
  name and destinations above. No physical task run occurred.
  The replay follow-up covered publication, isolated 180-second test gates
  and a 30-second anonymous numerical scene check on the same origins and
  station with no identity submission, physical run or footage retained.
  The researcher then requested “Increase the grip range...” for this
  task under the same AGENTS.md harness instructions. The scoped notice
  and approval contexts covered publishing the [bounded pitch planner](CONTROL-PREFLIGHT.md#bounded-pitch-for-lower-markers),
  anonymous numerical checks up to 30 seconds per check and offline gates
  up to 180 seconds each on the same origins and both Robo-house arms.
  No queue, identity, robot motion or video recording was used. The
  separate clearance confirmation concerned a hardware check only.
- Physical execution (date, method/configuration, YAM station/arm IDs, run ID):
- Live physical arm footage (website location and evidence link):
- Just-completed replay URL / matching run reference / immediate availability
  and observed playback/seeking result:
  [Recorder admission and recovery](CONTROL-PREFLIGHT.md#replay-admission-and-camera-gap-recovery)
  verified the FFmpeg, history, playback and byte-range routes offline with
  generated frames. The physical task and matching replay remain unverified.
- Previous-run browser URL / selected prior run reference / replay link and
  observed playback/seeking result:
- Simulation review (corresponding run reference, website review link, what ran
  and its results, suitable replay/visualization/outputs, clear simulation label;
  or explicit not-applicable explanation if nothing executes in simulation):
  The physical-only release used synthetic command-contract fixtures and
  produced no simulated task run. The RoboSimStudio integration now has a
  local CPU scene check using an archived Robo-house reach survey. It ran for
  2 seconds of simulated time. The marker settled 3.29 mm onto the simulated
  bench without commanded arm motion. The scene uses provisional calibration
  and assumed marker mass, length, friction and heading. The exact saved
  unbound marker workflow (SHA-256
  `c7105357a95dd2dcb6bd4c4bf3f8a25515174502614d73312df2d25b87debeb2`)
  ran its overhead perception and setup check on rendered RGB-D. It measured
  the marker center at 9.27 mm on the bench versus a 17.59 mm nominal reach
  floor. With a 25 mm simulated support, the same graph measured 34.65 mm
  and passed the left-arm height and horizontal checks. Local CPU rollouts
  then executed the same graph in RoboSimStudio using its dynamic i2rt YAM
  and rendered overhead RGB-D. Two end supports left finger clearance.
  The reported Robo-house camera pose and intrinsics reduced occlusion in
  the raised-marker trials. The graph verified a 108.5 mm lift with a 44.3 mm
  hand-to-observed-marker distance in one such trial, below the unchanged
  60 mm limit. With the archived keyboard position, the left arm reached
  pickup and stalled 38.3 mm short of the nominal release pose. Right-arm
  trials stalled on approach to the marker. The published calibration
  retains its experimental quality status.

  With the keyboard translated 95 mm toward the bases and 75 mm toward the
  left arm, two 25 mm supports under the marker, and a withdrawal that
  retracts the wrist toward the arm, that workflow verified pickup and
  placement in two local CPU trials. The initial marker headings were 0°
  and -16.68°. The trials finished in 15 and 14 simulated commands,
  including about 10 seconds of simulated time each. The final camera
  measured about 48 mm of margin around the visible marker region and
  about 103 mm of hand separation. The full simulated body rested on the
  keyboard in physics. The final image contains a partial marker view.
  The public camera-only release serves the [0° rollout](https://graph-as-policy.54.209.185.15.sslip.io/simulation/marker-on-keyboard/nominal)
  and [−16.68° rollout](https://graph-as-policy.54.209.185.15.sslip.io/simulation/marker-on-keyboard/angled).
  Both rendered in a logged-out browser with all eight stage frames and
  the [public numeric evidence](https://graph-as-policy.54.209.185.15.sslip.io/simulation/marker-on-keyboard/results.json).
  The review now opens on the 35 mm fixture and also shows its
  [0° rollout](https://graph-as-policy.54.209.185.15.sslip.io/simulation/marker-on-keyboard/raised-nominal),
  [−16.68° rollout](https://graph-as-policy.54.209.185.15.sslip.io/simulation/marker-on-keyboard/raised-angled)
  and [staging evidence](https://graph-as-policy.54.209.185.15.sslip.io/simulation/marker-on-keyboard/staging-evidence.json).
  A logged-out browser verified all four pages and their 16 frames.
  Association with a completed physical run remains pending.
- Per-run timing verification (tester/date, browser/session/network and robot
  readiness; evidence for every run in the timing table above):
- Optional diagnostic context (site entry `t_entry`, starting state and
  browser/session/network):
- `t_run` / `t_home` / `t_motion`, full Run-to-motion and post-Home-to-motion
  seconds, queue-adjusted Run seconds and separate target outcomes:
- Queue evidence (`t_queue` / `t_admit`, matched run/request/session/lease IDs,
  lifecycle links and persistent inline stages), excluded `Q_run` seconds; or
  evidenced already-admitted/no-wait with zero exclusion:
- Matched settled Home completion evidence for participating arms, or no-Home
  reason and earliest robot-ready timestamp/evidence (already ready: Run time):
- GPU launch start/ready/full interval and inline UI/lifecycle evidence, `B_run`
  / `B_home`, queue/GPU overlap `O_run`, excluded union, adjusted calculations and
  exception outcome if applicable (otherwise "none"):
- Timed screen recording / matching physical run evidence and clock correlation:
- Remaining gaps: Stage the pen within reach, independently check the camera
  against the arm base, verify the active controller collision guard, bind
  the reviewed arm and grasp settings, and repeat release checks for any
  new runtime or validator. Verify the command-enabled UI, attribution,
  wait stages, physical outcome, matched timing, recordings and both replays.
  The block-and-box reference variant still needs its separate vision
  deployment. The marker workflow uses CPU RGB-D. The [current station evidence](CONTROL-PREFLIGHT.md#current-robo-house-gateway-preflight)
  separates the offline guard result from active guard binding, physical
  readiness, and camera calibration.

