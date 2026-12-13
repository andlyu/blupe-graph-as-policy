#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
runtime="${BLUPE_GAP_PYTHON:-$root/.venv/bin/python}"
: "${ROBOSIMSTUDIO_PYTHON:?Set ROBOSIMSTUDIO_PYTHON to the RoboSimStudio venv Python}"
module=blupe_gap.sim_probe
if [[ "${1:-}" == "rollout" ]]; then
    module=blupe_gap.sim_rollout
    shift
fi
# The two projects pin different MuJoCo versions. Use RoboSimStudio's site first
# and make the BluPe runtime's additional packages (including OpenCV) available.
runtime_site="$("$runtime" -c 'from sysconfig import get_path; print(get_path("purelib"))')"
export BLUPE_GAP_PYTHON="$ROBOSIMSTUDIO_PYTHON"
exec bash "$root/tools/run.sh" -c '
import runpy
import sys
module = sys.argv.pop(1)
sys.path.append(sys.argv.pop(1))
runpy.run_module(module, run_name="__main__")
' "$module" "$runtime_site" "$@"
