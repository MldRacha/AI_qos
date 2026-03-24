"""Dashboard Data Aggregator for combining all layer outputs."""
import logging
from typing import Dict, List, Any, Optional
from datetime import datetime, timedelta
from sqlalchemy.orm import Session

from backend.models import get_db, MetricModel, AlertModel, AgentModel, PredictionModel, OptimizationModel
from backend.analytics.stats_engine import StatisticalEngine
from backend.analytics.trend_analysis import TrendAnalysisEngine
from backend.ml.qos_predictor import get_qos_predictor
from backend.ml.anomaly_detector import get_anomaly_detector
from backend.alerts.alert_manager import get_alert_manager, AlertSeverity
from backend.optimization.optimization_engine import get_optimization_engine

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class DashboardDataAggregator:
    """
    Aggregates data from all system layers for dashboard presentation.
    Combines real-time metrics, predictions, alerts, and optimizations.
    """
    
    def __init__(self):
        self.stats_engine = StatisticalEngine()
        self.trend_engine = TrendAnalysisEngine()
        self.qos_predictor = get_qos_predictor()
        self.anomaly_detector = get_anomaly_detector()
        self.alert_manager = get_alert_manager()
        self.optimization_engine = get_optimization_engine()
    
    def get_dashboard_summary(self, db: Session, hours: int = 24) -> Dict[str, Any]:
        """Get comprehensive dashboard summary."""
        now = datetime.utcnow()
        since = now - timedelta(hours=hours)
        
        return {
            "timestamp": now.isoformat(),
            "period_hours": hours,
            "overview": self._get_overview_stats(db, since),
            "network_health": self._get_network_health(db, since),
            "active_alerts": self._get_alerts_summary(db),
            "predictions": self._get_predictions_summary(db),
            "optimizations": self._get_optimizations_summary(db),
            "top_agents": self._get_top_agents(db, since),
            "system_status": self._get_system_status(db)
        }
    
    def _get_overview_stats(self, db: Session, since: datetime) -> Dict[str, Any]:
        """Get high-level overview statistics."""
        # Agent counts
        total_agents = db.query(AgentModel).count()
        online_agents = db.query(AgentModel).filter(AgentModel.status == 'online').count()
        offline_agents = db.query(AgentModel).filter(AgentModel.status == 'offline').count()
        warning_agents = db.query(AgentModel).filter(AgentModel.status == 'warning').count()
        
        # Metric counts
        total_metrics = db.query(MetricModel).filter(MetricModel.timestamp >= since).count()
        
        # Latest metrics averages
        latest_metrics = db.query(MetricModel).order_by(MetricModel.timestamp.desc()).limit(100).all()
        
        avg_latency = sum(m.latency for m in latest_metrics if m.latency) / len([m for m in latest_metrics if m.latency]) if latest_metrics else 0
        avg_packet_loss = sum(m.packet_loss for m in latest_metrics if m.packet_loss) / len([m for m in latest_metrics if m.packet_loss]) if latest_metrics else 0
        avg_throughput = sum(m.throughput for m in latest_metrics if m.throughput) / len([m for m in latest_metrics if m.throughput]) if latest_metrics else 0
        
        return {
            "agents": {
                "total": total_agents,
                "online": online_agents,
                "offline": offline_agents,
                "warning": warning_agents,
                "availability_pct": round((online_agents / total_agents * 100), 1) if total_agents > 0 else 0
            },
            "metrics": {
                "total_collected_24h": total_metrics,
                "avg_latency_ms": round(avg_latency, 2),
                "avg_packet_loss_pct": round(avg_packet_loss, 2),
                "avg_throughput_mbps": round(avg_throughput, 2)
            }
        }
    
    def _get_network_health(self, db: Session, since: datetime) -> Dict[str, Any]:
        """Calculate overall network health score."""
        # Get recent metrics
        recent = db.query(MetricModel).filter(MetricModel.timestamp >= since).all()
        
        if not recent:
            return {"score": 0, "status": "unknown", "factors": []}
        
        # Calculate score components
        latencies = [m.latency for m in recent if m.latency is not None]
        packet_losses = [m.packet_loss for m in recent if m.packet_loss is not None]
        throughputs = [m.throughput for m in recent if m.throughput is not None]
        
        # Score calculations (0-100 each)
        latency_score = max(0, 100 - (sum(latencies) / len(latencies) / 2)) if latencies else 100
        packet_loss_score = max(0, 100 - (sum(packet_losses) / len(packet_losses) * 20)) if packet_losses else 100
        throughput_score = min(100, (sum(throughputs) / len(throughputs) / 10) * 100) if throughputs else 50
        
        # Weighted average
        health_score = (latency_score * 0.4 + packet_loss_score * 0.4 + throughput_score * 0.2)
        
        # Determine status
        if health_score >= 80:
            status = "excellent"
        elif health_score >= 60:
            status = "good"
        elif health_score >= 40:
            status = "fair"
        elif health_score >= 20:
            status = "poor"
        else:
            status = "critical"
        
        return {
            "score": round(health_score, 1),
            "status": status,
            "factors": {
                "latency_score": round(latency_score, 1),
                "packet_loss_score": round(packet_loss_score, 1),
                "throughput_score": round(throughput_score, 1)
            }
        }
    
    def _get_alerts_summary(self, db: Session) -> Dict[str, Any]:
        """Get alerts summary for dashboard."""
        # Get from database
        open_alerts = db.query(AlertModel).filter(AlertModel.status == 'open').all()
        
        by_severity = {"critical": 0, "high": 0, "medium": 0, "low": 0, "info": 0}
        recent_alerts = []
        
        for alert in open_alerts:
            by_severity[alert.severity] = by_severity.get(alert.severity, 0) + 1
            recent_alerts.append({
                "id": alert.id,
                "title": alert.title,
                "severity": alert.severity,
                "agent_id": alert.agent_id,
                "created_at": alert.created_at.isoformat() if alert.created_at else None
            })
        
        # Sort by severity and time
        severity_order = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
        recent_alerts.sort(key=lambda x: (severity_order.get(x["severity"], 5), x["created_at"]))
        
        return {
            "total_open": len(open_alerts),
            "by_severity": by_severity,
            "critical_unacknowledged": by_severity.get("critical", 0),
            "recent": recent_alerts[:10]  # Top 10 most recent/severe
        }
    
    def _get_predictions_summary(self, db: Session) -> Dict[str, Any]:
        """Get ML predictions summary."""
        active_predictions = db.query(PredictionModel).filter(PredictionModel.status == 'active').all()
        
        by_type = {}
        high_confidence = []
        
        for pred in active_predictions:
            pred_type = pred.prediction_type
            by_type[pred_type] = by_type.get(pred_type, 0) + 1
            
            if pred.confidence and pred.confidence >= 0.8:
                high_confidence.append({
                    "id": pred.id,
                    "title": pred.title,
                    "type": pred_type,
                    "confidence": pred.confidence,
                    "agent_id": pred.agent_id
                })
        
        return {
            "total_active": len(active_predictions),
            "by_type": by_type,
            "high_confidence_count": len(high_confidence),
            "high_confidence_predictions": sorted(high_confidence, key=lambda x: x["confidence"], reverse=True)[:5]
        }
    
    def _get_optimizations_summary(self, db: Session) -> Dict[str, Any]:
        """Get optimization recommendations summary."""
        pending_opts = db.query(OptimizationModel).filter(OptimizationModel.status == 'pending').all()
        
        by_priority = {"5": 0, "4": 0, "3": 0, "2": 0, "1": 0}
        high_priority_items = []
        
        for opt in pending_opts:
            priority = str(opt.priority)
            by_priority[priority] = by_priority.get(priority, 0) + 1
            
            if opt.priority >= 4:
                high_priority_items.append({
                    "id": opt.id,
                    "title": opt.title,
                    "category": opt.category,
                    "priority": opt.priority,
                    "expected_improvement": opt.expected_improvement,
                    "agent_id": opt.agent_id
                })
        
        return {
            "total_pending": len(pending_opts),
            "by_priority": by_priority,
            "high_priority_count": len(high_priority_items),
            "high_priority_items": sorted(high_priority_items, key=lambda x: x["priority"], reverse=True)[:5]
        }
    
    def _get_top_agents(self, db: Session, since: datetime, limit: int = 5) -> List[Dict[str, Any]]:
        """Get top agents by activity and issues."""
        from sqlalchemy import func
        
        # Agents with most metrics
        active_agents = db.query(
            MetricModel.agent_id,
            func.count(MetricModel.id).label('metric_count'),
            func.avg(MetricModel.latency).label('avg_latency'),
            func.avg(MetricModel.packet_loss).label('avg_packet_loss')
        ).filter(MetricModel.timestamp >= since).group_by(MetricModel.agent_id).order_by(func.count(MetricModel.id).desc()).limit(limit).all()
        
        result = []
        for agent_data in active_agents:
            agent = db.query(AgentModel).filter(AgentModel.agent_id == agent_data.agent_id).first()
            
            result.append({
                "agent_id": agent_data.agent_id,
                "name": agent.name if agent else agent_data.agent_id,
                "location": agent.location if agent else "Unknown",
                "status": agent.status if agent else "unknown",
                "metrics_count": agent_data.metric_count,
                "avg_latency_ms": round(agent_data.avg_latency, 2) if agent_data.avg_latency else 0,
                "avg_packet_loss_pct": round(agent_data.avg_packet_loss, 2) if agent_data.avg_packet_loss else 0
            })
        
        return result
    
    def _get_system_status(self, db: Session) -> Dict[str, Any]:
        """Get overall system status."""
        # Check data freshness
        latest_metric = db.query(MetricModel).order_by(MetricModel.timestamp.desc()).first()
        
        if latest_metric:
            last_update = latest_metric.timestamp
            minutes_ago = (datetime.utcnow() - last_update).total_seconds() / 60
            
            if minutes_ago < 5:
                data_freshness = "fresh"
            elif minutes_ago < 15:
                data_freshness = "stale"
            else:
                data_freshness = "old"
        else:
            data_freshness = "no_data"
            minutes_ago = None
        
        return {
            "data_freshness": data_freshness,
            "last_metric_minutes_ago": round(minutes_ago, 1) if minutes_ago else None,
            "api_status": "operational",
            "ml_status": "operational",
            "analytics_status": "operational"
        }
    
    def get_agent_details(self, db: Session, agent_id: str) -> Dict[str, Any]:
        """Get detailed information for a specific agent."""
        agent = db.query(AgentModel).filter(AgentModel.agent_id == agent_id).first()
        
        if not agent:
            return {"error": "Agent not found"}
        
        # Latest metrics
        latest = db.query(MetricModel).filter(MetricModel.agent_id == agent_id).order_by(MetricModel.timestamp.desc()).first()
        
        # Recent metrics history
        since = datetime.utcnow() - timedelta(hours=24)
        history = db.query(MetricModel).filter(
            MetricModel.agent_id == agent_id,
            MetricModel.timestamp >= since
        ).order_by(MetricModel.timestamp.desc()).limit(100).all()
        
        # Related alerts
        alerts = db.query(AlertModel).filter(AlertModel.agent_id == agent_id).filter(AlertModel.status == 'open').all()
        
        # Predictions for this agent
        predictions = db.query(PredictionModel).filter(
            PredictionModel.agent_id == agent_id,
            PredictionModel.status == 'active'
        ).all()
        
        return {
            "agent": agent.to_dict(),
            "latest_metrics": latest.to_dict() if latest else None,
            "metrics_history_24h": [m.to_dict() for m in history],
            "active_alerts": [{
                "id": a.id,
                "title": a.title,
                "severity": a.severity,
                "created_at": a.created_at.isoformat() if a.created_at else None
            } for a in alerts],
            "predictions": [{
                "id": p.id,
                "title": p.title,
                "type": p.prediction_type,
                "confidence": p.confidence
            } for p in predictions],
            "health_trend": self._calculate_agent_health_trend(history)
        }
    
    def _calculate_agent_health_trend(self, history: List[MetricModel]) -> str:
        """Calculate health trend from metric history."""
        if len(history) < 10:
            return "insufficient_data"
        
        # Split into first and second half
        mid = len(history) // 2
        first_half = history[:mid]
        second_half = history[mid:]
        
        # Compare average latency
        first_latency = sum(m.latency for m in first_half if m.latency) / len([m for m in first_half if m.latency]) if first_half else 0
        second_latency = sum(m.latency for m in second_half if m.latency) / len([m for m in second_half if m.latency]) if second_half else 0
        
        if second_latency < first_latency * 0.9:
            return "improving"
        elif second_latency > first_latency * 1.1:
            return "degrading"
        else:
            return "stable"
    
    def get_realtime_metrics(self, db: Session, agent_ids: Optional[List[str]] = None) -> Dict[str, Any]:
        """Get real-time metrics for dashboard live view."""
        query = db.query(MetricModel).order_by(MetricModel.timestamp.desc())
        
        if agent_ids:
            query = query.filter(MetricModel.agent_id.in_(agent_ids))
        
        latest_per_agent = {}
        for metric in query.limit(100).all():
            if metric.agent_id not in latest_per_agent:
                latest_per_agent[metric.agent_id] = metric.to_dict()
        
        return {
            "timestamp": datetime.utcnow().isoformat(),
            "agent_count": len(latest_per_agent),
            "metrics": latest_per_agent
        }


# Singleton instance
_dashboard_aggregator = None

def get_dashboard_aggregator() -> DashboardDataAggregator:
    """Get or create dashboard aggregator singleton."""
    global _dashboard_aggregator
    if _dashboard_aggregator is None:
        _dashboard_aggregator = DashboardDataAggregator()
    return _dashboard_aggregator
