"""System integrator to orchestrate real-time processing across all layers."""
import logging
from typing import Dict, Any, Optional
from sqlalchemy.orm import Session
from datetime import datetime

logger = logging.getLogger(__name__)

class SystemIntegrator:
    """Orchestrates metric processing through ML, anomaly detection, and optimization."""
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(SystemIntegrator, cls).__new__(cls)
            cls._instance._init_layers()
        return cls._instance

    def _init_layers(self):
        """Lazy-load intelligence layers."""
        try:
            from backend.ml.qos_predictor import QoSPredictor
            from backend.ml.anomaly_detector import LSTMAnomalyDetector
            from backend.optimization_engine import optimization_engine

            self.qos_predictor = QoSPredictor()
            self.anomaly_detector = LSTMAnomalyDetector()
            self.optimization_engine = optimization_engine
            logger.info("SystemIntegrator layers initialized")
        except Exception as e:
            logger.error(f"Failed to initialize intelligence layers: {e}")
            self.qos_predictor = None
            self.anomaly_detector = None
            self.optimization_engine = None

    def _derive_traffic_features(self, metric_data: Dict[str, Any]) -> Dict[str, float]:
        """Approximate traffic features from QoS/system metrics for anomaly detector."""
        throughput_mbps = float(metric_data.get("throughput") or metric_data.get("bandwidth") or 0.0)
        packet_loss_pct = float(metric_data.get("packet_loss") or 0.0)
        jitter_ms = float(metric_data.get("jitter") or 0.0)
        active_connections = float(metric_data.get("active_connections") or 0.0)
        latency_ms = float(metric_data.get("latency") or 0.0)

        byte_rate_bps = max(0.0, throughput_mbps * 1_000_000)  # Mbps → bytes/sec (approx)
        packet_size_avg = max(64.0, min(1500.0, 900.0 if throughput_mbps > 50 else 600.0))
        packet_rate = byte_rate_bps / max(packet_size_avg, 1.0)

        connection_rate = max(0.0, active_connections * 0.05)
        unique_ports = max(1.0, min(65535.0, active_connections * 0.02 + (10.0 if jitter_ms > 10 else 3.0)))
        unique_ips = max(1.0, min(500.0, active_connections * 0.03 + (5.0 if throughput_mbps > 100 else 2.0)))

        tcp_syn_ratio = max(0.0, min(1.0, 0.15 + (latency_ms / 500.0)))
        udp_ratio = max(0.0, min(1.0, 0.20 + (jitter_ms / 200.0)))
        icmp_ratio = max(0.0, min(1.0, 0.05 + (packet_loss_pct / 100.0)))
        error_rate = max(0.0, min(1.0, packet_loss_pct / 100.0))

        return {
            "packet_rate": float(packet_rate),
            "byte_rate": float(byte_rate_bps),
            "connection_rate": float(connection_rate),
            "unique_ports": float(unique_ports),
            "unique_ips": float(unique_ips),
            "packet_size_avg": float(packet_size_avg),
            "tcp_syn_ratio": float(tcp_syn_ratio),
            "udp_ratio": float(udp_ratio),
            "icmp_ratio": float(icmp_ratio),
            "error_rate": float(error_rate),
        }

    def process_metric_through_layers(self, metric_data: Dict[str, Any], db: Session) -> Dict[str, Any]:
        """Process incoming metric through ML, anomaly detection, and optimization."""
        agent_id = metric_data.get("agent_id")
        results = {
            "agent_id": agent_id,
            "processed_at": datetime.utcnow().isoformat(),
            "alerts_generated": [],
            "predictions": [],
            "optimizations": [],
        }

        try:
            from backend.models import AlertModel, AnomalyModel

            if self.qos_predictor:
                self.qos_predictor.add_metric_sample(agent_id, metric_data)

            if self.anomaly_detector:
                traffic = self._derive_traffic_features(metric_data)
                self.anomaly_detector.add_traffic_sample(agent_id, traffic)
                detection = self.anomaly_detector.detect(agent_id)
                if detection and detection.get("is_anomaly"):
                    # 1. Create Anomaly Record
                    anomaly = AnomalyModel(
                        agent_id=agent_id,
                        metric_type=detection.get("anomaly_type", "anomaly"),
                        actual_value=detection.get("anomaly_score", 0.0),
                        severity=detection.get("severity", "warning"),
                        confidence=detection.get("confidence", 0.0),
                        description=f"LSTM Detection: {detection.get('anomaly_type')} (Score: {detection.get('anomaly_score'):.2f})"
                    )
                    db.add(anomaly)
                    
                    # 2. Create Alert from Anomaly
                    alert = AlertModel(
                        agent_id=agent_id,
                        title=f"Anomaly Detected: {detection.get('anomaly_type', 'unknown')}",
                        description=f"Score {detection.get('anomaly_score', 0):.2f} | Prob {detection.get('attack_probability', 0):.2f}",
                        severity=detection.get("severity", "warning"),
                        metric_type=detection.get("anomaly_type", "anomaly"),
                        source="anomaly_detection",
                        status="open",
                    )
                    db.add(alert)
                    results["alerts_generated"].append(alert.to_dict())

            if self.optimization_engine:
                recommendations = self.optimization_engine.analyze_and_recommend(agent_id, metric_data)
                if recommendations:
                    saved_ids = self.optimization_engine.save_recommendations(recommendations)
                    results["optimizations"] = recommendations

            db.commit()
        except Exception as e:
            logger.error(f"Error during SystemIntegrator processing: {e}")
            try:
                db.rollback()
            except Exception:
                pass

        return results

def get_system_integrator() -> SystemIntegrator:
    """Get the singleton instance of SystemIntegrator."""
    return SystemIntegrator()
