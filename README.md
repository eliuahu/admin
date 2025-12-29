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
- `BLOG_DATABASE_URL` — database URL for SQLAlchemy (defaults to `sqlite:///./blog.db`).
- `PORT` — override default `8001` when using `make run`.

## Database setup

The app will create its tables automatically on startup, but you can also run the bootstrap script directly:

```bash
python scripts/bootstrap_db.py
```

To import existing JSON posts from `BLOG_DATA_DIR` into the database, run:

```bash
python scripts/import_json_posts.py
```
