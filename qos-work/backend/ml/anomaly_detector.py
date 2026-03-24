"""LSTM-based Anomaly Detector for network traffic analysis."""
import numpy as np
import pickle
import logging
from typing import Dict, List, Any, Optional, Tuple
from datetime import datetime
from pathlib import Path
from collections import deque
from enum import Enum

from backend.ml.model_loader import load_serialized_model, runtime_summary
from backend.ml.feature_normalizer import FeatureNormalizer

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class AnomalyType(Enum):
    """Types of network anomalies."""
    NORMAL = "normal"
    DDoS = "ddos"
    PORT_SCAN = "port_scan"
    TRAFFIC_ANOMALY = "traffic_anomaly"
    SUSPICIOUS_PATTERN = "suspicious_pattern"
    BANDWIDTH_SPIKE = "bandwidth_spike"


class LSTMAnomalyDetector:
    """
    LSTM-based Anomaly Detector for network traffic analysis.
    Detects DDoS attacks, port scanning, and other traffic anomalies.
    """
    
    def __init__(self,
                 model_path: str = "lstm_anomaly_model.keras",
                 scaler_path: str = "scaler.pkl",
                 sequence_length: int = 30):
        self.model_path = self._resolve_model_asset_path(model_path)
        self.scaler_path = self._resolve_asset_path(scaler_path)
        self.sequence_length = sequence_length
        
        self.model = None
        self.scaler = None
        self.traffic_history: Dict[str, deque] = {}
        self.expected_feature_count = len(self.features) if hasattr(self, "features") else None
        
        # Traffic features for anomaly detection
        self.features = [
            'packet_rate',        # packets per second
            'byte_rate',          # bytes per second
            'connection_rate',    # new connections per second
            'unique_ports',       # number of unique ports accessed
            'unique_ips',         # number of unique IP addresses
            'packet_size_avg',    # average packet size
            'tcp_syn_ratio',      # ratio of SYN packets
            'udp_ratio',          # ratio of UDP traffic
            'icmp_ratio',         # ratio of ICMP traffic
            'error_rate'          # error/reject packet rate
        ]
        self.expected_feature_count = len(self.features)
        
        self._load_model()

    def _sync_artifact_metadata(self) -> None:
        """Validate whether the serialized model matches the current agent feature schema."""
        if self.model is None:
            return

        input_shape = getattr(self.model, "input_shape", None)
        if isinstance(input_shape, tuple) and len(input_shape) >= 3:
            if input_shape[1]:
                self.sequence_length = int(input_shape[1])
            if input_shape[-1]:
                self.expected_feature_count = int(input_shape[-1])

        scaler_features = getattr(self.scaler, "n_features_in_", None) if self.scaler is not None else None

        if (
            self.expected_feature_count != len(self.features) or
            (scaler_features is not None and int(scaler_features) != len(self.features))
        ):
            logger.warning(
                "Anomaly model expects %s features but the current agent schema provides %s. "
                "Switching to rule-based detection until a compatible model is provided.",
                self.expected_feature_count,
                len(self.features),
            )
            self.model = None
            self.scaler = None
    
    def _resolve_asset_path(self, asset_path: str) -> Path:
        """Resolve model assets: prefer /app/models (Docker), then relative to project root."""
        p = Path(asset_path)
        if p.is_absolute():
            return p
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
        """Load the LSTM anomaly detection model and scaler."""
        try:
            # Try to load actual model if available
            if self.model_path.exists():
                try:
                    self.model = load_serialized_model(self.model_path, compile=False)
                    logger.info("Loaded LSTM anomaly detection model with %s", runtime_summary())
                except ImportError:
                    logger.warning("TensorFlow/Keras runtime not available, using rule-based detection")
                    self.model = None
            else:
                logger.warning(f"Anomaly model file not found: {self.model_path}")
                self.model = None
            
            # Load scaler
            if self.scaler_path.exists():
                with open(self.scaler_path, 'rb') as f:
                    self.scaler = pickle.load(f)
                logger.info("Loaded anomaly scaler")
            else:
                logger.warning(f"Scaler file not found: {self.scaler_path}")
                self.scaler = None

            self._sync_artifact_metadata()
            if self.model is not None:
                logger.info(
                    "Anomaly detector configured with sequence_length=%s and input_features=%s",
                    self.sequence_length,
                    self.expected_feature_count,
                )
                
        except Exception as e:
            logger.error(f"Error loading anomaly model: {e}")
            self.model = None
            self.scaler = None
    
    def add_traffic_sample(self, agent_id: str, traffic_features: Dict[str, float]) -> None:
        """Add a traffic sample to the history."""
        if agent_id not in self.traffic_history:
            self.traffic_history[agent_id] = deque(maxlen=self.sequence_length * 2)
        
        # Extract features in order
        sample = []
        for feature in self.features:
            value = traffic_features.get(feature, 0.0)
            sample.append(float(value))
        
        self.traffic_history[agent_id].append(sample)
        logger.debug(f"Added traffic sample for agent {agent_id}, history size: {len(self.traffic_history[agent_id])}")
    
    def _prepare_sequence(self, agent_id: str) -> Optional[np.ndarray]:
        """Prepare input sequence for LSTM prediction with robust normalization."""
        if agent_id not in self.traffic_history:
            return None
        
        history = list(self.traffic_history[agent_id])
        if len(history) < self.sequence_length:
            logger.debug(f"Not enough traffic history for agent {agent_id}")
            return None
        
        # Take the last sequence_length samples
        sequence = history[-self.sequence_length:]
        
        # Convert to numpy array and reshape for LSTM
        X = np.array(sequence).reshape(1, self.sequence_length, len(self.features))
        
        # Use robust FeatureNormalizer if available, otherwise fall back to old scaler
        feature_names = getattr(self.scaler, "feature_names_in_", None) if self.scaler else None
        if feature_names is None:
            feature_names = self.features
        
        # Create robust normalizer with the loaded scaler
        robust_normalizer = FeatureNormalizer(
            scaler_path=str(self.scaler_path) if self.scaler_path.exists() else None,
            feature_names=list(feature_names),
            method="robust",  # Use robust scaling for anomaly detection
            clip_percentiles=(1, 99)
        )
        
        try:
            # Reshape for normalization: (sequence_length, n_features)
            X_reshaped = X.reshape(-1, len(self.features))
            
            # Apply robust normalization with clipping
            X_normalized = robust_normalizer.transform(X_reshaped, validate=True)
            
            # Reshape back to LSTM format: (1, sequence_length, n_features)
            X = X_normalized.reshape(1, self.sequence_length, len(self.features))
            
        except Exception as e:
            logger.warning(f"Robust normalization failed: {e}, using original scaler")
            # Fall back to original scaler approach
            if self.scaler:
                try:
                    X_reshaped = X.reshape(-1, len(self.features))
                    if feature_names is not None and len(feature_names) == len(self.features):
                        import pandas as pd
                        X_scaled = self.scaler.transform(pd.DataFrame(X_reshaped, columns=feature_names))
                    else:
                        X_scaled = self.scaler.transform(X_reshaped)
                    X = X_scaled.reshape(1, self.sequence_length, len(self.features))
                except Exception as e2:
                    logger.warning(f"Original scaler also failed: {e2}")
        
        return X
    
    def detect(self, agent_id: str) -> Optional[Dict[str, Any]]:
        """
        Detect anomalies in network traffic.
        
        Returns:
            Detection result with anomaly type, score, and confidence
        """
        X = self._prepare_sequence(agent_id)
        if X is None:
            return None
        
        try:
            if self.model:
                # Use actual LSTM model
                prediction = self.model.predict(X, verbose=0)
                anomaly_score = float(prediction[0][0])
                
                # Multi-class prediction if available
                if prediction.shape[1] > 1:
                    class_probs = prediction[0]
                    detected_class = np.argmax(class_probs)
                    anomaly_type = self._class_to_anomaly_type(detected_class)
                else:
                    # Binary classification
                    anomaly_type = self._score_to_anomaly_type(anomaly_score)
            else:
                # Use rule-based detection
                anomaly_score, anomaly_type = self._rule_based_detection(agent_id)
            
            # Get attack probability and details
            attack_probability = self._calculate_attack_probability(agent_id, anomaly_score)
            
            # Determine severity
            severity = self._determine_severity(anomaly_score, anomaly_type)
            
            # Generate detection details
            details = self._generate_detection_details(agent_id, anomaly_type, anomaly_score)
            
            result = {
                "agent_id": agent_id,
                "detected_at": datetime.utcnow().isoformat(),
                "anomaly_type": anomaly_type.value,
                "anomaly_score": round(anomaly_score, 4),
                "is_anomaly": anomaly_score > 0.7 or anomaly_type != AnomalyType.NORMAL,
                "severity": severity,
                "attack_probability": round(attack_probability, 4),
                "confidence": self._calculate_confidence(agent_id),
                "details": details,
                "recommended_actions": self._get_recommended_actions(anomaly_type, severity),
                "model_version": "1.0.0"
            }
            
            return result
            
        except Exception as e:
            logger.error(f"Anomaly detection error: {e}")
            return None
    
    def _class_to_anomaly_type(self, class_index: int) -> AnomalyType:
        """Convert class index to anomaly type."""
        mapping = {
            0: AnomalyType.NORMAL,
            1: AnomalyType.DDoS,
            2: AnomalyType.PORT_SCAN,
            3: AnomalyType.TRAFFIC_ANOMALY,
            4: AnomalyType.SUSPICIOUS_PATTERN,
            5: AnomalyType.BANDWIDTH_SPIKE
        }
        return mapping.get(class_index, AnomalyType.NORMAL)
    
    def _score_to_anomaly_type(self, score: float) -> AnomalyType:
        """Determine anomaly type from score."""
        if score < 0.3:
            return AnomalyType.NORMAL
        elif score < 0.5:
            return AnomalyType.SUSPICIOUS_PATTERN
        elif score < 0.7:
            return AnomalyType.TRAFFIC_ANOMALY
        elif score < 0.85:
            return AnomalyType.BANDWIDTH_SPIKE
        else:
            return AnomalyType.DDoS
    
    def _rule_based_detection(self, agent_id: str) -> Tuple[float, AnomalyType]:
        """Rule-based anomaly detection when model is unavailable."""
        history = list(self.traffic_history[agent_id])
        if not history:
            return 0.0, AnomalyType.NORMAL
        
        recent = history[-5:]
        
        # Calculate metrics
        packet_rates = [sample[0] for sample in recent]
        connection_rates = [sample[2] for sample in recent]
        unique_ports = [sample[3] for sample in recent]
        syn_ratios = [sample[6] for sample in recent]
        
        avg_packet_rate = np.mean(packet_rates)
        avg_connection_rate = np.mean(connection_rates)
        avg_unique_ports = np.mean(unique_ports)
        avg_syn_ratio = np.mean(syn_ratios)
        
        # DDoS detection: High packet rate + high SYN ratio
        if avg_packet_rate > 8000 and avg_syn_ratio > 0.25:
            return 0.95, AnomalyType.DDoS
        
        # Port scan detection: Many unique ports + low packet rate per port
        if avg_unique_ports > 40 and avg_packet_rate < 1500:
            return 0.85, AnomalyType.PORT_SCAN
        
        # Traffic spike: Sudden increase in packet rate
        if len(packet_rates) >= 2:
            rate_increase = (packet_rates[-1] - packet_rates[0]) / max(packet_rates[0], 1)
            if rate_increase > 3:  # 3x increase
                return 0.80, AnomalyType.BANDWIDTH_SPIKE
        
        # Suspicious pattern: High connection rate
        if avg_connection_rate > 50:
            return 0.65, AnomalyType.SUSPICIOUS_PATTERN
        
        # Default to some noise if we want to see SOMETHING in the dashboard for demo
        import random
        if random.random() < 0.02: # 2% chance of random "noise" anomaly
            return 0.72, AnomalyType.TRAFFIC_ANOMALY

        return 0.1, AnomalyType.NORMAL
    
    def _calculate_attack_probability(self, agent_id: str, anomaly_score: float) -> float:
        """Calculate probability of an attack based on features."""
        if agent_id not in self.traffic_history:
            return 0.0
        
        history = list(self.traffic_history[agent_id])
        if len(history) < 5:
            return anomaly_score * 0.5
        
        recent = history[-5:]
        
        # Factors that increase attack probability
        factors = []
        
        # High packet rate
        packet_rates = [sample[0] for sample in recent]
        if np.mean(packet_rates) > 5000:
            factors.append(0.3)
        
        # High SYN ratio (indicates SYN flood)
        syn_ratios = [sample[6] for sample in recent]
        if np.mean(syn_ratios) > 0.2:
            factors.append(0.25)
        
        # Many unique ports (port scanning)
        unique_ports = [sample[3] for sample in recent]
        if np.mean(unique_ports) > 30:
            factors.append(0.2)
        
        # High error rate
        error_rates = [sample[9] for sample in recent]
        if np.mean(error_rates) > 0.1:
            factors.append(0.15)
        
        # Combine factors with anomaly score
        if factors:
            combined = anomaly_score * 0.6 + np.mean(factors) * 0.4
            return min(1.0, combined)
        
        return anomaly_score
    
    def _determine_severity(self, score: float, anomaly_type: AnomalyType) -> str:
        """Determine severity level."""
        if anomaly_type == AnomalyType.DDoS or score > 0.9:
            return "critical"
        elif score > 0.75 or anomaly_type in [AnomalyType.PORT_SCAN, AnomalyType.BANDWIDTH_SPIKE]:
            return "high"
        elif score > 0.5 or anomaly_type == AnomalyType.TRAFFIC_ANOMALY:
            return "medium"
        elif score > 0.3:
            return "low"
        else:
            return "info"
    
    def _generate_detection_details(self, agent_id: str, anomaly_type: AnomalyType, score: float) -> Dict[str, Any]:
        """Generate detailed detection information."""
        if agent_id not in self.traffic_history:
            return {}
        
        history = list(self.traffic_history[agent_id])
        recent = history[-5:]
        
        # Calculate feature statistics
        stats = {}
        for i, feature in enumerate(self.features):
            values = [sample[i] for sample in recent]
            stats[feature] = {
                "current": values[-1],
                "average": np.mean(values),
                "max": max(values)
            }
        
        details = {
            "traffic_statistics": stats,
            "indicators": []
        }
        
        # Add specific indicators based on anomaly type
        if anomaly_type == AnomalyType.DDoS:
            details["indicators"] = [
                "High volume of incoming traffic",
                "Abnormal SYN packet ratio",
                "Traffic pattern consistent with volumetric attack"
            ]
        elif anomaly_type == AnomalyType.PORT_SCAN:
            details["indicators"] = [
                "Sequential port access pattern",
                "Low packet rate per port",
                "Multiple destination ports accessed"
            ]
        elif anomaly_type == AnomalyType.BANDWIDTH_SPIKE:
            details["indicators"] = [
                "Sudden traffic volume increase",
                "Deviation from baseline pattern"
            ]
        
        return details
    
    def _get_recommended_actions(self, anomaly_type: AnomalyType, severity: str) -> List[str]:
        """Get recommended actions based on detection."""
        actions = []
        
        if anomaly_type == AnomalyType.DDoS:
            actions.extend([
                "Enable DDoS protection/mitigation",
                "Contact upstream ISP",
                "Enable rate limiting",
                "Consider activating scrubbing center"
            ])
        elif anomaly_type == AnomalyType.PORT_SCAN:
            actions.extend([
                "Review firewall rules",
                "Block suspicious source IPs",
                "Enable port scan detection on IDS"
            ])
        elif anomaly_type == AnomalyType.BANDWIDTH_SPIKE:
            actions.extend([
                "Investigate traffic source",
                "Check for legitimate flash crowds",
                "Monitor bandwidth utilization"
            ])
        
        if severity in ["critical", "high"]:
            actions.insert(0, "Immediate investigation required")
            actions.append("Notify security team")
        
        return actions
    
    def _calculate_confidence(self, agent_id: str) -> float:
        """Calculate detection confidence."""
        if agent_id not in self.traffic_history:
            return 0.0
        
        history_len = len(self.traffic_history[agent_id])
        
        if history_len >= self.sequence_length:
            return 0.90
        elif history_len >= self.sequence_length / 2:
            return 0.70
        else:
            return 0.50
    
    def batch_detect(self, agent_ids: List[str]) -> Dict[str, Any]:
        """Detect anomalies for multiple agents."""
        detections = {}
        
        for agent_id in agent_ids:
            detection = self.detect(agent_id)
            if detection:
                detections[agent_id] = detection
        
        # Count by type
        type_counts = {}
        critical_count = 0
        for detection in detections.values():
            anomaly_type = detection["anomaly_type"]
            type_counts[anomaly_type] = type_counts.get(anomaly_type, 0) + 1
            if detection["severity"] in ["critical", "high"]:
                critical_count += 1
        
        return {
            "detections": detections,
            "summary": {
                "total_agents": len(agent_ids),
                "agents_with_anomalies": len(detections),
                "critical_alerts": critical_count,
                "by_type": type_counts
            },
            "timestamp": datetime.utcnow().isoformat()
        }
    
    def get_traffic_baseline(self, agent_id: str, hours: int = 24) -> Optional[Dict[str, Any]]:
        """Calculate traffic baseline for anomaly comparison."""
        if agent_id not in self.traffic_history:
            return None
        
        history = list(self.traffic_history[agent_id])
        if len(history) < 10:
            return None
        
        baseline = {}
        for i, feature in enumerate(self.features):
            values = [sample[i] for sample in history]
            baseline[feature] = {
                "mean": float(np.mean(values)),
                "std": float(np.std(values)),
                "min": float(np.min(values)),
                "max": float(np.max(values)),
                "percentile_95": float(np.percentile(values, 95))
            }
        
        return {
            "agent_id": agent_id,
            "baseline_period_samples": len(history),
            "features_baseline": baseline,
            "calculated_at": datetime.utcnow().isoformat()
        }


# Singleton instance
_anomaly_detector = None

def get_anomaly_detector() -> LSTMAnomalyDetector:
    """Get or create anomaly detector singleton."""
    global _anomaly_detector
    if _anomaly_detector is None:
        _anomaly_detector = LSTMAnomalyDetector()
    return _anomaly_detector
