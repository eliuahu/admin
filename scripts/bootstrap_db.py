"""Create database tables for the blog admin app."""

from blog_admin.db import init_db


def main() -> None:
    init_db()
    print("Database tables ensured.")


if __name__ == "__main__":
    main()
