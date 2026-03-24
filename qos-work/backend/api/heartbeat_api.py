"""
Agent Heartbeat API.

Agents call POST /agent/heartbeat every 5 seconds.
Dashboard reads GET /agents/status to see Online / Warning / Offline.
"""
import logging
from datetime import datetime, timedelta
from typing import Dict, Any, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from sqlalchemy import Column, String, DateTime, Float, Integer
from sqlalchemy.ext.declarative import declarative_base

from backend.models import get_db, AgentModel
from backend.demo_network import get_demo_agent, get_demo_agents_status

router = APIRouter()
logger = logging.getLogger(__name__)

# ── Thresholds ──────────────────────────────────────────────────────────────
OFFLINE_SECONDS  = 30    # no heartbeat for 30 s → Offline
WARNING_SECONDS  = 15    # no heartbeat for 15 s → Warning

# ── In-memory heartbeat store (fast, no extra table required) ───────────────
# Structure: { agent_id: {"last_seen": datetime, "uptime_seconds": int, "version": str} }
_heartbeats: Dict[str, Dict[str, Any]] = {}


# ── Schemas ─────────────────────────────────────────────────────────────────
class HeartbeatIn(BaseModel):
    agent_id: str = Field(..., description="Unique agent identifier")
    uptime_seconds: Optional[int] = Field(None, description="Agent process uptime in seconds")
    version: Optional[str] = Field(None, description="Agent software version")
    location: Optional[str] = Field(None, description="Agent location label")


class AgentStatusOut(BaseModel):
    agent_id: str
    name: Optional[str]
    location: Optional[str]
    status: str              # "online" | "warning" | "offline"
    last_seen: Optional[str]
    uptime_seconds: Optional[int]
    version: Optional[str]
    seconds_since_heartbeat: Optional[float]


# ── Endpoints ────────────────────────────────────────────────────────────────
@router.post("/agent/heartbeat", tags=["heartbeat"])
async def receive_heartbeat(
    heartbeat: HeartbeatIn,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """
    Called by each agent every 5 seconds.
    Records last_seen timestamp and uptime.
    """
    now = datetime.utcnow()
    _heartbeats[heartbeat.agent_id] = {
        "last_seen": now,
        "uptime_seconds": heartbeat.uptime_seconds,
        "version": heartbeat.version,
        "location": heartbeat.location,
    }

    # Also update the AgentModel in DB if it exists
    try:
        agent = db.query(AgentModel).filter(
            AgentModel.agent_id == heartbeat.agent_id
        ).first()
        if agent:
            agent.status = "online"
            agent.last_seen = now
            db.commit()
    except Exception as e:
        logger.warning(f"Could not update agent DB record: {e}")
        db.rollback()

    logger.debug(f"Heartbeat received from {heartbeat.agent_id}")
    return {"status": "ok", "received_at": now.isoformat()}


@router.get("/agents/status", response_model=List[AgentStatusOut], tags=["heartbeat"])
async def get_agents_status(db: Session = Depends(get_db)) -> List[AgentStatusOut]:
    """
    Returns status for all known agents.
    Status is derived from time since last heartbeat:
      • < 15 s → online
      • 15–30 s → warning
      • > 30 s  → offline
    """
    now = datetime.utcnow()
    result = []

    try:
        db_agents: Dict[str, AgentModel] = {
            a.agent_id: a for a in db.query(AgentModel).all()
        }
    except Exception as exc:
        logger.warning("Heartbeat DB lookup failed, using demo statuses: %s", exc)
        return [AgentStatusOut(**item) for item in get_demo_agents_status()]

    # All known agent IDs (union of DB + heartbeats)
    all_ids = set(db_agents.keys()) | set(_heartbeats.keys())

    for agent_id in sorted(all_ids):
        hb = _heartbeats.get(agent_id)
        db_agent = db_agents.get(agent_id)

        if hb:
            last_seen = hb["last_seen"]
            delta = (now - last_seen).total_seconds()
        elif db_agent and db_agent.last_seen:
            last_seen = db_agent.last_seen
            delta = (now - last_seen).total_seconds()
        else:
            last_seen = None
            delta = None

        if delta is None:
            status = "offline"
        elif delta <= WARNING_SECONDS:
            status = "online"
        elif delta <= OFFLINE_SECONDS:
            status = "warning"
        else:
            status = "offline"

        result.append(AgentStatusOut(
            agent_id=agent_id,
            name=db_agent.name if db_agent else None,
            location=(hb or {}).get("location") or (db_agent.location if db_agent else None),
            status=status,
            last_seen=last_seen.isoformat() if last_seen else None,
            uptime_seconds=(hb or {}).get("uptime_seconds"),
            version=(hb or {}).get("version"),
            seconds_since_heartbeat=round(delta, 1) if delta is not None else None,
        ))

    if not result:
        return [AgentStatusOut(**item) for item in get_demo_agents_status()]

    return result


@router.get("/agents/{agent_id}/status", tags=["heartbeat"])
async def get_single_agent_status(agent_id: str) -> Dict[str, Any]:
    """Quick status check for a single agent."""
    now = datetime.utcnow()
    hb = _heartbeats.get(agent_id)

    if not hb:
        demo_agent = get_demo_agent(agent_id)
        if demo_agent:
            return {
                "agent_id": agent_id,
                "status": demo_agent["status"],
                "last_seen": demo_agent["last_seen"],
                "seconds_since_heartbeat": 20.0 if demo_agent["status"] != "offline" else 660.0,
                "uptime_seconds": int(demo_agent["uptime"] or 0),
                "version": demo_agent["version"],
            }
        return {"agent_id": agent_id, "status": "offline", "last_seen": None}

    delta = (now - hb["last_seen"]).total_seconds()
    if delta <= WARNING_SECONDS:
        status = "online"
    elif delta <= OFFLINE_SECONDS:
        status = "warning"
    else:
        status = "offline"

    return {
        "agent_id": agent_id,
        "status": status,
        "last_seen": hb["last_seen"].isoformat(),
        "seconds_since_heartbeat": round(delta, 1),
        "uptime_seconds": hb.get("uptime_seconds"),
        "version": hb.get("version"),
    }
