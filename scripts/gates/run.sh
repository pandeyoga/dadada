#!/usr/bin/env bash
cd "$(dirname "$0")/../.." && exec python3 scripts/gates/run.py "$@"
