#!/usr/bin/env bash
# Quick sanity for this integration only. Usage: ./run.sh [--platform android|ios] [--device <udid>] [--mode appium]
DIR="$(cd "$(dirname "$0")" && pwd)"
exec "$DIR/../../mobsanity.sh" run "$DIR" "$@"
