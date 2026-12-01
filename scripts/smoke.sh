#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")/.."
python3 -m unittest discover -s tests -p 'test_inspect_csv.py' -v
python3 -m src.ingestion.inspect_csv --help
python3 -m src.ingestion.cms --help
python3 -m src.warehouse --help
