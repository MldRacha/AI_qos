"""Advanced trend analysis for QoS metrics."""
import numpy as np
from typing import Dict, List, Any, Optional, Tuple
from collections import deque
from datetime import datetime, timedelta
from dataclasses import dataclass
from enum import Enum
import logging

logger = logging.getLogger(__name__)


class TrendDirection(Enum):
    """Trend direction enumeration."""
    INCREASING = "increasing"
    DECREASING = "decreasing"
    STABLE = "stable"
    VOLATILE = "volatile"


@dataclass
class TrendResult:
    """Result of trend analysis."""
    direction: TrendDirection
    slope: float
    intercept: float
    r_squared: float
    confidence: str
    prediction_next: float
    prediction_interval: Tuple[float, float]
    change_rate: float  # percentage change per time unit


class LinearRegressionTrend:
    """Linear regression-based trend analysis."""
    
    def __init__(self, min_points: int = 5, max_points: int = 100):
        self.min_points = min_points
        self.max_points = max_points
        self.data: Dict[str, List[Tuple[float, float]]] = {}  # metric -> [(timestamp, value)]
    
    def add_point(self, metric_name: str, timestamp: float, value: float) -> None:
        """Add a data point."""
        if metric_name not in self.data:
            self.data[metric_name] = []
        
        self.data[metric_name].append((timestamp, value))
        
        # Keep only recent data
        if len(self.data[metric_name]) > self.max_points:
            self.data[metric_name].pop(0)
    
    def analyze(self, metric_name: str) -> Optional[TrendResult]:
        """Analyze trend for a metric."""
        if metric_name not in self.data or len(self.data[metric_name]) < self.min_points:
            return None
        
        points = self.data[metric_name]
        x = np.array([p[0] for p in points])
        y = np.array([p[1] for p in points])
        
        # Normalize timestamps
        x_norm = x - x[0]
        time_span = x[-1] - x[0] if len(x) > 1 else 1
        
        try:
            # Linear regression
            coefficients = np.polyfit(x_norm, y, 1)
            slope = coefficients[0]
            intercept = coefficients[1]
            
            # Calculate predicted values
            y_pred = slope * x_norm + intercept
            
            # R-squared
            ss_res = np.sum((y - y_pred) ** 2)
            ss_tot = np.sum((y - np.mean(y)) ** 2)
            r_squared = 1 - (ss_res / ss_tot) if ss_tot != 0 else 0
            
            # Confidence level
            if r_squared > 0.8:
                confidence = "high"
            elif r_squared > 0.5:
                confidence = "medium"
            else:
                confidence = "low"
            
            # Determine direction
            if r_squared < 0.3:
                direction = TrendDirection.VOLATILE
            elif slope > 0.001:
                direction = TrendDirection.INCREASING
            elif slope < -0.001:
                direction = TrendDirection.DECREASING
            else:
                direction = TrendDirection.STABLE
            
            # Predict next value
            next_x = x_norm[-1] + np.mean(np.diff(x_norm)) if len(x_norm) > 1 else 1
            next_value = slope * next_x + intercept
            
            # Prediction interval (simple 95% confidence)
            residuals = y - y_pred
            mse = np.mean(residuals ** 2)
            std_error = np.sqrt(mse)
            interval = (next_value - 1.96 * std_error, next_value + 1.96 * std_error)
            
            # Change rate (% per time unit)
            if time_span > 0 and len(y) > 0 and y[0] != 0:
                change_rate = (slope * time_span / y[0]) * 100
            else:
                change_rate = 0
            
            return TrendResult(
                direction=direction,
                slope=float(slope),
                intercept=float(intercept),
                r_squared=float(r_squared),
                confidence=confidence,
                prediction_next=float(next_value),
                prediction_interval=(float(interval[0]), float(interval[1])),
                change_rate=float(change_rate)
            )
            
        except Exception as e:
            logger.error(f"Error in trend analysis for {metric_name}: {e}")
            return None


