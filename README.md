# Graph-as-Policy on BluPe

The adapter runs [Graph-as-Policy](https://github.com/graph-robots/graph-as-policy) v3 workflow artifacts through the upstream Python executor. It connects GaP's tool registry to the existing BluPe YAM trajectory builder, packet bridge and session controller. See the [integration checklist](docs/COMPLETION-CHECKLIST.md) for acceptance status.

## Run the offline contract check

Use Python 3.12+, Git, Bash and `patch`.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-runtime.txt
bash tools/dependencies.sh
bash tools/run.sh -m unittest discover -s tests -v
```

To export from local Git objects without fetching, set `GAP_SOURCE_CHECKOUT` and `BLUPE_SOURCE_CHECKOUT` to checkouts holding the pinned commits. The export uses Git objects, so edits in either working tree have no effect. The bootstrap applies a small patch to the BluPe export so the GaP session client attempts actuator POSTs once. The upstream source and ordinary retry default stay available to other clients. The offline CI workflow repeats the same check from fresh exports. Run it again with the deployment's environment and resolved dependencies before enabling hardware.

| Dependency | Revision |
| --- | --- |
| [Graph-as-Policy](https://github.com/graph-robots/graph-as-policy/commit/e572392cce48475d1ca4ba0f564d306e437a69cc) | `e572392cce48475d1ca4ba0f564d306e437a69cc` |
| [BluPe runner](https://github.com/andlyu/blupe-remote-bots/commit/5d8e056c47ea837a78dd8b9f6e05f08847b48e18) | `5d8e056c47ea837a78dd8b9f6e05f08847b48e18` |

## Adapter tools

| GaP node tool | Inputs and result |
| --- | --- |
| `yam.read_state` | Reads fresh, settled feedback for both arms. Returns positions in metres and rotation matrices in each arm's calibrated base frame, gripper fractions, and the matched cursor. |
| `yam.adjust_pose` | Requires `arm` (`left` or `right`), a 3-vector `delta_m` with norm no greater than 0.10 m, and a 3-vector `rotation_vector_rad` with norm no greater than 0.5 rad. The trajectory also has to satisfy the registered workspace, IK, joint pacing and predictive-contact checks. |
| `yam.set_gripper` | Requires `arm` and `fraction` in [0, 1], with 0 closed and 1 open. Preserves all joints and the other gripper. |

Motion tools return the measured state after correlated settled completion. BluPe sends degree-valued joints with contiguous step IDs at 10 Hz. The adapter has no direct session capability. BluPe owns queue, lease, Home, hardware validation, Stop, and normal release. Motion failure aborts the graph. Trace files record graph execution and measured tool results.

`blupe_gap.playground.GaPPlayground` is the provider hook for the existing BluPe playground. It takes an operator-configured task, reviewed GaP artifact, station calibration, and model metadata. The robot process accepts tool-only workflow artifacts. GaP generation and perception are pending model selection. The repository currently ships offline fixtures and an adapter. A task workflow, live playground deployment, and representative physical run are still pending.
