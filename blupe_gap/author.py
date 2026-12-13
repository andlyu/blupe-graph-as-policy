"""Author tool-only GaP v3 workflow candidates for the BluPe runner."""

import argparse
import asyncio
from functools import partial
import hashlib
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from gap_core.errors import GraphValidationError

from . import GRAPH_GENERATION_MODEL, VERTEX_LOCATION
from .policy import yam_tools
from .task_setup import load_task_setup, task_setup_snapshot
from .vertex import bearer_headers, error_fields, google_cli_token, model_version, response_text, send
from .workflow import UNBOUND_SETUP, prepare_workflow


MODEL = GRAPH_GENERATION_MODEL
REGION = VERTEX_LOCATION
TEMPERATURE = 0.3
MAX_SUBGRAPHS = 12

CONTRACT = """You are authoring a GaP v3 robot workflow for BluPe's bounded YAM runner.
Return only a JSON object. Work with the supplied station, arm and task details.
The catalog below is the complete set of runtime tools available. JSON values
can reference prior outputs as {"$ref":"node.field.subfield"}. Within a subgraph
reference a bound input as {"$ref":"in.name"}.

Use measured geometry in the selected arm's base frame. Fetch current paired
overhead RGB-D before locating an object. Stage approach, grasp, lift, transfer,
release and withdrawal when appropriate. Use reviewed TCP offsets and tool
orientation. Feed a planned delta directly to adjust_pose and use measured
state before another step. Route failed checks to a failure end. Use fresh
measured checks for any successful grasp and placement claims. If an actuator
result is unknown, terminate. Do not add fallback actuator commands.

For pick-and-place, pass the pre-close and post-lift detection IDs to
yam.verify_grasp. Enter transfer only on its verified route. After release and
withdrawal, use a new detection and pass its ID with the verified post-lift ID
to the placement verifier registered in the catalog. Use the reviewed target
geometry in the same arm base and the task's measured tolerances.

Tool nodes take an "inputs" object; subgraphs may also use noop exit markers.
No scripts, routers, external bundles, streams, executable checkpoints or
end recovery actions. Unknown geometry or an unavailable required capability
means you should return {"missing_capability":"specific missing requirement"}.
Vec3 is {x,y,z}; Quaternion is a unit {w,x,y,z}. Positions and offsets use
metres; rotation vectors use radians. An OrientedBoundingBox has center and
extent Vec3s (half-extents), and an orientation Quaternion.
"""

COORDINATOR = """Plan the task topology and subgraph contracts only.
Describe each subgraph with inputs, outputs, exit and on_error. Its internal
nodes, edges and conditional_edges are implemented in separate requests.
Include a START edge in the root graph. Return:
{
  "nodes": {"first": {"type":"subgraph","ref":"first"},
            "done":{"type":"end","status":"success"},
            "abort":{"type":"end","status":"failure"}},
  "edges": [["START","first"]],
  "conditional_edges": {"first":{"router_field":"_exit",
                        "mapping":{"ok":"done","failed":"abort"}}},
  "subgraphs": {"first":{"description":"...",
                "inputs":{},"outputs":{"name":"type name"},
                "exit":{"success_values":["ok"]},"on_error":"failed"}}
}
Adapt node names and topology to the task. Cross-subgraph outputs must have the
same names and types as the receiving inputs and be on their execution path.
"""

REVIEWED_SETUP = """Start by reading yam.read_task_setup. Use its arm and
object_name for motion and detections. Approach, grasp and lift use the original
pre-close detected obb.center with the corresponding offset_m output from the
setup. Release and withdrawal use box_interior.center with release_offset_m or
withdraw_offset_m. Offsets are expressed in the selected arm base. Use
tool_orientation for these planned goals. Use the setup's closed_fraction and
open_fraction for gripper commands. Feed the setup's values to the verification
tools. maximum_grasp_hand_distance_m maps to maximum_hand_distance_m in
verify_grasp. minimum_placement_hand_distance_m maps to minimum_hand_distance_m
in verify_placement. Pass needed values across subgraphs as typed outputs and
inputs. Use tool output references for these measurements and tolerances.
A successful workflow ends with verified placement at its last motion cursor.
If the workflow moves again, it needs a new verified placement check after that motion.
"""

