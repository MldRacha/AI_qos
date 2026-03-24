"""Database connection management for QoS Supervision."""
import os
import logging
from typing import Optional, Generator
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker, Session
from .models import Base, logger

# Database connection management
class DatabaseManager:
    """Manages database connections and sessions."""
    
    def __init__(self, database_url: str = None):
        self._database_url = database_url or os.getenv("DATABASE_URL", "sqlite:///./qos_supervision.db")
        self.engine = None
        self.SessionLocal = None
        self._initialized = False
    
    def _ensure_initialized(self):
        """Lazy initialization of database engine."""
        if not self._initialized:
            try:
                self.engine = create_engine(
                    self._database_url,
                    connect_args={"check_same_thread": False} if "sqlite" in self._database_url else {},
                    pool_pre_ping=True
                )
                Base.metadata.create_all(bind=self.engine)
                
                # Lightweight auto-migration for legacy local databases
                try:
                    inspector = inspect(self.engine)

                    def ensure_column(table_name: str, column_name: str, ddl: str) -> None:
                        if table_name not in inspector.get_table_names():
                            return
                        columns = [c['name'] for c in inspector.get_columns(table_name)]
                        if column_name in columns:
                            return
                        logger.info("Adding missing column '%s' to '%s' table", column_name, table_name)
                        with self.engine.begin() as conn:
                            conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {ddl};"))

                    ensure_column('predictions', 'predicted_value', 'predicted_value FLOAT')
                    ensure_column('predictions', 'metric_name', 'metric_name VARCHAR(100)')
                    ensure_column('alerts', 'source', "source VARCHAR(50) DEFAULT 'system'")
                    ensure_column('optimizations', 'optimization_type', "optimization_type VARCHAR(100) DEFAULT 'general'")
                    ensure_column('agents', 'description', 'description TEXT')
                    ensure_column('agents', 'is_enabled', 'is_enabled BOOLEAN DEFAULT 1')
                    ensure_column('agents', 'uptime', 'uptime FLOAT')
                    ensure_column('agents', 'version', 'version VARCHAR(50)')

                except Exception as migration_err:
                    logger.warning(f"Auto-migration failed: {migration_err}")

                self.SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)
                self._initialized = True
            except Exception as e:
                logger.warning(f"Failed to initialize database with URL {self._database_url}: {e}")
                # Create in-memory fallback if file-based fails
                self.engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
                Base.metadata.create_all(bind=self.engine)
                self.SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)
                self._initialized = True
    
    def get_session(self) -> Session:
        """Get a database session."""
        self._ensure_initialized()
        return self.SessionLocal()
    
    def close(self) -> None:
        """Close database connection."""
        if self.engine:
            self.engine.dispose()


# Global database manager instance
_database_url = os.getenv("DATABASE_URL", "sqlite:///./qos_supervision.db")
db_manager = DatabaseManager(_database_url)


def get_db() -> Generator[Session, None, None]:
    """Get database session dependency."""
    db = db_manager.get_session()
    try:
        yield db
    finally:
        db.close()
