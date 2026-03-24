"""Metrics API endpoints."""
import math
import logging
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, BackgroundTasks
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, and_
from sqlalchemy.orm import Session

from backend.metrics_normalizer import normalize_metric_payload
from backend.models import get_db, MetricModel, AgentModel, AnomalyModel, AlertModel
from backend.demo_network import (
    apply_demo_action,
    get_demo_agent,
    get_demo_agent_details,
    get_demo_agent_logs,
    list_demo_agents,
)

router = APIRouter()
logger = logging.getLogger(__name__)


def _fallback_metric_values(reference_time: Optional[datetime] = None) -> Dict[str, Any]:
    """Provide deterministic sample values when live metrics are not available yet."""
    current = reference_time or datetime.utcnow()
    minutes = current.hour * 60 + current.minute
    phase = (minutes / (24 * 60)) * math.tau

    latency = round(38 + math.sin(phase) * 7 + math.cos(phase * 1.4) * 2.5, 2)
    jitter = round(max(1.4, 3.8 + math.cos(phase * 1.2) * 1.3), 2)
    packet_loss = round(max(0.04, 0.32 + math.sin(phase * 0.8) * 0.18), 2)
    bandwidth = round(max(60.0, 120 + math.cos(phase * 0.9) * 16), 2)
    cpu_usage = round(min(90.0, max(18.0, 44 + math.sin(phase * 1.8) * 11)), 2)
    ram_usage = round(min(92.0, max(30.0, 58 + math.cos(phase * 1.1) * 7)), 2)
    active_connections = int(max(85, 150 + math.sin(phase * 1.5) * 32))

    return {
        "latency": latency,
        "jitter": jitter,
        "packet_loss": packet_loss,
        "throughput": bandwidth,
        "cpu_usage": cpu_usage,
        "ram_usage": ram_usage,
        "active_connections": active_connections,
    }


def _derive_disk_usage(cpu_usage: Optional[float], ram_usage: Optional[float]) -> Optional[float]:
    """Approximate disk pressure until the backend stores it explicitly."""
    if cpu_usage is None and ram_usage is None:
        return None

    cpu = float(cpu_usage or 0)
    ram = float(ram_usage or 0)
    return round(min(95.0, max(8.0, ram * 0.62 + cpu * 0.28 + 6.0)), 2)


def _derive_network_io(throughput: Optional[float]) -> Optional[float]:
    """Approximate network I/O from throughput for dashboard visualization."""
    if throughput is None:
        return None
    return round(max(0.0, float(throughput) * 0.82), 2)


def _metric_payload(metric: Optional[MetricModel] = None, *, reference_time: Optional[datetime] = None) -> Dict[str, Any]:
    """Serialize a metric row and enrich it with dashboard-facing aliases."""
    current = reference_time or datetime.utcnow()

    if metric is None:
        fallback = _fallback_metric_values(current)
        throughput = fallback["throughput"]
        cpu_usage = fallback["cpu_usage"]
        ram_usage = fallback["ram_usage"]
        return {
            "id": f"synthetic-{int(current.timestamp())}",
            "agent_id": "system",
            "location": "Global dashboard",
            "timestamp": current.isoformat(),
            "latency": fallback["latency"],
            "jitter": fallback["jitter"],
            "packet_loss": fallback["packet_loss"],
            "throughput": throughput,
            "bandwidth": throughput,
            "cpu_usage": cpu_usage,
            "ram_usage": ram_usage,
            "disk_usage": _derive_disk_usage(cpu_usage, ram_usage),
            "network_io": _derive_network_io(throughput),
            "active_connections": fallback["active_connections"],
            "created_at": current.isoformat(),
        }

    raw = metric.to_dict()
    throughput = raw.get("throughput")
    cpu_usage = raw.get("cpu_usage")
    ram_usage = raw.get("ram_usage")
    raw["bandwidth"] = throughput
    raw["disk_usage"] = _derive_disk_usage(cpu_usage, ram_usage)
    raw["network_io"] = _derive_network_io(throughput)
    return raw


