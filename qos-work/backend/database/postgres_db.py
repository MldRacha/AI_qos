"""PostgreSQL specialized database configuration for production QoS Supervision."""
import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from .models import Base

def get_postgres_engine(database_url: str = None):
    """Create a PostgreSQL engine specialized for production data."""
    db_url = database_url or os.getenv("DATABASE_URL")
    if not db_url or "postgresql" not in db_url:
        raise ValueError("DATABASE_URL must be a PostgreSQL connection string")
    
    engine = create_engine(
        db_url,
        pool_size=10,
        max_overflow=20,
        pool_recycle=3600,
        pool_pre_ping=True
    )
    Base.metadata.create_all(bind=engine)
    return engine

def get_session(database_url: str = None) -> Session:
    """Create a session for PostgreSQL."""
    engine = get_postgres_engine(database_url)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    return SessionLocal()
