# Mini Blog Admin

A tiny Starlette-based admin UI and JSON API for managing blog posts stored in a database. The code has been split into focused modules under `blog_admin/` for easier navigation and maintenance.

## Project layout

- `blog_admin/` — application package (routes, templates, models, utilities).
- `main.py` — uvicorn entrypoint that exposes `app` from the package.
- `requirements.txt` — runtime dependencies.
- `Makefile` — helper commands for installing dependencies and running the server.
- `posts/` — legacy disk-backed storage for post JSON files (used by the import script).

## Setup

1. Create and activate a Python 3.9+ environment.
2. Install dependencies:
   ```bash
   make install
   ```
3. Copy the example environment file and adjust values if necessary:
   ```bash
   cp .env.example .env
   ```

## Running the server

Start the development server with auto-reload:
```bash
make run
```
By default the app runs on http://127.0.0.1:8001. Override the port by passing `PORT`, for example `make run PORT=9000`.

Authenticate to the admin UI using HTTP Basic auth. Default credentials:
- `BLOG_ADMIN_USER=admin`
- `BLOG_ADMIN_PASS=admin`

## API and admin UI

- Admin UI: `http://127.0.0.1:8001/admin`
- Swagger UI: `http://127.0.0.1:8001/docs`
- OpenAPI JSON: `http://127.0.0.1:8001/openapi.json`

## Environment variables

- `BLOG_DATA_DIR` — where legacy post JSON files are stored (defaults to `./posts`).
- `BLOG_ADMIN_USER` / `BLOG_ADMIN_PASS` — HTTP Basic credentials for admin and write APIs.
- `BLOG_DATABASE_URL` — database URL for SQLAlchemy (defaults to `sqlite:///./blog.db`). Use `postgresql+psycopg://...`
  for PostgreSQL or `mysql+pymysql://...` for MySQL.
- `BLOG_CACHE_URL` — cache backend URL (set to `redis://...` for Redis, otherwise in-memory cache is used).
- `BLOG_CACHE_TTL` — cache lifetime in seconds (defaults to `60`).
- `BLOG_CORS_ORIGINS` — comma-separated origins allowed to call the API (defaults to `https://tevenix.ru`, `https://www.tevenix.ru`, `https://tevenix.com`, `https://www.tevenix.com`, and `https://api.tevenix.com`).
- `PORT` — override default `8001` when using `make run`.
- `TELEGRAM_BOT_TOKEN` / `TELEGRAM_USER_ID` — credentials for delivering обратная связь messages directly в Telegram.
- `TELEGRAM_API_BASE` — override Telegram API base URL if needed (defaults to `https://api.telegram.org`).

To switch between database backends, update `BLOG_DATABASE_URL` (and, for migrations, set `SOURCE_DATABASE_URL`/`TARGET_DATABASE_URL`).
For example, PostgreSQL inside Docker Compose expects:

```
BLOG_DATABASE_URL=postgresql+psycopg://blog_admin:blog_admin@postgres:5432/blog_admin
```

MySQL inside the legacy Docker Compose expects:

```
BLOG_DATABASE_URL=mysql+pymysql://blog_admin:blog_admin@db:3306/blog_admin?charset=utf8mb4
```

Large posts use `LONGTEXT` for the `content_html` column when running on MySQL. If you created tables before this
change, run an `ALTER TABLE posts MODIFY content_html LONGTEXT` migration to avoid `Data too long` errors when
importing or creating big articles.

## Database setup

The app will create its tables automatically on startup, but you can also run the bootstrap script directly. On MySQL
this bootstraps new deployments and upgrades an existing `content_html` column to `LONGTEXT` so large posts (including
embedded images) save without truncation:

```bash
python scripts/bootstrap_db.py
```

To import existing JSON posts from `BLOG_DATA_DIR` into the database, run:

```bash
python scripts/import_json_posts.py
```

## Backups

Backups use `SOURCE_DATABASE_URL` (fallback: `BLOG_DATABASE_URL`) to detect the database type and write dumps into
`backups/` with a timestamp suffix:

```bash
./scripts/backup_db.sh
```

The script supports SQLite (copies the database file) and MySQL (`mysqldump`). For SQLite you can override
`SOURCE_DATABASE_URL` to point at the correct file path if it differs from the default.

## PostgreSQL migration

1. **Backup** the existing database.
2. **Create schema** on PostgreSQL via `scripts/bootstrap_db.py`.
3. **Migrate data** for `posts` and `portfolio_materials`.
4. **Verify** counts/records in the target database.

Use the helper script to run the first three steps automatically:

```bash
SOURCE_DATABASE_URL=sqlite:///./blog.db \\
TARGET_DATABASE_URL=postgresql+psycopg://blog_admin:blog_admin@localhost:5432/blog_admin \\
  ./scripts/migrate_to_postgres.sh
```

You can also run the migration locally with:

```bash
SOURCE_DATABASE_URL=mysql+pymysql://blog_admin:blog_admin@localhost:3306/blog_admin?charset=utf8mb4 \\
TARGET_DATABASE_URL=postgresql+psycopg://blog_admin:blog_admin@localhost:5432/blog_admin \\
  python scripts/migrate_data.py
```

## Caching

Read-heavy endpoints leverage a small cache layer. By default an in-memory cache is used. To maximize throughput set
`BLOG_CACHE_URL` to a Redis connection string (for example `redis://localhost:6379/0`) or the Compose-provided
`redis://redis:6379/0`, and optionally tune `BLOG_CACHE_TTL`.

## Docker Compose

An optional `docker-compose.yml` is provided to spin up the app alongside MySQL and Redis.
For PostgreSQL, use `docker/docker-compose.postgres.yml`.

```bash
cp .env.example .env
docker-compose up --build
```

The services map the application to `http://localhost:8001` and expose MySQL on `localhost:3306` with the credentials defined in `.env` and Redis on `localhost:6379`.

To run PostgreSQL instead:

```bash
cp .env.example .env
docker-compose -f docker/docker-compose.postgres.yml up --build
```

For local (non-Docker) usage, point `BLOG_DATABASE_URL` to your database host (for example `localhost:5432` for
PostgreSQL or `localhost:3306` for MySQL) and run `make run`.
