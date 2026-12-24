"""
Phase 1 TDVC Test Suite: PostgreSQL / PgBouncer support, dialect-safe models,
rate limiting, CORS configuration, and dynamic SystemSetting endpoints.
"""
import os
import sys
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

# Ensure webai_api_server is importable regardless of pytest working directory
API_DIR = Path(__file__).resolve().parent
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

# Use an isolated SQLite DB for module import during tests if DATABASE_URL isn't set to SQLite
_TEST_TMP_DIR = tempfile.mkdtemp(prefix="webai_phase1_test_")
os.environ["DATABASE_URL"] = f"sqlite:///{os.path.join(_TEST_TMP_DIR, 'import_default.db')}"
os.environ.setdefault("CORS_ORIGINS", "http://localhost:8080,http://127.0.0.1:8080")


def test_normalize_database_url_and_pgbouncer_pool():
    """Verify URL normalization for postgres://, postgresql://, sqlite://, and legacy MSSQL ODBC."""
    import database

    assert database.normalize_database_url(
        "postgres://user:secret@db.supabase.co:5432/postgres"
    ) == "postgresql+psycopg2://user:secret@db.supabase.co:5432/postgres"

    assert database.normalize_database_url(
        "postgresql://user:secret@aws-0-ap-south-1.pooler.supabase.com:6543/postgres"
    ) == "postgresql+psycopg2://user:secret@aws-0-ap-south-1.pooler.supabase.com:6543/postgres"

    assert database.normalize_database_url(
        "postgresql+psycopg2://user:secret@host:5432/mydb"
    ) == "postgresql+psycopg2://user:secret@host:5432/mydb"

    assert database.normalize_database_url(
        "sqlite:///./local_test.db"
    ) == "sqlite:///./local_test.db"

    legacy_odbc = "DRIVER={ODBC Driver 17 for SQL Server};SERVER=sweet\\MSSQL;DATABASE=webai;UID=sa;PWD=pw;"
    normalized_odbc = database.normalize_database_url(legacy_odbc)
    assert normalized_odbc.startswith("mssql+pyodbc:///?odbc_connect=")

    already_odbc = "mssql+pyodbc:///?odbc_connect=DRIVER%3D%7BSQL+Server%7D"
    assert database.normalize_database_url(already_odbc) == already_odbc

    # PgBouncer port 6543 must select NullPool
    pgbouncer_engine = database.build_engine(
        "postgresql://user:secret@aws-0-ap-south-1.pooler.supabase.com:6543/postgres"
    )
    try:
        assert isinstance(pgbouncer_engine.pool, NullPool)
    finally:
        pgbouncer_engine.dispose()


def test_postgres_compatible_models_insert_and_indexes(tmp_path):
    """Verify ExecutionHistory, ExecutionLog, HITLMemory, and SystemSetting insert cleanly and have composite indexes."""
    import database
    import models

    db_file = tmp_path / "models_test.db"
    test_engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
    )
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)

    database.Base.metadata.create_all(bind=test_engine)

    # Inspect tables and composite indexes
    inspector = inspect(test_engine)
    tables = set(inspector.get_table_names())
    assert "system_settings" in tables
    assert "execution_history" in tables
    assert "execution_logs" in tables
    assert "hitl_learned_memory" in tables

    exec_indexes = {idx["name"]: tuple(idx["column_names"]) for idx in inspector.get_indexes("execution_history")}
    assert ("automation_id", "status") in exec_indexes.values()

    hitl_indexes = {idx["name"]: tuple(idx["column_names"]) for idx in inspector.get_indexes("hitl_learned_memory")}
    assert ("domain", "url_pattern") in hitl_indexes.values()

    # Ensure FetchedValue is NOT forcing PostgreSQL RETURNING errors on *_ist columns
    pg_dialect = postgresql.dialect()
    for table_cls in (models.ExecutionHistory, models.ExecutionLog, models.HITLMemory):
        insert_sql = str(table_cls.__table__.insert().compile(dialect=pg_dialect))
        assert "_ist" not in insert_sql or "RETURNING" not in insert_sql

    db = TestingSession()
    try:
        user = models.User(
            username="pg_tester",
            email="pg_tester@example.com",
            password_hash="hashed_pw",
            api_key="test-api-key-pg",
        )
        db.add(user)
        db.commit()
        db.refresh(user)

        automation = models.Automation(
            user_id=user.id,
            name="PG Compat Flow",
            steps_json=[{"action": "open", "url": "https://example.com"}],
        )
        db.add(automation)
        db.commit()
        db.refresh(automation)

        execution = models.ExecutionHistory(
            automation_id=automation.id,
            user_id=user.id,
            status="running",
        )
        db.add(execution)
        db.commit()
        db.refresh(execution)
        assert execution.id is not None

        log_row = models.ExecutionLog(
            execution_id=execution.id,
            automation_id=automation.id,
            level="INFO",
            source="api",
            message="PostgreSQL compatible log insert",
        )
        db.add(log_row)
        db.commit()
        db.refresh(log_row)
        assert log_row.id is not None

        hitl = models.HITLMemory(
            user_id=user.id,
            automation_id=automation.id,
            skill_name="login_flow",
            url_pattern="https://example.com/login",
            domain="example.com",
            learned_steps_json=[{"action": "click", "target": "Sign In"}],
        )
        db.add(hitl)
        db.commit()
        db.refresh(hitl)
        assert hitl.id is not None
    finally:
        db.close()
        test_engine.dispose()


