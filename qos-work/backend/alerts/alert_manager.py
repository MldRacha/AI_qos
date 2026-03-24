"""Alert Manager for generating and managing alerts."""
import logging
from typing import Dict, List, Any, Optional
from datetime import datetime, timedelta
from dataclasses import dataclass, field
from enum import Enum
import uuid

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class AlertSeverity(Enum):
    """Alert severity levels."""
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


class AlertStatus(Enum):
    """Alert status."""
    OPEN = "open"
    ACKNOWLEDGED = "acknowledged"
    RESOLVED = "resolved"
    SUPPRESSED = "suppressed"


class AlertSource(Enum):
    """Source of the alert."""
    THRESHOLD = "threshold"
    ANOMALY_DETECTION = "anomaly_detection"
    ML_PREDICTION = "ml_prediction"
    STATISTICAL_ANALYSIS = "statistical_analysis"
    STATISTICAL = "statistical_analysis"
    SECURITY = "security"
    SYSTEM = "system"


@dataclass
class Alert:
    """Alert data structure."""
    id: str
    agent_id: str
    title: str
    description: str
    severity: AlertSeverity
    source: AlertSource
    metric_type: Optional[str]
    threshold_value: Optional[float]
    actual_value: Optional[float]
    status: AlertStatus = field(default=AlertStatus.OPEN)
    created_at: datetime = field(default_factory=datetime.utcnow)
    acknowledged_at: Optional[datetime] = None
    resolved_at: Optional[datetime] = None
    acknowledged_by: Optional[str] = None
    resolution_notes: Optional[str] = None
    related_metrics: Dict[str, Any] = field(default_factory=dict)
    recommended_actions: List[str] = field(default_factory=list)


