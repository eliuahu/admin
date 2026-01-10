#!/usr/bin/env bash
set -euo pipefail

SOURCE_URL=${SOURCE_DATABASE_URL:-${BLOG_DATABASE_URL:-sqlite:///./blog.db}}
BACKUP_DIR=${BACKUP_DIR:-backups}
TIMESTAMP=$(date +"%Y%m%d_%H%M%S")

mkdir -p "$BACKUP_DIR"

DB_METADATA=$(python - <<'PY'
import os
from sqlalchemy.engine.url import make_url

source_url = os.environ.get("SOURCE_DATABASE_URL") or os.environ.get("BLOG_DATABASE_URL") or "sqlite:///./blog.db"
url = make_url(source_url)

print(f"DRIVER={url.drivername}")
print(f"DB_NAME={url.database or ''}")
print(f"DB_USER={url.username or ''}")
print(f"DB_PASSWORD={url.password or ''}")
print(f"DB_HOST={url.host or ''}")
print(f"DB_PORT={url.port or ''}")
PY
)

eval "$DB_METADATA"

case "$DRIVER" in
  sqlite)
    if [[ -z "$DB_NAME" ]]; then
      echo "SQLite database path is missing in $SOURCE_URL" >&2
      exit 1
    fi
    BACKUP_PATH="$BACKUP_DIR/sqlite-backup-$TIMESTAMP.db"
    cp "$DB_NAME" "$BACKUP_PATH"
    echo "SQLite backup created: $BACKUP_PATH"
    ;;
  mysql* )
    if [[ -z "$DB_NAME" || -z "$DB_USER" || -z "$DB_HOST" ]]; then
      echo "MySQL connection details are incomplete in $SOURCE_URL" >&2
      exit 1
    fi
    BACKUP_PATH="$BACKUP_DIR/mysql-backup-$TIMESTAMP.sql"
    DB_PORT=${DB_PORT:-3306}
    mysqldump --host="$DB_HOST" --port="$DB_PORT" --user="$DB_USER" --password="$DB_PASSWORD" "$DB_NAME" > "$BACKUP_PATH"
    echo "MySQL backup created: $BACKUP_PATH"
    ;;
  *)
    echo "Unsupported database driver for backup: $DRIVER" >&2
    exit 1
    ;;
esac
