"""Synthetic Algeria Telecom network model used when live fleet data is unavailable."""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any, Dict, Iterable, List, Optional


CORE_CITY = "Alger"
DEFAULT_VERSION = "AT Edge 2.6.1"


CITY_PROFILES: Dict[str, Dict[str, Any]] = {
    "Alger": {"region": "Centre", "zone": "metro", "base_latency": 16.0, "base_bandwidth": 195.0, "base_loss": 0.12, "base_jitter": 2.4, "x": 54.0, "y": 18.0, "backhaul": "Fibre metro 400G", "hub": "Backbone Centre"},
    "Blida": {"region": "Centre", "zone": "metro", "base_latency": 20.0, "base_bandwidth": 164.0, "base_loss": 0.22, "base_jitter": 3.2, "x": 49.0, "y": 28.0, "backhaul": "Metro-Ethernet 200G", "hub": "Backbone Centre"},
    "Tizi Ouzou": {"region": "Centre", "zone": "coastal", "base_latency": 24.0, "base_bandwidth": 146.0, "base_loss": 0.28, "base_jitter": 4.2, "x": 66.0, "y": 18.0, "backhaul": "Fibre montagne 100G", "hub": "Alger"},
    "Bejaia": {"region": "Est", "zone": "coastal", "base_latency": 29.0, "base_bandwidth": 138.0, "base_loss": 0.32, "base_jitter": 4.6, "x": 73.0, "y": 19.5, "backhaul": "Backbone cotier 100G", "hub": "Constantine"},
    "Setif": {"region": "Est", "zone": "highlands", "base_latency": 34.0, "base_bandwidth": 126.0, "base_loss": 0.48, "base_jitter": 5.8, "x": 68.0, "y": 31.0, "backhaul": "MPLS aggregation 80G", "hub": "Constantine"},
    "Constantine": {"region": "Est", "zone": "highlands", "base_latency": 37.0, "base_bandwidth": 132.0, "base_loss": 0.52, "base_jitter": 6.2, "x": 80.0, "y": 28.0, "backhaul": "Backbone Est 120G", "hub": "Backbone Est"},
    "Annaba": {"region": "Est", "zone": "coastal", "base_latency": 31.0, "base_bandwidth": 142.0, "base_loss": 0.34, "base_jitter": 4.8, "x": 90.0, "y": 23.0, "backhaul": "Fibre portuaire 100G", "hub": "Constantine"},
    "Batna": {"region": "Est", "zone": "highlands", "base_latency": 42.0, "base_bandwidth": 112.0, "base_loss": 0.72, "base_jitter": 7.2, "x": 77.0, "y": 38.0, "backhaul": "MPLS regional 60G", "hub": "Constantine"},
    "Oran": {"region": "Ouest", "zone": "coastal", "base_latency": 27.0, "base_bandwidth": 148.0, "base_loss": 0.31, "base_jitter": 4.1, "x": 18.0, "y": 23.0, "backhaul": "Backbone Ouest 120G", "hub": "Backbone Ouest"},
    "Mostaganem": {"region": "Ouest", "zone": "coastal", "base_latency": 30.0, "base_bandwidth": 136.0, "base_loss": 0.35, "base_jitter": 4.7, "x": 25.0, "y": 24.0, "backhaul": "Fibre cotiere 80G", "hub": "Oran"},
    "Chlef": {"region": "Ouest", "zone": "coastal", "base_latency": 28.0, "base_bandwidth": 140.0, "base_loss": 0.33, "base_jitter": 4.4, "x": 33.0, "y": 24.0, "backhaul": "Transit national 80G", "hub": "Alger"},
    "Tlemcen": {"region": "Ouest", "zone": "border", "base_latency": 38.0, "base_bandwidth": 118.0, "base_loss": 0.68, "base_jitter": 6.5, "x": 9.0, "y": 21.0, "backhaul": "Interco frontaliere 40G", "hub": "Oran"},
    "Tiaret": {"region": "Ouest", "zone": "highlands", "base_latency": 44.0, "base_bandwidth": 102.0, "base_loss": 0.82, "base_jitter": 7.5, "x": 24.0, "y": 36.0, "backhaul": "Aggregation hauts plateaux 40G", "hub": "Oran"},
    "Biskra": {"region": "Sud", "zone": "gateway", "base_latency": 55.0, "base_bandwidth": 88.0, "base_loss": 1.12, "base_jitter": 9.8, "x": 69.0, "y": 55.0, "backhaul": "Gateway Sud 30G", "hub": "Batna"},
    "Ghardaia": {"region": "Sud", "zone": "desert", "base_latency": 62.0, "base_bandwidth": 76.0, "base_loss": 1.36, "base_jitter": 11.2, "x": 44.0, "y": 59.0, "backhaul": "Backhaul desert 20G", "hub": "Alger"},
    "Ouargla": {"region": "Sud", "zone": "desert", "base_latency": 70.0, "base_bandwidth": 68.0, "base_loss": 1.62, "base_jitter": 12.4, "x": 56.0, "y": 70.0, "backhaul": "Microwave + fibre 20G", "hub": "Ghardaia"},
    "Adrar": {"region": "Sud", "zone": "remote", "base_latency": 92.0, "base_bandwidth": 48.0, "base_loss": 2.18, "base_jitter": 15.0, "x": 18.0, "y": 78.0, "backhaul": "Satellite secours 10G", "hub": "Ghardaia"},
}


