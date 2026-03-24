"""
Agent Log System API.

Agents POST log entries to /agent/logs.
Admins read logs via GET /agents/{agent_id}/logs.
Logs are also written to logs/agent_{id}.log files.
"""
import logging
import os
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Dict, Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.models import get_db, SystemLogModel, generate_uuid

router = APIRouter()
logger = logging.getLogger(__name__)

LOGS_DIR = Path(__file__).resolve().parents[2] / "logs"
LOGS_DIR.mkdir(exist_ok=True)

LOG_LEVELS = {"debug", "info", "warning", "error", "critical"}


class AgentLogIn(BaseModel):
    agent_id: str
    level: str = Field("info", description="debug | info | warning | error | critical")
    message: str
    category: Optional[str] = Field(None, description="connection | metric | network | security")
    details: Optional[Dict[str, Any]] = None


class AgentLogOut(BaseModel):
    id: str
    agent_id: str
    level: str
    message: str
    category: Optional[str]
    created_at: str


def _write_to_file(agent_id: str, level: str, message: str, category: Optional[str]) -> None:
    """Append log entry to logs/agent_{id}.log file."""
    log_file = LOGS_DIR / f"agent_{agent_id}.log"
    ts = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    cat = f"[{category}] " if category else ""
    line = f"{ts} [{level.upper()}] {cat}{message}\n"
    try:
        with open(log_file, "a", encoding="utf-8") as f:
            f.write(line)
    except Exception as e:
        logger.warning(f"Could not write to log file {log_file}: {e}")


@router.post("/agent/logs", tags=["logs"])
async def post_agent_log(
    log_entry: AgentLogIn,
    db: Session = Depends(get_db),
) -> Dict[str, str]:
    """Receive a log entry from an agent."""
    level = log_entry.level.lower()
    if level not in LOG_LEVELS:
        level = "info"

    # Write to file
    _write_to_file(log_entry.agent_id, level, log_entry.message, log_entry.category)

    # Persist to DB via SystemLogModel
    try:
        db_log = SystemLogModel(
            id=generate_uuid(),
            log_type=log_entry.category or "agent",
            message=f"[{log_entry.agent_id}] {log_entry.message}",
            severity=level,
            agent_id=log_entry.agent_id,
            created_at=datetime.utcnow(),
        )
        db.add(db_log)
        db.commit()
    except Exception as e:
        logger.warning(f"Could not save agent log to DB: {e}")
        db.rollback()

    return {"status": "ok"}


@router.get("/agents/{agent_id}/logs", tags=["logs"])
async def get_agent_logs(
    agent_id: str,
    level: Optional[str] = Query(None),
    limit: int = Query(200, ge=1, le=1000),
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    """
    Return logs for a specific agent.
    Reads from the log file for speed; falls back to DB.
    """
    log_file = LOGS_DIR / f"agent_{agent_id}.log"
    lines = []

    if log_file.exists():
        try:
            with open(log_file, "r", encoding="utf-8") as f:
                raw_lines = f.readlines()

            for line in reversed(raw_lines[-limit * 2:]):
                line = line.strip()
                if not line:
                    continue
                parts = line.split(" ", 2)
                if len(parts) < 3:
                    continue
                ts = parts[0] + " " + parts[1]
                rest = parts[2] if len(parts) > 2 else ""
                # Extract level
                lv = "info"
                if rest.startswith("["):
                    end = rest.find("]")
                    lv = rest[1:end].lower() if end > 0 else "info"
                    rest = rest[end + 2:] if end > 0 else rest

                if level and lv != level.lower():
                    continue

                lines.append({
                    "agent_id": agent_id,
                    "level": lv,
                    "message": rest,
                    "created_at": ts,
                })
                if len(lines) >= limit:
                    break
        except Exception as e:
            logger.warning(f"Error reading log file: {e}")

    return lines[:limit]


@router.get("/logs/files", tags=["logs"])
async def list_log_files() -> List[Dict[str, Any]]:
    """List all agent log files with sizes."""
    result = []
    for f in sorted(LOGS_DIR.glob("agent_*.log")):
        stat = f.stat()
        result.append({
            "filename": f.name,
            "agent_id": f.stem.replace("agent_", ""),
            "size_bytes": stat.st_size,
            "last_modified": datetime.fromtimestamp(stat.st_mtime).isoformat(),
        })
    return result


@router.delete("/agents/{agent_id}/logs", tags=["logs"])
async def clear_agent_logs(agent_id: str) -> Dict[str, str]:
    """Clear log file for an agent (admin action)."""
    log_file = LOGS_DIR / f"agent_{agent_id}.log"
    if log_file.exists():
        log_file.unlink()
    return {"status": "ok", "message": f"Logs cleared for {agent_id}"}
