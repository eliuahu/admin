import base64


def _admin_headers():
    token = base64.b64encode(b"admin:admin").decode("ascii")
    return {"Authorization": f"Basic {token}"}


def test_public_material_listing_and_detail(app_client):
    payload = {
        "slug": "public-case",
        "title": "Public Case",
        "summary": "Summary",
        "content_html": "<p>body</p>",
        "taxonomy_slugs": ["industry-ai"],
        "seo_title": "seo",
        "seo_description": "desc",
        "status": "published",
        "published_at": "2020-01-01",
    }
    created = app_client.post("/api/admin/materials", json=payload, headers=_admin_headers())
    assert created.status_code == 201

    listing = app_client.get("/api/portfolio/materials")
    assert listing.status_code == 200
    listing_body = listing.json()
    assert listing_body["total"] == 1
    assert listing_body["items"][0]["slug"] == payload["slug"]

    detail = app_client.get(f"/api/portfolio/materials/{payload['slug']}")
    assert detail.status_code == 200
    assert detail.json()["slug"] == payload["slug"]


def test_public_material_listing_with_plural_filters(app_client):
    payload = {
        "slug": "filtered-case",
        "title": "Filtered Case",
        "summary": "Summary",
        "content_html": "<p>body</p>",
        "taxonomy_slugs": ["service-support", "industry-ai"],
        "seo_title": "seo",
        "seo_description": "desc",
        "status": "published",
        "published_at": "2020-01-01",
    }
    created = app_client.post("/api/admin/materials", json=payload, headers=_admin_headers())
    assert created.status_code == 201

    listing = app_client.get("/api/portfolio/materials", params={"services[]": "service-support"})
    assert listing.status_code == 200
    listing_body = listing.json()
    assert listing_body["total"] == 1
    assert listing_body["items"][0]["slug"] == payload["slug"]


def test_public_taxonomies_endpoint(app_client):
    response = app_client.get("/api/portfolio/taxonomies")
    assert response.status_code == 200
    assert response.json() == []
