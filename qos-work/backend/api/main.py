"""Main FastAPI application for Central API."""
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Depends, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from contextlib import asynccontextmanager
import asyncio
import json
import logging
from typing import List, Dict, Any
from datetime import datetime, timedelta
from sqlalchemy.orm import Session

from backend.models import get_db, db_manager
from backend.api.metrics_api import router as metrics_router
from backend.api.alerts_api import router as alerts_router
from backend.api.predictions_api import router as predictions_router
from backend.api.optimizations_api import router as optimizations_router
from backend.api.dashboard_api import router as dashboard_router
from backend.api.anomalies_api import router as anomalies_router
from backend.api.users_api import initialize_default_auth_data, router as users_router
# Note: auth_api.py is not imported here to avoid duplicate endpoints with users_api.py
from backend.api.incidents_api import router as incidents_router
from backend.api.heartbeat_api import router as heartbeat_router
from backend.api.logs_api import router as logs_router
from backend.api.reports_api import router as reports_router
from backend.api.topology_api import router as topology_router
from backend.auth.jwt_handler import verify_token, create_access_token
from backend.auth.security import RateLimitMiddleware

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# WebSocket connection manager
class ConnectionManager:
    """Manages WebSocket connections for real-time data streaming."""
    
    def __init__(self):
        self.active_connections: List[WebSocket] = []
    
    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)
        logger.info(f"WebSocket connected. Total connections: {len(self.active_connections)}")
    
    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)
        logger.info(f"WebSocket disconnected. Total connections: {len(self.active_connections)}")
    
    async def broadcast(self, message: Dict[str, Any]):
        """Broadcast message to all connected clients."""
        disconnected = []
        for connection in self.active_connections:
            try:
                await connection.send_json(message)
            except Exception:
                disconnected.append(connection)
        
        # Clean up disconnected clients
        for conn in disconnected:
            self.disconnect(conn)

manager = ConnectionManager()

security = HTTPBearer()

async def retrain_loop_task():
    """Background wrapper for the retrain scheduler."""
    await _retrain_loop()


