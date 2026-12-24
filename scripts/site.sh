#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# scripts/site.sh OUT: the project's page as a site: web/ at its root, with the model, the programs and the measurements it loads.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p "$1/tools" "$1/test" "$1/docs"
cp -r web/. programs "$1/"
cp -r tools/vernier "$1/tools/"
cp -r test/protocols "$1/test/"
cp docs/protocols.md "$1/docs/"
cp fpga/results/codec_spi_shmoo.csv "$1/codec.csv"
find "$1" -name __pycache__ -prune -exec rm -r {} +
