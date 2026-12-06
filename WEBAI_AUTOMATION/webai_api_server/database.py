"""
Database configuration and session management for Supabase PostgreSQL, SQLite, and MSSQL.

This file connects the WebAI API server to the configured database backend.
It supports:
1. Normalizing `DATABASE_URL` across PostgreSQL (`postgres://`, `postgresql://`,
   `postgresql+psycopg2://`), SQLite (`sqlite:///...`), and legacy MSSQL ODBC strings.
2. Configuring SQLAlchemy `NullPool` with SSL and `pool_pre_ping=True` when Supabase
   PgBouncer transaction pooling (port `6543` or `USE_PGBOUNCER=true`) is active.
3. Providing `get_db()`, `init_db()`, and `test_connection()` for FastAPI routes
   and startup scripts.
"""
from sqlalchemy import create_engine, Engine
from sqlalchemy.orm import sessionmaker, declarative_base, Session
from sqlalchemy.pool import NullPool
import os
import urllib.parse
from typing import Generator, Optional
from dotenv import load_dotenv

# Load environment variables
load_dotenv()


def normalize_database_url(raw_url: str) -> str:
    """
    Normalize a raw database URL or legacy MSSQL ODBC string for SQLAlchemy.

    Args:
        raw_url (str): Raw connection string from `DATABASE_URL`.

    Returns:
        str: SQLAlchemy-compatible connection URL.
    """
    url = (raw_url or "").strip()
    if not url:
        raise ValueError("DATABASE_URL not found in environment variables")

    if url.startswith("postgres://"):
        return "postgresql+psycopg2://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg2://" + url[len("postgresql://"):]
    if url.startswith(("postgresql+psycopg2://", "sqlite://", "mssql+pyodbc://")):
        return url

    # Legacy raw MSSQL ODBC connection string (e.g. DRIVER={...};SERVER=...;)
    return f"mssql+pyodbc:///?odbc_connect={urllib.parse.quote_plus(url)}"


def build_engine(raw_url: Optional[str] = None) -> Engine:
    """
    Create a SQLAlchemy Engine tuned for the target database dialect and pooling mode.

    When `:6543/` is detected in the URL or `USE_PGBOUNCER=true` is set, configures
    `NullPool` and `pool_pre_ping=True` with SSL for Supabase PgBouncer transaction pooling.

    Args:
        raw_url (Optional[str]): Optional database URL override. Defaults to `DATABASE_URL`.

    Returns:
        Engine: Configured SQLAlchemy Engine instance.
    """
    target_raw = raw_url if raw_url is not None else os.getenv("DATABASE_URL", "")
    connection_url = normalize_database_url(target_raw)
    echo_enabled = os.getenv("DB_ECHO", "false").strip().lower() in ("1", "true", "yes")
    use_pgbouncer = (":6543/" in connection_url) or (
        os.getenv("USE_PGBOUNCER", "false").strip().lower() in ("1", "true", "yes")
    )

    if connection_url.startswith("postgresql"):
        sslmode = os.getenv("DB_SSLMODE", "require" if use_pgbouncer else "prefer")
        connect_args = {"sslmode": sslmode}
        if use_pgbouncer:
            return create_engine(
                connection_url,
                echo=echo_enabled,
                poolclass=NullPool,
                pool_pre_ping=True,
                connect_args=connect_args,
            )
        return create_engine(
            connection_url,
            echo=echo_enabled,
            pool_pre_ping=True,
            connect_args=connect_args,
        )

    if connection_url.startswith("sqlite"):
        return create_engine(
            connection_url,
            echo=echo_enabled,
            connect_args={"check_same_thread": False},
        )

    # Legacy MSSQL ODBC settings
    return create_engine(
        connection_url,
        echo=echo_enabled,
        pool_pre_ping=True,
        connect_args={"timeout": 30},
    )


# Get database URL from environment
DATABASE_URL = os.getenv("DATABASE_URL")

if not DATABASE_URL:
    raise ValueError("DATABASE_URL not found in environment variables")

connection_url = normalize_database_url(DATABASE_URL)

# Create shared engine
engine = build_engine(DATABASE_URL)

# Create session factory
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Base class for models
Base = declarative_base()


# Dependency for FastAPI routes
def get_db() -> Generator[Session, None, None]:
    """
    FastAPI dependency that yields a database session for one request.

    FastAPI calls this once per incoming HTTP request. The function opens a
    session, hands it to the route handler (via `Depends(get_db)`), and then
    closes the session in the `finally` block — even if the handler raised
    an exception. This prevents connection leaks.

    Yields:
        Session: An open SQLAlchemy session bound to the configured engine.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """
    Create every database table defined in `models.py` if it doesn't exist.

    Imports `models` for its side effect (registering the table classes on
    `Base.metadata`), then asks SQLAlchemy to run `CREATE TABLE IF NOT EXISTS`
    for each one. Safe to call repeatedly — existing tables are left alone.
    """
    import models  # Import models to register them
    Base.metadata.create_all(bind=engine)
    print("Database tables created successfully!")


def test_connection() -> bool:
    """
    Run a trivial query (`SELECT 1`) to confirm the database is reachable.

    Used on server startup (see `main.py` -> `startup()`) and by
    `init_db.py` before creating tables.

    Returns:
        bool: True if the query succeeded, False if the connection failed.
    """
    from sqlalchemy import text
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        print("Database connection successful!")
        return True
    except Exception as e:
        print(f"Database connection failed: {e}")
        return False
