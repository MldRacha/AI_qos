"""Statistical analysis engine for real-time metric processing."""
import numpy as np
from collections import deque
from typing import Dict, List, Any, Optional, Tuple
from datetime import datetime, timedelta
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class MovingAverageCalculator:
    """Calculate moving averages for metrics."""
    
    def __init__(self, window_size: int = 10):
        self.window_size = window_size
        self.buffers: Dict[str, deque] = {}
    
    def add_value(self, metric_name: str, value: float) -> Optional[float]:
        """Add value and return moving average."""
        if metric_name not in self.buffers:
            self.buffers[metric_name] = deque(maxlen=self.window_size)
        
        if value is not None:
            self.buffers[metric_name].append(value)
        
        if len(self.buffers[metric_name]) > 0:
            return sum(self.buffers[metric_name]) / len(self.buffers[metric_name])
        return None
    
    def get_average(self, metric_name: str) -> Optional[float]:
        """Get current moving average for a metric."""
        if metric_name in self.buffers and len(self.buffers[metric_name]) > 0:
            return sum(self.buffers[metric_name]) / len(self.buffers[metric_name])
        return None
    
    def get_std_dev(self, metric_name: str) -> Optional[float]:
        """Get standard deviation for a metric."""
        if metric_name in self.buffers and len(self.buffers[metric_name]) > 1:
            values = list(self.buffers[metric_name])
            return np.std(values, ddof=1)
        return None


class ZScoreAnomalyDetector:
    """Detect anomalies using Z-score method."""
    
    def __init__(self, threshold: float = 3.0):
        self.threshold = threshold
        self.calculator = MovingAverageCalculator(window_size=20)
    
    def detect(self, metric_name: str, value: float) -> Tuple[bool, Optional[float]]:
        """
        Detect anomaly using Z-score.
        Returns: (is_anomaly, z_score)
        """
        if value is None:
            return False, None
        
        # Add to calculator
        self.calculator.add_value(metric_name, value)
        
        # Get statistics
        mean = self.calculator.get_average(metric_name)
        std_dev = self.calculator.get_std_dev(metric_name)
        
        if mean is None or std_dev is None or std_dev == 0:
            return False, None
        
        # Calculate Z-score
        z_score = (value - mean) / std_dev
        
        is_anomaly = abs(z_score) > self.threshold
        
        if is_anomaly:
            logger.warning(f"Anomaly detected in {metric_name}: z={z_score:.2f}, value={value}")
        
        return is_anomaly, z_score


class SpikeDetector:
    """Detect sudden spikes in metrics."""
    
    def __init__(self, spike_threshold: float = 2.0):
        self.spike_threshold = spike_threshold
        self.previous_values: Dict[str, float] = {}
        self.calculator = MovingAverageCalculator(window_size=10)
    
    def detect_spike(self, metric_name: str, value: float) -> Tuple[bool, Optional[float]]:
        """
        Detect spike by comparing to moving average.
        Returns: (is_spike, spike_ratio)
        """
        if value is None:
            return False, None
        
        # Get moving average before adding new value
        avg = self.calculator.get_average(metric_name)
        
        # Add new value
        self.calculator.add_value(metric_name, value)
        
        if avg is None or avg == 0:
            return False, None
        
        # Calculate spike ratio
        spike_ratio = value / avg
        is_spike = spike_ratio > self.spike_threshold
        
        if is_spike:
            logger.warning(f"Spike detected in {metric_name}: ratio={spike_ratio:.2f}, value={value}")
        
        return is_spike, spike_ratio
    
    def detect_change(self, metric_name: str, value: float, change_threshold: float = 50.0) -> bool:
        """Detect significant change from previous value."""
        if value is None:
            return False
        
        if metric_name in self.previous_values:
            previous = self.previous_values[metric_name]
            if previous != 0:
                change_pct = abs((value - previous) / previous) * 100
                if change_pct > change_threshold:
                    logger.warning(f"Significant change in {metric_name}: {change_pct:.1f}%")
                    return True
        
        self.previous_values[metric_name] = value
        return False


class TrendAnalyzer:
    """Analyze trends using linear regression."""
    
    def __init__(self, window_size: int = 30):
        self.window_size = window_size
        self.data: Dict[str, List[Tuple[float, float]]] = {}  # metric_name -> [(timestamp, value)]
    
    def add_point(self, metric_name: str, timestamp: float, value: float) -> Optional[Dict[str, Any]]:
        """Add data point and analyze trend."""
        if metric_name not in self.data:
            self.data[metric_name] = []
        
        if value is not None:
            self.data[metric_name].append((timestamp, value))
            # Keep only recent data
            if len(self.data[metric_name]) > self.window_size:
                self.data[metric_name].pop(0)
        
        # Need at least 5 points for trend
        if len(self.data[metric_name]) < 5:
            return None
        
        return self._calculate_trend(metric_name)
    
    def _calculate_trend(self, metric_name: str) -> Optional[Dict[str, Any]]:
        """Calculate trend using linear regression."""
        points = self.data[metric_name]
        if len(points) < 5:
            return None
        
        # Extract x (time) and y (values)
        x = np.array([p[0] for p in points])
        y = np.array([p[1] for p in points])
        
        # Normalize x to prevent overflow
        x_normalized = x - x[0]
        
        # Linear regression: y = mx + b
        try:
            coefficients = np.polyfit(x_normalized, y, 1)
            slope = coefficients[0]
            intercept = coefficients[1]
            
            # Calculate R-squared
            y_pred = slope * x_normalized + intercept
            ss_res = np.sum((y - y_pred) ** 2)
            ss_tot = np.sum((y - np.mean(y)) ** 2)
            r_squared = 1 - (ss_res / ss_tot) if ss_tot != 0 else 0
            
            # Determine trend direction
            if slope > 0.001:
                direction = "increasing"
            elif slope < -0.001:
                direction = "decreasing"
            else:
                direction = "stable"
            
            # Predict next value
            next_x = x_normalized[-1] + (x_normalized[-1] - x_normalized[-2] if len(x_normalized) > 1 else 1)
            next_value = slope * next_x + intercept
            
            return {
                "direction": direction,
                "slope": float(slope),
                "r_squared": float(r_squared),
                "confidence": "high" if r_squared > 0.7 else "medium" if r_squared > 0.4 else "low",
                "next_predicted": float(next_value)
            }
        except Exception as e:
            logger.error(f"Error calculating trend for {metric_name}: {e}")
            return None