DEMO_AGENT_SPECS: List[Dict[str, Any]] = [
    {"agent_id": "at-alger-centre-01", "name": "AT Alger Centre", "location": "Alger", "site_type": "Core MPLS", "description": "Noeud coeur du backbone national.", "role": "core"},
    {"agent_id": "at-alger-est-01", "name": "AT Alger Est", "location": "Alger", "site_type": "Aggregation", "description": "Collecte metro et trafic entreprise.", "role": "aggregation"},
    {"agent_id": "at-blida-dc-01", "name": "AT Blida DC", "location": "Blida", "site_type": "Datacenter edge", "description": "Point de service cloud et cache national.", "role": "service"},
    {"agent_id": "at-tizi-access-01", "name": "AT Tizi Ouzou", "location": "Tizi Ouzou", "site_type": "Access fibre", "description": "Supervision acces FTTH Kabylie.", "role": "access"},
    {"agent_id": "at-bejaia-fibre-01", "name": "AT Bejaia Fibre", "location": "Bejaia", "site_type": "Backbone cotier", "description": "Transit cotier Est et trafic portuaire.", "role": "backbone"},
    {"agent_id": "at-setif-core-01", "name": "AT Setif Transit", "location": "Setif", "site_type": "Transit", "description": "Noeud hauts plateaux pour transit regional.", "role": "transit"},
    {"agent_id": "at-constantine-core-01", "name": "AT Constantine Core", "location": "Constantine", "site_type": "Core regional", "description": "Hub principal de l'Est.", "role": "core"},
    {"agent_id": "at-annaba-port-01", "name": "AT Annaba Port", "location": "Annaba", "site_type": "Port edge", "description": "Trafic portuaire, industrie et export.", "role": "service"},
    {"agent_id": "at-batna-edge-01", "name": "AT Batna Highlands", "location": "Batna", "site_type": "Regional edge", "description": "Collecte hauts plateaux Est.", "role": "aggregation"},
    {"agent_id": "at-oran-core-01", "name": "AT Oran Hub", "location": "Oran", "site_type": "Core regional", "description": "Hub principal de l'Ouest.", "role": "core"},
    {"agent_id": "at-mosta-coast-01", "name": "AT Mostaganem Coast", "location": "Mostaganem", "site_type": "Coastal edge", "description": "Sortie cotier Ouest et clients B2B.", "role": "service"},
    {"agent_id": "at-chlef-backbone-01", "name": "AT Chlef Backbone", "location": "Chlef", "site_type": "Backbone transit", "description": "Transit Ouest vers Alger.", "role": "backbone"},
    {"agent_id": "at-tlemcen-border-01", "name": "AT Tlemcen Border", "location": "Tlemcen", "site_type": "Border edge", "description": "Frontiere Ouest et interco regionale.", "role": "edge"},
    {"agent_id": "at-tiaret-agg-01", "name": "AT Tiaret Aggregation", "location": "Tiaret", "site_type": "Aggregation", "description": "Aggregation hauts plateaux Ouest.", "role": "aggregation"},
    {"agent_id": "at-biskra-gateway-01", "name": "AT Biskra Gateway", "location": "Biskra", "site_type": "Gateway Sud", "description": "Passerelle Nord-Sud et backbone desert.", "role": "gateway"},
    {"agent_id": "at-ghardaia-south-01", "name": "AT Ghardaia Core Sud", "location": "Ghardaia", "site_type": "Core Sud", "description": "Hub de repartition du Sud.", "role": "core"},
    {"agent_id": "at-ouargla-energy-01", "name": "AT Ouargla Energy", "location": "Ouargla", "site_type": "Industrial edge", "description": "Sites energie et trafic industriel.", "role": "service"},
    {"agent_id": "at-adrar-remote-01", "name": "AT Adrar Remote", "location": "Adrar", "site_type": "Remote access", "description": "Site eloigne avec secours satellite.", "role": "remote"},
]


