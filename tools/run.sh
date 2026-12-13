#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"
if [[ ! -f .deps/gap/SOURCE_REVISION || ! -f .deps/blupe/SOURCE_REVISION ]]; then
  echo "Run bash tools/dependencies.sh before loading the pinned runtime." >&2
  exit 1
fi
export PYTHONPATH="$root/.deps/gap:$root/.deps/gap/gap-core/src:$root/.deps/blupe/codex-runner:$root/.deps/blupe/codex-runner/src:$root"
exec "${BLUPE_GAP_PYTHON:-python3}" "$@"
