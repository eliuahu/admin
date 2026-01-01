import importlib
import os
import sys
from pathlib import Path

import pytest

os.environ.setdefault("BLOG_DATABASE_URL", "sqlite:///./test.db")
os.environ.setdefault("BLOG_CACHE_URL", "")
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def refresh_modules():
    db = importlib.reload(importlib.import_module("blog_admin.db"))
    models = importlib.reload(importlib.import_module("blog_admin.models"))
    db.init_db()
    repo = importlib.reload(importlib.import_module("blog_admin.repository"))
    return db, models, repo


def reset_database():
    db, models, _repo = refresh_modules()
    models.Base.metadata.drop_all(bind=db.engine)
    models.Base.metadata.create_all(bind=db.engine)


@pytest.fixture(autouse=True)
def _clean_database():
    reset_database()
    yield
    reset_database()


@pytest.fixture()
def app_client():
    from starlette.testclient import TestClient

    # Reload everything so the app picks up the in-memory database
    app_module = importlib.import_module("blog_admin.app")
    importlib.reload(app_module)
    reset_database()
    client = TestClient(app_module.app)
    return client


@pytest.fixture()
def portfolio_service():
    from blog_admin.repository import PortfolioMaterialService

    # use a fresh instance for isolation
    return PortfolioMaterialService()