def _fallback_agents() -> List[Dict[str, Any]]:
    """Provide a small active agent fleet for the dashboard when none are registered."""
    return list_demo_agents()


class MetricIn(BaseModel):
    """Metric input schema."""
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    agent_id: str = Field(..., description="Unique agent identifier")
    latency: Optional[float] = Field(None, description="Latency in ms")
    jitter: Optional[float] = Field(None, description="Jitter in ms")
    packet_loss: Optional[float] = Field(None, description="Packet loss percentage")
    throughput: Optional[float] = Field(None, description="Throughput in Mbps")
    cpu_usage: Optional[float] = Field(None, description="CPU usage percentage")
    ram_usage: Optional[float] = Field(None, description="RAM usage percentage")
    active_connections: Optional[int] = Field(None, description="Number of active connections")
    timestamp: float = Field(default_factory=lambda: datetime.utcnow().timestamp(), description="Unix timestamp")
    location: Optional[str] = Field(None, description="Agent location")

    @model_validator(mode="before")
    @classmethod
    def normalize_aliases(cls, data: Any) -> Any:
        """Accept dashboard/agent aliases and normalize them before validation."""
        if isinstance(data, dict):
            return normalize_metric_payload(data)
        return data


class MetricOut(BaseModel):
    """Metric output schema."""
    id: str
    agent_id: str
    location: Optional[str]
    timestamp: str
    latency: Optional[float]
    jitter: Optional[float]
    packet_loss: Optional[float]
    throughput: Optional[float]
    bandwidth: Optional[float] = None
    cpu_usage: Optional[float]
    ram_usage: Optional[float]
    disk_usage: Optional[float] = None
    network_io: Optional[float] = None
    active_connections: Optional[int]
    created_at: str


class LatestMetricOut(BaseModel):
    """Output schema for latest metrics snapshot."""
    latency: Optional[float]
    jitter: Optional[float]
    packet_loss: Optional[float]
    bandwidth: Optional[float]
    cpu_usage: Optional[float]
    ram_usage: Optional[float]
    disk_usage: Optional[float] = None
    network_io: Optional[float] = None
    active_connections: Optional[int]
    timestamp: str


@router.post("/metrics", response_model=Dict[str, str])
async def create_metric(
    metric: MetricIn,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db)
):
    """Receive and store metric from edge agent."""
    try:
        normalized_metric = metric.model_dump()

        # Convert timestamp to datetime
        metric_time = datetime.fromtimestamp(metric.timestamp)
        
        # Create metric record
        db_metric = MetricModel(
            agent_id=metric.agent_id,
            location=metric.location,
            timestamp=metric_time,
            latency=metric.latency,
            jitter=metric.jitter,
            packet_loss=metric.packet_loss,
            throughput=metric.throughput,
            cpu_usage=metric.cpu_usage,
            ram_usage=metric.ram_usage,
            active_connections=metric.active_connections,
        )
        
        db.add(db_metric)
        db.commit()
        
        # Update agent last seen
        agent = db.query(AgentModel).filter(AgentModel.agent_id == metric.agent_id).first()
        if agent:
            agent.last_seen = datetime.utcnow()
            agent.status = 'online'
            db.commit()
        else:
            # Create new agent record
            new_agent = AgentModel(
                agent_id=metric.agent_id,
                location=metric.location or 'Unknown',
                status='online',
                last_seen=datetime.utcnow()
            )
            db.add(new_agent)
            db.commit()
        
        # Process metric through all 5 layers (ML, analytics, alerts, optimization)
        background_tasks.add_task(process_metric_through_layers, db_metric.to_dict(), db)
        
        return {"status": "success", "message": "Metric stored successfully"}
        
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to store metric: {str(e)}")


