"""
Hybrid Anomaly Detection Engine.

Combines:
  1. Statistical detection  (threshold-based rules)
  2. AI detection           (LSTM prediction error)
  
Also provides AI Explainability — each anomaly explains WHY it was flagged.
"""
import logging
from datetime import datetime
from typing import Dict, List, Any, Optional

logger = logging.getLogger(__name__)

# ── Statistical thresholds ─────────────────────────────────────────────────
THRESHOLDS = {
    "latency_ms":       {"warning": 80,   "critical": 150},
    "packet_loss_pct":  {"warning": 2.0,  "critical": 5.0},
    "jitter_ms":        {"warning": 20,   "critical": 50},
    "cpu_usage":        {"warning": 75,   "critical": 90},
    "ram_usage":        {"warning": 80,   "critical": 95},
    "throughput_mbps":  {"warning": 10,   "critical": 2},   # LOW is bad
}

PREDICTION_ERROR_THRESHOLD = 0.35   # normalised MSE above this → AI anomaly


class HybridAnomalyDetector:
    """
    Hybrid (Statistical + AI) anomaly detector with explainability.
    Designed as a drop-in enhancement for the existing pipeline.
    """

    # ── Statistical detection ──────────────────────────────────────────────
    def detect_statistical(self, metrics: Dict[str, float]) -> List[Dict[str, Any]]:
        """
        Check each metric against predefined thresholds.
        Returns a list of anomaly dicts (may be empty).
        """
        anomalies = []

        checks = {
            "Latency spike":         ("latency_ms",      metrics.get("latency", metrics.get("latency_ms", 0)), "high"),
            "Packet loss increase":  ("packet_loss_pct", metrics.get("packet_loss", metrics.get("packet_loss_pct", 0)), "high"),
            "High jitter":           ("jitter_ms",        metrics.get("jitter",  metrics.get("jitter_ms", 0)),  "medium"),
            "CPU overload":          ("cpu_usage",        metrics.get("cpu_usage", 0),   "high"),
            "RAM overload":          ("ram_usage",        metrics.get("ram_usage", 0),   "medium"),
        }

        for reason, (key, value, impact) in checks.items():
            thresholds = THRESHOLDS.get(key)
            if thresholds is None:
                continue

            # Throughput: LOW is bad
            if key == "throughput_mbps":
                if value < thresholds["critical"]:
                    anomalies.append(self._build(reason, key, value, "critical", "statistical", impact))
                elif value < thresholds["warning"]:
                    anomalies.append(self._build(reason, key, value, "warning", "statistical", impact))
                continue

            if value >= thresholds["critical"]:
                anomalies.append(self._build(reason, key, value, "critical", "statistical", impact))
            elif value >= thresholds["warning"]:
                anomalies.append(self._build(reason, key, value, "warning", "statistical", impact))

        return anomalies

    # ── AI detection (prediction error) ───────────────────────────────────
    def detect_ai(
        self,
        actual: Dict[str, float],
        predicted: Dict[str, float],
        confidence: float = 0.8,
    ) -> Optional[Dict[str, Any]]:
        """
        Compare actual vs predicted values.
        If normalised error exceeds threshold → AI anomaly.
        Returns anomaly dict or None.
        """
        errors = []
        error_details = []

        feature_map = {
            "latency":      ("latency_ms",     100.0),
            "packet_loss":  ("packet_loss_pct", 5.0),
            "throughput":   ("throughput_mbps", 200.0),
            "jitter":       ("jitter_ms",        20.0),
        }

        for canon_key, (label, normaliser) in feature_map.items():
            a = actual.get(canon_key, actual.get(label, 0))
            p = predicted.get(canon_key, predicted.get(label, 0))
            err = abs(a - p) / max(normaliser, 1e-6)
            errors.append(err)
            if err > 0.1:
                direction = "spike" if a > p else "drop"
                error_details.append(
                    f"{label.replace('_', ' ').title()} {direction} "
                    f"(actual={a:.1f}, predicted={p:.1f})"
                )

        if not errors:
            return None

        avg_error = sum(errors) / len(errors)
        if avg_error < PREDICTION_ERROR_THRESHOLD:
            return None

        severity = "critical" if avg_error > 0.6 else "warning"
        reasons = error_details if error_details else ["Significant deviation from predicted pattern"]

        return {
            "type": "ai_prediction_error",
            "method": "ai",
            "severity": severity,
            "normalised_error": round(avg_error, 4),
            "confidence": round(confidence, 3),
            "reasons": reasons,
            "explanation": self._explain_ai(reasons, avg_error),
            "detected_at": datetime.utcnow().isoformat(),
        }

    # ── Combined detection ─────────────────────────────────────────────────
    def detect(
        self,
        agent_id: str,
        metrics: Dict[str, float],
        predicted: Optional[Dict[str, float]] = None,
        prediction_confidence: float = 0.8,
    ) -> Dict[str, Any]:
        """
        Run both detectors and merge results.
        Returns enriched anomaly report with full explainability.
        """
        stat_anomalies = self.detect_statistical(metrics)
        ai_anomaly = None
        if predicted:
            ai_anomaly = self.detect_ai(metrics, predicted, prediction_confidence)

        all_anomalies = list(stat_anomalies)
        if ai_anomaly:
            all_anomalies.append(ai_anomaly)

        is_anomaly = len(all_anomalies) > 0
        severity = self._aggregate_severity(all_anomalies)
        health_score = self._compute_health_score(metrics)

        # Build human-readable explanation
        explanation = self._build_explanation(all_anomalies, metrics, health_score)

        return {
            "agent_id": agent_id,
            "is_anomaly": is_anomaly,
            "severity": severity,
            "health_score": health_score,
            "anomalies_count": len(all_anomalies),
            "anomalies": all_anomalies,
            "explanation": explanation,
            "detected_at": datetime.utcnow().isoformat(),
        }

    # ── Health Score ───────────────────────────────────────────────────────
    def _compute_health_score(self, metrics: Dict[str, float]) -> float:
        """
        Network Health Score = 100 - penalties.
        Formula based on latency, packet loss, CPU usage.
        """
        latency = metrics.get("latency", metrics.get("latency_ms", 25))
        packet_loss = metrics.get("packet_loss", metrics.get("packet_loss_pct", 0))
        cpu = metrics.get("cpu_usage", 40)

        latency_penalty = min(40, max(0, (latency - 30) * 0.3))
        loss_penalty    = min(40, packet_loss * 8)
        cpu_penalty     = min(20, max(0, (cpu - 70) * 0.5))

        score = 100 - latency_penalty - loss_penalty - cpu_penalty
        return round(max(0, min(100, score)), 1)

    # ── Helpers ────────────────────────────────────────────────────────────
    @staticmethod
    def _build(
        reason: str,
        metric_key: str,
        value: float,
        severity: str,
        method: str,
        impact: str,
    ) -> Dict[str, Any]:
        return {
            "type": "statistical_threshold",
            "method": method,
            "severity": severity,
            "metric": metric_key,
            "value": round(value, 3),
            "reason": reason,
            "impact": impact,
            "explanation": f"{reason}: measured {value:.2f} exceeds {severity} threshold",
            "detected_at": datetime.utcnow().isoformat(),
        }

    @staticmethod
    def _explain_ai(reasons: List[str], error: float) -> str:
        lines = ["AI model detected unexpected network behaviour:"]
        for r in reasons:
            lines.append(f"  • {r}")
        lines.append(f"  • Overall prediction error: {error:.1%}")
        return "\n".join(lines)

    @staticmethod
    def _aggregate_severity(anomalies: List[Dict]) -> str:
        if not anomalies:
            return "none"
        severities = [a.get("severity", "info") for a in anomalies]
        if "critical" in severities:
            return "critical"
        if "warning" in severities or "high" in severities:
            return "warning"
        return "info"

    @staticmethod
    def _build_explanation(
        anomalies: List[Dict],
        metrics: Dict[str, float],
        health_score: float,
    ) -> str:
        if not anomalies:
            return f"Network operating normally. Health score: {health_score}/100."

        lines = [f"⚠ {len(anomalies)} anomaly(ies) detected. Health score: {health_score}/100."]
        for a in anomalies:
            method = a.get("method", "").upper()
            reason = a.get("reason") or (a.get("reasons") or ["Unknown"])[0]
            sev = a.get("severity", "warning").upper()
            lines.append(f"  [{method}][{sev}] {reason}")
        return "\n".join(lines)


# Module-level singleton
_hybrid_detector: Optional[HybridAnomalyDetector] = None


def get_hybrid_detector() -> HybridAnomalyDetector:
    global _hybrid_detector
    if _hybrid_detector is None:
        _hybrid_detector = HybridAnomalyDetector()
    return _hybrid_detector
