"""
Data Retention System.

Automatically deletes metrics older than RETENTION_DAYS.
Can run as:
  - Background async task (called from main.py)
  - Standalone: python -m backend.analytics.cleanup_old_metrics
"""
import asyncio
import logging
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, Any

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

logger = logging.getLogger(__name__)

RETENTION_DAYS       = 30    # keep metrics for 30 days
ANOMALY_RETENTION    = 90    # keep anomalies for 90 days
LOG_RETENTION_DAYS   = 14    # keep system logs for 14 days
CLEANUP_INTERVAL_H   = 6     # run cleanup every 6 hours


def run_cleanup(
    metrics_days: int = RETENTION_DAYS,
    anomaly_days: int = ANOMALY_RETENTION,
    log_days: int     = LOG_RETENTION_DAYS,
) -> Dict[str, Any]:
    """
    Delete old records from metrics, anomalies, system_logs tables.
    Returns a summary dict.
    """
    from backend.database.db_manager import db_manager
    from backend.database.models import MetricModel, AnomalyModel, SystemLogModel

    db = db_manager.get_session()
    summary = {}

    try:
        now = datetime.utcnow()

        # ── Metrics ────────────────────────────────────────────────────────
        cutoff_metrics = now - timedelta(days=metrics_days)
        n_metrics = (
            db.query(MetricModel)
            .filter(MetricModel.timestamp < cutoff_metrics)
            .delete(synchronize_session=False)
        )
        summary["metrics_deleted"] = n_metrics
        logger.info(f"Deleted {n_metrics} metric rows older than {metrics_days} days")

        # ── Anomalies ──────────────────────────────────────────────────────
        cutoff_anomaly = now - timedelta(days=anomaly_days)
        n_anomalies = (
            db.query(AnomalyModel)
            .filter(AnomalyModel.detected_at < cutoff_anomaly)
            .delete(synchronize_session=False)
        )
        summary["anomalies_deleted"] = n_anomalies
        logger.info(f"Deleted {n_anomalies} anomaly rows older than {anomaly_days} days")

        # ── System logs ────────────────────────────────────────────────────
        cutoff_logs = now - timedelta(days=log_days)
        n_logs = (
            db.query(SystemLogModel)
            .filter(SystemLogModel.created_at < cutoff_logs)
            .delete(synchronize_session=False)
        )
        summary["system_logs_deleted"] = n_logs
        logger.info(f"Deleted {n_logs} system log rows older than {log_days} days")

        db.commit()

    except Exception as e:
        logger.error(f"Cleanup error: {e}", exc_info=True)
        db.rollback()
        summary["error"] = str(e)
    finally:
        db.close()

    # ── Rotate old .log files ──────────────────────────────────────────────
    logs_dir = PROJECT_ROOT / "logs"
    deleted_files = 0
    if logs_dir.exists():
        cutoff_file = now - timedelta(days=log_days)
        for f in logs_dir.glob("*.log"):
            try:
                mtime = datetime.fromtimestamp(f.stat().st_mtime)
                if mtime < cutoff_file:
                    f.unlink()
                    deleted_files += 1
            except Exception:
                pass
    summary["log_files_deleted"] = deleted_files

    summary["ran_at"] = now.isoformat()
    return summary


async def cleanup_loop() -> None:
    """Async background cleanup task."""
    while True:
        try:
            result = run_cleanup()
            logger.info(f"Scheduled cleanup done: {result}")
        except Exception as e:
            logger.error(f"Scheduled cleanup failed: {e}", exc_info=True)
        await asyncio.sleep(CLEANUP_INTERVAL_H * 3600)


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    )
    result = run_cleanup()
    import json
    print(json.dumps(result, indent=2))
