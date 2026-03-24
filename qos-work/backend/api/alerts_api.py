"""Alerts API endpoints."""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field

from backend.models import get_db, AlertModel, MetricModel
from backend.demo_network import get_demo_alerts

router = APIRouter()


class AlertIn(BaseModel):
    """Alert creation schema."""
    agent_id: str = Field(..., description="Agent ID that triggered the alert")
    title: str = Field(..., description="Alert title")
    description: Optional[str] = Field(None, description="Alert description")
    severity: str = Field("warning", description="Severity: info, warning, critical")
    metric_type: Optional[str] = Field(None, description="Related metric type")
    threshold_value: Optional[float] = Field(None, description="Threshold that was exceeded")
    actual_value: Optional[float] = Field(None, description="Actual value that triggered alert")
    source: Optional[str] = Field(
        "system",
        description="Source of the alert: statistical, anomaly_detection, ml_prediction, system, threshold, security",
    )


class AlertOut(BaseModel):
    """Alert output schema."""
    id: str
    agent_id: str
    title: str
    description: Optional[str]
    severity: str
    metric_type: Optional[str]
    threshold_value: Optional[float]
    actual_value: Optional[float]
    status: str
    created_at: str
    resolved_at: Optional[str]
    source: Optional[str]


@router.post("/alerts", response_model=Dict[str, Any])
async def create_alert(
    alert: AlertIn,
    db: Session = Depends(get_db)
):
    """Create a new alert."""
    try:
        db_alert = AlertModel(
            agent_id=alert.agent_id,
            title=alert.title,
            description=alert.description,
            severity=alert.severity,
            metric_type=alert.metric_type,
            threshold_value=alert.threshold_value,
            actual_value=alert.actual_value,
            status='open',
            source=alert.source or "system",
        )
        
        db.add(db_alert)
        db.commit()
        db.refresh(db_alert)
        
        return {
            "status": "success",
            "alert_id": db_alert.id,
            "message": "Alert created successfully"
        }
        
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to create alert: {str(e)}")


@router.get("/alerts", response_model=List[AlertOut])
async def get_alerts(
    status: Optional[str] = Query(None, description="Filter by status: open, resolved, acknowledged"),
    severity: Optional[str] = Query(None, description="Filter by severity: info, warning, critical"),
    agent_id: Optional[str] = Query(None, description="Filter by agent ID"),
    limit: int = Query(50, ge=1, le=500),
    db: Session = Depends(get_db)
):
    """Get alerts with optional filtering."""
    query = db.query(AlertModel)
    
    if status:
        query = query.filter(AlertModel.status == status)
    if severity:
        query = query.filter(AlertModel.severity == severity)
    if agent_id:
        query = query.filter(AlertModel.agent_id == agent_id)
    
    alerts = query.order_by(AlertModel.created_at.desc()).limit(limit).all()
    if not alerts:
        return [AlertOut(**alert) for alert in get_demo_alerts(agent_id=agent_id, status=status, severity=severity, limit=limit)]
    return [AlertOut(**alert.to_dict()) for alert in alerts]


@router.get("/alerts/open", response_model=List[AlertOut])
async def get_open_alerts(
    severity: Optional[str] = Query(None, description="Filter by severity"),
    limit: int = Query(50, ge=1, le=500),
    db: Session = Depends(get_db)
):
    """Get all open alerts."""
    query = db.query(AlertModel).filter(AlertModel.status == 'open')
    
    if severity:
        query = query.filter(AlertModel.severity == severity)
    
    alerts = query.order_by(AlertModel.created_at.desc()).limit(limit).all()
    
    return [AlertOut(**alert.to_dict()) for alert in alerts]


@router.get("/alerts/summary", response_model=Dict[str, Any])
async def get_alerts_summary(
    hours: int = Query(24, ge=1, le=168),
    db: Session = Depends(get_db)
):
    """Get summary of alerts for dashboard."""
    since = datetime.utcnow() - timedelta(hours=hours)
    
    # Count by status
    open_count = db.query(AlertModel).filter(
        AlertModel.status == 'open'
    ).count()
    
    resolved_count = db.query(AlertModel).filter(
        AlertModel.status == 'resolved',
        AlertModel.resolved_at >= since
    ).count()
    
    # Count by severity
    critical_count = db.query(AlertModel).filter(
        AlertModel.status == 'open',
        AlertModel.severity == 'critical'
    ).count()
    
    warning_count = db.query(AlertModel).filter(
        AlertModel.status == 'open',
        AlertModel.severity == 'warning'
    ).count()
    
    info_count = db.query(AlertModel).filter(
        AlertModel.status == 'open',
        AlertModel.severity == 'info'
    ).count()
    
    # Recent alerts
    recent_alerts = db.query(AlertModel).filter(
        AlertModel.created_at >= since
    ).order_by(AlertModel.created_at.desc()).limit(10).all()
    
    return {
        "period_hours": hours,
        "summary": {
            "open": open_count,
            "resolved_recent": resolved_count,
            "by_severity": {
                "critical": critical_count,
                "warning": warning_count,
                "info": info_count
            }
        },
        "recent_alerts": [alert.to_dict() for alert in recent_alerts]
    }


@router.patch("/alerts/{alert_id}/resolve", response_model=Dict[str, Any])
async def resolve_alert(
    alert_id: str,
    db: Session = Depends(get_db)
):
    """Resolve an alert."""
    alert = db.query(AlertModel).filter(AlertModel.id == alert_id).first()
    
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")
    
    alert.status = 'resolved'
    alert.resolved_at = datetime.utcnow()
    db.commit()
    
    return {
        "status": "success",
        "message": f"Alert {alert_id} resolved"
    }


@router.patch("/alerts/{alert_id}/acknowledge", response_model=Dict[str, Any])
async def acknowledge_alert(
    alert_id: str,
    db: Session = Depends(get_db)
):
    """Acknowledge an alert."""
    alert = db.query(AlertModel).filter(AlertModel.id == alert_id).first()
    
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")
    
    alert.status = 'acknowledged'
    db.commit()
    
    return {
        "status": "success",
        "message": f"Alert {alert_id} acknowledged"
    }


@router.delete("/alerts/{alert_id}", response_model=Dict[str, Any])
async def delete_alert(
    alert_id: str,
    db: Session = Depends(get_db)
):
    """Delete an alert."""
    alert = db.query(AlertModel).filter(AlertModel.id == alert_id).first()
    
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")
    
    db.delete(alert)
    db.commit()
    
    return {
        "status": "success",
        "message": f"Alert {alert_id} deleted"
    }
