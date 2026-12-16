import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "test.db"))
    with TestClient(app) as c:  # context manager runs lifespan -> init_db
        yield c


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_create_and_redirect(client):
    r = client.post("/links", json={"url": "https://example.com/some/long/path"})
    assert r.status_code == 201
    code = r.json()["code"]
    assert len(code) == 7

    r = client.get(f"/{code}", follow_redirects=False)
    assert r.status_code == 302
    assert r.headers["location"] == "https://example.com/some/long/path"


def test_click_counter(client):
    code = client.post("/links", json={"url": "https://example.com"}).json()["code"]
    for _ in range(3):
        client.get(f"/{code}", follow_redirects=False)
    assert client.get(f"/links/{code}").json()["clicks"] == 3


def test_custom_code_and_conflict(client):
    r = client.post("/links", json={"url": "https://example.com", "custom_code": "my-link"})
    assert r.status_code == 201
    r = client.post("/links", json={"url": "https://other.com", "custom_code": "my-link"})
    assert r.status_code == 409


def test_reserved_and_invalid_codes(client):
    for bad in ("links", "a", "has space"):
        r = client.post("/links", json={"url": "https://example.com", "custom_code": bad})
        assert r.status_code == 400


def test_invalid_url_rejected(client):
    assert client.post("/links", json={"url": "not-a-url"}).status_code == 422


def test_list_and_delete(client):
    code = client.post("/links", json={"url": "https://example.com"}).json()["code"]
    assert len(client.get("/links").json()) == 1
    assert client.delete(f"/links/{code}").status_code == 204
    assert client.get(f"/links/{code}").status_code == 404
    assert client.delete(f"/links/{code}").status_code == 404


def test_unknown_code_404(client):
    assert client.get("/nope123", follow_redirects=False).status_code == 404