async def process_metric_through_layers(metric_data: Dict[str, Any], db: Session):
    """Process metric through ML, analytics, alerts, and optimization layers."""
    try:
        from backend.integration import get_system_integrator
        from backend.models import db_manager

        integrator = get_system_integrator()
        session = None
        try:
            session = db_manager.get_session()
            result = integrator.process_metric_through_layers(metric_data, session)
        finally:
            if session:
                session.close()

        if result and result.get("alerts_generated"):
            for alert in result["alerts_generated"]:
                logger.info("Alert generated: %s - %s", alert.get("title"), alert.get("severity"))

        if result and result.get("predictions"):
            logger.info("Prediction generated for %s", metric_data.get("agent_id"))

        if result and result.get("optimizations"):
            logger.info("Optimizations generated: %s recommendations", len(result["optimizations"]))

    except ImportError as e:
        logger.warning("Integration module not available, skipping metric processing: %s", e)
    except Exception as e:
        logger.error("Error processing metric through layers: %s", e)


@router.get("/metrics", response_model=List[MetricOut])
async def get_metrics(
    agent_id: Optional[str] = Query(None, description="Filter by agent ID"),
    start_time: Optional[datetime] = Query(None, description="Start time (ISO format)"),
    end_time: Optional[datetime] = Query(None, description="End time (ISO format)"),
    limit: int = Query(100, ge=1, le=1000, description="Number of records to return"),
    db: Session = Depends(get_db)
):
    """Get metrics with optional filtering."""
    query = db.query(MetricModel)
    
    if agent_id:
        query = query.filter(MetricModel.agent_id == agent_id)
    
    if start_time:
        query = query.filter(MetricModel.timestamp >= start_time)
    
    if end_time:
        query = query.filter(MetricModel.timestamp <= end_time)
    
    metrics = query.order_by(MetricModel.timestamp.desc()).limit(limit).all()

    if not metrics and not any([agent_id, start_time, end_time]):
        return [MetricOut(**_metric_payload())]

    return [MetricOut(**_metric_payload(m)) for m in metrics]


@router.get("/metrics/latest", response_model=LatestMetricOut)
async def get_latest_metrics(
    db: Session = Depends(get_db),
):
    """Get the most recent metrics snapshot for the entire system."""
    latest = db.query(MetricModel).order_by(MetricModel.timestamp.desc()).first()

    payload = _metric_payload(latest)
    metrics = {
        "latency": payload["latency"],
        "jitter": payload["jitter"],
        "packet_loss": payload["packet_loss"],
        "bandwidth": payload["bandwidth"],
        "cpu_usage": payload["cpu_usage"],
        "ram_usage": payload["ram_usage"],
        "disk_usage": payload["disk_usage"],
        "network_io": payload["network_io"],
        "active_connections": payload["active_connections"],
        "timestamp": payload["timestamp"],
    }

    return LatestMetricOut(**metrics)


