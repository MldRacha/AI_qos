"""Incidents and system logs API."""
from datetime import datetime
from typing import List, Dict, Any, Optional

from fastapi import APIRouter, Depends, HTTPException, status, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field

from backend.models import get_db, IncidentModel, SystemLogModel
from backend.auth.jwt_handler import verify_token


router = APIRouter()
security = HTTPBearer()


class IncidentCreate(BaseModel):
    title: str = Field(..., description="Incident title")
    description: Optional[str] = Field(None, description="Incident description")
    severity: str = Field("medium", description="Severity: info, low, medium, high, critical")


class IncidentUpdate(BaseModel):
    status: Optional[str] = Field(None, description="New status: open, investigating, mitigated, resolved")
    root_cause: Optional[str] = Field(None, description="Root cause analysis")


class IncidentOut(BaseModel):
    id: str
    title: str
    description: Optional[str]
    severity: str
    status: str
    root_cause: Optional[str]
    started_at: str
    resolved_at: Optional[str]
    created_at: str


class SystemLogOut(BaseModel):
    id: str
    level: str
    source: Optional[str]
    message: str
    details: Optional[str]
    created_at: str


def get_current_payload(credentials: HTTPAuthorizationCredentials = Depends(security)) -> Dict[str, Any]:
    token = credentials.credentials
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")
    return payload


@router.post("/incidents", response_model=IncidentOut)
async def create_incident(
    incident: IncidentCreate,
    db: Session = Depends(get_db),
    payload: Dict[str, Any] = Depends(get_current_payload),
):
    """Create a new incident."""
    db_incident = IncidentModel(
        title=incident.title,
        description=incident.description,
        severity=incident.severity,
        status="open",
        started_at=datetime.utcnow(),
    )
    db.add(db_incident)
    db.commit()
    db.refresh(db_incident)

    return IncidentOut(
        id=db_incident.id,
        title=db_incident.title,
        description=db_incident.description,
        severity=db_incident.severity,
        status=db_incident.status,
        root_cause=db_incident.root_cause,
        started_at=db_incident.started_at.isoformat() if db_incident.started_at else "",
        resolved_at=db_incident.resolved_at.isoformat() if db_incident.resolved_at else None,
        created_at=db_incident.created_at.isoformat() if db_incident.created_at else "",
    )


@router.get("/incidents", response_model=List[IncidentOut])
async def list_incidents(
    status_filter: Optional[str] = Query(None, alias="status", description="Filter by status"),
    db: Session = Depends(get_db),
    payload: Dict[str, Any] = Depends(get_current_payload),
):
    """List incidents, optionally filtered by status."""
    query = db.query(IncidentModel)
    if status_filter:
        query = query.filter(IncidentModel.status == status_filter)

    incidents = query.order_by(IncidentModel.started_at.desc()).all()
    results: List[IncidentOut] = []
    for inc in incidents:
        results.append(
            IncidentOut(
                id=inc.id,
                title=inc.title,
                description=inc.description,
                severity=inc.severity,
                status=inc.status,
                root_cause=inc.root_cause,
                started_at=inc.started_at.isoformat() if inc.started_at else "",
                resolved_at=inc.resolved_at.isoformat() if inc.resolved_at else None,
                created_at=inc.created_at.isoformat() if inc.created_at else "",
            )
        )
    return results


@router.patch("/incidents/{incident_id}", response_model=IncidentOut)
async def update_incident(
    incident_id: str,
    update: IncidentUpdate,
    db: Session = Depends(get_db),
    payload: Dict[str, Any] = Depends(get_current_payload),
):
    """Update incident status or root cause."""
    inc = db.query(IncidentModel).filter(IncidentModel.id == incident_id).first()
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found")

    if update.status:
        inc.status = update.status
        if update.status == "resolved":
            inc.resolved_at = datetime.utcnow()
    if update.root_cause:
        inc.root_cause = update.root_cause

    db.commit()
    db.refresh(inc)

    return IncidentOut(
        id=inc.id,
        title=inc.title,
        description=inc.description,
        severity=inc.severity,
        status=inc.status,
        root_cause=inc.root_cause,
        started_at=inc.started_at.isoformat() if inc.started_at else "",
        resolved_at=inc.resolved_at.isoformat() if inc.resolved_at else None,
        created_at=inc.created_at.isoformat() if inc.created_at else "",
    )


@router.get("/logs", response_model=List[SystemLogOut])
async def list_system_logs(
    level: Optional[str] = Query(None, description="Filter by level: info, warning, error, critical"),
    source: Optional[str] = Query(None, description="Filter by source component name"),
    limit: int = Query(100, ge=1, le=1000),
    db: Session = Depends(get_db),
    payload: Dict[str, Any] = Depends(get_current_payload),
):
    """List recent system logs."""
    query = db.query(SystemLogModel)
    if level:
        query = query.filter(SystemLogModel.level == level)
    if source:
        query = query.filter(SystemLogModel.source == source)

    logs = query.order_by(SystemLogModel.created_at.desc()).limit(limit).all()
    return [
        SystemLogOut(
            id=log.id,
            level=log.level,
            source=log.source,
            message=log.message,
            details=log.details,
            created_at=log.created_at.isoformat() if log.created_at else "",
        )
        for log in logs
    ]