FAULT_SCENARIOS: Dict[str, Dict[str, Any]] = {
    "core_congestion": {"label": "Congestion coeur MPLS", "status": "warning", "latency_delta": 34.0, "bandwidth_delta": -38.0, "loss_delta": 0.85, "jitter_delta": 7.5, "anomaly": "lstm_latency_drift", "severity": "warning", "optimization": "Activer le reroutage QoS vers le coeur de secours."},
    "fibre_cut": {"label": "Coupure fibre regionale", "status": "offline", "latency_delta": 88.0, "bandwidth_delta": -72.0, "loss_delta": 2.4, "jitter_delta": 16.0, "anomaly": "lstm_backhaul_break", "severity": "critical", "optimization": "Basculer sur lien de secours et ouvrir incident transport."},
    "desert_backhaul": {"label": "Instabilite backhaul Sud", "status": "warning", "latency_delta": 46.0, "bandwidth_delta": -28.0, "loss_delta": 1.6, "jitter_delta": 12.0, "anomaly": "lstm_packet_loss_spike", "severity": "critical", "optimization": "Basculer trafic prioritaire sur faisceau reserve."},
    "power_instability": {"label": "Micro-coupures electriques", "status": "warning", "latency_delta": 22.0, "bandwidth_delta": -19.0, "loss_delta": 0.7, "jitter_delta": 6.5, "anomaly": "lstm_resource_instability", "severity": "warning", "optimization": "Transfert charge vers noeud voisin et supervision energie."},
}


_runtime_state: Dict[str, Dict[str, Any]] = {}
_runtime_logs: defaultdict[str, List[Dict[str, Any]]] = defaultdict(list)


def _agent_seed(agent_id: str) -> int:
    return sum((index + 1) * ord(char) for index, char in enumerate(agent_id))


def _spec_index(agent_id: str) -> int:
    for index, spec in enumerate(DEMO_AGENT_SPECS):
        if spec["agent_id"] == agent_id:
            return index
    return 0


def _ensure_runtime_state(agent_id: str) -> Dict[str, Any]:
    return _runtime_state.setdefault(agent_id, {"disabled": False, "restart_until": None, "fault": None, "fault_until": None})


def _now() -> datetime:
    return datetime.utcnow()


def _hash_wave(when: datetime, agent_id: str, period_minutes: int, amplitude: float, offset: float = 0.0) -> float:
    seed = _agent_seed(agent_id)
    minutes = when.toordinal() * 1440 + when.hour * 60 + when.minute
    phase = ((minutes + seed) / period_minutes) * math.tau
    return math.sin(phase) * amplitude + offset


def _profile(spec: Dict[str, Any]) -> Dict[str, Any]:
    return CITY_PROFILES[spec["location"]]


def _scenario_for_spec(spec: Dict[str, Any]) -> str:
    profile = _profile(spec)
    if profile["region"] == "Sud":
        return "desert_backhaul"
    if spec["location"] in {"Annaba", "Bejaia", "Mostaganem"}:
        return "fibre_cut"
    if spec["role"] == "core":
        return "core_congestion"
    return "power_instability"


def _push_runtime_log(agent_id: str, level: str, message: str, when: Optional[datetime] = None) -> None:
    _runtime_logs[agent_id].insert(0, {"timestamp": (when or _now()).isoformat(), "level": level.upper(), "message": message})
    del _runtime_logs[agent_id][40:]


def _resolve_fault(state: Dict[str, Any], when: datetime) -> Optional[Dict[str, Any]]:
    fault_key = state.get("fault")
    fault_until = state.get("fault_until")
    if not fault_key or not fault_until or when >= fault_until:
        state["fault"] = None
        state["fault_until"] = None
        return None
    return FAULT_SCENARIOS[fault_key]


def _admin_overrides(spec: Dict[str, Any], when: datetime) -> Dict[str, Any]:
    state = _ensure_runtime_state(spec["agent_id"])
    fault = _resolve_fault(state, when)
    restart_until = state.get("restart_until")
    restarting = bool(restart_until and when < restart_until)
    if restart_until and when >= restart_until:
        state["restart_until"] = None
        restarting = False
    return {"disabled": bool(state.get("disabled")), "fault": fault, "restarting": restarting}


def _default_optimization_hint(spec: Dict[str, Any], predicted_latency: float, packet_loss: Optional[float]) -> str:
    if predicted_latency >= 100:
        return "Activer la priorisation QoS et rerouter le trafic sensible."
    if packet_loss is not None and packet_loss >= 1.0:
        return "Verifier la file d'attente uplink et reequilibrer le trafic."
    if spec["role"] in {"core", "backbone"}:
        return "Maintenir la reserve backbone et surveiller la saturation."
    return "Aucune optimisation urgente."


