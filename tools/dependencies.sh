#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
deps="$root/.deps"
gap_commit=e572392cce48475d1ca4ba0f564d306e437a69cc
runner_commit=5d8e056c47ea837a78dd8b9f6e05f08847b48e18
skills_commit=752dfbd96968d4d08379f8111765efbf6457800b

if [[ -e "$deps" ]]; then
  echo "Use a fresh checkout or move the existing .deps directory before exporting dependencies." >&2
  exit 1
fi
temp="$(mktemp -d "$root/.deps.XXXXXXXX")"
trap 'rm -rf "$temp"' EXIT

export_pin() {
  local dest="$1" revision="$2" url="$3" local_source="$4"
  shift 4
  if [[ -z "$local_source" ]]; then
    local_source="$temp/git-$(basename "$dest")"
    git init --bare --quiet "$local_source"
    git -C "$local_source" fetch --depth=1 --no-tags "$url" "$revision"
  fi
  [[ "$(git -C "$local_source" rev-parse "$revision^{commit}")" == "$revision" ]]
  mkdir -p "$dest"
  git -C "$local_source" archive "$revision" "$@" | tar -xf - -C "$dest"
  printf '%s\n' "$revision" > "$dest/SOURCE_REVISION"
}

export_pin "$temp/export/gap" "$gap_commit" https://github.com/graph-robots/graph-as-policy.git "${GAP_SOURCE_CHECKOUT:-}" gap gap-core/src LICENSE NOTICE.md
export_pin "$temp/export/blupe" "$runner_commit" https://github.com/andlyu/blupe-remote-bots.git "${BLUPE_SOURCE_CHECKOUT:-}" codex-runner
export_pin "$temp/export/reference-skills" "$skills_commit" https://github.com/graph-robots/open-robot-skills.git "${SKILLS_SOURCE_CHECKOUT:-}" \
  LICENSE skills/perceiving-objects tools/geometry/_impl.py

(
  cd "$temp/export/blupe"
  patch --batch --forward -p1 < "$root/patches/blupe-no-actuator-retry.patch"
  patch --batch --forward -p1 < "$root/patches/blupe-playground-replay.patch"
  patch --batch --forward -p1 < "$root/patches/blupe-lifecycle-timestamps.patch"
  patch --batch --forward -p1 < "$root/patches/blupe-replay-admission.patch"
)
mv "$temp/export" "$deps"
