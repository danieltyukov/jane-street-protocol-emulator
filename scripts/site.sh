#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# scripts/site.sh OUT: collects what the page in web/ loads, so that OUT can be served as a site.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p "$1/tools" "$1/test"
cp -r web programs "$1/"
cp -r tools/vernier "$1/tools/"
cp -r test/protocols "$1/test/"
find "$1" -name __pycache__ -prune -exec rm -r {} +
echo '<!DOCTYPE html><html lang="en"><meta charset="utf-8"><title>Vernier</title><meta http-equiv="refresh" content="0; url=web/"><a href="web/">Vernier: run a protocol</a></html>' > "$1/index.html"
