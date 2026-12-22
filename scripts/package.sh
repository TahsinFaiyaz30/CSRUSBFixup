#!/bin/bash
# Local release packaging. Never tag, upload or overwrite an existing ZIP.
set -euo pipefail
cd "$(dirname "$0")/.."
scripts/build.sh Release
scripts/build.sh Debug
scripts/test.sh
python3 -IB scripts/distribute.py --tag "v$(cat VERSION)" --out release
