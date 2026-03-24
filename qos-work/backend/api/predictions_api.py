"""Predictions API endpoints."""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field

from backend.models import get_db, PredictionModel
from backend.demo_network import get_demo_predictions

router = APIRouter()


class PredictionIn(BaseModel):
    """Prediction creation schema."""
    agent_id: str = Field(..., description="Agent ID for the prediction")
    prediction_type: str = Field(..., description="Type: congestion, anomaly, failure, etc.")
    title: str = Field(..., description="Prediction title")
    description: Optional[str] = Field(None, description="Detailed description")
    expected_at: Optional[datetime] = Field(None, description="When event is expected")
    confidence: float = Field(..., ge=0, le=1, description="Confidence score 0-1")


class PredictionOut(BaseModel):
    """Prediction output schema."""
    id: str
    agent_id: str
    prediction_type: str
    title: str
    description: Optional[str]
    predicted_at: str
    expected_at: Optional[str]
    confidence: Optional[float]
    status: str
    created_at: str


@router.post("/predictions", response_model=Dict[str, Any])
async def create_prediction(
    prediction: PredictionIn,
    db: Session = Depends(get_db)
):
    """Create a new ML prediction."""
    try:
        db_prediction = PredictionModel(
            agent_id=prediction.agent_id,
            prediction_type=prediction.prediction_type,
            title=prediction.title,
            description=prediction.description,
            predicted_at=datetime.utcnow(),
            expected_at=prediction.expected_at,
            confidence=prediction.confidence,
            status='active'
        )
        
        db.add(db_prediction)
        db.commit()
        db.refresh(db_prediction)
        
        return {
            "status": "success",
            "prediction_id": db_prediction.id,
            "message": "Prediction created successfully"
        }
        
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to create prediction: {str(e)}")


@router.get("/predictions", response_model=List[PredictionOut])
async def get_predictions(
    status: Optional[str] = Query(None, description="Filter by status: active, resolved, false_positive"),
    agent_id: Optional[str] = Query(None, description="Filter by agent ID"),
    prediction_type: Optional[str] = Query(None, description="Filter by type"),
    limit: int = Query(50, ge=1, le=500),
    db: Session = Depends(get_db)
):
    """Get predictions with optional filtering."""
    query = db.query(PredictionModel)
    
    if status:
        query = query.filter(PredictionModel.status == status)
    if agent_id:
        query = query.filter(PredictionModel.agent_id == agent_id)
    if prediction_type:
        query = query.filter(PredictionModel.prediction_type == prediction_type)
    
    predictions = query.order_by(PredictionModel.predicted_at.desc()).limit(limit).all()
    if not predictions:
        return [PredictionOut(**pred) for pred in get_demo_predictions(agent_id=agent_id, status=status, prediction_type=prediction_type, limit=limit)]
    return [PredictionOut(**pred.to_dict()) for pred in predictions]


@router.get("/predictions/active", response_model=List[PredictionOut])
async def get_active_predictions(
    agent_id: Optional[str] = Query(None, description="Filter by agent ID"),
    min_confidence: float = Query(0.5, ge=0, le=1, description="Minimum confidence threshold"),
    limit: int = Query(50, ge=1, le=500),
    db: Session = Depends(get_db)
):
    """Get all active predictions with confidence filtering."""
    query = db.query(PredictionModel).filter(
        PredictionModel.status == 'active',
        PredictionModel.confidence >= min_confidence
    )
    
    if agent_id:
        query = query.filter(PredictionModel.agent_id == agent_id)
    
    predictions = query.order_by(PredictionModel.confidence.desc()).limit(limit).all()
    if not predictions:
        return [PredictionOut(**pred) for pred in get_demo_predictions(agent_id=agent_id, status="active", min_confidence=min_confidence, limit=limit)]
    return [PredictionOut(**pred.to_dict()) for pred in predictions]


@router.get("/predictions/summary", response_model=Dict[str, Any])
async def get_predictions_summary(
    hours: int = Query(24, ge=1, le=168),
    db: Session = Depends(get_db)
):
    """Get summary of predictions for dashboard."""
    since = datetime.utcnow() - timedelta(hours=hours)
    
    # Count by status
    active_count = db.query(PredictionModel).filter(
        PredictionModel.status == 'active'
    ).count()
    
    resolved_count = db.query(PredictionModel).filter(
        PredictionModel.status == 'resolved'
    ).count()
    
    false_positive_count = db.query(PredictionModel).filter(
        PredictionModel.status == 'false_positive'
    ).count()
    
    # Count by type
    congestion_count = db.query(PredictionModel).filter(
        PredictionModel.prediction_type == 'congestion',
        PredictionModel.status == 'active'
    ).count()
    
    anomaly_count = db.query(PredictionModel).filter(
        PredictionModel.prediction_type == 'anomaly',
        PredictionModel.status == 'active'
    ).count()
    
    failure_count = db.query(PredictionModel).filter(
        PredictionModel.prediction_type == 'failure',
        PredictionModel.status == 'active'
    ).count()
    
    # High confidence predictions
    high_confidence = db.query(PredictionModel).filter(
        PredictionModel.status == 'active',
        PredictionModel.confidence >= 0.8
    ).order_by(PredictionModel.confidence.desc()).limit(5).all()
    
    return {
        "period_hours": hours,
        "summary": {
            "active": active_count,
            "resolved": resolved_count,
            "false_positive": false_positive_count,
            "by_type": {
                "congestion": congestion_count,
                "anomaly": anomaly_count,
                "failure": failure_count
            }
        },
        "high_confidence_predictions": [pred.to_dict() for pred in high_confidence]
    }


@router.patch("/predictions/{prediction_id}/resolve", response_model=Dict[str, Any])
async def resolve_prediction(
    prediction_id: str,
    db: Session = Depends(get_db)
):
    """Mark a prediction as resolved (came true)."""
    prediction = db.query(PredictionModel).filter(PredictionModel.id == prediction_id).first()
    
    if not prediction:
        raise HTTPException(status_code=404, detail="Prediction not found")
    
    prediction.status = 'resolved'
    db.commit()
    
    return {
        "status": "success",
        "message": f"Prediction {prediction_id} marked as resolved"
    }


@router.patch("/predictions/{prediction_id}/false-positive", response_model=Dict[str, Any])
async def mark_false_positive(
    prediction_id: str,
    db: Session = Depends(get_db)
):
    """Mark a prediction as false positive."""
    prediction = db.query(PredictionModel).filter(PredictionModel.id == prediction_id).first()
    
    if not prediction:
        raise HTTPException(status_code=404, detail="Prediction not found")
    
    prediction.status = 'false_positive'
    db.commit()
    
    return {
        "status": "success",
        "message": f"Prediction {prediction_id} marked as false positive"
    }


@router.delete("/predictions/{prediction_id}", response_model=Dict[str, Any])
async def delete_prediction(
    prediction_id: str,
    db: Session = Depends(get_db)
):
    """Delete a prediction."""
    prediction = db.query(PredictionModel).filter(PredictionModel.id == prediction_id).first()
    
    if not prediction:
        raise HTTPException(status_code=404, detail="Prediction not found")
    
    db.delete(prediction)
    db.commit()
    
    return {
        "status": "success",
        "message": f"Prediction {prediction_id} deleted"
    }
