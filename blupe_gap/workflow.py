"""Execute upstream v3 workflows against the tools registered for this runner."""

from pathlib import Path

from gap.runtime.executor import WorkflowExecutor
from gap.runtime.validate import validate_workflow
from gap.runtime.workflow import load_workflow
from gap_core.errors import GraphValidationError, GuardLimitExceeded, PipelineError
from gap_core.tools import ToolRegistry


def prepare_workflow(path: Path, registry: ToolRegistry):
    if path.name != "workflow.json":
        raise ValueError("A GaP artifact must be named workflow.json")
    workflow = load_workflow(path)
    # The privileged runner has a closed tool surface. A generated artifact
    # may contain Python, but it cannot import or execute it in this process.
    if workflow.requires_tools:
        raise ValueError("External tool bundles are unavailable in the BluPe runner")
    scopes = [workflow.nodes, *(graph.nodes for graph in workflow.subgraphs.values())]
    for nodes in scopes:
        for name, node in nodes.items():
            if node.streaming or node.recovery or node.type in {"script", "router"}:
                raise ValueError(f"{name}: executable scripts, streams and end recovery are unavailable")
            if node.type != "tool":
                continue
            if node.tool not in registry:
                raise ValueError(f"{name}: tool {node.tool!r} is unavailable")
            inputs = registry.get(node.tool).schema.inputs
            missing = {key for key, field in inputs.items() if field.required} - node.inputs.keys()
            unknown = node.inputs.keys() - inputs.keys()
            if missing or unknown:
                raise ValueError(f"{name}: missing inputs {sorted(missing)}, unknown inputs {sorted(unknown)}")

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
