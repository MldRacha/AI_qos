"""Optimizations API endpoints."""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field

from backend.models import get_db, OptimizationModel
from backend.demo_network import get_demo_optimizations

router = APIRouter()


class OptimizationIn(BaseModel):
    """Optimization creation schema."""
    agent_id: str = Field(..., description="Agent ID for the optimization")
    title: str = Field(..., description="Optimization title")
    description: Optional[str] = Field(None, description="Detailed description")
    category: str = Field(..., description="Category: bandwidth, latency, routing, etc.")
    priority: int = Field(1, ge=1, le=5, description="Priority 1-5")
    expected_improvement: Optional[float] = Field(None, description="Expected % improvement")


class OptimizationOut(BaseModel):
    """Optimization output schema."""
    id: str
    agent_id: str
    title: str
    description: Optional[str]
    category: str
    priority: int
    expected_improvement: Optional[float]
    status: str
    created_at: str
    applied_at: Optional[str]


@router.post("/optimizations", response_model=Dict[str, Any])
async def create_optimization(
    optimization: OptimizationIn,
    db: Session = Depends(get_db)
):
    """Create a new optimization recommendation."""
    try:
        db_opt = OptimizationModel(
            agent_id=optimization.agent_id,
            title=optimization.title,
            description=optimization.description,
            category=optimization.category,
            priority=optimization.priority,
            expected_improvement=optimization.expected_improvement,
            status='pending'
        )
        
        db.add(db_opt)
        db.commit()
        db.refresh(db_opt)
        
        return {
            "status": "success",
            "optimization_id": db_opt.id,
            "message": "Optimization created successfully"
        }
        
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to create optimization: {str(e)}")


@router.get("/optimizations", response_model=List[OptimizationOut])
async def get_optimizations(
    status: Optional[str] = Query(None, description="Filter by status: pending, applied, rejected"),
    agent_id: Optional[str] = Query(None, description="Filter by agent ID"),
    category: Optional[str] = Query(None, description="Filter by category"),
    min_priority: Optional[int] = Query(None, ge=1, le=5, description="Minimum priority"),
    limit: int = Query(50, ge=1, le=500),
    db: Session = Depends(get_db)
):
    """Get optimization recommendations with optional filtering."""
    query = db.query(OptimizationModel)
    
    if status:
        query = query.filter(OptimizationModel.status == status)
    if agent_id:
        query = query.filter(OptimizationModel.agent_id == agent_id)
    if category:
        query = query.filter(OptimizationModel.category == category)
    if min_priority:
        query = query.filter(OptimizationModel.priority >= min_priority)
    
    optimizations = query.order_by(
        OptimizationModel.priority.desc(),
        OptimizationModel.created_at.desc()
    ).limit(limit).all()
    if not optimizations:
        return [OptimizationOut(**opt) for opt in get_demo_optimizations(agent_id=agent_id, status=status, category=category, min_priority=min_priority, limit=limit)]
    return [OptimizationOut(**opt.to_dict()) for opt in optimizations]


@router.get("/optimizations/pending", response_model=List[OptimizationOut])
async def get_pending_optimizations(
    agent_id: Optional[str] = Query(None, description="Filter by agent ID"),
    min_priority: int = Query(1, ge=1, le=5, description="Minimum priority"),
    limit: int = Query(50, ge=1, le=500),
    db: Session = Depends(get_db)
):
    """Get pending optimization recommendations."""
    query = db.query(OptimizationModel).filter(
        OptimizationModel.status == 'pending',
        OptimizationModel.priority >= min_priority
    )
    
    if agent_id:
        query = query.filter(OptimizationModel.agent_id == agent_id)
    
    optimizations = query.order_by(
        OptimizationModel.priority.desc(),
        OptimizationModel.created_at.desc()
    ).limit(limit).all()
    if not optimizations:
        return [OptimizationOut(**opt) for opt in get_demo_optimizations(agent_id=agent_id, status="pending", min_priority=min_priority, limit=limit)]
    return [OptimizationOut(**opt.to_dict()) for opt in optimizations]


@router.get("/optimizations/summary", response_model=Dict[str, Any])
async def get_optimizations_summary(
    db: Session = Depends(get_db)
):
    """Get summary of optimizations for dashboard."""
    # Count by status
    pending_count = db.query(OptimizationModel).filter(
        OptimizationModel.status == 'pending'
    ).count()
    
    applied_count = db.query(OptimizationModel).filter(
        OptimizationModel.status == 'applied'
    ).count()
    
    rejected_count = db.query(OptimizationModel).filter(
        OptimizationModel.status == 'rejected'
    ).count()
    
    # High priority pending
    high_priority = db.query(OptimizationModel).filter(
        OptimizationModel.status == 'pending',
        OptimizationModel.priority >= 4
    ).order_by(OptimizationModel.priority.desc()).limit(5).all()
    
    # By category
    categories = db.query(OptimizationModel.category).distinct().all()
    by_category = {}
    for cat in categories:
        cat_name = cat[0]
        count = db.query(OptimizationModel).filter(
            OptimizationModel.category == cat_name,
            OptimizationModel.status == 'pending'
        ).count()
        by_category[cat_name] = count
    
    return {
        "summary": {
            "pending": pending_count,
            "applied": applied_count,
            "rejected": rejected_count,
        },
        "by_category": by_category,
        "high_priority_pending": [opt.to_dict() for opt in high_priority]
    }


@router.patch("/optimizations/{optimization_id}/apply", response_model=Dict[str, Any])
async def apply_optimization(
    optimization_id: str,
    db: Session = Depends(get_db)
):
    """Mark an optimization as applied."""
    opt = db.query(OptimizationModel).filter(OptimizationModel.id == optimization_id).first()
    
    if not opt:
        raise HTTPException(status_code=404, detail="Optimization not found")
    
    opt.status = 'applied'
    opt.applied_at = datetime.utcnow()
    db.commit()
    
    return {
        "status": "success",
        "message": f"Optimization {optimization_id} marked as applied"
    }


@router.patch("/optimizations/{optimization_id}/reject", response_model=Dict[str, Any])
async def reject_optimization(
    optimization_id: str,
    db: Session = Depends(get_db)
):
    """Reject an optimization."""
    opt = db.query(OptimizationModel).filter(OptimizationModel.id == optimization_id).first()
    
    if not opt:
        raise HTTPException(status_code=404, detail="Optimization not found")
    
    opt.status = 'rejected'
    db.commit()
    
    return {
        "status": "success",
        "message": f"Optimization {optimization_id} rejected"
    }


@router.delete("/optimizations/{optimization_id}", response_model=Dict[str, Any])
async def delete_optimization(
    optimization_id: str,
    db: Session = Depends(get_db)
):
    """Delete an optimization."""
    opt = db.query(OptimizationModel).filter(OptimizationModel.id == optimization_id).first()
    
    if not opt:
        raise HTTPException(status_code=404, detail="Optimization not found")
    
    db.delete(opt)
    db.commit()
    
    return {
        "status": "success",
        "message": f"Optimization {optimization_id} deleted"
    }
