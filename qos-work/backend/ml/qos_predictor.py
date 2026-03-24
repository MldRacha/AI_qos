"""LSTM-based QoS Predictor for network condition forecasting."""
import numpy as np
import pickle
import logging
from typing import Dict, List, Any, Optional
from datetime import datetime, timedelta
from pathlib import Path
from collections import deque

from backend.metrics_normalizer import qos_feature_payload
from backend.ml.model_loader import load_serialized_model, runtime_summary
from backend.ml.feature_normalizer import FeatureNormalizer

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


FEATURE_NAME_ALIASES = {
    "latency": "latency",
    "latency_ms": "latency",
    "jitter": "jitter",
    "jitter_ms": "jitter",
    "packet_loss": "packet_loss",
    "packet_loss_pct": "packet_loss",
    "throughput": "throughput",
    "throughput_mbps": "throughput",
    "bandwidth": "throughput",
}


class QoSPredictor:
    """
    LSTM QoS Predictor for forecasting network conditions.
    Uses trained LSTM model to predict future metrics.
    """
    
    def __init__(self, 
                 model_path: str = "lstm_qos_model.keras",
                 scaler_path: str = "qos_scaler.pkl",
                 sequence_length: int = 20):
        self.model_path = self._resolve_model_asset_path(model_path)
        self.scaler_path = self._resolve_asset_path(scaler_path)
        self.sequence_length = sequence_length
        
        self.model = None
        self.scaler = None
        self.metrics_history: Dict[str, deque] = {}
        
        # Canonical metric order used across the backend.
        self.target_metrics = ['latency', 'packet_loss', 'throughput', 'jitter']
        self.model_feature_order = list(self.target_metrics)
        self.target_metric = "latency"
        self.model_output_dim = len(self.target_metrics)
        
        self._load_model()

    def _map_feature_name(self, feature_name: Any) -> Optional[str]:
        """Map artifact feature names back to the canonical metric keys."""
        if feature_name is None:
            return None
        return FEATURE_NAME_ALIASES.get(str(feature_name).strip().lower())

    def _sync_artifact_metadata(self) -> None:
        """Align runtime settings with the actual model/scaler artifacts."""
        if self.model is not None:
            input_shape = getattr(self.model, "input_shape", None)
            output_shape = getattr(self.model, "output_shape", None)

            if isinstance(input_shape, tuple) and len(input_shape) >= 3 and input_shape[1]:
                self.sequence_length = int(input_shape[1])

            if isinstance(output_shape, tuple) and output_shape[-1]:
                self.model_output_dim = int(output_shape[-1])

        if self.scaler is not None:
            feature_names = getattr(self.scaler, "feature_names_in_", None)
            if feature_names is not None:
                mapped_order = [self._map_feature_name(name) for name in feature_names]
                if all(mapped_order) and len(mapped_order) == len(self.target_metrics):
                    self.model_feature_order = mapped_order

        if self.target_metric not in self.model_feature_order:
            self.target_metric = self.model_feature_order[0]

    def _canonical_sample(self, metrics: Dict[str, float]) -> np.ndarray:
        """Return a sample in canonical backend order."""
        normalized = qos_feature_payload(metrics)
        return np.array([normalized[metric] for metric in self.target_metrics], dtype=float)

    def _canonical_to_model_order(self, values: Any) -> np.ndarray:
        """Translate canonical metric values into the model/scaler feature order."""
        sample = list(values)
        metric_index = {metric: idx for idx, metric in enumerate(self.target_metrics)}
        return np.array([sample[metric_index[metric]] for metric in self.model_feature_order], dtype=float)

    def _model_order_to_canonical(self, values: Any) -> np.ndarray:
        """Translate model/scaler ordered values into canonical backend order."""
        ordered_values = list(values)
        by_metric = {
            metric: float(ordered_values[idx])
            for idx, metric in enumerate(self.model_feature_order)
        }
        return np.array([by_metric.get(metric, 0.0) for metric in self.target_metrics], dtype=float)

    def _inflate_single_output_prediction(self, agent_id: str, X: np.ndarray, prediction_value: float) -> np.ndarray:
        """Expand a single-target model output into the canonical metric vector."""
        target_index = self.model_feature_order.index(self.target_metric)

        if self.scaler is not None:
            baseline_scaled = X[0, -1, :].astype(float).copy()
            baseline_scaled[target_index] = float(prediction_value)
            restored = self.scaler.inverse_transform(baseline_scaled.reshape(1, -1))[0]
            return self._model_order_to_canonical(restored)

        latest_canonical = np.array(list(self.metrics_history[agent_id])[-1], dtype=float)
        latest_model_order = self._canonical_to_model_order(latest_canonical)
        latest_model_order[target_index] = float(prediction_value)
        return self._model_order_to_canonical(latest_model_order)
    
    def _resolve_asset_path(self, asset_path: str) -> Path:
        """Resolve model assets: prefer /app/models (Docker), then relative to this module."""
        # If given an absolute path, use it directly
        p = Path(asset_path)
        if p.is_absolute():
            return p
        # Strip any leading ../ - just use the bare filename for /app/models lookup
        fname = p.name
        # 1. Docker standard location
        docker_path = Path("/app/models") / fname
        if docker_path.exists():
            return docker_path
        # 2. Relative to project root (sibling of backend/)
        project_root = Path(__file__).resolve().parents[2]
        project_path = project_root / "models" / fname
        if project_path.exists():
            return project_path
        # 2b. Check in backend/models
        backend_models = Path(__file__).resolve().parents[1] / "models" / fname
        if backend_models.exists():
            return backend_models
        # 3. Relative to this module (legacy)
        module_relative = (Path(__file__).resolve().parent / p).resolve()
        return module_relative

    def _resolve_model_asset_path(self, asset_path: str) -> Path:
        """Resolve model path and transparently fallback between .keras and .h5."""
        path = self._resolve_asset_path(asset_path)
        if path.exists():
            return path

        if path.suffix == ".keras":
            fallback = path.with_suffix(".h5")
            if fallback.exists():
                return fallback
        elif path.suffix == ".h5":
            fallback = path.with_suffix(".keras")
            if fallback.exists():
                return fallback

        return path
    
    def _load_model(self) -> None:
        """Load the LSTM model and scaler."""
        try:
            # Try to load actual model if available
            if self.model_path.exists():
                try:
                    self.model = load_serialized_model(self.model_path, compile=False)
                    logger.info("Loaded LSTM QoS model with %s", runtime_summary())
                except ImportError:
                    logger.warning("TensorFlow/Keras runtime not available, using mock predictions")
                    self.model = None
            else:
                logger.warning(f"Model file not found: {self.model_path}")
                self.model = None
            
            # Load scaler
            if self.scaler_path.exists():
                with open(self.scaler_path, 'rb') as f:
                    self.scaler = pickle.load(f)
                logger.info("Loaded QoS scaler")
            else:
                logger.warning(f"Scaler file not found: {self.scaler_path}")
                self.scaler = None

            self._sync_artifact_metadata()
            logger.info(
                "QoS predictor configured with sequence_length=%s, input_features=%s, output_dim=%s",
                self.sequence_length,
                len(self.model_feature_order),
                self.model_output_dim,
            )
                
        except Exception as e:
            logger.error(f"Error loading model: {e}")
            self.model = None
            self.scaler = None
    
    def add_metric_sample(self, agent_id: str, metrics: Dict[str, float]) -> None:
        """Add a metric sample to the history."""
        if agent_id not in self.metrics_history:
            self.metrics_history[agent_id] = deque(maxlen=self.sequence_length * 2)
        
        sample = self._canonical_sample(metrics).tolist()
        
        self.metrics_history[agent_id].append(sample)
        logger.debug(f"Added sample for agent {agent_id}, history size: {len(self.metrics_history[agent_id])}")
    
    def _prepare_sequence(self, agent_id: str) -> Optional[np.ndarray]:
        """Prepare input sequence for LSTM prediction with robust normalization."""
        if agent_id not in self.metrics_history:
            return None
        
        history = list(self.metrics_history[agent_id])
        if len(history) < self.sequence_length:
            logger.debug(f"Not enough history for agent {agent_id}: {len(history)}/{self.sequence_length}")
            return None
        
        # Take the last sequence_length samples
        sequence = history[-self.sequence_length:]
        model_sequence = [self._canonical_to_model_order(sample) for sample in sequence]
        
        # Convert to numpy array and reshape for LSTM (samples, time steps, features)
        X = np.array(model_sequence, dtype=float).reshape(1, self.sequence_length, len(self.model_feature_order))
        
        # Use robust FeatureNormalizer if available, otherwise fall back to old scaler
        feature_names = getattr(self.scaler, "feature_names_in_", None) if self.scaler else None
        if feature_names is None:
            feature_names = self.model_feature_order
        
        # Create robust normalizer with the loaded scaler
        robust_normalizer = FeatureNormalizer(
            scaler_path=str(self.scaler_path) if self.scaler_path.exists() else None,
            feature_names=list(feature_names),
            method="standard",
            clip_percentiles=(1, 99)
        )
        
        try:
            # Reshape for normalization: (sequence_length, n_features)
            X_reshaped = X.reshape(-1, len(self.model_feature_order))
            
            # Apply robust normalization with clipping
            X_normalized = robust_normalizer.transform(X_reshaped, validate=True)
            
            # Reshape back to LSTM format: (1, sequence_length, n_features)
            X = X_normalized.reshape(1, self.sequence_length, len(self.model_feature_order))
            
        except Exception as e:
            logger.warning(f"Robust normalization failed: {e}, using original scaler")
            # Fall back to original scaler approach
            if self.scaler:
                try:
                    X_reshaped = X.reshape(-1, len(self.model_feature_order))
                    if feature_names is not None:
                        import pandas as pd
                        X_scaled = self.scaler.transform(pd.DataFrame(X_reshaped, columns=feature_names))
                    else:
                        X_scaled = self.scaler.transform(X_reshaped)
                    X = X_scaled.reshape(1, self.sequence_length, len(self.model_feature_order))
                except Exception as e2:
                    logger.warning(f"Original scaler also failed: {e2}")
        
        return X
    
    def predict(self, agent_id: str, steps_ahead: int = 1) -> Optional[Dict[str, Any]]:
        """
        Predict future network conditions.
        
        Args:
            agent_id: Agent identifier
            steps_ahead: Number of prediction steps (minutes)
            
        Returns:
            Prediction results with confidence scores
        """
        X = self._prepare_sequence(agent_id)
        if X is None:
            return None
        
        try:
            if self.model:
                # Use actual LSTM model
                prediction = np.asarray(self.model.predict(X, verbose=0), dtype=float)

                if self.model_output_dim == len(self.model_feature_order):
                    predicted_model_values = prediction[0]
                    if self.scaler:
                        predicted_model_values = self.scaler.inverse_transform(
                            predicted_model_values.reshape(1, -1)
                        )[0]
                    predicted_values = self._model_order_to_canonical(predicted_model_values)
                elif self.model_output_dim == 1:
                    predicted_values = self._inflate_single_output_prediction(
                        agent_id,
                        X,
                        float(prediction.reshape(-1)[0]),
                    )
                else:
                    logger.warning(
                        "Unsupported QoS model output_dim=%s. Falling back to trend-based prediction.",
                        self.model_output_dim,
                    )
                    predicted_values = self._mock_prediction(agent_id)
            else:
                # Mock prediction based on trend
                predicted_values = self._mock_prediction(agent_id)
            
            # Calculate network health score (0-100)
            health_score = self._calculate_health_score(predicted_values)
            
            # Detect future issues
            issues = self._detect_future_issues(predicted_values)
            
            result = {
                "agent_id": agent_id,
                "predicted_at": datetime.utcnow().isoformat(),
                "prediction_horizon_minutes": steps_ahead,
                "predictions": {
                    "latency_ms": float(predicted_values[0]),
                    "packet_loss_pct": float(predicted_values[1]),
                    "throughput_mbps": float(predicted_values[2]),
                    "jitter_ms": float(predicted_values[3]) if len(predicted_values) > 3 else None,
                },
                "network_health_score": health_score,
                "health_status": self._get_health_status(health_score),
                "predicted_issues": issues,
                "confidence": self._calculate_confidence(agent_id),
                "model_version": "1.0.0"
            }
            
            return result
            
        except Exception as e:
            logger.error(f"Prediction error: {e}")
            return None
    
    def _mock_prediction(self, agent_id: str) -> np.ndarray:
        """Generate mock prediction based on recent trend."""
        history = list(self.metrics_history[agent_id])
        if len(history) < 2:
            return np.array([50.0, 1.0, 100.0, 5.0])  # Default values
        
        # Calculate trend from last few samples
        recent = history[-5:]
        trends = []
        
        for i in range(len(self.target_metrics)):
            values = [sample[i] for sample in recent]
            if len(values) >= 2:
                trend = (values[-1] - values[0]) / len(values)
                predicted = values[-1] + trend * 3  # Project forward
                trends.append(max(0, predicted))  # Ensure non-negative
            else:
                trends.append(values[-1] if values else 50.0)
        
        return np.array(trends)
    
    def _calculate_health_score(self, predicted_values: np.ndarray) -> float:
        """Calculate network health score from predicted values."""
        latency = predicted_values[0]
        packet_loss = predicted_values[1]
        throughput = predicted_values[2]
        
        # Score components (0-100 each)
        # Lower latency is better
        latency_score = max(0, 100 - (latency / 2))
        
        # Lower packet loss is better
        packet_loss_score = max(0, 100 - (packet_loss * 20))
        
        # Higher throughput is better (normalize to typical max of 1000 Mbps)
        throughput_score = min(100, (throughput / 10) * 100)
        
        # Weighted average
        health_score = (
            latency_score * 0.4 +
            packet_loss_score * 0.4 +
            throughput_score * 0.2
        )
        
        return round(health_score, 1)
    
    def _get_health_status(self, score: float) -> str:
        """Get health status from score."""
        if score >= 80:
            return "excellent"
        elif score >= 60:
            return "good"
        elif score >= 40:
            return "fair"
        elif score >= 20:
            return "poor"
        else:
            return "critical"
    
    def _detect_future_issues(self, predicted_values: np.ndarray) -> List[Dict[str, Any]]:
        """Detect potential future issues from predictions."""
        issues = []
        
        latency = predicted_values[0]
        packet_loss = predicted_values[1]
        throughput = predicted_values[2]
        
        # Check for congestion
        if latency > 100 or packet_loss > 2:
            issues.append({
                "type": "congestion",
                "severity": "high" if latency > 200 else "medium",
                "description": f"Predicted congestion: latency={latency:.1f}ms, loss={packet_loss:.2f}%",
                "recommended_action": "Consider load balancing or bandwidth upgrade"
            })
        
        # Check for bandwidth saturation
        if throughput < 10:
            issues.append({
                "type": "bandwidth_saturation",
                "severity": "high",
                "description": f"Predicted bandwidth saturation: throughput={throughput:.1f}Mbps",
                "recommended_action": "Investigate bandwidth usage and consider upgrade"
            })
        
        # Check for degradation
        if latency > 50 or packet_loss > 0.5:
            issues.append({
                "type": "degradation",
                "severity": "medium",
                "description": f"Predicted performance degradation",
                "recommended_action": "Monitor closely and investigate root cause"
            })
        
        return issues
    
    def _calculate_confidence(self, agent_id: str) -> float:
        """Calculate prediction confidence based on data quality."""
        if agent_id not in self.metrics_history:
            return 0.0
        
        history_len = len(self.metrics_history[agent_id])
        
        # More data = higher confidence
        if history_len >= self.sequence_length:
            return 0.85
        elif history_len >= self.sequence_length / 2:
            return 0.60
        else:
            return 0.40
    
    def batch_predict(self, agent_ids: List[str], steps_ahead: int = 1) -> Dict[str, Any]:
        """Predict for multiple agents."""
        predictions = {}
        
        for agent_id in agent_ids:
            pred = self.predict(agent_id, steps_ahead)
            if pred:
                predictions[agent_id] = pred
        
        return {
            "predictions": predictions,
            "total_agents": len(agent_ids),
            "successful_predictions": len(predictions),
            "timestamp": datetime.utcnow().isoformat()
        }
    
    def get_prediction_trend(self, agent_id: str, hours: int = 1) -> Optional[Dict[str, Any]]:
        """Get prediction trend over time."""
        if agent_id not in self.metrics_history:
            return None
        
        # Generate predictions for different time horizons
        horizons = [1, 5, 15, 30, 60]  # minutes
        trends = []
        
        for horizon in horizons:
            if horizon <= hours * 60:
                pred = self.predict(agent_id, horizon)
                if pred:
                    trends.append({
                        "horizon_minutes": horizon,
                        "health_score": pred["network_health_score"],
                        "health_status": pred["health_status"],
                        "predicted_latency": pred["predictions"]["latency_ms"]
                    })
        
        return {
            "agent_id": agent_id,
            "trend_data": trends,
            "overall_trend": "improving" if trends and trends[-1]["health_score"] > trends[0]["health_score"] else "degrading"
        }


# Singleton instance
_qos_predictor = None

def get_qos_predictor() -> QoSPredictor:
    """Get or create QoS predictor singleton."""
    global _qos_predictor
    if _qos_predictor is None:
        _qos_predictor = QoSPredictor()
    return _qos_predictor
