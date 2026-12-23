#!/bin/sh
set -e
python -c "import db; db.init_db()"
exec gunicorn --workers 3 --bind 0.0.0.0:8000 --access-logfile - app:app
