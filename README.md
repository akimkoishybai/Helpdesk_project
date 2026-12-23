# HelpDesk — Желілік ақаулар мен техникалық қолдау жүйесі

Желілік ақауларды және техникалық қолдау өтінімдерін басқаруға арналған веб-жүйе.

## Технологиялар

| Компонент | Технология |
|-----------|-----------|
| Backend | Python 3.12 + Flask 3.1 |
| Деректер базасы | SQLite 3 (WAL режимі) |
| Frontend | HTML5 + CSS3 + JavaScript (кітапханасыз) |
| Веб-сервер | Nginx 1.27 (кері прокси) + Gunicorn |
| Хабарландыру | Mailpit (SMTP тест сервері) |
| Мониторинг | Prometheus + Grafana |
| Сақтық көшірме | Python stdlib (sqlite3.backup + tarfile) |

## Архитектура (8 контейнер)

```
┌─────────────────────────────────────────────────────┐
│                    Docker Compose                     │
│                                                       │
│  :8080          :8000                                 │
│  nginx ──────── app (gunicorn)  ─── worker            │
│    │              │                    │               │
│    │          helpdesk-data (SQLite)   │               │
│    │              │                    │               │
│    └── /static    └── uploads     mailpit :8025        │
│                                                       │
│  backup ──── helpdesk-data ─── helpdesk-backups       │
│  prometheus ─── app:8000/metrics                      │
│  grafana ────── prometheus:9090                       │
└─────────────────────────────────────────────────────┘
```

## Жылдам іске қосу

```bash
git clone <repo-url>
cd helpdesk
./scripts/start.sh
```

Скрипт автоматты түрде:
- `.env` жасайды және `SECRET_KEY` орнатады
- Docker контейнерлерін жинайды
- Барлық сервистерді іске қосады

## URL-адрестер

| Сервис | URL |
|--------|-----|
| HelpDesk | http://localhost:8080 |
| Mailpit (email) | http://localhost:8025 |
| Prometheus | http://localhost:9090 |
| Grafana | http://localhost:3000 |

## Демо аккаунттар

| Логин | Құпиясөз | Рөл |
|-------|----------|-----|
| admin | admin123 | Әкімші |
| tech1 | tech123 | Маман |
| tech2 | tech123 | Маман |
| user1 | user123 | Қызметкер |
| user2 | user123 | Қызметкер |

## Орта айнымалылары (.env)

| Айнымалы | Әдепкі | Сипаттама |
|----------|--------|-----------|
| `SECRET_KEY` | (кездейсоқ) | Flask сессия кілті |
| `HTTP_PORT` | 8080 | Nginx порты |
| `TZ_OFFSET_HOURS` | 5 | Уақыт белдеуі (UTC+5) |
| `SEED_DEMO` | 1 | Демо деректер (0 = өшіру) |
| `APP_URL` | http://localhost:8080 | Email-дегі сілтемелер үшін |
| `SMTP_FROM` | helpdesk@localhost | Жіберуші email |
| `WORKER_INTERVAL` | 20 | Worker цикл интервалы (сек) |
| `AUTO_CLOSE_DAYS` | 3 | Шешілген тикетті автожабу (күн) |
| `MAILPIT_PORT` | 8025 | Mailpit веб UI порты |
| `PROMETHEUS_PORT` | 9090 | Prometheus порты |
| `GRAFANA_PORT` | 3000 | Grafana порты |
| `GF_SECURITY_ADMIN_PASSWORD` | admin | Grafana admin құпиясөзі |
| `BACKUP_INTERVAL` | 3600 | Сақтық көшірме интервалы (сек) |
| `BACKUP_KEEP` | 7 | Сақталатын архив саны |

## Негізгі функциялар

### Тикет жүйесі
- **Статустар:** Жаңа → Орындалуда → Шешілді → Жабылды
- **Басымдылық:** Шұғыл (4 сағ SLA), Жоғары (8 сағ), Орташа (24 сағ), Төмен (72 сағ)
- **Санаттар:** Желі, Жабдық, Бағдарлама, Қол жеткізу, Басқа
- **Файл тіркемелері:** PNG, JPG, GIF, PDF, TXT, LOG, CSV, DOCX, XLSX (5 МБ дейін, тикетке 10 файл)
- **CSV экспорт** (маман/әкімші)

### Рөлдер
| Рөл | Мүмкіндіктер |
|-----|-------------|
| Қызметкер | Тикет ашу, өз тикеттерін қарау, пікір жазу |
| Маман | + Тикеттерді қабылдау, статус/басымдылық өзгерту, тағайындалу |
| Әкімші | + Пайдаланушылар тізімі, рөл өзгерту |

### Автоматты процестер (Worker)
- SLA мерзімін бақылау және белгілеу
- Шешілген тикеттерді автоматты жабу (N күннен кейін)
- Email хабарландырулар (mailpit арқылы)
- Ескі кіру әрекеттерін тазалау

### Мониторинг
- `/metrics` Prometheus форматы
- Grafana dashboard: тикеттер статистикасы, SLA, хабарландырулар

## Тесттерді іске қосу

```bash
./scripts/test.sh
```

Немесе тікелей:
```bash
cd helpdesk
python -m unittest discover -s tests -v
```

## Сақтық көшірмелер

```bash
# Тізім
./scripts/backup.sh --list

# Бір рет жасау
./scripts/backup.sh

# Қалпына келтіру
./scripts/restore.sh latest
./scripts/restore.sh 20241015-120000
```

## Тоқтату

```bash
./scripts/stop.sh          # Тоқтату (деректерді сақтай)
./scripts/reset.sh         # Толық тазалау (деректер жойылады!)
```

## Жоба құрылымы

```
helpdesk/
├── app/                   # Flask қосымшасы
│   ├── Dockerfile
│   ├── app.py             # Негізгі маршруттар
│   ├── db.py              # Деректер базасы
│   ├── requirements.txt
│   ├── templates/         # Jinja2 шаблондары
│   └── static/            # CSS, JS
├── worker/                # Фондық процес
│   ├── Dockerfile
│   └── worker.py
├── backup/                # Сақтық көшірме агенті
│   ├── Dockerfile
│   └── backup.py
├── nginx/                 # Кері прокси
│   ├── Dockerfile
│   └── nginx.conf
├── monitoring/
│   ├── prometheus.yml
│   └── grafana/           # Provisioning + dashboard
├── tests/                 # unittest тестері
│   ├── test_app.py
│   ├── test_worker.py
│   └── test_db.py
├── scripts/
│   ├── start.sh
│   ├── stop.sh
│   ├── reset.sh
│   ├── test.sh
│   ├── backup.sh
│   └── restore.sh
├── docs/
│   ├── architecture.md
│   └── user-guide.md
├── docker-compose.yml
└── .env.example
```
