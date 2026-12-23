#!/usr/bin/env bash
# Сақтық көшірме жасау (Docker контейнерінде іске қосу)
# Қолданылу: ./scripts/backup.sh [--list | --restore <ts|latest>]
set -euo pipefail

if [[ "${1:-}" == "--list" ]]; then
  docker exec helpdesk-backup python backup.py --list
elif [[ "${1:-}" == "--restore" ]]; then
  TARGET="${2:-latest}"
  echo "НАЗАР АУДАРЫҢЫЗ: қалпына келтіру жұмыс істеп тұрған DB-ді ауыстырады!"
  read -r -p "Жалғастыру? [y/N] " confirm
  if [[ "$confirm" =~ ^[Yy]$ ]]; then
    docker exec helpdesk-backup python backup.py --restore "$TARGET"
    echo "Қалпына келтіру аяқталды. Қосымшаны қайта іске қосыңыз:"
    echo "  docker compose restart app worker"
  else
    echo "Бас тартылды."
  fi
else
  echo "Бір рет сақтық көшірме жасау..."
  docker exec helpdesk-backup python backup.py --once
  echo "Сақтық көшірмелер тізімі:"
  docker exec helpdesk-backup python backup.py --list
fi
