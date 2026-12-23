"""Tests run against TEST_DATABASE_URL only, and wipe it."""

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_session
from app.main import app

ROOT = Path(__file__).resolve().parent.parent
TABLES = ("purchases", "autopay", "autopay_audit")


@pytest.fixture(scope="session")
def engine():
    test_url = get_settings().test_database_url
    if test_url is None:
        pytest.exit("Set TEST_DATABASE_URL to run the tests.", returncode=1)
    url = test_url.get_secret_value()
    # The tables are dropped and recreated, so refuse anything not clearly a test database.
    if not (make_url(url).database or "").endswith("_test"):
        pytest.exit("TEST_DATABASE_URL must name a database ending in _test.", returncode=1)

    alembic_config = Config(str(ROOT / "alembic.ini"))
    alembic_config.attributes["database_url"] = url
    command.downgrade(alembic_config, "base")
    command.upgrade(alembic_config, "head")

    engine = create_engine(url, pool_size=20)
    yield engine
    engine.dispose()


@pytest.fixture
def clean_db(engine):
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE autopay_audit, autopay, purchases RESTART IDENTITY"))
    return engine


@pytest.fixture
def client(clean_db):
    def session_on_test_db():
        with Session(clean_db) as session:
            yield session

    api_key = get_settings().service_api_key.get_secret_value()
    app.dependency_overrides[get_session] = session_on_test_db
    with TestClient(app, headers={"X-API-Key": api_key}) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def snapshot(clean_db):
    """Every row of every table, with xmin, which changes on any UPDATE."""

    def take():
        with clean_db.connect() as conn:
            return {
                table: [
                    tuple(row)
                    for row in conn.execute(text(f"SELECT xmin::text, * FROM {table} ORDER BY id"))
                ]
                for table in TABLES
            }

    return take
