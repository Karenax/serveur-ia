#!/bin/sh
set -eu
base=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
export PYTHONNOUSERSITE=1
umask 077
exec "$base/.venv/bin/python" "$base/linux_launch.py" "$@"