REVIEWED_SURFACE_SETUP = """Capture overhead RGB-D and pass its frame_id
to yam.read_surface_setup and the initial yam.locate_overhead_object call
before sending any motion. Use the setup's arm and object_name for all
motion and detections. Plan approach, grasp and lift
from the pre-close detected obb.center and the corresponding reviewed offsets.
Use placement_surface.center for release and withdrawal plans, with the
corresponding reviewed offsets and placement_tool_orientation. Use the reviewed gripper
fractions and grasp tolerances. Transfer only after yam.verify_grasp succeeds.
After release and withdrawal, pass the verified grasp ID and fresh released
detection ID to yam.verify_surface_placement. Its verified route is the only
successful exit at the final motion cursor.
"""

SUBGRAPH = """Implement the requested contract as a GaP v3 SubgraphDef JSON
object with "skill", "inputs", "outputs", "nodes", "edges", "conditional_edges",
"exit" and "on_error". Keep the promised input types and exit names. Bind outputs
as references to actual tool results. An exit marker is a noop node with an edge
to END. Set the error exit in on_error. A conditional edge has
"router_field" and a "mapping" of result values to declared next node names.
Use registered "tool" nodes and "noop" exit nodes. Emit only this SubgraphDef.
"""


def tool_catalog(registry) -> dict:
    def fields(items):
        return {name: {"type": field.type_str, "required": field.required, "default": field.default}
                for name, field in items.items()}

    return {
        name: {"summary": descriptor.summary, "inputs": fields(descriptor.schema.inputs),
               "outputs": fields(descriptor.schema.outputs)}
        for name, descriptor in registry.runtime_tools().items()
    }


async def _ask(complete, system: str, payload: str) -> dict:
    raw = await complete(system=system, messages=[{"role": "user", "content": payload}])
    result = json.loads(raw)
    if not isinstance(result, dict):
        raise ValueError("Authoring response must be a JSON object")
    if "missing_capability" in result:
        raise ValueError(f"The authoring model reported a missing capability: {result['missing_capability']}")
    return result


def _contract(spec: dict) -> tuple[dict, dict, list, str]:
    inputs, outputs, exit_spec = (spec.get(key, {}) for key in ("inputs", "outputs", "exit"))
    if not all(isinstance(block, dict) for block in (inputs, outputs, exit_spec)):
        raise ValueError("Subgraph inputs, outputs and exit must be JSON objects")
    success = exit_spec.get("success_values")
    on_error = spec.get("on_error")
    if (not isinstance(success, list) or not success
            or not all(isinstance(value, str) and value for value in success)
            or not isinstance(on_error, str) or not on_error):
        raise ValueError("Subgraph contracts need success values and an error exit")
    return inputs, outputs, success, on_error


async def compose(task: str, registry, complete, *, model: str, region: str,
                  max_subgraphs: int = MAX_SUBGRAPHS) -> dict:
    catalog = json.dumps(tool_catalog(registry), indent=2, allow_nan=False)
    setup = ""
    if "yam.read_surface_setup" in registry:
        setup = REVIEWED_SURFACE_SETUP
    elif "yam.read_task_setup" in registry:
        setup = REVIEWED_SETUP
    context = f"{CONTRACT}\n{setup}\nYAM tool catalog:\n{catalog}\n"
    topology = await _ask(complete, context + COORDINATOR, task)
    if not {"nodes", "edges", "subgraphs"}.issubset(topology):
        raise ValueError("The coordinator must return nodes, edges, and subgraph contracts")
    contracts = topology["subgraphs"]
    if not isinstance(contracts, dict) or not contracts:
        raise ValueError("The coordinator must specify at least one subgraph")
    if len(contracts) > max_subgraphs or not all(isinstance(contract, dict) for contract in contracts.values()):
        raise ValueError(f"Expected up to {max_subgraphs} GaP subgraph contracts")

    subgraphs = {}
    for name, contract in contracts.items():
        inputs, outputs, success, on_error = _contract(contract)
        payload = json.dumps({
            "task": task, "subgraph": name, "contract": contract, "topology": topology,
        }, allow_nan=False)
        generated = await _ask(complete, context + SUBGRAPH, payload)
        generated_inputs, generated_outputs, generated_success, generated_error = _contract(generated)
        if generated_inputs != inputs:
            raise ValueError(f"{name}: generated inputs differ from the coordinator contract")
        if generated_outputs.keys() != outputs.keys():
            raise ValueError(f"{name}: generated outputs differ from the coordinator contract")
        if generated_success != success:
            raise ValueError(f"{name}: generated exit values differ from the coordinator contract")
        if generated_error != on_error:
            raise ValueError(f"{name}: generated error exit differs from the coordinator contract")
        subgraphs[name] = generated

    return {
        "version": 3,
        "meta": {
            "name": "blupe-yam",
            "description": task,
            "authoring_provider": "vertex",
            "authoring_coordinator_model_requested": model,
            "authoring_subgraph_model_requested": model,
            "authoring_region": region,
            "authoring_temperature": str(TEMPERATURE),
        },
        "nodes": topology["nodes"],
        "edges": topology["edges"],
        "conditional_edges": topology.get("conditional_edges", {}),
        "subgraphs": subgraphs,
    }