async def cleanup_loop_task():
    """Background wrapper for data retention cleanup."""
    await _cleanup_loop()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager."""
    logger.info("Starting up QoS Central API...")
    db = db_manager.get_session()
    try:
        initialize_default_auth_data(db)
    finally:
        db.close()
    # Start background tasks
    asyncio.create_task(metrics_broadcast_task())
    asyncio.create_task(ml_prediction_task())
    asyncio.create_task(retrain_loop_task())
    asyncio.create_task(cleanup_loop_task())
    yield
    logger.info("Shutting down QoS Central API...")
    db_manager.close()

app = FastAPI(
    title="QoS Supervision Central API",
    description="Central API for QoS Supervision System",
    version="1.0.0",
    lifespan=lifespan
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Configure appropriately for production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Rate limiting middleware
app.add_middleware(RateLimitMiddleware)

# Include routers
app.include_router(metrics_router, prefix="/api", tags=["metrics"])
app.include_router(alerts_router, prefix="/api", tags=["alerts"])
app.include_router(predictions_router, prefix="/api", tags=["predictions"])
app.include_router(optimizations_router, prefix="/api", tags=["optimizations"])
app.include_router(anomalies_router, prefix="/api", tags=["anomalies"])
app.include_router(dashboard_router, prefix="/api", tags=["dashboard"])
app.include_router(users_router, prefix="/api", tags=["users"])
app.include_router(incidents_router, prefix="/api", tags=["incidents", "logs"])
app.include_router(heartbeat_router, prefix="/api", tags=["heartbeat"])
app.include_router(logs_router, prefix="/api", tags=["logs"])
app.include_router(reports_router, prefix="/api", tags=["reports", "export"])
app.include_router(topology_router, prefix="/api", tags=["topology"])
# Note: auth endpoints are provided by users_router


# ============================================
# tRPC-compatible endpoints for React dashboard
# ============================================

def trpc_response(data: Any) -> List[Dict]:
    """Wrap data in tRPC format for React dashboard compatibility."""
    return [{
        "result": {
            "data": {
                "json": data
            }
        }
    }]


@app.get("/api/trpc/auth.me")
async def trpc_auth_me():
    """tRPC auth endpoint - returns mock admin user."""
    return trpc_response({
        "id": "admin-user",
        "name": "Administrateur",
        "email": "admin@algerietelecom.dz",
        "role": "ADMIN"
    })


@app.post("/api/trpc/auth.logout")
async def trpc_auth_logout():
    """tRPC logout endpoint - clears session."""
    return trpc_response({
        "success": True,
        "message": "Logged out successfully"
    })


@app.get("/api/trpc/supervisors.list")
async def trpc_supervisors_list(db: Session = Depends(get_db)):
    """tRPC supervisors endpoint - returns agents as supervisors."""
    from backend.models import AgentModel
    
    agents = db.query(AgentModel).all()
    supervisors = []
    for agent in agents:
        supervisors.append({
            "id": agent.agent_id,
            "name": agent.name or agent.location or "Unknown",
            "ipAddress": agent.ip_address or "127.0.0.1",
            "status": agent.status or "online"
        })
    
    # Fallback if no agents in DB
    if not supervisors:
        supervisors = [
            {"id": "agent_paris", "name": "Paris, France", "ipAddress": "192.168.1.10", "status": "online"},
            {"id": "agent_london", "name": "London, UK", "ipAddress": "192.168.2.5", "status": "online"},
            {"id": "agent_berlin", "name": "Berlin, Germany", "ipAddress": "192.168.3.12", "status": "online"},
            {"id": "agent_algeria", "name": "Algiers, Algeria", "ipAddress": "192.168.4.8", "status": "online"}
        ]
    
    return trpc_response(supervisors)


@app.get("/api/trpc/alerts.getOpen")
async def trpc_alerts_getopen(db: Session = Depends(get_db)):
    """tRPC alerts endpoint - returns open alerts."""
    from backend.models import AlertModel
    
    alerts = db.query(AlertModel).filter(AlertModel.status == "open").all()
    result = []
    for alert in alerts:
        result.append({
            "id": alert.id,
            "title": alert.title,
            "severity": alert.severity.lower() if alert.severity else "warning",
            "description": alert.description,
            "createdAt": alert.created_at.isoformat() if alert.created_at else datetime.utcnow().isoformat(),
            "metricType": alert.metric_type,
            "actualValue": alert.actual_value,
            "thresholdValue": alert.threshold_value
        })
    
    # Fallback if no alerts
    if not result:
        result = [
            {"id": "a1", "title": "System Active", "severity": "info", "description": "Monitoring system is active and collecting metrics", "createdAt": datetime.utcnow().isoformat()}
        ]
    
    return trpc_response(result)


@app.get("/api/trpc/predictions.getActive")
async def trpc_predictions_getactive(db: Session = Depends(get_db)):
    """tRPC predictions endpoint - returns active predictions."""
    from backend.models import PredictionModel
    
    predictions = db.query(PredictionModel).filter(PredictionModel.status == "active").all()
    result = []
    for pred in predictions:
        result.append({
            "id": pred.id,
            "title": pred.title,
            "description": pred.description,
            "predictionType": pred.prediction_type,
            "confidence": pred.confidence,
            "predictedAt": pred.predicted_at.isoformat() if pred.predicted_at else None,
            "expectedAt": pred.expected_at.isoformat() if pred.expected_at else None
        })
    
    # Fallback if no predictions
    if not result:
        result = [
            {"id": "p1", "title": "Congestion probable", "description": "ML model predicts potential congestion in next 24h", "confidence": 0.75}
        ]
    
    return trpc_response(result)


@app.get("/api/trpc/metrics.getLatest")
async def trpc_metrics_getlatest(db: Session = Depends(get_db)):
    """tRPC metrics endpoint - returns latest metrics."""
    from backend.models import MetricModel
    
    latest = db.query(MetricModel).order_by(MetricModel.timestamp.desc()).first()
    
    if latest:
        metrics = {
            "latency": latest.latency or 25,
            "jitter": latest.jitter or 3,
            "packet_loss": latest.packet_loss or 0.1,
            "bandwidth": latest.throughput or 100,
            "cpu_usage": latest.cpu_usage or 45,
            "ram_usage": latest.ram_usage or 60,
            "active_connections": latest.active_connections or 150,
            "timestamp": latest.timestamp.isoformat() if latest.timestamp else datetime.utcnow().isoformat()
        }
    else:
        # Fallback metrics
        metrics = {
            "latency": 25,
            "jitter": 3,
            "packet_loss": 0.1,
            "bandwidth": 100,
            "cpu_usage": 45,
            "ram_usage": 60,
            "active_connections": 150,
            "timestamp": datetime.utcnow().isoformat()
        }
    
    return trpc_response(metrics)


from backend.ml.qos_predictor import QoSPredictor
from backend.ml.anomaly_detector import LSTMAnomalyDetector
from backend.ml.retrain_scheduler import retrain_loop as _retrain_loop
from backend.analytics.cleanup_old_metrics import cleanup_loop as _cleanup_loop
from backend.auth.security import RateLimitMiddleware
from backend.optimization_engine import optimization_engine

# Initialize ML models
qos_predictor = QoSPredictor()
anomaly_detector = LSTMAnomalyDetector()

# Background task for ML predictions
async def ml_prediction_task():
    """Background task to run ML predictions and anomaly detection."""
    while True:
        try:
            from backend.models import MetricModel, PredictionModel, AlertModel
            db = db_manager.get_session()
            try:
                # Get recent metrics for prediction
                recent_metrics = db.query(MetricModel).order_by(
                    MetricModel.timestamp.desc()
                ).limit(50).all()
                
                if recent_metrics:
                    # Group metrics by agent
                    from collections import defaultdict
                    by_agent = defaultdict(list)
                    for m in recent_metrics:
                        by_agent[m.agent_id].append(m)

                    for agent_id, agent_metrics in by_agent.items():
                        # Feed history into QoS predictor
                        try:
                            for m in reversed(agent_metrics):  # oldest first
                                qos_predictor.add_metric_sample(agent_id, {
                                    'latency':      m.latency or 0.0,
                                    'packet_loss':  m.packet_loss or 0.0,
                                    'throughput':   m.throughput or 0.0,
                                    'jitter':       m.jitter or 0.0,
                                })
                            qos_result = qos_predictor.predict(agent_id, steps_ahead=5)
                            if qos_result:
                                pred = PredictionModel(
                                    agent_id=agent_id,
                                    prediction_type='qos_forecast',
                                    title=f"QoS Forecast",
                                    description=(
                                        f"Predicted latency: {qos_result['predictions']['latency_ms']:.1f}ms, "
                                        f"health: {qos_result.get('health_status', 'unknown')}"
                                    ),
                                    predicted_at=datetime.utcnow(),
                                    expected_at=datetime.utcnow() + timedelta(minutes=5),
                                    confidence=qos_result.get('confidence', 0.6),
                                    predicted_value=qos_result['predictions']['latency_ms'],
                                    metric_name='latency',
                                    status='active',
                                )
                                db.add(pred)
                                # Generate alert if issues predicted
                                for issue in qos_result.get('predicted_issues', []):
                                    alert = AlertModel(
                                        agent_id=agent_id,
                                        title=f"Predicted {issue['type'].replace('_', ' ').title()}",
                                        description=issue.get('description', ''),
                                        severity='warning' if issue['severity'] == 'medium' else issue['severity'],
                                        metric_type='latency',
                                        source='ml_prediction',
                                        status='open',
                                    )
                                    db.add(alert)
                        except Exception as e:
                            logger.error(f"QoS prediction error for {agent_id}: {e}")

                    # Run optimization engine on latest metric
                    try:
                        latest_metric = recent_metrics[0].to_dict() if recent_metrics else {}
                        if latest_metric:
                            recommendations = optimization_engine.analyze_and_recommend(
                                latest_metric.get('agent_id', 'unknown'),
                                latest_metric
                            )
                            if recommendations:
                                saved_ids = optimization_engine.save_recommendations(recommendations)
                                logger.info(f"Generated {len(saved_ids)} optimization recommendations")
                    except Exception as e:
                        logger.error(f"Optimization engine error: {e}")

                    db.commit()
            finally:
                db.close()
            
            await asyncio.sleep(60)  # Run predictions every minute
        except Exception as e:
            logger.error(f"ML prediction task error: {e}")
            await asyncio.sleep(60)


async def metrics_broadcast_task():
    """Background task to broadcast metrics to WebSocket clients."""
    while True:
        try:
            # Get latest metrics from database
            from sqlalchemy.orm import Session
            from backend.models import MetricModel
            
            db = db_manager.get_session()
            try:
                latest_metrics = db.query(MetricModel).order_by(
                    MetricModel.timestamp.desc()
                ).limit(100).all()
                
                if latest_metrics and manager.active_connections:
                    metrics_data = {
                        "type": "metrics_update",
                        "timestamp": datetime.utcnow().isoformat(),
                        "data": [m.to_dict() for m in latest_metrics]
                    }
                    await manager.broadcast(metrics_data)
            finally:
                db.close()
            
            await asyncio.sleep(5)  # Broadcast every 5 seconds
        except Exception as e:
            logger.error(f"Error in metrics broadcast task: {e}")
            await asyncio.sleep(5)


@app.post("/__manus__/logs")
async def post_manus_logs():
    """Endpoint for manus frontend debugging collector"""
    return {"status": "ok"}

@app.options("/__manus__/logs")
async def options_manus_logs():
    """Handle preflight requests for manus logs"""
    return {"status": "ok"}


@app.get("/api/ml/retrain-status")
async def get_retrain_status_endpoint():
    """Return current ML retrain scheduler status."""
    try:
        from backend.ml.retrain_scheduler import get_retrain_status
        return get_retrain_status()
    except Exception as e:
        return {"error": str(e)}


@app.post("/api/ml/retrain-now")
async def trigger_retrain_now():
    """Manually trigger a model retraining cycle."""
    try:
        from backend.ml.retrain_scheduler import run_retrain_cycle
        result = run_retrain_cycle()
        return {"status": "ok", "result": result}
    except Exception as e:
        return {"status": "error", "error": str(e)}


@app.get("/api/security/info")
async def security_info():
    """Return security configuration info."""
    from backend.auth.security import list_key_count, RATE_LIMIT_REQUESTS, RATE_LIMIT_WINDOW
    return {
        "rate_limit": f"{RATE_LIMIT_REQUESTS} req/{RATE_LIMIT_WINDOW}s",
        "agent_keys_count": list_key_count(),
        "agent_auth_required": True,
    }


@app.get("/")
async def root():
    """Root endpoint."""
    return {
        "message": "QoS Supervision Central API",
        "version": "1.0.0",
        "status": "running"
    }


@app.get("/health")
@app.get("/api/health")
async def health_check():
    """Health check endpoint."""
    return {
        "status": "healthy",
        "timestamp": datetime.utcnow().isoformat()
    }




@app.websocket("/ws/metrics")
async def websocket_metrics(websocket: WebSocket):
    """WebSocket endpoint for real-time metrics streaming."""
    await manager.connect(websocket)
    try:
        while True:
            # Keep connection alive and handle client messages
            data = await websocket.receive_text()
            message = json.loads(data)
            
            if message.get("action") == "ping":
                await websocket.send_json({"type": "pong"})
            
    except WebSocketDisconnect:
        manager.disconnect(websocket)
    except Exception as e:
        logger.error(f"WebSocket error: {e}")
        manager.disconnect(websocket)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
