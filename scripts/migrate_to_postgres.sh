#!/usr/bin/env bash
set -euo pipefail

if [[ -z ${SOURCE_DATABASE_URL:-} ]]; then
  echo "SOURCE_DATABASE_URL is required." >&2
  exit 1
fi

if [[ -z ${TARGET_DATABASE_URL:-} ]]; then
  echo "TARGET_DATABASE_URL is required." >&2
  exit 1
fi

scripts/backup_db.sh

BLOG_DATABASE_URL="$TARGET_DATABASE_URL" python scripts/bootstrap_db.py

SOURCE_DATABASE_URL="$SOURCE_DATABASE_URL" TARGET_DATABASE_URL="$TARGET_DATABASE_URL" \
  python scripts/migrate_data.py

echo "Migration complete."
