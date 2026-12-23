#!/usr/bin/env bash
# Тесттерді іске қосу
set -euo pipefail
cd "$(dirname "$0")/.."

export PYTHONPATH="app:worker:$PYTHONPATH"
export SEED_DEMO=0

echo "=== HelpDesk тесттері ==="
python -m unittest discover -s tests -p "test_*.py" -v
echo "=== Тесттер сәтті аяқталды ==="