class AlertManager:
    """
    Alert Manager for generating, tracking, and managing alerts
    from various sources including thresholds, ML, and anomaly detection.
    """
    
    def __init__(self):
        self.active_alerts: Dict[str, Alert] = {}
        self.alert_history: List[Alert] = []
        self.suppression_rules: List[Dict] = []
        self.notification_handlers: List[callable] = []
    
    def generate_alert(self, agent_id: str, title: str, description: str,
                      severity: AlertSeverity, source: AlertSource,
                      metric_type: Optional[str] = None,
                      threshold_value: Optional[float] = None,
                      actual_value: Optional[float] = None,
                      recommended_actions: Optional[List[str]] = None,
                      related_metrics: Optional[Dict[str, Any]] = None) -> Alert:
        """
        Generate a new alert.
        
        Args:
            agent_id: Agent that triggered the alert
            title: Alert title
            description: Alert description
            severity: Alert severity level
            source: Source of the alert
            metric_type: Related metric type (optional)
            threshold_value: Threshold that was exceeded (optional)
            actual_value: Actual value that triggered alert (optional)
            recommended_actions: List of recommended actions
            related_metrics: Additional related metrics
            
        Returns:
            Generated Alert object
        """
        # Check for duplicate alerts (same agent, title, within last hour)
        duplicate = self._check_duplicate(agent_id, title)
        if duplicate:
            logger.info(f"Duplicate alert suppressed: {title} for {agent_id}")
            return duplicate
        
        # Check suppression rules
        if self._is_suppressed(agent_id, severity, source):
            logger.info(f"Alert suppressed by rule: {title} for {agent_id}")
            return None
        
        # Create alert
        alert = Alert(
            id=str(uuid.uuid4()),
            agent_id=agent_id,
            title=title,
            description=description,
            severity=severity,
            source=source,
            metric_type=metric_type,
            threshold_value=threshold_value,
            actual_value=actual_value,
            recommended_actions=recommended_actions or [],
            related_metrics=related_metrics or {}
        )
        
        # Store alert
        self.active_alerts[alert.id] = alert
        self.alert_history.append(alert)
        
        # Notify
        self._notify_alert_generated(alert)
        
        logger.warning(f"Alert generated: [{severity.value}] {title} for {agent_id}")
        
        return alert
    
    def generate_threshold_alert(self, agent_id: str, metric_type: str,
                                threshold_value: float, actual_value: float,
                                severity: AlertSeverity = AlertSeverity.HIGH) -> Alert:
        """Generate a threshold-based alert."""
        return self.generate_alert(
            agent_id=agent_id,
            title=f"{metric_type.replace('_', ' ').title()} Threshold Exceeded",
            description=f"{metric_type} value ({actual_value:.2f}) exceeded threshold ({threshold_value:.2f})",
            severity=severity,
            source=AlertSource.THRESHOLD,
            metric_type=metric_type,
            threshold_value=threshold_value,
            actual_value=actual_value,
            recommended_actions=self._get_threshold_actions(metric_type)
        )
    
    def generate_anomaly_alert(self, agent_id: str, anomaly_type: str,
                              anomaly_score: float, details: Dict[str, Any]) -> Alert:
        """Generate an anomaly detection alert."""
        severity = AlertSeverity.CRITICAL if anomaly_score > 0.9 else \
                  AlertSeverity.HIGH if anomaly_score > 0.75 else AlertSeverity.MEDIUM
        
        return self.generate_alert(
            agent_id=agent_id,
            title=f"Anomaly Detected: {anomaly_type}",
            description=f"Statistical anomaly detected with score {anomaly_score:.2f}. {details.get('message', '')}",
            severity=severity,
            source=AlertSource.ANOMALY_DETECTION,
            metric_type=details.get('metric_type'),
            related_metrics=details,
            recommended_actions=["Investigate metric patterns", "Check for external factors", "Review recent changes"]
        )
    
    def generate_ml_prediction_alert(self, agent_id: str, prediction: Dict[str, Any]) -> Optional[Alert]:
        """Generate alert based on ML prediction."""
        issues = prediction.get('predicted_issues', [])
        if not issues:
            return None
        
        # Create combined alert for all predicted issues
        severity = AlertSeverity.HIGH if any(i['severity'] == 'high' for i in issues) else AlertSeverity.MEDIUM
        
        issue_descriptions = "\n".join([f"- {i['type']}: {i['description']}" for i in issues])
        
        return self.generate_alert(
            agent_id=agent_id,
            title=f"Predicted Network Issue: {prediction.get('health_status', 'Unknown').title()}",
            description=f"ML model predicts potential issues:\n{issue_descriptions}",
            severity=severity,
            source=AlertSource.ML_PREDICTION,
            related_metrics={
                "predicted_latency": prediction.get('predictions', {}).get('latency_ms'),
                "predicted_packet_loss": prediction.get('predictions', {}).get('packet_loss_pct'),
                "health_score": prediction.get('network_health_score'),
                "confidence": prediction.get('confidence')
            },
            recommended_actions=list(set(sum([i.get('recommended_action', '').split('. ') for i in issues], [])))
        )
    
    def generate_security_alert(self, agent_id: str, detection: Dict[str, Any]) -> Alert:
        """Generate a security-related alert."""
        return self.generate_alert(
            agent_id=agent_id,
            title=f"Security Alert: {detection.get('anomaly_type', 'Unknown').replace('_', ' ').title()}",
            description=f"Security anomaly detected. Type: {detection.get('anomaly_type')}, "
                       f"Severity: {detection.get('severity')}, "
                       f"Attack Probability: {detection.get('attack_probability', 0):.2f}",
            severity=AlertSeverity.CRITICAL if detection.get('severity') == 'critical' else AlertSeverity.HIGH,
            source=AlertSource.SECURITY,
            related_metrics=detection.get('details', {}),
            recommended_actions=detection.get('recommended_actions', [])
        )
    
    def acknowledge_alert(self, alert_id: str, acknowledged_by: str) -> bool:
        """Acknowledge an alert."""
        if alert_id not in self.active_alerts:
            return False
        
        alert = self.active_alerts[alert_id]
        alert.status = AlertStatus.ACKNOWLEDGED
        alert.acknowledged_at = datetime.utcnow()
        alert.acknowledged_by = acknowledged_by
        
        logger.info(f"Alert {alert_id} acknowledged by {acknowledged_by}")
        return True
    
    def resolve_alert(self, alert_id: str, resolution_notes: str = "") -> bool:
        """Resolve an alert."""
        if alert_id not in self.active_alerts:
            return False
        
        alert = self.active_alerts[alert_id]
        alert.status = AlertStatus.RESOLVED
        alert.resolved_at = datetime.utcnow()
        alert.resolution_notes = resolution_notes
        
        # Move from active to history only
        del self.active_alerts[alert_id]
        
        logger.info(f"Alert {alert_id} resolved: {resolution_notes}")
        return True
    
    def get_active_alerts(self, agent_id: Optional[str] = None,
                         severity: Optional[AlertSeverity] = None,
                         source: Optional[AlertSource] = None) -> List[Alert]:
        """Get active alerts with optional filtering."""
        alerts = list(self.active_alerts.values())
        
        if agent_id:
            alerts = [a for a in alerts if a.agent_id == agent_id]
        if severity:
            alerts = [a for a in alerts if a.severity == severity]
        if source:
            alerts = [a for a in alerts if a.source == source]
        
        # Sort by severity (critical first) then by creation time
        severity_order = {AlertSeverity.CRITICAL: 0, AlertSeverity.HIGH: 1, 
                         AlertSeverity.MEDIUM: 2, AlertSeverity.LOW: 3, AlertSeverity.INFO: 4}
        alerts.sort(key=lambda a: (severity_order.get(a.severity, 5), a.created_at))
        
        return alerts
    
    def get_alert_summary(self) -> Dict[str, Any]:
        """Get summary of current alert state."""
        active = self.get_active_alerts()
        
        by_severity = {sev.value: 0 for sev in AlertSeverity}
        by_source = {src.value: 0 for src in AlertSource}
        
        for alert in active:
            by_severity[alert.severity.value] += 1
            by_source[alert.source.value] += 1
        
        # Time-based stats
        now = datetime.utcnow()
        last_24h = [a for a in self.alert_history if a.created_at > now - timedelta(hours=24)]
        
        return {
            "active_alerts": len(active),
            "total_24h": len(last_24h),
            "by_severity": by_severity,
            "by_source": by_source,
            "critical_unacknowledged": len([a for a in active if a.severity == AlertSeverity.CRITICAL and a.status == AlertStatus.OPEN]),
            "high_unacknowledged": len([a for a in active if a.severity == AlertSeverity.HIGH and a.status == AlertStatus.OPEN]),
            "last_updated": now.isoformat()
        }
    
    def add_suppression_rule(self, agent_pattern: Optional[str] = None,
                           severity: Optional[AlertSeverity] = None,
                           source: Optional[AlertSource] = None,
                           duration_minutes: int = 60,
                           reason: str = "") -> None:
        """Add a suppression rule."""
        rule = {
            "id": str(uuid.uuid4()),
            "agent_pattern": agent_pattern,
            "severity": severity.value if severity else None,
            "source": source.value if source else None,
            "created_at": datetime.utcnow(),
            "expires_at": datetime.utcnow() + timedelta(minutes=duration_minutes),
            "reason": reason
        }
        self.suppression_rules.append(rule)
        logger.info(f"Added suppression rule: {reason}")
    
    def _check_duplicate(self, agent_id: str, title: str, window_minutes: int = 60) -> Optional[Alert]:
        """Check for duplicate alert within time window."""
        cutoff = datetime.utcnow() - timedelta(minutes=window_minutes)
        
        for alert in self.active_alerts.values():
            if alert.agent_id == agent_id and alert.title == title and alert.created_at > cutoff:
                return alert
        
        return None
    
    def _is_suppressed(self, agent_id: str, severity: AlertSeverity, source: AlertSource) -> bool:
        """Check if alert should be suppressed."""
        now = datetime.utcnow()
        
        for rule in self.suppression_rules:
            if rule["expires_at"] < now:
                continue
            
            # Check if rule applies
            if rule["agent_pattern"] and rule["agent_pattern"] not in agent_id:
                continue
            if rule["severity"] and rule["severity"] != severity.value:
                continue
            if rule["source"] and rule["source"] != source.value:
                continue
            
            return True
        
        return False
    
    def _notify_alert_generated(self, alert: Alert) -> None:
        """Notify all registered handlers of new alert."""
        for handler in self.notification_handlers:
            try:
                handler(alert)
            except Exception as e:
                logger.error(f"Notification handler error: {e}")
    
    def register_notification_handler(self, handler: callable) -> None:
        """Register a notification handler."""
        self.notification_handlers.append(handler)
    
    def _get_threshold_actions(self, metric_type: str) -> List[str]:
        """Get recommended actions for threshold alerts."""
        actions_map = {
            "latency": ["Check network path", "Investigate routing", "Check for congestion"],
            "packet_loss": ["Check physical connections", "Verify MTU settings", "Check for buffer overflow"],
            "cpu_usage": ["Identify high CPU processes", "Consider load balancing", "Optimize resource usage"],
            "ram_usage": ["Check memory leaks", "Consider upgrade", "Optimize memory usage"],
            "jitter": ["Enable QoS", "Check buffer sizes", "Verify circuit stability"],
        }
        return actions_map.get(metric_type, ["Investigate metric", "Check related metrics"])
    
    def to_dict(self, alert: Alert) -> Dict[str, Any]:
        """Convert alert to dictionary."""
        return {
            "id": alert.id,
            "agent_id": alert.agent_id,
            "title": alert.title,
            "description": alert.description,
            "severity": alert.severity.value,
            "source": alert.source.value,
            "metric_type": alert.metric_type,
            "threshold_value": alert.threshold_value,
            "actual_value": alert.actual_value,
            "status": alert.status.value,
            "created_at": alert.created_at.isoformat() if alert.created_at else None,
            "acknowledged_at": alert.acknowledged_at.isoformat() if alert.acknowledged_at else None,
            "resolved_at": alert.resolved_at.isoformat() if alert.resolved_at else None,
            "acknowledged_by": alert.acknowledged_by,
            "resolution_notes": alert.resolution_notes,
            "related_metrics": alert.related_metrics,
            "recommended_actions": alert.recommended_actions
        }


# Singleton instance
_alert_manager = None

def get_alert_manager() -> AlertManager:
    """Get or create alert manager singleton."""
    global _alert_manager
    if _alert_manager is None:
        _alert_manager = AlertManager()
    return _alert_manager
