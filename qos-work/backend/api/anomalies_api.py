"""Anomalies API endpoints."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from typing import List, Dict, Any, Optional
from datetime import datetime

from backend.models import get_db, AlertModel, AnomalyModel
from backend.demo_network import get_demo_anomalies

router = APIRouter()


@router.get("/anomalies", response_model=List[Dict[str, Any]])
async def get_anomalies(
    agent_id: Optional[str] = Query(None, description="Filter by agent ID"),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    """
    Get detected anomalies for the dashboard.
    Returns data from the dedicated anomalies table.
    """
    query = db.query(AnomalyModel)

    if agent_id:
        query = query.filter(AnomalyModel.agent_id == agent_id)

    anomalies = query.order_by(AnomalyModel.created_at.desc()).limit(limit).all()
    if not anomalies:
        return get_demo_anomalies(agent_id=agent_id, limit=limit)

    results: List[Dict[str, Any]] = []
    for anomaly in anomalies:
        results.append(
            {
                "id": anomaly.id,
                "agentId": anomaly.agent_id,
                "type": anomaly.metric_type or "anomaly",
                "severity": (anomaly.severity or "warning").lower(),
                "description": anomaly.description,
                "confidence": anomaly.confidence,
                "createdAt": anomaly.created_at.isoformat() if anomaly.created_at else datetime.utcnow().isoformat(),
                "actualValue": anomaly.actual_value,
                "thresholdValue": anomaly.threshold_value,
            }
        )

    return results

