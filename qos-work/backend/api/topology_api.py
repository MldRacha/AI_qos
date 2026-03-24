"""
Network Topology API.

Returns a graph of nodes (agents) and edges (latency between them)
for the topology visualization on the dashboard.
"""
import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.models import get_db, MetricModel, AgentModel
from backend.demo_network import get_demo_topology

router = APIRouter()
logger = logging.getLogger(__name__)


def _latest_latency(db: Session, agent_id: str) -> Optional[float]:
    """Fetch the most recent latency for an agent."""
    m = (
        db.query(MetricModel)
        .filter(MetricModel.agent_id == agent_id, MetricModel.latency.isnot(None))
        .order_by(MetricModel.timestamp.desc())
        .first()
    )
    return round(m.latency, 1) if m else None


def _health_status(latency: Optional[float], packet_loss: Optional[float]) -> str:
    if latency is None:
        return "unknown"
    if latency < 50 and (packet_loss or 0) < 1:
        return "good"
    if latency < 100 and (packet_loss or 0) < 3:
        return "degraded"
    return "poor"


@router.get("/topology", tags=["topology"])
async def get_topology(db: Session = Depends(get_db)) -> Dict[str, Any]:
    """
    Return network topology as nodes + edges for the dashboard map.

    Nodes  = agents (cities)
    Edges  = logical links between agents, annotated with avg latency
    """
    try:
        agents = db.query(AgentModel).all()
    except Exception as exc:
        logger.warning("Falling back to demo topology: %s", exc)
        return get_demo_topology()

    # ── Nodes ──────────────────────────────────────────────────────────────
    nodes: List[Dict[str, Any]] = []
    for a in agents:
        # Get latest metric for this agent
        m = (
            db.query(MetricModel)
            .filter(MetricModel.agent_id == a.agent_id)
            .order_by(MetricModel.timestamp.desc())
            .first()
        )
        lat  = round(m.latency, 1)     if (m and m.latency)      else None
        loss = round(m.packet_loss, 2) if (m and m.packet_loss)  else None
        cpu  = round(m.cpu_usage, 1)   if (m and m.cpu_usage)    else None

        nodes.append({
            "id":       a.agent_id,
            "label":    a.name or a.location or a.agent_id,
            "location": a.location,
            "status":   a.status or "unknown",
            "latency":  lat,
            "packet_loss": loss,
            "cpu_usage":   cpu,
            "health":   _health_status(lat, loss),
        })

    # ── Edges ──────────────────────────────────────────────────────────────
    # Build a simple full-mesh between agents; weight = average of both-end latencies
    edges: List[Dict[str, Any]] = []
    node_ids = [n["id"] for n in nodes]
    latency_map = {n["id"]: n["latency"] for n in nodes}

    for i in range(len(node_ids)):
        for j in range(i + 1, len(node_ids)):
            src = node_ids[i]
            dst = node_ids[j]
            lat_src = latency_map.get(src)
            lat_dst = latency_map.get(dst)

            if lat_src is not None and lat_dst is not None:
                link_latency = round((lat_src + lat_dst) / 2, 1)
            elif lat_src is not None:
                link_latency = lat_src
            elif lat_dst is not None:
                link_latency = lat_dst
            else:
                link_latency = None

            # Edge health
            if link_latency is None:
                edge_health = "unknown"
            elif link_latency < 60:
                edge_health = "good"
            elif link_latency < 120:
                edge_health = "degraded"
            else:
                edge_health = "poor"

            edges.append({
                "source":      src,
                "target":      dst,
                "latency_ms":  link_latency,
                "health":      edge_health,
            })

    if len(nodes) < 8:
        return get_demo_topology()

    return {
        "nodes": nodes,
        "edges": edges,
        "generated_at": datetime.utcnow().isoformat(),
        "node_count": len(nodes),
        "edge_count": len(edges),
    }
