"""Alert Engine - Centralized alert generation and management."""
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
    INFO = "info"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class AlertSource(Enum):
    """Source of the alert."""
    STATISTICAL_ANALYSIS = "statistical_analysis"
    ML_PREDICTION = "ml_prediction"
    ANOMALY_DETECTION = "anomaly_detection"
    THRESHOLD = "threshold"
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
    metric_type: Optional[str] = None
    threshold_value: Optional[float] = None
    actual_value: Optional[float] = None
    status: str = "open"  # open, acknowledged, resolved
    created_at: datetime = field(default_factory=datetime.utcnow)
    acknowledged_at: Optional[datetime] = None
    resolved_at: Optional[datetime] = None
    acknowledged_by: Optional[str] = None
    resolution_notes: Optional[str] = None
    related_metrics: Dict[str, Any] = field(default_factory=dict)
    recommended_actions: List[str] = field(default_factory=list)


class AlertEngine:
    """
    Centralized Alert Engine for generating alerts from various sources.
    Handles alert generation, storage, and notification triggers.
    """
    
    def __init__(self):
        self.active_alerts: Dict[str, Alert] = {}
        self.alert_history: List[Alert] = []
        self.suppression_rules: List[Dict] = []
        self.notification_handlers: List[callable] = []
        self._alert_counter = 0
    
    def generate_from_statistical_analysis(self, agent_id: str, 
                                          analysis_results: Dict[str, Any]) -> List[Alert]:
        """Generate alerts from statistical analysis results."""
        alerts = []
        
        # Check for anomalies
        if analysis_results.get('is_anomaly'):
            alert = self._create_alert(
                agent_id=agent_id,
                title=f"Statistical Anomaly: {analysis_results.get('metric', 'Unknown')}",
                description=f"Anomaly detected with z-score: {analysis_results.get('z_score', 'N/A')}",
                severity=AlertSeverity.MEDIUM if analysis_results.get('z_score', 0) < 4 else AlertSeverity.CRITICAL,
                source=AlertSource.STATISTICAL_ANALYSIS,
                metric_type=analysis_results.get('metric'),
                actual_value=analysis_results.get('value'),
                related_metrics=analysis_results,
                recommended_actions=[
                    "Review metric trends",
                    "Check for external factors",
                    "Investigate root cause"
                ]
            )
            alerts.append(alert)
        
        # Check for spikes
        if analysis_results.get('is_spike'):
            spike_ratio = analysis_results.get('spike_ratio', 0)
            alert = self._create_alert(
                agent_id=agent_id,
                title=f"Metric Spike: {analysis_results.get('metric', 'Unknown')}",
                description=f"Sudden spike detected (ratio: {spike_ratio:.2f}x normal)",
                severity=AlertSeverity.CRITICAL if spike_ratio > 5 else AlertSeverity.MEDIUM,
                source=AlertSource.STATISTICAL_ANALYSIS,
                metric_type=analysis_results.get('metric'),
                actual_value=analysis_results.get('value'),
                related_metrics=analysis_results,
                recommended_actions=[
                    "Identify traffic source",
                    "Apply rate limiting if needed",
                    "Monitor for sustained elevation"
                ]
            )
            alerts.append(alert)
        
        # Check threshold violations from analysis
        threshold_alerts = analysis_results.get('alerts', [])
        for threshold_alert in threshold_alerts:
            alert = self._create_alert(
                agent_id=agent_id,
                title=threshold_alert.get('message', 'Threshold Exceeded'),
                description=f"Threshold violation for {threshold_alert.get('type', 'unknown')}",
                severity=AlertSeverity(threshold_alert.get('severity', 'medium')),
                source=AlertSource.THRESHOLD,
                metric_type=analysis_results.get('metric'),
                threshold_value=threshold_alert.get('threshold'),
                actual_value=threshold_alert.get('actual_value'),
                recommended_actions=["Investigate metric", "Check related systems"]
            )
            alerts.append(alert)
        
        return alerts
    
    def generate_from_ml_prediction(self, agent_id: str, 
                                   prediction: Dict[str, Any]) -> List[Alert]:
        """Generate alerts from ML prediction results."""
        alerts = []
        
        predicted_issues = prediction.get('predicted_issues', [])
        health_score = prediction.get('network_health_score', 100)
        
        for issue in predicted_issues:
            issue_type = issue.get('type', '')
            severity_str = issue.get('severity', 'medium')
            
            # Map severity
            if severity_str == 'high':
                severity = AlertSeverity.CRITICAL
            elif severity_str == 'medium':
                severity = AlertSeverity.MEDIUM
            else:
                severity = AlertSeverity.INFO
            
            alert = self._create_alert(
                agent_id=agent_id,
                title=f"Predicted Issue: {issue_type.replace('_', ' ').title()}",
                description=issue.get('description', 'ML model predicts network issue'),
                severity=severity,
                source=AlertSource.ML_PREDICTION,
                related_metrics={
                    'predicted_latency': prediction.get('predictions', {}).get('latency_ms'),
                    'predicted_packet_loss': prediction.get('predictions', {}).get('packet_loss_pct'),
                    'health_score': health_score,
                    'confidence': prediction.get('confidence')
                },
                recommended_actions=[issue.get('recommended_action', 'Monitor closely')]
            )
            alerts.append(alert)
        
        # Alert on poor health score
        if health_score < 30:
            alert = self._create_alert(
                agent_id=agent_id,
                title="Critical: Poor Network Health Predicted",
                description=f"ML predicts critical network health score: {health_score}",
                severity=AlertSeverity.CRITICAL,
                source=AlertSource.ML_PREDICTION,
                related_metrics={'health_score': health_score},
                recommended_actions=[
                    "Immediate investigation required",
                    "Consider traffic rerouting",
                    "Prepare capacity augmentation"
                ]
            )
            alerts.append(alert)
        elif health_score < 50:
            alert = self._create_alert(
                agent_id=agent_id,
                title="Warning: Degraded Network Health Predicted",
                description=f"ML predicts degraded network health score: {health_score}",
                severity=AlertSeverity.MEDIUM,
                source=AlertSource.ML_PREDICTION,
                related_metrics={'health_score': health_score},
                recommended_actions=[
                    "Monitor closely",
                    "Review capacity planning"
                ]
            )
            alerts.append(alert)
        
        return alerts
    
    def generate_from_anomaly_detection(self, agent_id: str, 
                                       detection: Dict[str, Any]) -> List[Alert]:
        """Generate alerts from anomaly detection results."""
        alerts = []
        
        if not detection.get('is_anomaly', False):
            return alerts
        
        anomaly_type = detection.get('anomaly_type', 'unknown')
        severity_str = detection.get('severity', 'low')
        attack_probability = detection.get('attack_probability', 0)
        
        # Map severity
        severity_map = {
            'critical': AlertSeverity.CRITICAL,
            'high': AlertSeverity.CRITICAL,
            'medium': AlertSeverity.MEDIUM,
            'low': AlertSeverity.INFO,
            'info': AlertSeverity.INFO
        }
        severity = severity_map.get(severity_str, AlertSeverity.MEDIUM)
        
        # Create main anomaly alert
        alert = self._create_alert(
            agent_id=agent_id,
            title=f"Anomaly Detected: {anomaly_type.replace('_', ' ').title()}",
            description=f"{detection.get('description', 'Network anomaly detected')}. "
                       f"Attack probability: {attack_probability:.1%}",
            severity=severity,
            source=AlertSource.ANOMALY_DETECTION,
            related_metrics={
                'anomaly_score': detection.get('anomaly_score'),
                'attack_probability': attack_probability,
                'details': detection.get('details', {})
            },
            recommended_actions=detection.get('recommended_actions', [
                "Investigate traffic patterns",
                "Check security logs"
            ])
        )
        alerts.append(alert)
        
        # Additional critical alert for high attack probability
        if attack_probability > 0.8:
            critical_alert = self._create_alert(
                agent_id=agent_id,
                title="CRITICAL: High Attack Probability",
                description=f"Attack probability is {attack_probability:.1%}. Immediate action required.",
                severity=AlertSeverity.CRITICAL,
                source=AlertSource.ANOMALY_DETECTION,
                related_metrics={'attack_probability': attack_probability},
                recommended_actions=[
                    "Activate DDoS protection",
                    "Contact security team",
                    "Enable emergency rate limiting"
                ]
            )
            alerts.append(critical_alert)
        
        return alerts
    
    def generate_system_alert(self, title: str, description: str, 
                             severity: AlertSeverity = AlertSeverity.INFO) -> Alert:
        """Generate system-level alert."""
        return self._create_alert(
            agent_id="system",
            title=title,
            description=description,
            severity=severity,
            source=AlertSource.SYSTEM,
            recommended_actions=["Check system logs"]
        )
    
    def _create_alert(self, **kwargs) -> Alert:
        """Create and store alert with auto-generated ID."""
        self._alert_counter += 1
        alert_id = f"ALT_{kwargs['agent_id']}_{self._alert_counter}_{datetime.utcnow().strftime('%Y%m%d%H%M%S')}"
        
        # Check for duplicates
        if self._is_duplicate(kwargs['agent_id'], kwargs['title']):
            logger.info(f"Duplicate alert suppressed: {kwargs['title']}")
            return None
        
        # Check suppression rules
        if self._is_suppressed(kwargs['agent_id'], kwargs['severity'], kwargs['source']):
            logger.info(f"Alert suppressed by rule: {kwargs['title']}")
            return None
        
        alert = Alert(
            id=alert_id,
            agent_id=kwargs.get('agent_id', 'unknown'),
            title=kwargs.get('title', 'Alert'),
            description=kwargs.get('description', ''),
            severity=kwargs.get('severity', AlertSeverity.INFO),
            source=kwargs.get('source', AlertSource.SYSTEM),
            metric_type=kwargs.get('metric_type'),
            threshold_value=kwargs.get('threshold_value'),
            actual_value=kwargs.get('actual_value'),
            related_metrics=kwargs.get('related_metrics', {}),
            recommended_actions=kwargs.get('recommended_actions', [])
        )
        
        # Store alert
        self.active_alerts[alert.id] = alert
        self.alert_history.append(alert)
        
        # Trigger notifications
        self._trigger_notifications(alert)
        
        logger.warning(f"Alert generated: [{alert.severity.value}] {alert.title} for {alert.agent_id}")
        
        return alert
    
    def _is_duplicate(self, agent_id: str, title: str, window_minutes: int = 60) -> bool:
        """Check for duplicate alert within time window."""
        cutoff = datetime.utcnow() - timedelta(minutes=window_minutes)
        
        for alert in self.active_alerts.values():
            if alert.agent_id == agent_id and alert.title == title and alert.created_at > cutoff:
                return True
        
        return False
    
    def _is_suppressed(self, agent_id: str, severity: AlertSeverity, source: AlertSource) -> bool:
        """Check if alert should be suppressed."""
        now = datetime.utcnow()
        
        for rule in self.suppression_rules:
            if rule.get('expires_at', now) < now:
                continue
            
            # Check agent pattern
            agent_pattern = rule.get('agent_pattern')
            if agent_pattern and agent_pattern not in agent_id:
                continue
            
            # Check severity
            rule_severity = rule.get('severity')
            if rule_severity and rule_severity != severity.value:
                continue
            
            # Check source
            rule_source = rule.get('source')
            if rule_source and rule_source != source.value:
                continue
            
            return True
        
        return False
    
    def _trigger_notifications(self, alert: Alert) -> None:
        """Trigger all registered notification handlers."""
        for handler in self.notification_handlers:
            try:
                handler(alert)
            except Exception as e:
                logger.error(f"Notification handler error: {e}")
    
    def acknowledge_alert(self, alert_id: str, acknowledged_by: str) -> bool:
        """Acknowledge an alert."""
        if alert_id not in self.active_alerts:
            return False
        
        alert = self.active_alerts[alert_id]
        alert.status = "acknowledged"
        alert.acknowledged_at = datetime.utcnow()
        alert.acknowledged_by = acknowledged_by
        
        logger.info(f"Alert {alert_id} acknowledged by {acknowledged_by}")
        return True
    
    def resolve_alert(self, alert_id: str, resolution_notes: str = "") -> bool:
        """Resolve an alert."""
        if alert_id not in self.active_alerts:
            return False
        
        alert = self.active_alerts[alert_id]
        alert.status = "resolved"
        alert.resolved_at = datetime.utcnow()
        alert.resolution_notes = resolution_notes
        
        # Move from active to history only
        del self.active_alerts[alert_id]
        
        logger.info(f"Alert {alert_id} resolved: {resolution_notes}")
        return True
    
    def get_active_alerts(self, agent_id: Optional[str] = None,
                         severity: Optional[AlertSeverity] = None) -> List[Alert]:
        """Get active alerts with optional filtering."""
        alerts = list(self.active_alerts.values())
        
        if agent_id:
            alerts = [a for a in alerts if a.agent_id == agent_id]
        if severity:
            alerts = [a for a in alerts if a.severity == severity]
        
        # Sort by severity (critical first) then by creation time
        severity_order = {AlertSeverity.CRITICAL: 0, AlertSeverity.MEDIUM: 1, AlertSeverity.INFO: 2}
        alerts.sort(key=lambda a: (severity_order.get(a.severity, 3), a.created_at))
        
        return alerts
    
    def get_alert_summary(self) -> Dict[str, Any]:
        """Get summary of current alert state."""
        active = self.get_active_alerts()
        
        by_severity = {sev.value: 0 for sev in AlertSeverity}
        by_source = {src.value: 0 for src in AlertSource}
        
        for alert in active:
            by_severity[alert.severity.value] += 1
            by_source[alert.source.value] += 1
        
        return {
            "total_active": len(active),
            "by_severity": by_severity,
            "by_source": by_source,
            "critical_unacknowledged": len([a for a in active if a.severity == AlertSeverity.CRITICAL and a.status == "open"]),
            "last_updated": datetime.utcnow().isoformat()
        }
    
    def register_notification_handler(self, handler: callable) -> None:
        """Register a notification handler."""
        self.notification_handlers.append(handler)
        logger.info(f"Registered notification handler: {handler.__name__}")
    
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
            "status": alert.status,
            "created_at": alert.created_at.isoformat() if alert.created_at else None,
            "acknowledged_at": alert.acknowledged_at.isoformat() if alert.acknowledged_at else None,
            "resolved_at": alert.resolved_at.isoformat() if alert.resolved_at else None,
            "acknowledged_by": alert.acknowledged_by,
            "resolution_notes": alert.resolution_notes,
            "related_metrics": alert.related_metrics,
            "recommended_actions": alert.recommended_actions
        }


# Singleton instance
_alert_engine = None

def get_alert_engine() -> AlertEngine:
    """Get or create alert engine singleton."""
    global _alert_engine
    if _alert_engine is None:
        _alert_engine = AlertEngine()
    return _alert_engine
