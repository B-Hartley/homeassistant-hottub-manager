#!/usr/bin/env bash
# Run from the repository root in the Home Assistant test environment.
set -euo pipefail
coverage_dir=$(mktemp -d)
export COVERAGE_FILE="$coverage_dir/.coverage"
trap 'python -m coverage erase; rmdir "$coverage_dir"' EXIT
measure=(python -m coverage run --parallel-mode --branch --source=custom_components/hottub_manager)
"${measure[@]}" -m unittest discover -s tests
"${measure[@]}" -m pytest -q --asyncio-mode=auto tests/ha
python -m coverage combine
python -m coverage report --include='*/config_flow.py,*/sensor.py' --fail-under=100
# The aggregate floor protects progress. Review individual modules for Silver.
python -m coverage report --show-missing --sort=cover --precision=2 --fail-under=95.01