async def _recorded_completion(request, requested_model, model_receipts, *, system, messages):
    payload = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": message["role"], "parts": [{"text": message["content"]}]}
                     for message in messages],
        "generationConfig": {"temperature": TEMPERATURE, "maxOutputTokens": 20_480,
                             "responseMimeType": "application/json"},
    }
    try:
        _, response = await asyncio.to_thread(request, payload)
    except Exception as exc:
        details = error_fields(exc)
        raise ValueError(f"Vertex authoring request failed ({json.dumps(details, sort_keys=True)})") from None
    version = model_version(response)
    if version != requested_model:
        raise ValueError(f"Vertex reported {version or 'no model version'} for requested model {requested_model}")
    raw = response_text(response)
    if not raw.strip():
        raise ValueError("Vertex returned no graph authoring text")
    model_receipts.append(version)
    return raw


def write_candidate(output: Path, candidate: dict, registry, *, task_setup_sha256: str | None = None) -> str:
    if output.name != "workflow.json":
        raise ValueError("Set --output to a new workflow.json path")
    output.parent.mkdir(parents=True, exist_ok=True)
    artifact = (json.dumps(candidate, indent=2, allow_nan=False) + "\n").encode()
    with TemporaryDirectory(dir=output.parent) as scratch:
        pending = Path(scratch) / "workflow.json"
        pending.write_bytes(artifact)
        prepare_workflow(pending, registry, task_setup_sha256=task_setup_sha256)
        os.link(pending, output)
    return hashlib.sha256(artifact).hexdigest()