class StatisticalEngine:
    """Main statistical analysis engine."""
    
    def __init__(self):
        self.moving_avg = MovingAverageCalculator(window_size=10)
        self.anomaly_detector = ZScoreAnomalyDetector(threshold=3.0)
        self.spike_detector = SpikeDetector(spike_threshold=2.0)
        self.trend_analyzer = TrendAnalyzer(window_size=30)
        self.last_analysis: Dict[str, Dict[str, Any]] = {}
    
    def process_metric(self, metric_name: str, value: float, timestamp: float) -> Dict[str, Any]:
        """Process a single metric and return analysis results."""
        if value is None:
            return {"status": "no_data"}
        
        result = {
            "metric": metric_name,
            "value": value,
            "timestamp": timestamp,
            "moving_average": None,
            "z_score": None,
            "is_anomaly": False,
            "is_spike": False,
            "spike_ratio": None,
            "trend": None,
            "alerts": []
        }
        
        # Moving average
        result["moving_average"] = self.moving_avg.add_value(metric_name, value)
        
        # Anomaly detection
        is_anomaly, z_score = self.anomaly_detector.detect(metric_name, value)
        result["is_anomaly"] = is_anomaly
        result["z_score"] = z_score
        
        # Spike detection
        is_spike, spike_ratio = self.spike_detector.detect_spike(metric_name, value)
        result["is_spike"] = is_spike
        result["spike_ratio"] = spike_ratio
        
        # Trend analysis
        result["trend"] = self.trend_analyzer.add_point(metric_name, timestamp, value)
        
        # Generate alerts
        alerts = []
        if is_anomaly:
            alerts.append({
                "type": "anomaly",
                "severity": "medium",
                "message": f"Anomaly detected in {metric_name} (z-score: {z_score:.2f})"
            })
        
        if is_spike:
            alerts.append({
                "type": "spike",
                "severity": "critical" if spike_ratio and spike_ratio > 5 else "medium",
                "message": f"Spike detected in {metric_name} (ratio: {spike_ratio:.2f}x)"
            })
        
        # Check thresholds
        threshold_alerts = self._check_thresholds(metric_name, value)
        alerts.extend(threshold_alerts)
        
        result["alerts"] = alerts
        
        # Store analysis
        self.last_analysis[metric_name] = result
        
        return result
    
    def _check_thresholds(self, metric_name: str, value: float) -> List[Dict[str, Any]]:
        """Check metric against predefined thresholds."""
        alerts = []
        
        thresholds = {
            "latency": [(100, "medium"), (200, "critical")],  # ms
            "packet_loss": [(2, "medium"), (5, "critical")],  # %
            "cpu_usage": [(80, "medium"), (95, "critical")],  # %
            "ram_usage": [(85, "medium"), (95, "critical")],  # %
            "jitter": [(10, "medium"), (20, "critical")],  # ms
        }
        
        if metric_name in thresholds and value is not None:
            for threshold, severity in thresholds[metric_name]:
                if value > threshold:
                    alerts.append({
                        "type": "threshold",
                        "severity": severity,
                        "message": f"{metric_name} exceeded {threshold} ({value:.2f})",
                        "threshold": threshold,
                        "actual_value": value
                    })
                    break  # Only report highest severity
        
        return alerts
    
    def process_metrics_batch(self, metrics: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Process multiple metrics at once."""
        timestamp = metrics.get("timestamp", datetime.utcnow().timestamp())
        
        results = []
        metric_fields = ["latency", "jitter", "packet_loss", "throughput", 
                        "cpu_usage", "ram_usage", "active_connections"]
        
        for field in metric_fields:
            if field in metrics and metrics[field] is not None:
                result = self.process_metric(field, float(metrics[field]), timestamp)
                results.append(result)
        
        return results
    
    def get_summary(self) -> Dict[str, Any]:
        """Get summary of current analysis state."""
        return {
            "metrics_tracked": list(self.last_analysis.keys()),
            "anomalies_detected": sum(1 for r in self.last_analysis.values() if r.get("is_anomaly")),
            "spikes_detected": sum(1 for r in self.last_analysis.values() if r.get("is_spike")),
            "active_alerts": sum(len(r.get("alerts", [])) for r in self.last_analysis.values())
        }
