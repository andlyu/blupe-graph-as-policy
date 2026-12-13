"""Execute upstream v3 workflows against the tools registered for this runner."""

from pathlib import Path

from gap.runtime.executor import WorkflowExecutor
from gap.runtime.validate import validate_workflow
from gap.runtime.workflow import load_workflow
from gap_core.errors import GraphValidationError, GuardLimitExceeded, PipelineError
from gap_core.tools import ToolRegistry


UNBOUND_SETUP = "unbound"


def prepare_workflow(path: Path, registry: ToolRegistry, *, task_setup_sha256: str | None = None):
    if path.name != "workflow.json":
        raise ValueError("A GaP artifact must be named workflow.json")
    workflow = load_workflow(path)
    # The privileged runner has a closed tool surface. A generated artifact
    # may contain Python, but it cannot import or execute it in this process.
    if workflow.requires_tools:
        raise ValueError("External tool bundles are unavailable in the BluPe runner")
    reviewed_setup = workflow.meta.get("task_setup_sha256")
    if reviewed_setup is not None and reviewed_setup != task_setup_sha256:
        raise ValueError("Workflow needs the reviewed task setup used during authoring")
    scopes = [workflow.nodes, *(graph.nodes for graph in workflow.subgraphs.values())]
    uses_task_setup = False
    for nodes in scopes:
        for name, node in nodes.items():
            if node.streaming or node.recovery or node.type in {"script", "router"}:
                raise ValueError(f"{name}: executable scripts, streams and end recovery are unavailable")
            if node.type != "tool":
                continue
            if node.tool not in registry:
                raise ValueError(f"{name}: tool {node.tool!r} is unavailable")
            uses_task_setup |= node.tool in {"yam.read_task_setup", "yam.read_surface_setup"}
            inputs = registry.get(node.tool).schema.inputs
            missing = {key for key, field in inputs.items() if field.required} - node.inputs.keys()
            unknown = node.inputs.keys() - inputs.keys()
            if missing or unknown:
                raise ValueError(f"{name}: missing inputs {sorted(missing)}, unknown inputs {sorted(unknown)}")
    if reviewed_setup is not None and not uses_task_setup:
        raise ValueError("Workflow must read its reviewed task setup")

    issues = validate_workflow(workflow, tool_registry=registry)
    errors = [issue for issue in issues if issue.severity == "error"]
    if errors:
        raise GraphValidationError(errors)
    return workflow


def execute_workflow(workflow, registry: ToolRegistry, trace_dir: Path):
    executor = WorkflowExecutor(
        workflow, tool_registry=registry, trace_dir=trace_dir,
        max_node_workers=1, node_visit_cap=128,
    )
    try:
        executor.execute()
        if executor.exit_status != "success":
            raise PipelineError("Graph-as-Policy ended without a success result")
    except GuardLimitExceeded as exc:
        # GaP raises this as a BaseException to bypass graph recovery. The
        # worker must return an ordinary policy failure to RunnerController.
        raise RuntimeError(str(exc)) from exc
    finally:
        executor.close()
