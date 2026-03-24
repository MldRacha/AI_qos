"""SQLite specialized database configuration for QoS Supervision."""
import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from .models import Base

def get_sqlite_engine(db_path: str = "./qos_supervision.db"):
    """Create a SQLite engine specialized for local development."""
    db_url = f"sqlite:///{db_path}"
    engine = create_engine(
        db_url,
        connect_args={"check_same_thread": False},
        pool_pre_ping=True
    )
    Base.metadata.create_all(bind=engine)
    return engine

def get_session(db_path: str = "./qos_supervision.db") -> Session:
    """Create a session for SQLite."""
    engine = get_sqlite_engine(db_path)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    return SessionLocal()