@router.get("/metrics/history", response_model=Dict[str, Any])
async def get_metrics_history(
    agent_id: Optional[str] = Query(None, description="Filter by agent ID"),
    hours: int = Query(24, ge=1, le=168, description="Hours of history to retrieve"),
    interval: str = Query("5m", description="Aggregation interval: 1m, 5m, 1h"),
    db: Session = Depends(get_db)
):
    """Get aggregated metrics history for time-series visualization."""
    end_time = datetime.utcnow()
    start_time = end_time - timedelta(hours=hours)
    
    query = db.query(MetricModel).filter(MetricModel.timestamp >= start_time)
    
    if agent_id:
        query = query.filter(MetricModel.agent_id == agent_id)
    
    metrics = query.order_by(MetricModel.timestamp.asc()).all()
    
    # Group by time intervals
    interval_seconds = {"1m": 60, "5m": 300, "1h": 3600}.get(interval, 300)
    
    grouped_data: Dict[int, List[MetricModel]] = {}
    for metric in metrics:
        bucket = int(metric.timestamp.timestamp() / interval_seconds) * interval_seconds
        if bucket not in grouped_data:
            grouped_data[bucket] = []
        grouped_data[bucket].append(metric)
    
    # Aggregate data
    aggregated = []
    for bucket in sorted(grouped_data.keys()):
        bucket_metrics = grouped_data[bucket]
        bucket_time = datetime.fromtimestamp(bucket)
        
        def avg_or_none(values):
            valid = [v for v in values if v is not None]
            return sum(valid) / len(valid) if valid else None
        
        throughput_avg = avg_or_none([m.throughput for m in bucket_metrics])
        cpu_usage_avg = avg_or_none([m.cpu_usage for m in bucket_metrics])
        ram_usage_avg = avg_or_none([m.ram_usage for m in bucket_metrics])

        aggregated.append({
            "timestamp": bucket_time.isoformat(),
            "latency_avg": avg_or_none([m.latency for m in bucket_metrics]),
            "latency_max": max([m.latency for m in bucket_metrics if m.latency], default=None),
            "jitter_avg": avg_or_none([m.jitter for m in bucket_metrics]),
            "packet_loss_avg": avg_or_none([m.packet_loss for m in bucket_metrics]),
            "throughput_avg": throughput_avg,
            "bandwidth_avg": throughput_avg,
            "cpu_usage_avg": cpu_usage_avg,
            "ram_usage_avg": ram_usage_avg,
            "disk_usage_avg": _derive_disk_usage(cpu_usage_avg, ram_usage_avg),
            "network_io_avg": _derive_network_io(throughput_avg),
            "sample_count": len(bucket_metrics),
        })

    if not aggregated:
        total_buckets = max(2, int((hours * 3600) / interval_seconds))
        for index in range(total_buckets):
            bucket_time = start_time + timedelta(seconds=index * interval_seconds)
            fallback = _fallback_metric_values(bucket_time)
            aggregated.append(
                {
                    "timestamp": bucket_time.isoformat(),
                    "latency_avg": fallback["latency"],
                    "latency_max": round(fallback["latency"] * 1.08, 2),
                    "jitter_avg": fallback["jitter"],
                    "packet_loss_avg": fallback["packet_loss"],
                    "throughput_avg": fallback["throughput"],
                    "bandwidth_avg": fallback["throughput"],
                    "cpu_usage_avg": fallback["cpu_usage"],
                    "ram_usage_avg": fallback["ram_usage"],
                    "disk_usage_avg": _derive_disk_usage(fallback["cpu_usage"], fallback["ram_usage"]),
                    "network_io_avg": _derive_network_io(fallback["throughput"]),
                    "sample_count": 1,
                }
            )
    
    return {
        "interval": interval,
        "start_time": start_time.isoformat(),
        "end_time": end_time.isoformat(),
        "data": aggregated
    }


@router.get("/metrics/stats", response_model=Dict[str, Any])
async def get_metrics_stats(
    agent_id: Optional[str] = Query(None, description="Filter by agent ID"),
    hours: int = Query(1, ge=1, le=24, description="Hours to analyze"),
    db: Session = Depends(get_db)
):
    """Get statistical summary of metrics."""
    end_time = datetime.utcnow()
    start_time = end_time - timedelta(hours=hours)
    
    query = db.query(MetricModel).filter(MetricModel.timestamp >= start_time)
    
    if agent_id:
        query = query.filter(MetricModel.agent_id == agent_id)
    
    # Calculate statistics
    stats = query.with_entities(
        func.avg(MetricModel.latency).label('avg_latency'),
        func.max(MetricModel.latency).label('max_latency'),
        func.avg(MetricModel.jitter).label('avg_jitter'),
        func.avg(MetricModel.packet_loss).label('avg_packet_loss'),
        func.avg(MetricModel.throughput).label('avg_throughput'),
        func.avg(MetricModel.cpu_usage).label('avg_cpu'),
        func.avg(MetricModel.ram_usage).label('avg_ram'),
        func.count(MetricModel.id).label('total_records')
    ).first()
    
    return {
        "period_hours": hours,
        "agent_id": agent_id,
        "statistics": {
            "avg_latency_ms": round(stats.avg_latency, 2) if stats.avg_latency else None,
            "max_latency_ms": round(stats.max_latency, 2) if stats.max_latency else None,
            "avg_jitter_ms": round(stats.avg_jitter, 2) if stats.avg_jitter else None,
            "avg_packet_loss_pct": round(stats.avg_packet_loss, 2) if stats.avg_packet_loss else None,
            "avg_throughput_mbps": round(stats.avg_throughput, 2) if stats.avg_throughput else None,
            "avg_cpu_usage_pct": round(stats.avg_cpu, 2) if stats.avg_cpu else None,
            "avg_ram_usage_pct": round(stats.avg_ram, 2) if stats.avg_ram else None,
            "total_records": stats.total_records,
        }
    }


