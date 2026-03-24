"""Anomaly detection rules and thresholds."""
from typing import Dict, Any, List, Optional, Callable
from dataclasses import dataclass
from enum import Enum
import logging

logger = logging.getLogger(__name__)


class Severity(Enum):
    """Alert severity levels."""
    INFO = "info"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class AnomalyType(Enum):
    """Types of anomalies."""
    THRESHOLD_EXCEEDED = "threshold_exceeded"
    Z_SCORE_ANOMALY = "z_score_anomaly"
    SPIKE_DETECTED = "spike_detected"
    TREND_CHANGE = "trend_change"
    PATTERN_DEVIATION = "pattern_deviation"


@dataclass
class AnomalyRule:
    """Rule for detecting anomalies."""
    metric_name: str
    anomaly_type: AnomalyType
    severity: Severity
    threshold: float
    message_template: str
    condition: str  # 'gt', 'lt', 'eq', 'change_pct'
    duration_seconds: Optional[int] = None  # How long condition must persist


@dataclass
class AnomalyResult:
    """Result of anomaly detection."""
    is_anomaly: bool
    anomaly_type: Optional[AnomalyType]
    severity: Optional[Severity]
    message: Optional[str]
    metric_value: float
    threshold_value: float
    confidence: float  # 0-1


class AnomalyRulesEngine:
    """Engine for evaluating anomaly detection rules."""
    
    # Default rules for QoS metrics
    DEFAULT_RULES: List[AnomalyRule] = [
        # Latency rules
        AnomalyRule(
            metric_name="latency",
            anomaly_type=AnomalyType.THRESHOLD_EXCEEDED,
            severity=Severity.MEDIUM,
            threshold=100.0,
            message_template="Latency exceeded warning threshold: {value}ms > {threshold}ms",
            condition="gt"
        ),
        AnomalyRule(
            metric_name="latency",
            anomaly_type=AnomalyType.THRESHOLD_EXCEEDED,
            severity=Severity.CRITICAL,
            threshold=200.0,
            message_template="CRITICAL: Latency exceeded critical threshold: {value}ms > {threshold}ms",
            condition="gt"
        ),
        
        # Packet loss rules
        AnomalyRule(
            metric_name="packet_loss",
            anomaly_type=AnomalyType.THRESHOLD_EXCEEDED,
            severity=Severity.MEDIUM,
            threshold=2.0,
            message_template="Packet loss exceeded warning threshold: {value}% > {threshold}%",
            condition="gt"
        ),
        AnomalyRule(
            metric_name="packet_loss",
            anomaly_type=AnomalyType.THRESHOLD_EXCEEDED,
            severity=Severity.CRITICAL,
            threshold=5.0,
            message_template="CRITICAL: Packet loss exceeded critical threshold: {value}% > {threshold}%",
            condition="gt"
        ),
        
        # CPU usage rules
        AnomalyRule(
            metric_name="cpu_usage",
            anomaly_type=AnomalyType.THRESHOLD_EXCEEDED,
            severity=Severity.MEDIUM,
            threshold=80.0,
            message_template="CPU usage exceeded warning threshold: {value}% > {threshold}%",
            condition="gt"
        ),
        AnomalyRule(
            metric_name="cpu_usage",
            anomaly_type=AnomalyType.THRESHOLD_EXCEEDED,
            severity=Severity.CRITICAL,
            threshold=95.0,
            message_template="CRITICAL: CPU usage exceeded critical threshold: {value}% > {threshold}%",
            condition="gt"
        ),
        
        # RAM usage rules
        AnomalyRule(
            metric_name="ram_usage",
            anomaly_type=AnomalyType.THRESHOLD_EXCEEDED,
            severity=Severity.MEDIUM,
            threshold=85.0,
            message_template="RAM usage exceeded warning threshold: {value}% > {threshold}%",
            condition="gt"
        ),
        AnomalyRule(
            metric_name="ram_usage",
            anomaly_type=AnomalyType.THRESHOLD_EXCEEDED,
            severity=Severity.CRITICAL,
            threshold=95.0,
            message_template="CRITICAL: RAM usage exceeded critical threshold: {value}% > {threshold}%",
            condition="gt"
        ),
        
        # Jitter rules
        AnomalyRule(
            metric_name="jitter",
            anomaly_type=AnomalyType.THRESHOLD_EXCEEDED,
            severity=Severity.MEDIUM,
            threshold=10.0,
            message_template="Jitter exceeded warning threshold: {value}ms > {threshold}ms",
            condition="gt"
        ),
        AnomalyRule(
            metric_name="jitter",
            anomaly_type=AnomalyType.THRESHOLD_EXCEEDED,
            severity=Severity.CRITICAL,
            threshold=20.0,
            message_template="CRITICAL: Jitter exceeded critical threshold: {value}ms > {threshold}ms",
            condition="gt"
        ),
        
        # Throughput rules (low throughput)
        AnomalyRule(
            metric_name="throughput",
            anomaly_type=AnomalyType.THRESHOLD_EXCEEDED,
            severity=Severity.MEDIUM,
            threshold=10.0,
            message_template="Throughput dropped below warning threshold: {value}Mbps < {threshold}Mbps",
            condition="lt"
        ),
        
        # Active connections (too many)
        AnomalyRule(
            metric_name="active_connections",
            anomaly_type=AnomalyType.THRESHOLD_EXCEEDED,
            severity=Severity.MEDIUM,
            threshold=1000,
            message_template="Active connections exceeded warning threshold: {value} > {threshold}",
            condition="gt"
        ),
    ]
    
    def __init__(self, custom_rules: Optional[List[AnomalyRule]] = None):
        """Initialize with default or custom rules."""
        self.rules = custom_rules or self.DEFAULT_RULES
        self.persistent_conditions: Dict[str, Dict[str, Any]] = {}
    
    def evaluate_metric(self, metric_name: str, value: float, 
                        additional_data: Optional[Dict[str, Any]] = None) -> List[AnomalyResult]:
        """Evaluate all rules for a metric."""
        results = []
        additional_data = additional_data or {}
        
        for rule in self.rules:
            if rule.metric_name != metric_name:
                continue
            
            result = self._evaluate_rule(rule, value, additional_data)
            if result.is_anomaly:
                results.append(result)
        
        return results
    
    def _evaluate_rule(self, rule: AnomalyRule, value: float, 
                       additional_data: Dict[str, Any]) -> AnomalyResult:
        """Evaluate a single rule."""
        condition_met = False
        
        if rule.condition == "gt":
            condition_met = value > rule.threshold
        elif rule.condition == "lt":
            condition_met = value < rule.threshold
        elif rule.condition == "eq":
            condition_met = value == rule.threshold
        elif rule.condition == "change_pct":
            prev_value = additional_data.get("previous_value")
            if prev_value and prev_value != 0:
                change_pct = abs((value - prev_value) / prev_value) * 100
                condition_met = change_pct > rule.threshold
        
        if not condition_met:
            return AnomalyResult(
                is_anomaly=False,
                anomaly_type=None,
                severity=None,
                message=None,
                metric_value=value,
                threshold_value=rule.threshold,
                confidence=0.0
            )
        
        # Format message
        message = rule.message_template.format(
            value=f"{value:.2f}",
            threshold=f"{rule.threshold:.2f}"
        )
        
        # Calculate confidence based on how much threshold was exceeded
        if rule.condition in ["gt", "lt"]:
            if rule.condition == "gt":
                confidence = min(1.0, (value - rule.threshold) / rule.threshold) if rule.threshold > 0 else 0.5
            else:
                confidence = min(1.0, (rule.threshold - value) / rule.threshold) if rule.threshold > 0 else 0.5
        else:
            confidence = 0.7
        
        return AnomalyResult(
            is_anomaly=True,
            anomaly_type=rule.anomaly_type,
            severity=rule.severity,
            message=message,
            metric_value=value,
            threshold_value=rule.threshold,
            confidence=round(confidence, 2)
        )
    
    def add_custom_rule(self, rule: AnomalyRule) -> None:
        """Add a custom rule."""
        self.rules.append(rule)
        logger.info(f"Added custom rule for {rule.metric_name}: {rule.anomaly_type.value}")
    
    def remove_rules_for_metric(self, metric_name: str) -> None:
        """Remove all rules for a specific metric."""
        self.rules = [r for r in self.rules if r.metric_name != metric_name]
        logger.info(f"Removed all rules for metric: {metric_name}")
    
    def get_rules_summary(self) -> Dict[str, List[str]]:
        """Get summary of all rules."""
        summary = {}
        for rule in self.rules:
            if rule.metric_name not in summary:
                summary[rule.metric_name] = []
            summary[rule.metric_name].append(f"{rule.anomaly_type.value} ({rule.severity.value}): {rule.condition} {rule.threshold}")
        return summary


