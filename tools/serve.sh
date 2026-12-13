#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
bash "$root/tools/run.sh" -m unittest discover -s tests -v
exec bash "$root/tools/run.sh" -m blupe_gap "$@"