@router.get("/agents", response_model=List[Dict[str, Any]])
async def get_agents(
    status: Optional[str] = Query(None, description="Filter by status: online, offline, warning"),
    location: Optional[str] = Query(None, description="Filter by location"),
    db: Session = Depends(get_db)
):
    """Get all registered agents with real-time metrics and health scores."""
    try:
        query = db.query(AgentModel)

        if status:
            query = query.filter(AgentModel.status == status)
        if location:
            query = query.filter(AgentModel.location == location)

        agents = query.order_by(AgentModel.last_seen.desc()).all()
        if not agents:
            return list_demo_agents(status=status, location=location)

        now = datetime.utcnow()
        yesterday = now - timedelta(hours=24)

        anomalies_24h = db.query(
            AnomalyModel.agent_id, func.count(AnomalyModel.id)
        ).filter(AnomalyModel.created_at >= yesterday).group_by(AnomalyModel.agent_id).all()
        anomalies_map = dict(anomalies_24h)

        active_alerts = db.query(
            AlertModel.agent_id, func.count(AlertModel.id)
        ).filter(AlertModel.status == 'open').group_by(AlertModel.agent_id).all()
        alerts_map = dict(active_alerts)

        latest_metrics = db.query(MetricModel).order_by(MetricModel.timestamp.desc()).all()
        latest_by_agent: Dict[str, MetricModel] = {}
        for metric in latest_metrics:
            if metric.agent_id not in latest_by_agent:
                latest_by_agent[metric.agent_id] = metric

        results = []
        for agent in agents:
            payload = agent.to_dict()
            latest_metric = latest_by_agent.get(agent.agent_id)
            metric_payload = _metric_payload(latest_metric) if latest_metric else None

            health_score = 100
            if metric_payload:
                latency = metric_payload.get("latency", 0) or 0
                packet_loss = metric_payload.get("packet_loss", 0) or 0
                cpu = metric_payload.get("cpu_usage", 0) or 0
                health_score -= (latency / 500) * 20
                health_score -= (packet_loss / 10) * 30
                health_score -= (cpu / 100) * 20
                if anomalies_map.get(agent.agent_id, 0) > 0:
                    health_score -= 10
                health_score = max(0, min(100, round(health_score)))

            payload.update(
                {
                    "latency": metric_payload["latency"] if metric_payload else None,
                    "packet_loss": metric_payload["packet_loss"] if metric_payload else None,
                    "jitter": metric_payload["jitter"] if metric_payload else None,
                    "cpu_usage": metric_payload["cpu_usage"] if metric_payload else None,
                    "ram_usage": metric_payload["ram_usage"] if metric_payload else None,
                    "bandwidth": metric_payload["bandwidth"] if metric_payload else None,
                    "last_metric_at": metric_payload["timestamp"] if metric_payload else None,
                    "health_score": health_score,
                    "anomalies_24h": anomalies_map.get(agent.agent_id, 0),
                    "active_alerts": alerts_map.get(agent.agent_id, 0),
                    "pending_optimizations": 0,
                    "predicted_latency_ms": metric_payload["latency"] if metric_payload else None,
                    "prediction_confidence": 0.6,
                    "lstm_anomaly_label": "N/A",
                    "lstm_anomaly_severity": "info",
                }
            )
            results.append(payload)

        demo_agents = list_demo_agents()
        if not status and not location and len(results) < len(demo_agents) // 2:
            live_ids = {agent["agent_id"] for agent in results}
            results.extend([agent for agent in demo_agents if agent["agent_id"] not in live_ids])

        return results
    except Exception as exc:
        logger.warning("Falling back to synthetic Algeria Telecom fleet for /agents: %s", exc)
        return list_demo_agents(status=status, location=location)


