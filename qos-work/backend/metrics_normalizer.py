"""Canonical metric normalization for ingestion, analytics, and ML."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, Mapping, Optional


METRIC_ALIASES = {
    "agent_id": ("agent_id", "agentId"),
    "location": ("location", "site"),
    "timestamp": ("timestamp", "ts", "time", "collected_at", "collectedAt"),
    "latency": ("latency",),
    "jitter": ("jitter",),
    "packet_loss": ("packet_loss", "packetLoss", "packetloss", "loss"),
    "throughput": ("throughput", "bandwidth", "bw"),
    "cpu_usage": ("cpu_usage", "cpu", "cpuPercent", "cpu_pct"),
    "ram_usage": ("ram_usage", "ram", "memory", "memory_usage", "ramPercent"),
    "active_connections": ("active_connections", "connections", "activeConnections", "connection_count"),
}

QOS_FEATURE_FIELDS = ("latency", "packet_loss", "throughput", "jitter")
SYSTEM_FEATURE_FIELDS = ("cpu_usage", "ram_usage", "active_connections")


def _pick_value(payload: Mapping[str, Any], *aliases: str) -> Any:
    """Return the first non-empty value across aliases."""
    for alias in aliases:
        if alias in payload:
            value = payload[alias]
            if value not in (None, ""):
                return value
    return None


def _parse_number(value: Any) -> Optional[float]:
    """Parse numeric telemetry values, tolerating common unit suffixes."""
    if value in (None, ""):
        return None

    if isinstance(value, bool):
        return float(value)

    if isinstance(value, (int, float)):
        return float(value)

    if isinstance(value, str):
        cleaned = value.strip().lower()
        for token in ("mbps", "ms", "%"):
            cleaned = cleaned.replace(token, "")
        cleaned = cleaned.strip()
        if not cleaned:
            return None
        return float(cleaned)

    raise ValueError(f"Unsupported numeric value: {value!r}")


def _clamp(value: Optional[float], *, minimum: Optional[float] = None, maximum: Optional[float] = None) -> Optional[float]:
    """Clamp values to sane ranges."""
    if value is None:
        return None

    if minimum is not None:
        value = max(minimum, value)
    if maximum is not None:
        value = min(maximum, value)
    return value


def normalize_timestamp(value: Any) -> float:
    """Normalize timestamps to unix seconds."""
    if value in (None, ""):
        return datetime.utcnow().timestamp()

    if isinstance(value, datetime):
        return value.timestamp()

    if isinstance(value, (int, float)):
        numeric = float(value)
        if numeric > 1_000_000_000_000:
            numeric /= 1000.0
        return numeric

    if isinstance(value, str):
        text = value.strip()
        if not text:
            return datetime.utcnow().timestamp()

        try:
            return normalize_timestamp(float(text))
        except ValueError:
            pass

        try:
            return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()
        except ValueError as exc:
            raise ValueError(f"Invalid timestamp format: {value!r}") from exc

    raise ValueError(f"Unsupported timestamp value: {value!r}")


def normalize_metric_payload(payload: Mapping[str, Any]) -> Dict[str, Any]:
    """Normalize agent telemetry into the canonical schema used by ML and analytics."""
    normalized = {
        "agent_id": _pick_value(payload, *METRIC_ALIASES["agent_id"]),
        "location": _pick_value(payload, *METRIC_ALIASES["location"]),
        "timestamp": normalize_timestamp(_pick_value(payload, *METRIC_ALIASES["timestamp"])),
        "latency": _clamp(_parse_number(_pick_value(payload, *METRIC_ALIASES["latency"])), minimum=0.0),
        "jitter": _clamp(_parse_number(_pick_value(payload, *METRIC_ALIASES["jitter"])), minimum=0.0),
        "packet_loss": _clamp(_parse_number(_pick_value(payload, *METRIC_ALIASES["packet_loss"])), minimum=0.0, maximum=100.0),
        "throughput": _clamp(_parse_number(_pick_value(payload, *METRIC_ALIASES["throughput"])), minimum=0.0),
        "cpu_usage": _clamp(_parse_number(_pick_value(payload, *METRIC_ALIASES["cpu_usage"])), minimum=0.0, maximum=100.0),
        "ram_usage": _clamp(_parse_number(_pick_value(payload, *METRIC_ALIASES["ram_usage"])), minimum=0.0, maximum=100.0),
        "active_connections": _clamp(_parse_number(_pick_value(payload, *METRIC_ALIASES["active_connections"])), minimum=0.0),
    }

    if normalized["active_connections"] is not None:
        normalized["active_connections"] = int(round(normalized["active_connections"]))

    return normalized


def qos_feature_payload(payload: Mapping[str, Any]) -> Dict[str, float]:
    """Extract the canonical QoS feature vector expected by the LSTM predictor."""
    normalized = normalize_metric_payload(payload)
    return {field: float(normalized.get(field) or 0.0) for field in QOS_FEATURE_FIELDS}