def bind_candidate(template: Path, output: Path, registry, *, task_setup_sha256: str) -> str:
    artifact = template.read_bytes()
    candidate = json.loads(artifact)
    if (not isinstance(candidate, dict) or not isinstance(candidate.get("meta"), dict)
            or candidate["meta"].get("task_setup_sha256") != UNBOUND_SETUP):
        raise ValueError("Bind a workflow authored with --unbound-task-setup")
    prepare_workflow(template, registry, task_setup_sha256=UNBOUND_SETUP)
    candidate["meta"]["authoring_candidate_sha256"] = hashlib.sha256(artifact).hexdigest()
    candidate["meta"]["task_setup_sha256"] = task_setup_sha256
    return write_candidate(output, candidate, registry, task_setup_sha256=task_setup_sha256)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    catalog = actions.add_parser("catalog", help="Show the registered tool schemas offline")
    validate = actions.add_parser("validate", help="Check a workflow with the BluPe launch validator")
    validate.add_argument("workflow", type=Path)
    bind = actions.add_parser("bind", help="Bind an unbound candidate to reviewed station measurements")
    bind.add_argument("workflow", type=Path)
    bind.add_argument("--task-setup", type=Path, required=True, help="Operator-reviewed station measurements")
    bind.add_argument("--output", type=Path, required=True, help="New candidate named workflow.json")
    generate = actions.add_parser("generate", help="Compose a candidate through the selected Vertex model")
    generate.add_argument("--project-id", required=True, help="Authorized Vertex AI project")
    generate.add_argument("--task-file", required=True, type=Path, help="Reviewed station and task instructions")
    generate.add_argument("--output", required=True, type=Path, help="New candidate named workflow.json")
    generate.add_argument("--model", default=MODEL)
    generate.add_argument("--region", default=REGION)
    generate.add_argument("--gcloud", action="store_true",
                          help="Use the configured Google CLI identity and retain response model versions")
    generate.add_argument("--max-subgraphs", type=int, default=MAX_SUBGRAPHS,
                          help="Bound the number of model-authored subgraphs")
    catalog.add_argument("--task-setup", type=Path, help="Operator-reviewed station measurements")
    for action in (validate, generate):
        setup_choice = action.add_mutually_exclusive_group()
        setup_choice.add_argument("--task-setup", type=Path, help="Operator-reviewed station measurements")
        setup_choice.add_argument("--unbound-task-setup", action="store_true",
                                  help="Use the reviewed setup schema without binding physical measurements")
        setup_choice.add_argument("--unbound-surface-setup", action="store_true",
                                  help="Use the placement-surface schema without binding physical measurements")
    args = parser.parse_args()

    try:
        setup = load_task_setup(args.task_setup) if args.task_setup else None
        setup_sha256 = task_setup_snapshot(setup)[1] if setup is not None else None
        unbound_surface = getattr(args, "unbound_surface_setup", False)
        surface_setup = unbound_surface or (setup is not None and "placement_surface" in setup)
        if getattr(args, "unbound_task_setup", False) or unbound_surface:
            setup_sha256 = UNBOUND_SETUP
        registry = yam_tools(overhead=True, reference=True, task_setup=setup_sha256 is not None,
                             surface_setup=surface_setup)
        if args.action == "catalog":
            print(json.dumps(tool_catalog(registry), indent=2))
        elif args.action == "validate":
            prepare_workflow(args.workflow, registry, task_setup_sha256=setup_sha256)
            print(f"Validated {args.workflow}")
        elif args.action == "bind":
            checksum = bind_candidate(args.workflow, args.output, registry, task_setup_sha256=setup_sha256)
            print(f"Bound candidate {args.output}\nSHA-256 {checksum}")
        else:
            if args.output.name != "workflow.json" or args.output.exists():
                parser.error("Set --output to a new workflow.json path")
            if not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", args.project_id):
                parser.error("Set --project-id to the authorized Google Cloud project ID")
            if not re.fullmatch(r"global|[a-z]+(?:-[a-z0-9]+)+", args.region):
                parser.error("Set --region to a Vertex AI location")
            if not 1 <= args.max_subgraphs <= MAX_SUBGRAPHS:
                parser.error(f"Set --max-subgraphs between 1 and {MAX_SUBGRAPHS}")
            task = args.task_file.read_text(encoding="utf-8").strip()
            if not task:
                parser.error("Provide the reviewed task and station details in --task-file")

            if setup_sha256 == UNBOUND_SETUP:
                setup_reader = "yam.read_surface_setup" if surface_setup else "yam.read_task_setup"
                task += ("\nThe measured setup is intentionally absent during authoring. "
                         f"Read reviewed scene measurements from {setup_reader} at runtime.")
            model_receipts = []
            if args.gcloud:
                authorization = partial(bearer_headers, google_cli_token())
                request = partial(send, args.project_id, authorization, args.model, region=args.region, timeout=90)
                completion = partial(_recorded_completion, request, args.model, model_receipts)
            else:
                from gap.agent import LlmConfig, complete

                config = LlmConfig(provider="vertex", project_id=args.project_id, model=args.model,
                                   region=args.region, temperature=TEMPERATURE)
                completion = partial(complete, config)
            candidate = asyncio.run(compose(task, registry, completion, model=args.model,
                                            region=args.region, max_subgraphs=args.max_subgraphs))
            if args.gcloud:
                candidate["meta"]["authoring_model_resolutions"] = json.dumps({
                    "coordinator": model_receipts[0],
                    "subgraphs": dict(zip(candidate["subgraphs"], model_receipts[1:], strict=True)),
                }, sort_keys=True)
            if setup_sha256 is not None:
                candidate["meta"]["task_setup_sha256"] = setup_sha256
            checksum = write_candidate(args.output, candidate, registry, task_setup_sha256=setup_sha256)
            print(f"Validated candidate {args.output}\nSHA-256 {checksum}")
    except ModuleNotFoundError as exc:
        parser.error(f"{exc}. For generation, install requirements-codegen.txt.")
    except (ValueError, OSError, GraphValidationError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
