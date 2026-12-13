#!/usr/bin/env bash
set -euo pipefail
umask 077

if [[ $# != 2 ]]; then
  echo "Usage: bash tools/prepare-reference.sh OPEN_ROBOT_SKILLS_CHECKOUT CHECKPOINT_CACHE" >&2
  exit 2
fi

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
skills="$(cd "$1" && pwd -P)"
cache="$2"
engine="$(dirname "$skills")/graph-as-policy"
verify_checkout() {
  local checkout="$1" expected="$2"
  if [[ "$(git -C "$checkout" rev-parse HEAD)" != "$expected" ]] ||
     [[ -n "$(git -C "$checkout" status --porcelain --untracked-files=no)" ]]; then
    echo "Expected an unmodified checkout of $expected at $checkout" >&2
    exit 1
  fi
}
verify_checkout "$skills" 752dfbd96968d4d08379f8111765efbf6457800b
verify_checkout "$engine" e572392cce48475d1ca4ba0f564d306e437a69cc

# The lockfiles resolve gap-core from the sibling engine checkout.
export UV_PROJECT_ENVIRONMENT=.venv
for bundle in grounding-dino sam3 vlm geometry; do
  uv sync --locked --python 3.11 --project "$skills/tools/$bundle"
done

PYTHONPATH="$root" "$skills/tools/grounding-dino/.venv/bin/python" -m blupe_gap.reference_weights "$cache"
