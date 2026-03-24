"""Build training dataset from database metrics."""
import os
import sys
import csv
import logging
from datetime import datetime, timedelta
from pathlib import Path

# Allow running standalone
PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

logger = logging.getLogger(__name__)

DEFAULT_OUTPUT = str(PROJECT_ROOT / "backend" / "ml" / "data" / "qos_dataset.csv")
COLUMNS = ["timestamp", "agent_id", "latency", "packet_loss", "throughput", "jitter",
           "cpu_usage", "ram_usage", "active_connections"]


def build_from_db(
    days_back: int = 30,
    output_path: str = DEFAULT_OUTPUT,
    min_rows: int = 100
) -> int:
    """
    Extract metrics from SQLite/Postgres DB and write a training CSV.
    Returns number of rows written.
    """
    from backend.database.db_manager import db_manager
    from backend.database.models import MetricModel

    since = datetime.utcnow() - timedelta(days=days_back)
    db = db_manager.get_session()
    try:
        rows = (
            db.query(MetricModel)
            .filter(MetricModel.timestamp >= since)
            .order_by(MetricModel.timestamp.asc())
            .all()
        )
    finally:
        db.close()

    if len(rows) < min_rows:
        logger.warning(
            f"Only {len(rows)} rows found (minimum {min_rows}). "
            "Dataset may be too small for reliable training."
        )

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        for m in rows:
            writer.writerow({
                "timestamp": m.timestamp.isoformat() if m.timestamp else "",
                "agent_id": m.agent_id or "",
                "latency": m.latency or 0.0,
                "packet_loss": m.packet_loss or 0.0,
                "throughput": m.throughput or 0.0,
                "jitter": m.jitter or 0.0,
                "cpu_usage": m.cpu_usage or 0.0,
                "ram_usage": m.ram_usage or 0.0,
                "active_connections": m.active_connections or 0,
            })

    logger.info(f"Dataset written: {len(rows)} rows → {output_path}")
    return len(rows)


def generate_synthetic_dataset(
    n_rows: int = 2000,
    output_path: str = DEFAULT_OUTPUT,
    seed: int = 42
) -> int:
    """
    Generate synthetic QoS time-series data for initial model bootstrapping.
    Useful when no real data is available yet.
    """
    import numpy as np

    rng = np.random.default_rng(seed)
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)

    base_time = datetime.utcnow() - timedelta(seconds=n_rows * 30)

    with open(output_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()

        # Simulate realistic network patterns with trends & noise
        latency = 30.0
        packet_loss = 0.5
        throughput = 150.0
        jitter = 5.0

        for i in range(n_rows):
            ts = base_time + timedelta(seconds=i * 30)
            # Random walk with mean reversion
            latency = max(1, latency + rng.normal(0, 2) - 0.05 * (latency - 30))
            packet_loss = max(0, min(10, packet_loss + rng.normal(0, 0.1)))
            throughput = max(5, throughput + rng.normal(0, 5) + 0.02 * (150 - throughput))
            jitter = max(0, jitter + rng.normal(0, 0.5) - 0.1 * (jitter - 5))

            # Occasional spikes (simulate incidents)
            if rng.random() < 0.02:
                latency += rng.uniform(50, 200)
                packet_loss += rng.uniform(2, 8)

            writer.writerow({
                "timestamp": ts.isoformat(),
                "agent_id": rng.choice(["agent_algeria", "agent_oran"]),
                "latency": round(latency, 2),
                "packet_loss": round(packet_loss, 3),
                "throughput": round(throughput, 2),
                "jitter": round(jitter, 2),
                "cpu_usage": round(rng.uniform(20, 90), 1),
                "ram_usage": round(rng.uniform(30, 85), 1),
                "active_connections": int(rng.integers(50, 500)),
            })

    logger.info(f"Synthetic dataset generated: {n_rows} rows → {output_path}")
    return n_rows


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    import argparse

    parser = argparse.ArgumentParser(description="Build QoS training dataset")
    parser.add_argument("--mode", choices=["db", "synthetic"], default="synthetic")
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--rows", type=int, default=5000)
    parser.add_argument("--output", default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    if args.mode == "db":
        n = build_from_db(days_back=args.days, output_path=args.output)
    else:
        n = generate_synthetic_dataset(n_rows=args.rows, output_path=args.output)

    print(f"Done: {n} rows written to {args.output}")
