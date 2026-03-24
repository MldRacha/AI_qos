"""Main Edge Agent implementation."""
import os
import time
import requests
import logging
import logging.handlers
import threading
import signal
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, List, Optional
from collector import MetricsCollector
from buffer import MetricsBuffer
from config import AgentConfig

# ── File logging setup ──────────────────────────────────────────────────────
def _setup_file_logging(agent_id: str) -> None:
    """Set up rotating file handler for this agent."""
    logs_dir = Path(__file__).resolve().parents[1] / "logs"
    logs_dir.mkdir(exist_ok=True)
    log_file = logs_dir / f"agent_{agent_id}.log"
    handler = logging.handlers.RotatingFileHandler(
        log_file, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    ))
    logging.getLogger().addHandler(handler)


logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

HEARTBEAT_INTERVAL = 5    # seconds
AGENT_KEY = os.getenv("AGENT_API_KEY", "dev-key-default")


class EdgeAgent:
    """Edge agent that collects and sends metrics to central API."""
    
    def __init__(self, config: AgentConfig = None):
        self.config = config or AgentConfig.from_env()
        self.collector = MetricsCollector(self.config.agent_id, self.config.location)
        self.buffer = MetricsBuffer(self.config.buffer_file)
        self.running = False
        self._start_time = time.time()
        self._heartbeat_thread: Optional[threading.Thread] = None
        
        _setup_file_logging(self.config.agent_id)
        
        # Handle graceful shutdown
        signal.signal(signal.SIGINT, self._signal_handler)
        signal.signal(signal.SIGTERM, self._signal_handler)
    
    def _signal_handler(self, signum, frame):
        """Handle shutdown signals gracefully."""
        logger.info(f"Received signal {signum}, shutting down gracefully...")
        self.stop()
    
    @property
    def _api_base(self) -> str:
        return getattr(self.config, 'api_url',
                       self.config.api_endpoint.split('/api/')[0])

    @property
    def _auth_headers(self) -> Dict[str, str]:
        return {
            "Content-Type": "application/json",
            "X-Agent-Key": AGENT_KEY,
        }

    # ── Heartbeat ────────────────────────────────────────────────────────
    def _heartbeat_loop(self) -> None:
        """Background thread: send heartbeat every HEARTBEAT_INTERVAL seconds."""
        while self.running:
            try:
                uptime = int(time.time() - self._start_time)
                payload = {
                    "agent_id": self.config.agent_id,
                    "uptime_seconds": uptime,
                    "version": "2.0.0",
                    "location": self.config.location,
                }
                requests.post(
                    f"{self._api_base}/api/agent/heartbeat",
                    json=payload,
                    headers=self._auth_headers,
                    timeout=5,
                )
            except Exception as e:
                logger.debug(f"Heartbeat failed (will retry): {e}")
            time.sleep(HEARTBEAT_INTERVAL)

    # ── Remote log sender ────────────────────────────────────────────────
    def _send_log(self, level: str, message: str, category: str = "agent") -> None:
        """Send a log entry to the central API (non-blocking, best-effort)."""
        try:
            requests.post(
                f"{self._api_base}/api/agent/logs",
                json={
                    "agent_id": self.config.agent_id,
                    "level": level,
                    "message": message,
                    "category": category,
                },
                headers=self._auth_headers,
                timeout=3,
            )
        except Exception:
            pass  # log sending is best-effort

    def start(self):
        """Start the agent's main loop."""
        if self.running:
            logger.warning("Agent is already running")
            return
        
        logger.info(f"Starting edge agent: {self.config.agent_id} at {self.config.location}")
        logger.info(f"API endpoint: {self.config.api_endpoint}")
        logger.info(f"Collection interval: {self.config.collection_interval}s")
        
        self.running = True

        # Start background heartbeat thread
        self._heartbeat_thread = threading.Thread(
            target=self._heartbeat_loop, daemon=True, name="heartbeat"
        )
        self._heartbeat_thread.start()
        logger.info("Heartbeat thread started")
        
        try:
            # Register agent with backend
            self._register_agent()
            self._send_log("info", f"Agent started at {self.config.location}", "connection")
            
            # Main collection loop
            while self.running:
                try:
                    self._run_cycle()
                    time.sleep(self.config.collection_interval)
                except Exception as e:
                    logger.error(f"Error in collection cycle: {e}")
                    self._send_log("error", f"Collection cycle error: {e}", "metric")
                    time.sleep(5)  # Brief pause on error
                    
        except KeyboardInterrupt:
            logger.info("Received keyboard interrupt")
        finally:
            self.stop()
    
    def stop(self):
        """Stop the agent gracefully."""
        if not self.running:
            return
            
        logger.info("Stopping Edge Agent...")
        self.running = False
        
        buffered_count = self.buffer.size()
        if buffered_count > 0:
            logger.warning(f"{buffered_count} metrics remain in buffer")
        logger.info("Edge agent stopped")
    
    def _register_agent(self):
        """Register this agent with the central API."""
        try:
            agent_data = {
                "agent_id": self.config.agent_id,
                "name": f"Agent {self.config.agent_id}",
                "location": self.config.location,
                "ip_address": "127.0.0.1", # Simplification or dynamically detect if needed
                "status": "online"
            }
            
            # Use api_url from config
            api_url = getattr(self.config, 'api_url', self.config.api_endpoint.split('/api/')[0])
            
            response = requests.post(
                f"{api_url}/api/agents/register",
                json=agent_data,
                timeout=10
            )
            
            if response.status_code in [200, 201]:
                logger.info(f"Agent {self.config.agent_id} registered successfully")
            else:
                logger.warning(f"Agent registration failed: {response.status_code}")
                
        except Exception as e:
            logger.warning(f"Failed to register agent: {e}")
    
    def _collect_and_prepare(self) -> Dict[str, Any]:
        """Collect metrics and add metadata."""
        metrics = self.collector.collect_metrics()
        metrics['agent_id'] = self.config.agent_id
        metrics['location'] = self.config.location
        return metrics
    
    def _validate_metric(self, metric: Dict[str, Any]) -> bool:
        """Validate metric values are within acceptable ranges."""
        # Simple validation
        return True # Rely on backend for strict validation or implement thresholds here
    
    def _send_to_api(self, metric: Dict[str, Any]) -> bool:
        """Send metric to API with retry logic."""
        for attempt in range(self.config.max_retries):
            try:
                response = requests.post(
                    self.config.api_endpoint,
                    json=metric,
                    timeout=10,
                    headers={'Content-Type': 'application/json'}
                )
                if response.status_code in [200, 201]:
                    logger.info(f"Metric sent successfully: {metric['agent_id']} @ {metric['timestamp']}")
                    return True
                else:
                    logger.warning(f"API returned status {response.status_code}: {response.text}")
                    # If 404 or something, break early or handle accordingly
            except requests.exceptions.RequestException as e:
                logger.warning(f"Attempt {attempt + 1}/{self.config.max_retries} failed: {e}")
                if attempt < self.config.max_retries - 1:
                    time.sleep(self.config.retry_delay)
        
        return False
    
    def _send_buffered_metrics(self) -> None:
        """Attempt to send any buffered metrics."""
        buffered = self.buffer.get_all()
        if not buffered:
            return
        
        logger.info(f"Attempting to send {len(buffered)} buffered metrics")
        failed = []
        
        # To avoid blocking the cycle, we send them carefully 
        # or clear and re-buffer if mass failure occurs
        for metric in buffered:
            if self._send_to_api(metric):
                pass # success
            else:
                failed.append(metric)
        
        # Update buffer
        self.buffer.clear()
        if failed:
            for metric in failed:
                self.buffer.add(metric)
            logger.warning(f"{len(failed)} metrics still failing, re-buffered")
        else:
            logger.info("All buffered metrics sent successfully")
    
    def _run_cycle(self) -> None:
        """Run one collection and send cycle."""
        metric = self._collect_and_prepare()
        
        if not self._validate_metric(metric):
            logger.warning("Metric validation failed, skipping")
            return
        
        if not self._send_to_api(metric):
            logger.warning("Failed to send metric, buffering locally")
            self.buffer.add(metric)
        
        # Also try to flush buffer
        if self.buffer.size() > 0:
            self._send_buffered_metrics()
    
    def send_single(self) -> bool:
        """Send a single metric (for testing)."""
        metric = self._collect_and_prepare()
        if self._validate_metric(metric):
            return self._send_to_api(metric)
        return False


if __name__ == "__main__":
    agent = EdgeAgent()
    agent.start()
