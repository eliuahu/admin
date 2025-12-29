"""Import existing JSON posts into the configured database."""

from blog_admin.config import DATA_DIR
from blog_admin.db import init_db
from blog_admin.repository import create_post, ensure_unique_slug, get_post_by_slug
from blog_admin.utils import read_json, slugify, strip_tags_keep_text, utc_now_iso


def main() -> None:
    init_db()
    imported = 0
    skipped = 0
    for path in DATA_DIR.glob("*.json"):
        data = read_json(path)
        raw_slug = data.get("slug") or path.stem
        slug = ensure_unique_slug(slugify(raw_slug))

        if get_post_by_slug(slug):
            skipped += 1
            continue

        title = str(data.get("title") or path.stem)
        content_html = str(data.get("content_html") or "")
        description = str(data.get("description") or "").strip()
        if not description:
            description = strip_tags_keep_text(content_html).strip()[:160]

        tags = data.get("tags") or []
        if not isinstance(tags, list):
            tags = []
        tags = [str(t).strip() for t in tags if str(t).strip()]

        created_at = str(data.get("created_at") or utc_now_iso())
        updated_at = str(data.get("updated_at") or created_at)

        create_post(
            slug=slug,
            title=title,
            description=description,
            content_html=content_html,
            tags=tags,
            created_at=created_at,
            updated_at=updated_at,
        )
        imported += 1

    print(f"Imported {imported} posts, skipped {skipped} existing entries.")


if __name__ == "__main__":
    main()
