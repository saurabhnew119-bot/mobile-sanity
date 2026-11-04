#!/usr/bin/env bash
# mobsanity launcher (macOS/Linux). Usage: ./mobsanity.sh devices | new | list | run | run-all | setup-cert | sessions
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
PY="$DIR/.venv/bin/python"
if [ ! -x "$PY" ]; then
  echo "Virtual env missing - creating it and installing requirements (one time) ..."
  python3 -m venv "$DIR/.venv"
  "$PY" -m pip install --quiet --upgrade pip
  "$PY" -m pip install --quiet -r "$DIR/requirements.txt"
fi
cd "$DIR"
exec "$PY" -m mobsanity "$@"