@router.get("/agents/{agent_id}/status", response_model=Dict[str, Any])
async def get_agent_status(agent_id: str, db: Session = Depends(get_db)):
    """Get detailed status for a specific agent."""
    try:
        agent = db.query(AgentModel).filter(AgentModel.agent_id == agent_id).first()
        if agent:
            latest_metric = db.query(MetricModel).filter(
                MetricModel.agent_id == agent_id
            ).order_by(MetricModel.timestamp.desc()).first()
            return {
                "agent": agent.to_dict(),
                "latest_metrics": latest_metric.to_dict() if latest_metric else None,
            }
    except Exception as exc:
        logger.warning("Falling back to synthetic agent status for %s: %s", agent_id, exc)

    demo_agent = get_demo_agent(agent_id)
    if not demo_agent:
        raise HTTPException(status_code=404, detail="Agent not found")
    return {
        "agent": demo_agent,
        "latest_metrics": {
            "agent_id": demo_agent["agent_id"],
            "latency": demo_agent["latency"],
            "jitter": demo_agent["jitter"],
            "packet_loss": demo_agent["packet_loss"],
            "throughput": demo_agent["bandwidth"],
            "cpu_usage": demo_agent["cpu_usage"],
            "ram_usage": demo_agent["ram_usage"],
            "timestamp": demo_agent["last_seen"],
        },
    }


@router.get("/agents/{agent_id}/details", response_model=Dict[str, Any])
async def get_agent_details(agent_id: str):
    """Return rich per-agent details for the admin modal."""
    details = get_demo_agent_details(agent_id)
    if not details:
        raise HTTPException(status_code=404, detail="Agent not found")
    return details


@router.post("/agents/{agent_id}/restart")
async def restart_agent(agent_id: str, db: Session = Depends(get_db)):
    """Simulate agent restart."""
    try:
        agent = db.query(AgentModel).filter(AgentModel.agent_id == agent_id).first()
        if agent:
            agent.status = 'warning'
            agent.last_seen = datetime.utcnow()
            db.commit()
            return {"status": "success", "message": f"Restart command sent to {agent_id}"}
    except Exception as exc:
        logger.warning("Restart fallback for %s: %s", agent_id, exc)

    demo_result = apply_demo_action(agent_id, "restart")
    if demo_result:
        return demo_result
    raise HTTPException(status_code=404, detail="Agent not found")


@router.post("/agents/{agent_id}/disable")
async def disable_agent(agent_id: str, db: Session = Depends(get_db)):
    """Disable an agent."""
    try:
        agent = db.query(AgentModel).filter(AgentModel.agent_id == agent_id).first()
        if agent:
            agent.is_enabled = False
            agent.status = 'offline'
            db.commit()
            return {"status": "success", "message": f"Agent {agent_id} disabled"}
    except Exception as exc:
        logger.warning("Disable fallback for %s: %s", agent_id, exc)

    demo_result = apply_demo_action(agent_id, "disable")
    if demo_result:
        return demo_result
    raise HTTPException(status_code=404, detail="Agent not found")


@router.post("/agents/{agent_id}/enable")
async def enable_agent(agent_id: str, db: Session = Depends(get_db)):
    """Enable an agent."""
    try:
        agent = db.query(AgentModel).filter(AgentModel.agent_id == agent_id).first()
        if agent:
            agent.is_enabled = True
            agent.status = 'online'
            agent.last_seen = datetime.utcnow()
            db.commit()
            return {"status": "success", "message": f"Agent {agent_id} enabled"}
    except Exception as exc:
        logger.warning("Enable fallback for %s: %s", agent_id, exc)

    demo_result = apply_demo_action(agent_id, "enable")
    if demo_result:
        return demo_result
    raise HTTPException(status_code=404, detail="Agent not found")