def _metric_snapshot(spec: Dict[str, Any], when: Optional[datetime] = None) -> Dict[str, Any]:
    current = when or _now()
    profile = _profile(spec)
    overrides = _admin_overrides(spec, current)

    load = 1.0 if 18 <= current.hour <= 22 else 0.0
    pulse = _hash_wave(current, spec["agent_id"], 180, 1.0)
    drift = _hash_wave(current, spec["agent_id"], 720, 1.0)

    latency = profile["base_latency"] + max(0.0, load * 7.5) + pulse * 4.5 + drift * 6.0
    bandwidth = profile["base_bandwidth"] - max(0.0, load * 12.0) + pulse * 7.0 - max(0.0, drift) * 10.0
    packet_loss = profile["base_loss"] + max(0.0, pulse * 0.35) + max(0.0, drift * 0.25)
    jitter = profile["base_jitter"] + abs(pulse) * 2.8 + max(0.0, drift * 2.2)

    fault = overrides["fault"]
    status = "online"
    if fault:
        latency += fault["latency_delta"]
        bandwidth += fault["bandwidth_delta"]
        packet_loss += fault["loss_delta"]
        jitter += fault["jitter_delta"]
        status = fault["status"]
    elif overrides["restarting"]:
        latency += 14.0
        packet_loss += 0.45
        jitter += 4.2
        bandwidth -= 8.0
        status = "warning"

    if overrides["disabled"]:
        status = "offline"
        latency = None
        bandwidth = 0.0
        packet_loss = None
        jitter = None

    cpu_usage = 34.0 + max(0.0, load * 10.0) + abs(pulse) * 16.0 + max(0.0, drift) * 9.0
    ram_usage = 48.0 + abs(drift) * 12.0 + max(0.0, load * 6.0)
    active_connections = int(max(24, profile["base_bandwidth"] * 3.2 + pulse * 42 + load * 88))

    predicted_latency = (latency or profile["base_latency"]) + 6.0 + max(0.0, drift * 12.0) + max(0.0, load * 8.0)
    prediction_confidence = round(min(0.96, max(0.62, 0.74 + abs(drift) * 0.12 + (0.08 if fault else 0.0))), 2)

    anomalies = 0
    active_alerts = 0
    pending_optimizations = 0
    anomaly_label = "LSTM stable"
    anomaly_severity = "info"

    if fault:
        anomalies = 2 if fault["severity"] == "warning" else 3
        active_alerts = 1 if fault["severity"] == "warning" else 2
        pending_optimizations = 1
        anomaly_label = fault["anomaly"].replace("_", " ")
        anomaly_severity = fault["severity"]
    elif latency is not None and predicted_latency > max(latency + 12.0, 75.0):
        anomalies = 1
        active_alerts = 1 if predicted_latency >= 78.0 else 0
        pending_optimizations = 1 if predicted_latency >= 85.0 or packet_loss >= 1.0 else 0
        anomaly_label = "lstm latency drift"
        anomaly_severity = "critical" if predicted_latency >= 110.0 else "warning"
    elif packet_loss is not None and packet_loss >= 1.2:
        anomalies = 1
        active_alerts = 1
        pending_optimizations = 1
        anomaly_label = "lstm packet loss spike"
        anomaly_severity = "warning"

    health_score = 100.0
    if latency is not None:
        health_score -= max(0.0, latency - 18.0) * 0.42
    if packet_loss is not None:
        health_score -= packet_loss * 11.5
    if jitter is not None:
        health_score -= max(0.0, jitter - 3.0) * 1.2
    health_score -= max(0.0, 110.0 - max(bandwidth, 0.0)) * 0.16
    health_score -= active_alerts * 6.0 + anomalies * 4.0
    if status == "offline":
        health_score = min(health_score, 12.0)
    elif status == "warning":
        health_score -= 7.0
    health_score = max(4.0, min(99.0, round(health_score)))

    if status == "offline":
        last_seen = (current - timedelta(minutes=11)).isoformat()
    elif overrides["restarting"]:
        last_seen = (current - timedelta(seconds=75)).isoformat()
    else:
        last_seen = (current - timedelta(seconds=18 + (_spec_index(spec["agent_id"]) % 9))).isoformat()

    return {
        "latency": round(latency, 2) if latency is not None else None,
        "bandwidth": round(max(0.0, bandwidth), 2),
        "packet_loss": round(packet_loss, 2) if packet_loss is not None else None,
        "jitter": round(jitter, 2) if jitter is not None else None,
        "cpu_usage": round(min(96.0, cpu_usage), 2),
        "ram_usage": round(min(93.0, ram_usage), 2),
        "active_connections": active_connections,
        "status": status,
        "health_score": int(health_score),
        "anomalies_24h": anomalies,
        "active_alerts": active_alerts,
        "pending_optimizations": pending_optimizations,
        "predicted_latency_ms": round(predicted_latency, 2),
        "prediction_confidence": prediction_confidence,
        "lstm_anomaly_label": anomaly_label,
        "lstm_anomaly_severity": anomaly_severity,
        "last_seen": last_seen,
        "fault_label": fault["label"] if fault else None,
        "optimization_hint": (fault or {}).get("optimization") if fault else _default_optimization_hint(spec, predicted_latency, packet_loss),
    }


