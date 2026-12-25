#!/usr/bin/env bash
# Runs `skylos done` for a pull request. Skylos gets its own virtualenv, so the
# pull request's dependencies cannot replace it. The tests run with whatever
# pytest or test command the earlier steps installed.
set -euo pipefail

output="${GITHUB_OUTPUT:-/dev/null}"

stop() {
  echo "::error title=Skylos Done::$1"
  echo "verdict=error" >> "$output"
  exit 2
}

case "${GITHUB_EVENT_NAME:-}" in
  pull_request_target | workflow_run)
    stop "This runs the pull request's own tests, so it must not run on ${GITHUB_EVENT_NAME}, where the job can hold secrets. Use 'on: pull_request'."
    ;;
esac

path="${DONE_PATH:-.}"
version="${DONE_SKYLOS_VERSION:?}"
[[ "$version" =~ ^[0-9]+(\.[0-9]+)+$ ]] || stop "skylos-version must be a plain release number such as 5.13.0."

git -C "$path" rev-parse --git-dir > /dev/null 2>&1 || stop "No Git repository at '$path'. Run actions/checkout first."

base="${DONE_BASE:-}"
if [ -z "$base" ]; then
  [ -n "${GITHUB_BASE_REF:-}" ] || stop "No pull request base found. Set the 'base' input, for example origin/main."
  base="origin/$GITHUB_BASE_REF"
fi

if [ "$(git -C "$path" rev-parse --is-shallow-repository)" = "true" ]; then
  git -C "$path" fetch --quiet --no-tags --unshallow origin ||
    stop "The checkout is shallow and its history could not be fetched. Set fetch-depth: 0 on actions/checkout."
fi
if ! git -C "$path" rev-parse --verify --quiet "$base^{commit}" > /dev/null && [ -n "${GITHUB_BASE_REF:-}" ]; then
  git -C "$path" fetch --quiet --no-tags origin "+refs/heads/$GITHUB_BASE_REF:refs/remotes/origin/$GITHUB_BASE_REF" || true
fi
git -C "$path" rev-parse --verify --quiet "$base^{commit}" > /dev/null ||
  stop "Base '$base' is not in this checkout. Set fetch-depth: 0 on actions/checkout, or fix the 'base' input."

find_python() {
  local candidate
  for candidate in python3 python python3.14 python3.13 python3.12 python3.11 /usr/bin/python3; do
    command -v "$candidate" > /dev/null 2>&1 || continue
    if "$candidate" -I -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2> /dev/null; then
      command -v "$candidate"
      return 0
    fi
  done
  return 1
}

venv="${RUNNER_TEMP:?}/skylos-done-$version"
if [ ! -x "$venv/bin/skylos" ]; then
  python="$(find_python)" || stop "Skylos needs Python 3.11 or newer on the runner. Add actions/setup-python before this step."
  "$python" -I -m venv "$venv"
  "$venv/bin/python" -I -m pip install --quiet --disable-pip-version-check "skylos==$version" ||
    stop "Could not install skylos $version from PyPI."
fi

status=0
"$venv/bin/skylos" done "$path" --base "$base" || status=$?

case "$status" in
  0) verdict=pass ;;
  1) verdict=fail ;;
  *) verdict=error ;;
esac
receipt="$path/.skylos/receipts/latest.json"
[ "$verdict" != "error" ] && [ -f "$receipt" ] || receipt=""
{
  echo "verdict=$verdict"
  echo "receipt=$receipt"
} >> "$output"
exit "$status"