class PatternBasedAnomalyDetector:
    """Detect anomalies based on patterns in time series."""
    
    def __init__(self, window_size: int = 10):
        self.window_size = window_size
        self.history: Dict[str, List[float]] = {}
    
    def add_value(self, metric_name: str, value: float) -> Optional[AnomalyResult]:
        """Add value and detect pattern-based anomalies."""
        if metric_name not in self.history:
            self.history[metric_name] = []
        
        self.history[metric_name].append(value)
        
        # Keep only recent values
        if len(self.history[metric_name]) > self.window_size:
            self.history[metric_name].pop(0)
        
        # Need enough data
        if len(self.history[metric_name]) < 5:
            return None
        
        return self._check_patterns(metric_name)
    
    def _check_patterns(self, metric_name: str) -> Optional[AnomalyResult]:
        """Check for anomalous patterns."""
        values = self.history[metric_name]
        
        # Pattern 1: Sudden drop
        if len(values) >= 3:
            recent_drop = (values[-2] - values[-1]) / values[-2] if values[-2] != 0 else 0
            if recent_drop > 0.5:  # 50% drop
                return AnomalyResult(
                    is_anomaly=True,
                    anomaly_type=AnomalyType.PATTERN_DEVIATION,
                    severity=Severity.MEDIUM,
                    message=f"Sudden drop detected in {metric_name}: {recent_drop*100:.1f}% decrease",
                    metric_value=values[-1],
                    threshold_value=values[-2],
                    confidence=0.8
                )
        
        # Pattern 2: Consistent increase (possible runaway)
        if len(values) >= 5:
            increasing = all(values[i] < values[i+1] for i in range(-5, -1))
            if increasing:
                total_increase = (values[-1] - values[-5]) / values[-5] if values[-5] != 0 else 0
                if total_increase > 0.3:  # 30% increase over 5 samples
                    return AnomalyResult(
                        is_anomaly=True,
                        anomaly_type=AnomalyType.TREND_CHANGE,
                        severity=Severity.MEDIUM,
                        message=f"Sustained increase detected in {metric_name}: {total_increase*100:.1f}% over 5 samples",
                        metric_value=values[-1],
                        threshold_value=values[-5],
                        confidence=0.75
                    )
        
        return None