def _agent_payload(spec: Dict[str, Any], when: Optional[datetime] = None) -> Dict[str, Any]:
    current = when or _now()
    profile = _profile(spec)
    metrics = _metric_snapshot(spec, current)
    state = _ensure_runtime_state(spec["agent_id"])

    return {
        "id": f"demo-{spec['agent_id']}",
        "agent_id": spec["agent_id"],
        "name": spec["name"],
        "location": spec["location"],
        "region": profile["region"],
        "wilaya": spec["location"],
        "ip_address": f"10.{16 + _spec_index(spec['agent_id'])}.0.{11 + _spec_index(spec['agent_id'])}",
        "description": spec["description"],
        "site_type": spec["site_type"],
        "topology_role": spec["role"],
        "network_profile": f"{profile['region']} / {profile['zone']}",
        "backhaul": profile["backhaul"],
        "hub_name": profile["hub"],
        "coords": {"x": profile["x"], "y": profile["y"]},
        "is_enabled": not state.get("disabled", False),
        "uptime": float((48 + _spec_index(spec["agent_id"]) * 7) * 3600),
        "version": DEFAULT_VERSION,
        "status": metrics["status"],
        "last_seen": metrics["last_seen"],
        "created_at": (current - timedelta(days=40 + _spec_index(spec["agent_id"]))).isoformat(),
        "latency": metrics["latency"],
        "packet_loss": metrics["packet_loss"],
        "jitter": metrics["jitter"],
        "cpu_usage": metrics["cpu_usage"],
        "ram_usage": metrics["ram_usage"],
        "bandwidth": metrics["bandwidth"],
        "active_connections": metrics["active_connections"],
        "health_score": metrics["health_score"],
        "anomalies_24h": metrics["anomalies_24h"],
        "active_alerts": metrics["active_alerts"],
        "pending_optimizations": metrics["pending_optimizations"],
        "predicted_latency_ms": metrics["predicted_latency_ms"],
        "prediction_confidence": metrics["prediction_confidence"],
        "lstm_anomaly_label": metrics["lstm_anomaly_label"],
        "lstm_anomaly_severity": metrics["lstm_anomaly_severity"],
        "fault_label": metrics["fault_label"],
        "optimization_hint": metrics["optimization_hint"],
        "synthetic": True,
    }


def list_demo_agents(*, status: Optional[str] = None, location: Optional[str] = None, limit: Optional[int] = None, now: Optional[datetime] = None) -> List[Dict[str, Any]]:
    current = now or _now()
    agents = [_agent_payload(spec, current) for spec in DEMO_AGENT_SPECS]
    if status:
        agents = [agent for agent in agents if agent["status"] == status]
    if location:
        agents = [agent for agent in agents if agent["location"] == location]
    if limit:
        agents = agents[:limit]
    return agents


def get_demo_agent(agent_id: str, now: Optional[datetime] = None) -> Optional[Dict[str, Any]]:
    current = now or _now()
    for spec in DEMO_AGENT_SPECS:
        if spec["agent_id"] == agent_id:
            return _agent_payload(spec, current)
    return None


def get_demo_agents_status(now: Optional[datetime] = None) -> List[Dict[str, Any]]:
    current = now or _now()
    statuses = []
    for agent in list_demo_agents(now=current):
        last_seen = datetime.fromisoformat(agent["last_seen"]) if agent.get("last_seen") else None
        delta = (current - last_seen).total_seconds() if last_seen else None
        statuses.append({"agent_id": agent["agent_id"], "name": agent["name"], "location": agent["location"], "status": agent["status"], "last_seen": agent["last_seen"], "uptime_seconds": int(agent["uptime"] or 0), "version": agent["version"], "seconds_since_heartbeat": round(delta, 1) if delta is not None else None})
    return statuses