class ExponentialSmoothing:
    """Exponential smoothing for forecasting."""
    
    def __init__(self, alpha: float = 0.3):
        self.alpha = alpha
        self.smoothed: Dict[str, float] = {}
        self.last_values: Dict[str, float] = {}
    
    def update(self, metric_name: str, value: float) -> float:
        """Update with new value and return smoothed value."""
        if metric_name not in self.smoothed:
            self.smoothed[metric_name] = value
        else:
            self.smoothed[metric_name] = (
                self.alpha * value + (1 - self.alpha) * self.smoothed[metric_name]
            )
        
        self.last_values[metric_name] = value
        return self.smoothed[metric_name]
    
    def forecast(self, metric_name: str, steps: int = 1) -> float:
        """Simple forecast (assumes smoothed value persists)."""
        if metric_name in self.smoothed:
            return self.smoothed[metric_name]
        return 0.0


class SeasonalityDetector:
    """Detect seasonal patterns in metrics."""
    
    def __init__(self, periods_to_check: List[int] = None):
        self.periods_to_check = periods_to_check or [24, 12, 6]  # For hourly patterns
        self.history: Dict[str, List[Tuple[datetime, float]]] = {}
    
    def add_value(self, metric_name: str, timestamp: datetime, value: float) -> None:
        """Add a value with timestamp."""
        if metric_name not in self.history:
            self.history[metric_name] = []
        
        self.history[metric_name].append((timestamp, value))
        
        # Keep last 7 days of hourly data
        cutoff = datetime.utcnow() - timedelta(days=7)
        self.history[metric_name] = [
            (ts, val) for ts, val in self.history[metric_name] if ts > cutoff
        ]
    
    def detect_seasonality(self, metric_name: str) -> Optional[Dict[str, Any]]:
        """Detect if metric has seasonal patterns."""
        if metric_name not in self.history or len(self.history[metric_name]) < 48:
            return None
        
        data = self.history[metric_name]
        hourly_avg: Dict[int, List[float]] = {h: [] for h in range(24)}
        
        for ts, value in data:
            hour = ts.hour
            hourly_avg[hour].append(value)
        
        # Calculate hourly means
        hourly_means = {h: np.mean(vals) if vals else 0 for h, vals in hourly_avg.items()}
        
        # Check for significant variation
        all_means = list(hourly_means.values())
        if not all_means or np.mean(all_means) == 0:
            return None
        
        cv = np.std(all_means) / np.mean(all_means)  # Coefficient of variation
        
        # Find peak hours
        sorted_hours = sorted(hourly_means.items(), key=lambda x: x[1], reverse=True)
        peak_hours = [h for h, v in sorted_hours[:3]]
        low_hours = [h for h, v in sorted_hours[-3:]]
        
        return {
            "has_seasonality": cv > 0.2,  # CV > 20% indicates seasonality
            "coefficient_of_variation": float(cv),
            "hourly_pattern": {str(h): float(v) for h, v in hourly_means.items()},
            "peak_hours": peak_hours,
            "low_hours": low_hours,
            "peak_to_trough_ratio": float(sorted_hours[0][1] / sorted_hours[-1][1]) if sorted_hours[-1][1] > 0 else 0
        }


class ChangePointDetector:
    """Detect significant change points in time series."""
    
    def __init__(self, window_size: int = 10, threshold: float = 2.0):
        self.window_size = window_size
        self.threshold = threshold
        self.history: Dict[str, List[float]] = {}
    
    def add_value(self, metric_name: str, value: float) -> Optional[Dict[str, Any]]:
        """Add value and detect change points."""
        if metric_name not in self.history:
            self.history[metric_name] = []
        
        self.history[metric_name].append(value)
        
        if len(self.history[metric_name]) > self.window_size * 2:
            self.history[metric_name].pop(0)
        
        if len(self.history[metric_name]) < self.window_size * 2:
            return None
        
        return self._detect_change(metric_name)
    
    def _detect_change(self, metric_name: str) -> Optional[Dict[str, Any]]:
        """CUMSUM-based change point detection."""
        values = self.history[metric_name]
        mid = len(values) // 2
        
        before = values[:mid]
        after = values[mid:]
        
        if not before or not after:
            return None
        
        mean_before = np.mean(before)
        mean_after = np.mean(after)
        std_before = np.std(before) if len(before) > 1 else 0
        
        if std_before == 0:
            return None
        
        # CUSUM test
        cusum_stat = abs(mean_after - mean_before) / (std_before / np.sqrt(len(after)))
        
        if cusum_stat > self.threshold:
            change_pct = ((mean_after - mean_before) / mean_before * 100) if mean_before != 0 else 0
            
            return {
                "change_detected": True,
                "metric": metric_name,
                "mean_before": float(mean_before),
                "mean_after": float(mean_after),
                "change_percentage": float(change_pct),
                "cusum_statistic": float(cusum_stat),
                "direction": "increase" if change_pct > 0 else "decrease"
            }
        
        return None


