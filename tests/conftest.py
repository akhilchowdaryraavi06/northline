from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.settings import Settings


@pytest.fixture
def client(tmp_path: Path):
    settings = Settings(
        db_url="sqlite:///" + (tmp_path / "t.db").as_posix(),
        secret="test-secret",
        uploads_dir=str(tmp_path / "uploads"),
        integration_key="demo-uipath-key",
        data_dir=str(tmp_path),
    )
    app = create_app(settings)
    with TestClient(app) as test_client:
        yield test_client


def login(client, email="maya.chen@northline.example"):
    response = client.post("/api/auth/login", json={"email": email, "password": "Northline#2026"})
    assert response.status_code == 200, response.text
    return {"Authorization": "Bearer " + response.json()["token"]}