def _history_points(spec: Dict[str, Any], *, hours: int = 12, interval_minutes: int = 30) -> List[Dict[str, Any]]:
    now = _now().replace(second=0, microsecond=0)
    points: List[Dict[str, Any]] = []
    total = max(8, int((hours * 60) / interval_minutes))
    for offset in range(total - 1, -1, -1):
        point_time = now - timedelta(minutes=offset * interval_minutes)
        payload = _agent_payload(spec, point_time)
        points.append({"timestamp": point_time.isoformat(), "latency": payload["latency"], "packet_loss": payload["packet_loss"], "bandwidth": payload["bandwidth"], "jitter": payload["jitter"], "health_score": payload["health_score"], "predicted_latency_ms": payload["predicted_latency_ms"]})
    return points


def _demo_alerts_for_agent(agent: Dict[str, Any]) -> List[Dict[str, Any]]:
    alerts: List[Dict[str, Any]] = []
    now = _now()
    if agent["active_alerts"] >= 1:
        alerts.append({"id": f"demo-alert-{agent['agent_id']}-latency", "agent_id": agent["agent_id"], "title": f"{agent['location']} - degradation QoS", "description": f"Latence future estimee a {agent['predicted_latency_ms']} ms sur {agent['site_type'].lower()}.", "severity": "critical" if agent["status"] == "offline" or agent["predicted_latency_ms"] >= 110 else "warning", "metric_type": "latency", "threshold_value": 80.0, "actual_value": agent["predicted_latency_ms"], "status": "open", "source": "ml_prediction", "created_at": (now - timedelta(minutes=18 + _spec_index(agent["agent_id"]) * 3)).isoformat(), "resolved_at": None})
    if agent["fault_label"]:
        alerts.append({"id": f"demo-alert-{agent['agent_id']}-fault", "agent_id": agent["agent_id"], "title": agent["fault_label"], "description": agent["optimization_hint"], "severity": "critical" if agent["status"] == "offline" else "warning", "metric_type": "backhaul", "threshold_value": None, "actual_value": agent["latency"], "status": "open", "source": "system", "created_at": (now - timedelta(minutes=7)).isoformat(), "resolved_at": None})
    return alerts


def _demo_anomalies_for_agent(agent: Dict[str, Any]) -> List[Dict[str, Any]]:
    if agent["anomalies_24h"] <= 0:
        return []
    now = _now()
    items = [{"id": f"demo-anomaly-{agent['agent_id']}-1", "agentId": agent["agent_id"], "type": agent["lstm_anomaly_label"], "severity": agent["lstm_anomaly_severity"], "description": f"LSTM a detecte une derive sur {agent['location']} ({agent['site_type'].lower()}).", "confidence": agent["prediction_confidence"], "createdAt": (now - timedelta(minutes=12)).isoformat(), "actualValue": agent["latency"], "thresholdValue": 75.0}]
    if agent["fault_label"]:
        items.append({"id": f"demo-anomaly-{agent['agent_id']}-2", "agentId": agent["agent_id"], "type": "lstm_backhaul_instability", "severity": "critical" if agent["status"] == "offline" else "warning", "description": f"Correlation LSTM avec incident backhaul: {agent['fault_label'].lower()}.", "confidence": min(0.99, agent["prediction_confidence"] + 0.07), "createdAt": (now - timedelta(minutes=8)).isoformat(), "actualValue": agent["packet_loss"], "thresholdValue": 1.2})
    return items[: agent["anomalies_24h"]]


def _demo_predictions_for_agent(agent: Dict[str, Any]) -> List[Dict[str, Any]]:
    now = _now()
    return [{"id": f"demo-pred-{agent['agent_id']}", "agent_id": agent["agent_id"], "prediction_type": "qos_forecast", "title": f"Forecast QoS {agent['location']}", "description": f"Latence attendue a 15 min: {agent['predicted_latency_ms']} ms.", "predicted_at": (now - timedelta(minutes=4)).isoformat(), "expected_at": (now + timedelta(minutes=15)).isoformat(), "confidence": agent["prediction_confidence"], "status": "active", "predicted_value": agent["predicted_latency_ms"], "metric_name": "latency", "created_at": (now - timedelta(minutes=4)).isoformat()}]


def _demo_optimizations_for_agent(agent: Dict[str, Any]) -> List[Dict[str, Any]]:
    if agent["pending_optimizations"] <= 0:
        return []
    category = "routing" if agent["predicted_latency_ms"] >= 95 else "bandwidth"
    return [{"id": f"demo-opt-{agent['agent_id']}", "agent_id": agent["agent_id"], "title": f"Optimisation {agent['location']}", "description": agent["optimization_hint"], "optimization_type": "rerouting" if category == "routing" else "bandwidth_allocation", "category": category, "priority": 5 if agent["status"] == "offline" else 4, "expected_improvement": 18.0 if category == "routing" else 11.0, "status": "pending", "created_at": (_now() - timedelta(minutes=6)).isoformat(), "applied_at": None}]


