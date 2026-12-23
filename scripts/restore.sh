#!/usr/bin/env bash
# Сақтық көшірмеден қалпына келтіру
# Қолданылу: ./scripts/restore.sh [<timestamp|latest>]
set -euo pipefail

TARGET="${1:-latest}"

echo "=== HelpDesk қалпына келтіру: $TARGET ==="
echo "НАЗАР АУДАРЫҢЫЗ: бұл ағымдағы деректерді ауыстырады!"
read -r -p "Жалғастыру? [y/N] " confirm

if [[ ! "$confirm" =~ ^[Yy]$ ]]; then
  echo "Бас тартылды."
  exit 0
fi

echo "→ app және worker тоқтатылуда..."
docker compose stop app worker

echo "→ Қалпына келтіру орындалуда..."
docker compose run --rm backup python backup.py --restore "$TARGET"

echo "→ Процестер қайта іске қосылуда..."
docker compose start app worker

echo "=== Қалпына келтіру аяқталды ==="
