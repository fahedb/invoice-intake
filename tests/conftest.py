import pgserver
import psycopg
import pytest
from fastapi.testclient import TestClient

KEY = "test-key"


@pytest.fixture(scope="session")
def database(tmp_path_factory):
    server = pgserver.get_server(tmp_path_factory.mktemp("pg") / "data", cleanup_mode="stop")
    yield server.get_uri()
    server.cleanup()


@pytest.fixture
def client(database, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", database)
    monkeypatch.setenv("INTAKE_API_KEY", KEY)
    monkeypatch.setenv("EXTRACTOR", "demo")
    from app.main import app

    with TestClient(app, headers={"X-API-Key": KEY}) as test_client:
        yield test_client
    with psycopg.connect(database) as db:
        db.execute("TRUNCATE invoices")
