import json
from datetime import datetime, timezone
from typing import List, Optional
import sqlalchemy as sa
from sqlalchemy import text
from cqrs.events import DomainEvent


class EventStore:
    def __init__(self, db_path_or_uri: Optional[str] = None):
        if not db_path_or_uri:
            from config import get_config
            db_path_or_uri = get_config().SQLALCHEMY_DATABASE_URI

        self.db_path_or_uri = db_path_or_uri
        uri = self.db_path_or_uri

        if uri == ":memory:" or uri == "sqlite:///:memory:":
            uri = "sqlite:///:memory:"
            from sqlalchemy.pool import StaticPool
            self.engine = sa.create_engine(
                uri,
                connect_args={"check_same_thread": False},
                poolclass=StaticPool,
            )
        elif not ("://" in uri):
            uri = f"sqlite:///{uri}"
            self.engine = sa.create_engine(uri, connect_args={"check_same_thread": False})
        elif uri.startswith("sqlite"):
            self.engine = sa.create_engine(uri, connect_args={"check_same_thread": False})
        else:
            # MS SQL Server (Somee) or external database
            self.engine = sa.create_engine(
                uri,
                pool_pre_ping=True,
                pool_recycle=1800,
            )

        self._init_db()

    def _init_db(self):
        import time
        max_attempts = 3
        for attempt in range(1, max_attempts + 1):
            try:
                with self.engine.begin() as conn:
                    if self.engine.dialect.name == "sqlite":
                        conn.execute(text("""
                            CREATE TABLE IF NOT EXISTS event_store (
                                event_id TEXT PRIMARY KEY,
                                stream_id TEXT NOT NULL,
                                stream_type TEXT NOT NULL,
                                version INTEGER NOT NULL,
                                event_type TEXT NOT NULL,
                                payload TEXT NOT NULL,
                                metadata TEXT,
                                created_at TEXT NOT NULL
                            )
                        """))
                        conn.execute(text("CREATE INDEX IF NOT EXISTS idx_stream ON event_store(stream_id, version)"))
                        conn.execute(text("CREATE INDEX IF NOT EXISTS idx_event_type ON event_store(event_type)"))
                        conn.execute(text("CREATE INDEX IF NOT EXISTS idx_created_at ON event_store(created_at)"))
                    elif self.engine.dialect.name == "mssql":
                        conn.execute(text("""
                            IF OBJECT_ID('dbo.event_store', 'U') IS NULL
                            BEGIN
                                CREATE TABLE dbo.event_store (
                                    event_id VARCHAR(36) PRIMARY KEY,
                                    stream_id VARCHAR(64) NOT NULL,
                                    stream_type VARCHAR(32) NOT NULL,
                                    version INT NOT NULL,
                                    event_type VARCHAR(64) NOT NULL,
                                    payload NVARCHAR(MAX) NOT NULL,
                                    metadata NVARCHAR(MAX),
                                    created_at DATETIME2 DEFAULT GETUTCDATE()
                                );
                                CREATE NONCLUSTERED INDEX idx_stream ON dbo.event_store(stream_id, version);
                                CREATE NONCLUSTERED INDEX idx_event_type ON dbo.event_store(event_type);
                                CREATE NONCLUSTERED INDEX idx_created_at ON dbo.event_store(created_at);
                            END
                        """))
                break
            except Exception:
                if attempt == max_attempts:
                    raise
                time.sleep(1.5 * attempt)

    def append(self, event: DomainEvent) -> DomainEvent:
        with self.engine.begin() as conn:
            res = conn.execute(
                text("SELECT MAX(version) as max_v FROM event_store WHERE stream_id = :stream_id"),
                {"stream_id": event.stream_id}
            ).fetchone()
            current_version = res[0] if res and res[0] is not None else 0
            event.version = current_version + 1

            conn.execute(
                text("""
                    INSERT INTO event_store (
                        event_id, stream_id, stream_type, version, event_type, payload, metadata, created_at
                    ) VALUES (
                        :event_id, :stream_id, :stream_type, :version, :event_type, :payload, :metadata, :created_at
                    )
                """),
                {
                    "event_id": event.event_id,
                    "stream_id": event.stream_id,
                    "stream_type": event.stream_type,
                    "version": event.version,
                    "event_type": event.event_type,
                    "payload": json.dumps(event.payload, ensure_ascii=False),
                    "metadata": json.dumps(event.metadata, ensure_ascii=False),
                    "created_at": event.created_at,
                }
            )
            return event

    def get_stream(self, stream_id: str) -> List[DomainEvent]:
        with self.engine.connect() as conn:
            rows = conn.execute(
                text("SELECT * FROM event_store WHERE stream_id = :stream_id ORDER BY version ASC"),
                {"stream_id": stream_id}
            ).mappings().all()
            return [DomainEvent.from_dict(dict(r)) for r in rows]

    def get_all_events(self, event_type: Optional[str] = None) -> List[DomainEvent]:
        with self.engine.connect() as conn:
            if event_type:
                rows = conn.execute(
                    text("SELECT * FROM event_store WHERE event_type = :event_type ORDER BY created_at ASC"),
                    {"event_type": event_type}
                ).mappings().all()
            else:
                rows = conn.execute(
                    text("SELECT * FROM event_store ORDER BY created_at ASC")
                ).mappings().all()
            return [DomainEvent.from_dict(dict(r)) for r in rows]

    def sync_token(self) -> str:
        """Fingerprint of the append-only log, used to refresh in-memory projections."""
        with self.engine.connect() as conn:
            total = conn.execute(text("SELECT COUNT(*) FROM event_store")).scalar() or 0
            if not total:
                return "0:"
            if self.engine.dialect.name == "mssql":
                statement = "SELECT TOP 1 event_id FROM event_store ORDER BY created_at DESC"
            else:
                statement = "SELECT event_id FROM event_store ORDER BY created_at DESC LIMIT 1"
            event_id = conn.execute(text(statement)).scalar()
            return f"{total}:{event_id}"

    def clear(self):
        with self.engine.begin() as conn:
            conn.execute(text("DELETE FROM event_store"))