def get_demo_alerts(*, agent_id: Optional[str] = None, status: Optional[str] = None, severity: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
    alerts: List[Dict[str, Any]] = []
    for agent in list_demo_agents():
        if agent_id and agent["agent_id"] != agent_id:
            continue
        alerts.extend(_demo_alerts_for_agent(agent))
    if status:
        alerts = [item for item in alerts if item.get("status") == status]
    if severity:
        alerts = [item for item in alerts if item.get("severity") == severity]
    alerts.sort(key=lambda item: item["created_at"], reverse=True)
    return alerts[:limit]


def get_demo_anomalies(*, agent_id: Optional[str] = None, limit: int = 100) -> List[Dict[str, Any]]:
    anomalies: List[Dict[str, Any]] = []
    for agent in list_demo_agents():
        if agent_id and agent["agent_id"] != agent_id:
            continue
        anomalies.extend(_demo_anomalies_for_agent(agent))
    anomalies.sort(key=lambda item: item["createdAt"], reverse=True)
    return anomalies[:limit]


def get_demo_predictions(*, agent_id: Optional[str] = None, status: Optional[str] = None, prediction_type: Optional[str] = None, min_confidence: float = 0.0, limit: int = 50) -> List[Dict[str, Any]]:
    predictions: List[Dict[str, Any]] = []
    for agent in list_demo_agents():
        if agent_id and agent["agent_id"] != agent_id:
            continue
        predictions.extend(_demo_predictions_for_agent(agent))
    if status:
        predictions = [item for item in predictions if item.get("status") == status]
    if prediction_type:
        predictions = [item for item in predictions if item.get("prediction_type") == prediction_type]
    predictions = [item for item in predictions if float(item.get("confidence") or 0.0) >= min_confidence]
    predictions.sort(key=lambda item: item["predicted_at"], reverse=True)
    return predictions[:limit]


def get_demo_optimizations(*, agent_id: Optional[str] = None, status: Optional[str] = None, category: Optional[str] = None, min_priority: Optional[int] = None, limit: int = 50) -> List[Dict[str, Any]]:
    optimizations: List[Dict[str, Any]] = []
    for agent in list_demo_agents():
        if agent_id and agent["agent_id"] != agent_id:
            continue
        optimizations.extend(_demo_optimizations_for_agent(agent))
    if status:
        optimizations = [item for item in optimizations if item.get("status") == status]
    if category:
        optimizations = [item for item in optimizations if item.get("category") == category]
    if min_priority is not None:
        optimizations = [item for item in optimizations if int(item.get("priority") or 0) >= min_priority]
    optimizations.sort(key=lambda item: (item["priority"], item["created_at"]), reverse=True)
    return optimizations[:limit]


def get_demo_agent_logs(agent_id: str, *, limit: int = 200) -> List[Dict[str, Any]]:
    agent = get_demo_agent(agent_id)
    if not agent:
        return []
    now = _now()
    logs = list(_runtime_logs.get(agent_id, []))
    auto_logs = [
        {"timestamp": (now - timedelta(minutes=3)).isoformat(), "level": "INFO", "message": f"Polling metrics on {agent['site_type'].lower()} ({agent['location']})."},
        {"timestamp": (now - timedelta(minutes=7)).isoformat(), "level": "INFO", "message": f"Predicted latency window updated to {agent['predicted_latency_ms']} ms."},
        {"timestamp": (now - timedelta(minutes=11)).isoformat(), "level": "WARNING" if agent["anomalies_24h"] else "INFO", "message": agent["fault_label"] or agent["lstm_anomaly_label"]},
    ]
    merged = logs + auto_logs
    merged.sort(key=lambda item: item["timestamp"], reverse=True)
    return [{"created_at": item["timestamp"], "level": item["level"], "message": item["message"]} for item in merged[:limit]]


def apply_demo_action(agent_id: str, action: str) -> Optional[Dict[str, Any]]:
    agent = get_demo_agent(agent_id)
    if not agent:
        return None
    state = _ensure_runtime_state(agent_id)
    now = _now()
    if action == "restart":
        state["disabled"] = False
        state["restart_until"] = now + timedelta(minutes=2)
        _push_runtime_log(agent_id, "warning", "Restart admin declenche. Fenetre de reprise en cours.", now)
        return {"status": "success", "message": f"Restart sequence launched for {agent_id}"}
    if action == "disable":
        state["disabled"] = True
        state["fault"] = None
        state["fault_until"] = None
        _push_runtime_log(agent_id, "critical", "Agent desactive par l'administrateur.", now)
        return {"status": "success", "message": f"Agent {agent_id} disabled"}
    if action == "enable":
        state["disabled"] = False
        state["restart_until"] = now + timedelta(seconds=45)
        _push_runtime_log(agent_id, "info", "Agent reactive, reprise progressive du trafic.", now)
        return {"status": "success", "message": f"Agent {agent_id} enabled"}
    if action in {"simulate-outage", "simulate-failure"}:
        spec = next(spec for spec in DEMO_AGENT_SPECS if spec["agent_id"] == agent_id)
        scenario = _scenario_for_spec(spec)
        state["disabled"] = False
        state["fault"] = scenario
        state["fault_until"] = now + timedelta(minutes=18)
        _push_runtime_log(agent_id, "critical", f"Panne simulee: {FAULT_SCENARIOS[scenario]['label']}.", now)
        return {"status": "success", "message": f"Panne simulee sur {agent_id}: {FAULT_SCENARIOS[scenario]['label']}", "scenario": FAULT_SCENARIOS[scenario]["label"], "until": state["fault_until"].isoformat()}
    return None


def get_demo_agent_details(agent_id: str) -> Optional[Dict[str, Any]]:
    spec = next((item for item in DEMO_AGENT_SPECS if item["agent_id"] == agent_id), None)
    if not spec:
        return None
    agent = _agent_payload(spec)
    history = _history_points(spec)
    hub_name = _profile(spec)["hub"]
    neighbor_ids = []
    for candidate in DEMO_AGENT_SPECS:
        if candidate["agent_id"] == agent_id:
            continue
        candidate_profile = _profile(candidate)
        if candidate["location"] == hub_name or candidate_profile["region"] == agent["region"]:
            neighbor_ids.append(candidate["agent_id"])
        if len(neighbor_ids) >= 4:
            break
    neighbors = []
    for neighbor_id in neighbor_ids:
        neighbor = get_demo_agent(neighbor_id)
        if not neighbor:
            continue
        latency_ms = round((agent["latency"] + neighbor["latency"]) / 2.0, 1) if agent["latency"] is not None and neighbor["latency"] is not None else None
        neighbors.append({"agent_id": neighbor["agent_id"], "name": neighbor["name"], "location": neighbor["location"], "role": neighbor["topology_role"], "status": neighbor["status"], "latency_ms": latency_ms, "health_score": neighbor["health_score"]})
    return {"agent": agent, "history": history, "related": {"alerts": _demo_alerts_for_agent(agent), "anomalies": _demo_anomalies_for_agent(agent), "predictions": _demo_predictions_for_agent(agent), "optimizations": _demo_optimizations_for_agent(agent)}, "neighbors": neighbors, "regional_context": {"hub_name": agent["hub_name"], "backhaul": agent["backhaul"], "network_profile": agent["network_profile"], "site_type": agent["site_type"]}}


def get_demo_topology() -> Dict[str, Any]:
    agents = list_demo_agents()
    nodes = [{"id": agent["agent_id"], "label": agent["location"], "name": agent["name"], "location": agent["location"], "region": agent["region"], "status": agent["status"], "latency": agent["latency"], "packet_loss": agent["packet_loss"], "cpu_usage": agent["cpu_usage"], "health": "good" if agent["health_score"] >= 85 else ("degraded" if agent["health_score"] >= 60 else "poor"), "x": agent["coords"]["x"], "y": agent["coords"]["y"]} for agent in agents]
    agent_map = {agent["agent_id"]: agent for agent in agents}
    edges: List[Dict[str, Any]] = []
    added = set()
    for spec in DEMO_AGENT_SPECS:
        agent = agent_map[spec["agent_id"]]
        hub_name = _profile(spec)["hub"]
        hub_agent = next((item for item in agents if item["location"] == hub_name), None)
        if hub_agent and hub_agent["agent_id"] != agent["agent_id"]:
            key = tuple(sorted([agent["agent_id"], hub_agent["agent_id"]]))
            if key not in added:
                added.add(key)
                link_latency = round((agent["latency"] + hub_agent["latency"]) / 2.0, 1) if agent["latency"] is not None and hub_agent["latency"] is not None else None
                health = "good" if (link_latency or 0) < 55 else ("degraded" if (link_latency or 999) < 95 else "poor")
                edges.append({"source": agent["agent_id"], "target": hub_agent["agent_id"], "latency_ms": link_latency, "health": health})
    return {"nodes": nodes, "edges": edges, "generated_at": _now().isoformat(), "node_count": len(nodes), "edge_count": len(edges)}


def iter_demo_locations() -> Iterable[str]:
    for spec in DEMO_AGENT_SPECS:
        yield spec["location"]