@pytest.fixture()
def api_client(tmp_path):
    """Provide an isolated FastAPI TestClient backed by a temporary SQLite database."""
    import database
    import main

    db_file = tmp_path / "api_test.db"
    test_engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
    )
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    database.Base.metadata.create_all(bind=test_engine)

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    main.app.dependency_overrides[database.get_db] = override_get_db
    # Reset limiter storage between tests to prevent cross-test 429 bleed
    if hasattr(main.app.state, "limiter") and hasattr(main.app.state.limiter, "reset"):
        main.app.state.limiter.reset()

    with TestClient(main.app) as client:
        yield client

    main.app.dependency_overrides.clear()
    test_engine.dispose()


def test_get_settings_seeds_industrial_defaults(api_client):
    """GET /settings should seed and return all 12 runtime configuration defaults."""
    resp = api_client.get("/settings")
    assert resp.status_code == 200
    payload = resp.json()
    assert "settings" in payload

    by_key = {item["key"]: item["value"] for item in payload["settings"]}
    expected_defaults = {
        "vision_provider": "kimi_k3",
        "vision_model": "kimi-k3",
        "llm_temperature": "0.2",
        "action_timeout_ms": "10000",
        "page_load_timeout_ms": "30000",
        "subprocess_timeout_sec": "600",
        "max_llm_rounds": "12",
        "max_actions_per_round": "6",
        "hitl_threshold": "2",
        "voice_model": "whisper",
        "storage_backend": "local",
        "gcs_bucket_name": "webai-enterprise-artifacts-demo",
    }
    for key, expected_val in expected_defaults.items():
        assert by_key.get(key) == expected_val


def test_put_settings_updates_runtime_config_live(api_client):
    """PUT /settings should update Vision LLM provider, model, timeouts, and round caps live."""
    # Seed defaults first
    seed_resp = api_client.get("/settings")
    assert seed_resp.status_code == 200

    update_payload = {
        "settings": [
            {"key": "vision_provider", "value": "gemini", "category": "llm"},
            {"key": "vision_model", "value": "gemini-2.5-pro", "category": "llm"},
            {"key": "action_timeout_ms", "value": "15000", "category": "timeouts"},
            {"key": "max_llm_rounds", "value": "20", "category": "guardrails"},
        ]
    }
    put_resp = api_client.put("/settings", json=update_payload)
    assert put_resp.status_code == 200

    by_key = {item["key"]: item["value"] for item in put_resp.json()["settings"]}
    assert by_key["vision_provider"] == "gemini"
    assert by_key["vision_model"] == "gemini-2.5-pro"
    assert by_key["action_timeout_ms"] == "15000"
    assert by_key["max_llm_rounds"] == "20"

    # Subsequent GET must reflect persisted changes and preserve untouched defaults
    get_resp = api_client.get("/settings")
    assert get_resp.status_code == 200
    persisted = {item["key"]: item["value"] for item in get_resp.json()["settings"]}
    assert persisted["vision_provider"] == "gemini"
    assert persisted["vision_model"] == "gemini-2.5-pro"
    assert persisted["action_timeout_ms"] == "15000"
    assert persisted["max_llm_rounds"] == "20"
    assert persisted["storage_backend"] == "local"


def test_rate_limiting_middleware_active_on_health_and_settings(api_client):
    """Rate limiter (120/minute) must be active on /health and /settings."""
    import main
    from slowapi import Limiter

    assert hasattr(main.app.state, "limiter")
    assert isinstance(main.app.state.limiter, Limiter)

    health_resp = api_client.get("/health")
    assert health_resp.status_code == 200
    assert health_resp.json()["status"] == "healthy"

    # Exhaust the 120/minute limit on /settings and verify HTTP 429 is enforced
    statuses = [api_client.get("/settings").status_code for _ in range(125)]
    assert 429 in statuses
