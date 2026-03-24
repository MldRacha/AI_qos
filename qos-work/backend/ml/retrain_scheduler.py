"""
Retrain scheduler — runs the LSTM training pipeline every 24 hours.

Can be launched:
  - As a background asyncio task from main.py
  - As a standalone process: python -m backend.ml.retrain_scheduler
"""
import asyncio
import logging
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

logger = logging.getLogger(__name__)

RETRAIN_INTERVAL_HOURS = 24
MIN_NEW_ROWS = 500          # minimum new rows needed to trigger retraining
STATE_FILE = PROJECT_ROOT / "backend" / "ml" / "data" / "retrain_state.json"


def _load_state() -> dict:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text())
        except Exception:
            pass
    return {"last_retrain": None, "total_retrains": 0, "last_metrics": {}}


def _save_state(state: dict) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, indent=2))


def _count_new_metrics_since(since: datetime) -> int:
    """Count metrics rows added since a given timestamp."""
    try:
        from backend.database.db_manager import db_manager
        from backend.database.models import MetricModel
        db = db_manager.get_session()
        try:
            return db.query(MetricModel).filter(MetricModel.timestamp >= since).count()
        finally:
            db.close()
    except Exception as e:
        logger.warning(f"Could not count metrics: {e}")
        return 0


def run_retrain_cycle() -> dict:
    """
    Execute one retrain cycle:
      1. Build fresh dataset from DB
      2. Train model
      3. Return metrics
    """
    from backend.ml.dataset_builder import build_from_db
    from backend.ml.train_model import train

    logger.info("=== Starting retrain cycle ===")

    # Build dataset from last 60 days
    n_rows = build_from_db(days_back=60)
    if n_rows < 100:
        logger.warning(f"Too few rows ({n_rows}) — skipping this retrain cycle.")
        return {"skipped": True, "reason": "insufficient_data", "rows": n_rows}

    metrics = train()
    metrics["rows_used"] = n_rows
    logger.info(f"Retrain complete: MSE={metrics.get('test_mse')}, MAE={metrics.get('test_mae')}")
    return metrics


async def retrain_loop() -> None:
    """
    Async loop that checks every hour whether retraining is due.
    Designed to be launched with asyncio.create_task().
    """
    while True:
        try:
            state = _load_state()
            last_retrain_str = state.get("last_retrain")
            now = datetime.utcnow()

            if last_retrain_str:
                last_retrain = datetime.fromisoformat(last_retrain_str)
                hours_since = (now - last_retrain).total_seconds() / 3600
                new_rows = _count_new_metrics_since(last_retrain)
            else:
                hours_since = RETRAIN_INTERVAL_HOURS + 1   # force first run
                new_rows = MIN_NEW_ROWS + 1
                last_retrain = now - timedelta(hours=RETRAIN_INTERVAL_HOURS + 1)

            should_retrain = (
                hours_since >= RETRAIN_INTERVAL_HOURS and
                new_rows >= MIN_NEW_ROWS
            )

            if should_retrain:
                logger.info(
                    f"Retraining triggered: {hours_since:.1f}h since last run, "
                    f"{new_rows} new rows available."
                )
                try:
                    metrics = run_retrain_cycle()
                    state["last_retrain"] = now.isoformat()
                    state["total_retrains"] = state.get("total_retrains", 0) + 1
                    state["last_metrics"] = metrics
                    _save_state(state)
                    logger.info("Retrain cycle finished and state saved.")
                except Exception as e:
                    logger.error(f"Retrain cycle failed: {e}", exc_info=True)
            else:
                logger.debug(
                    f"No retrain needed: {hours_since:.1f}h since last, "
                    f"{new_rows} new rows (need {MIN_NEW_ROWS})"
                )

        except Exception as e:
            logger.error(f"retrain_loop error: {e}", exc_info=True)

        # Check every hour
        await asyncio.sleep(3600)


def get_retrain_status() -> dict:
    """Return current retrain status (for API/dashboard)."""
    state = _load_state()
    now = datetime.utcnow()
    last_str = state.get("last_retrain")

    if last_str:
        last_dt = datetime.fromisoformat(last_str)
        hours_since = (now - last_dt).total_seconds() / 3600
        next_retrain = last_dt + timedelta(hours=RETRAIN_INTERVAL_HOURS)
    else:
        hours_since = None
        next_retrain = now

    return {
        "last_retrain": last_str,
        "hours_since_last_retrain": round(hours_since, 1) if hours_since is not None else None,
        "next_scheduled_retrain": next_retrain.isoformat(),
        "total_retrains": state.get("total_retrains", 0),
        "last_metrics": state.get("last_metrics", {}),
        "retrain_interval_hours": RETRAIN_INTERVAL_HOURS,
        "min_new_rows_required": MIN_NEW_ROWS,
    }


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    )
    logger.info("Running single retrain cycle (standalone mode)...")
    metrics = run_retrain_cycle()
    print(json.dumps(metrics, indent=2))