class TrendAnalysisEngine:
    """Main engine for trend analysis."""
    
    def __init__(self):
        self.linear_trend = LinearRegressionTrend()
        self.exponential_smoothing = ExponentialSmoothing(alpha=0.3)
        self.seasonality = SeasonalityDetector()
        self.change_points = ChangePointDetector()
    
    def process_metric(self, metric_name: str, timestamp: float, value: float) -> Dict[str, Any]:
        """Process a metric and return comprehensive trend analysis."""
        # Add to all analyzers
        self.linear_trend.add_point(metric_name, timestamp, value)
        self.exponential_smoothing.update(metric_name, value)
        
        dt = datetime.fromtimestamp(timestamp)
        self.seasonality.add_value(metric_name, dt, value)
        change_point = self.change_points.add_value(metric_name, value)
        
        # Get analyses
        trend = self.linear_trend.analyze(metric_name)
        seasonality = self.seasonality.detect_seasonality(metric_name)
        
        result = {
            "metric": metric_name,
            "value": value,
            "timestamp": timestamp,
            "smoothed_value": self.exponential_smoothing.smoothed.get(metric_name),
            "forecast_next": self.exponential_smoothing.forecast(metric_name),
            "change_point": change_point,
        }
        
        if trend:
            result["trend"] = {
                "direction": trend.direction.value,
                "slope": trend.slope,
                "r_squared": trend.r_squared,
                "confidence": trend.confidence,
                "prediction_next": trend.prediction_next,
                "prediction_interval": trend.prediction_interval,
                "change_rate_per_hour": trend.change_rate,
            }
        
        if seasonality:
            result["seasonality"] = seasonality
        
        return result
    
    def get_degradation_risk(self, metric_name: str, 
                             warning_threshold: float = None,
                             critical_threshold: float = None) -> Optional[Dict[str, Any]]:
        """Assess risk of metric degradation based on trend."""
        trend = self.linear_trend.analyze(metric_name)
        
        if not trend or trend.direction != TrendDirection.INCREASING:
            return None
        
        # For metrics where increase is bad (latency, packet_loss, etc.)
        current_value = self.linear_trend.data[metric_name][-1][1] if metric_name in self.linear_trend.data else 0
        
        # Time to threshold (if applicable)
        time_to_warning = None
        time_to_critical = None
        
        if warning_threshold and trend.slope > 0:
            time_to_warning = (warning_threshold - current_value) / trend.slope
        
        if critical_threshold and trend.slope > 0:
            time_to_critical = (critical_threshold - current_value) / trend.slope
        
        return {
            "metric": metric_name,
            "current_value": current_value,
            "risk_level": "high" if time_to_critical and time_to_critical < 3600 else 
                         "medium" if time_to_warning and time_to_warning < 3600 else "low",
            "time_to_warning_seconds": time_to_warning,
            "time_to_critical_seconds": time_to_critical,
            "estimated_degradation_rate": trend.change_rate,
            "recommendation": "investigate" if time_to_warning and time_to_warning < 3600 else "monitor"
        }
    
    def get_all_summaries(self) -> Dict[str, Any]:
        """Get summary of all tracked metrics."""
        return {
            "metrics_tracked": list(self.linear_trend.data.keys()),
            "trend_summary": {
                metric: self.linear_trend.analyze(metric).direction.value 
                if self.linear_trend.analyze(metric) else "unknown"
                for metric in self.linear_trend.data.keys()
            }
        }
