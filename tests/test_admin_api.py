import base64


def _admin_headers():
    token = base64.b64encode(b"admin:admin").decode("ascii")
    return {"Authorization": f"Basic {token}"}


def test_admin_materials_requires_auth(app_client):
    response = app_client.get("/api/admin/materials")
    assert response.status_code == 401


def test_admin_material_crud_cycle(app_client):
    # create
    payload = {
        "slug": "api-test",
        "title": "API Test",
        "summary": "s",
        "content_html": "<p>body</p>",
        "taxonomy_slugs": [],
        "seo_title": "seo",
        "seo_description": "desc",
        "status": "draft",
        "published_at": "2020-01-01",
    }
    created = app_client.post("/api/admin/materials", json=payload, headers=_admin_headers())
    assert created.status_code == 201
    assert created.json()["slug"] == "api-test"

    # update
    update_resp = app_client.put(
        "/api/admin/materials/api-test",
        json={"title": "Updated", "status": "published", "summary": "updated"},
        headers=_admin_headers(),
    )
    assert update_resp.status_code == 200
    assert update_resp.json()["title"] == "Updated"
    assert update_resp.json()["status"] == "published"

    # list
    listed = app_client.get("/api/admin/materials", headers=_admin_headers())
    assert listed.status_code == 200
    body = listed.json()
    assert body["total"] == 1
    assert body["items"][0]["slug"] == "api-test"

    # delete
    delete_resp = app_client.delete("/api/admin/materials/api-test", headers=_admin_headers())
    assert delete_resp.status_code == 200
    assert delete_resp.json()["ok"] is True

    # ensure gone
    missing = app_client.get("/api/admin/materials", headers=_admin_headers())
    assert missing.json()["total"] == 0
