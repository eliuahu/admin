from typing import List

from blog_admin.models import PortfolioMaterial


class TestPortfolioMaterialService:
    def test_create_and_get_material(self, portfolio_service):
        created = portfolio_service.create_material(
            slug="first-case",
            title="First Case",
            summary="Overview",
            content_html="<p>content</p>",
            taxonomy_slugs=["a", "b"],
            seo_title="SEO",
            seo_description="Desc",
            status="draft",
            published_at="2020-01-01",
        )

        fetched = portfolio_service.get_material_by_slug(created.slug)
        assert fetched is not None
        assert fetched.slug == created.slug
        assert fetched.title == "First Case"
        assert fetched.taxonomy_slugs == ["a", "b"]

    def test_update_material(self, portfolio_service):
        portfolio_service.create_material(
            slug="update-me",
            title="Old",
            summary="Old",
            content_html="old",
            taxonomy_slugs=[],
            seo_title="Old",
            seo_description="Old",
            status="draft",
            published_at="2020-01-01",
        )

        updated = portfolio_service.update_material(
            "update-me",
            title="New Title",
            summary="New Summary",
            taxonomy_slugs=["x"],
            status="published",
        )

        assert updated is not None
        assert updated.title == "New Title"
        assert updated.summary == "New Summary"
        assert updated.taxonomy_slugs == ["x"]
        assert updated.status == "published"

    def test_list_materials_orders_and_counts(self, portfolio_service):
        def make(slug: str, title: str) -> PortfolioMaterial:
            return portfolio_service.create_material(
                slug=slug,
                title=title,
                summary="s",
                content_html="c",
                taxonomy_slugs=[],
                seo_title="seo",
                seo_description="desc",
                status="draft",
                published_at="2020-01-01",
            )

        created: List[PortfolioMaterial] = [make(f"slug-{i}", f"Title {i}") for i in range(3)]

        materials, total = portfolio_service.list_materials(page=1, page_size=2)
        assert total == 3
        assert len(materials) == 2

        materials_page2, _ = portfolio_service.list_materials(page=2, page_size=2)
        returned = [m.slug for m in materials + materials_page2]
        assert set(returned) == {m.slug for m in created}

    def test_delete_material(self, portfolio_service):
        portfolio_service.create_material(
            slug="remove-me",
            title="To Remove",
            summary="s",
            content_html="c",
            taxonomy_slugs=[],
            seo_title="seo",
            seo_description="desc",
            status="draft",
            published_at="2020-01-01",
        )

        assert portfolio_service.delete_material("remove-me") is True
        assert portfolio_service.get_material_by_slug("remove-me") is None

    def test_ensure_unique_slug(self, portfolio_service):
        portfolio_service.create_material(
            slug="dup",
            title="dup",
            summary="s",
            content_html="c",
            taxonomy_slugs=[],
            seo_title="seo",
            seo_description="desc",
            status="draft",
            published_at="2020-01-01",
        )

        unique = portfolio_service.ensure_unique_slug("dup")
        assert unique == "dup-2"