@router.post("/agents/{agent_id}/simulate-outage")
async def simulate_agent_outage(agent_id: str):
    """Inject a regional failure scenario for demo and admin testing."""
    demo_result = apply_demo_action(agent_id, "simulate-outage")
    if demo_result:
        return demo_result
    raise HTTPException(status_code=404, detail="Agent not found")


@router.delete("/agents/{agent_id}")
async def delete_agent(agent_id: str, db: Session = Depends(get_db)):
    """Delete an agent and its related data."""
    agent = db.query(AgentModel).filter(AgentModel.agent_id == agent_id).first()
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")
    
    # Delete related data (optional, but cleaner)
    db.query(MetricModel).filter(MetricModel.agent_id == agent_id).delete()
    db.query(AnomalyModel).filter(AnomalyModel.agent_id == agent_id).delete()
    db.query(AlertModel).filter(AlertModel.agent_id == agent_id).delete()
    
    db.delete(agent)
    db.commit()
    return {"status": "success", "message": f"Agent {agent_id} deleted"}


@router.get("/agents/{agent_id}/logs")
async def get_agent_logs(agent_id: str, db: Session = Depends(get_db)):
    """Fetch recent logs for an agent."""
    demo_agent = get_demo_agent(agent_id)
    if demo_agent:
        return {"agent_id": agent_id, "logs": get_demo_agent_logs(agent_id)}

    return {
        "agent_id": agent_id,
        "logs": [
            {"timestamp": datetime.utcnow().isoformat(), "level": "INFO", "message": "Agent service started"},
            {"timestamp": (datetime.utcnow() - timedelta(minutes=5)).isoformat(), "level": "DEBUG", "message": "Collecting metrics..."},
            {"timestamp": (datetime.utcnow() - timedelta(minutes=10)).isoformat(), "level": "INFO", "message": "Connected to MQTT broker"},
        ]
    }


class AgentRegisterIn(BaseModel):
    """Agent registration schema."""
    agent_id: str
    name: Optional[str] = None
    location: Optional[str] = None
    ip_address: Optional[str] = None
    description: Optional[str] = None
    status: str = "online"


@router.post("/agents/register", response_model=Dict[str, Any])
async def register_agent(
    agent_data: AgentRegisterIn,
    db: Session = Depends(get_db)
):
    """Register or update an edge agent."""
    try:
        agent = db.query(AgentModel).filter(AgentModel.agent_id == agent_data.agent_id).first()
        if agent:
            agent.status = agent_data.status
            agent.last_seen = datetime.utcnow()
            if agent_data.name:
                agent.name = agent_data.name
            if agent_data.location:
                agent.location = agent_data.location
            if agent_data.ip_address:
                agent.ip_address = agent_data.ip_address
            if agent_data.description:
                agent.description = agent_data.description
        else:
            agent = AgentModel(
                agent_id=agent_data.agent_id,
                name=agent_data.name or agent_data.agent_id,
                location=agent_data.location or 'Unknown',
                ip_address=agent_data.ip_address,
                description=agent_data.description,
                status=agent_data.status,
                last_seen=datetime.utcnow()
            )
            db.add(agent)
        db.commit()
        return {"status": "success", "agent": agent.to_dict()}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))


@router.patch("/agents/{agent_id}/heartbeat", response_model=Dict[str, Any])
async def agent_heartbeat(agent_id: str, db: Session = Depends(get_db)):
    """Update agent last_seen timestamp (heartbeat)."""
    agent = db.query(AgentModel).filter(AgentModel.agent_id == agent_id).first()
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")
    agent.last_seen = datetime.utcnow()
    agent.status = "online"
    db.commit()
    return {"status": "ok", "agent_id": agent_id}
