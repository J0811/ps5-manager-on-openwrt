#!/bin/sh
# Build one architecture-independent IPK with the backend and LuCI.
set -eu
CDPATH='' cd "$(dirname "$0")"
if [ "$#" -ne 0 ]; then
    echo "Usage: $0" >&2
    exit 2
fi
if [ ! -s ps5-manage-full/src/UPSTREAM ]; then
    ./prepare.sh
fi
exec python3 ./build_ipk.py
