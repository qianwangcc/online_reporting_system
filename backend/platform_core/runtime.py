from __future__ import annotations

import time
from pathlib import Path

from sqlalchemy import create_engine, event, inspect
from sqlalchemy.exc import IntegrityError, OperationalError, ProgrammingError
from sqlalchemy.orm import sessionmaker

from platform_core.models import Base
from platform_core.platform_config import PlatformConfig, load_platform_config
from platform_core.settings import Settings
from platform_core.storage import ObjectStore, build_storage


class AppContext:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.config: PlatformConfig = load_platform_config(settings.config_path)
        self.engine = _engine(settings.database_url)
        _create_schema(self.engine)
        self.session_factory = sessionmaker(bind=self.engine, autoflush=False, expire_on_commit=False)
        self.storage: ObjectStore = build_storage(settings, self.config)

    def read_config(self) -> PlatformConfig:
        self.config = load_platform_config(self.settings.config_path)
        return self.config


def _engine(url: str):
    if url.startswith("sqlite:///"):
        path = url.removeprefix("sqlite:///")
        if path and path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    engine = create_engine(url, pool_pre_ping=True, connect_args=connect_args)
    if url.startswith("sqlite"):

        def _fk_on(dbapi_connection, _record) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        event.listen(engine, "connect", _fk_on)
    return engine


def _create_schema(engine) -> None:
    """Create tables, retrying when several processes start against an empty Postgres."""
    for attempt in range(12):
        try:
            Base.metadata.create_all(engine)
            _ensure_columns(engine)
            return
        except (IntegrityError, OperationalError, ProgrammingError):
            if inspect(engine).has_table("users") and inspect(engine).has_table("jobs"):
                _ensure_columns(engine)
                return
            if attempt == 11:
                raise
            time.sleep(0.4 * (attempt + 1))


def _ensure_columns(engine) -> None:
    """Add columns introduced after the first deploy (create_all does not alter)."""
    if not inspect(engine).has_table("stored_files"):
        return
    existing = {column["name"] for column in inspect(engine).get_columns("stored_files")}
    statements: list[str] = []
    if "genome_build" not in existing:
        statements.append("ALTER TABLE stored_files ADD COLUMN genome_build VARCHAR(20) DEFAULT ''")
    if "panel" not in existing:
        statements.append("ALTER TABLE stored_files ADD COLUMN panel VARCHAR(40) DEFAULT ''")
    if not statements:
        return
    from sqlalchemy import text

    with engine.begin() as conn:
        for statement in statements:
            conn.execute(text(statement))


def build_context(settings: Settings) -> AppContext:
    return AppContext(settings)
