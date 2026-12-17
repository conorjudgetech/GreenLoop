import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import web
from app.config import Settings


@pytest.fixture
def site(tmp_path):
    (tmp_path / "index.html").write_text("<div id=root></div>")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("console.log(1)")
    app = FastAPI()

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    web.serve(app, str(tmp_path))
    return TestClient(app)


def test_the_web_app_is_served_at_the_root(site):
    r = site.get("/")
    assert r.status_code == 200
    assert "root" in r.text


def test_a_screen_of_the_web_app_gets_its_index_page(site):
    for path in ("/home", "/p/3f0c2b7e-1d2a-4c55-9f00-0b3c1e2d4a5b", "/deals/new"):
        r = site.get(path)
        assert r.status_code == 200, path
        assert "root" in r.text


def test_a_built_file_is_served_as_itself(site):
    r = site.get("/assets/app.js")
    assert r.status_code == 200
    assert r.text == "console.log(1)"


def test_a_missing_file_is_not_answered_with_the_index_page(site):
    assert site.get("/assets/gone.js").status_code == 404


def test_the_api_keeps_its_own_routes_and_missing_ones_stay_missing(site):
    assert site.get("/api/health").json() == {"status": "ok"}
    assert site.get("/api/nowhere").status_code == 404
    assert site.post("/api/nowhere").status_code == 404


def test_the_web_app_is_off_unless_a_folder_is_set():
    assert Settings({}).web_dir == ""
    assert Settings({"WEB_DIR": "/srv/web"}).web_dir == "/srv/web"
