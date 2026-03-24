"""Configuration for Edge Agent."""
import os
from dataclasses import dataclass
from typing import Optional


@dataclass
class AgentConfig:
    """Configuration for edge agent."""
    agent_id: str = "agent_default_01"
    location: str = "unknown"
    api_url: str = "http://localhost:8000"
    api_endpoint: Optional[str] = None
    collection_interval: int = 5  # seconds
    buffer_file: str = "metrics_buffer.json"
    max_retries: int = 3
    retry_delay: int = 5  # seconds
    
    # Metric thresholds for validation
    max_latency: float = 1000.0  # ms
    max_packet_loss: float = 100.0  # %
    max_cpu_usage: float = 100.0  # %
    max_ram_usage: float = 100.0  # %
    
    def __post_init__(self):
        if self.api_endpoint is None:
            self.api_endpoint = f"{self.api_url}/api/metrics"

    @classmethod
    def from_env(cls) -> "AgentConfig":
        """Load configuration from environment variables."""
        api_url = os.getenv("API_URL", "http://localhost:8000")
        return cls(
            agent_id=os.getenv("AGENT_ID", "agent_default_01"),
            location=os.getenv("LOCATION") or os.getenv("AGENT_LOCATION", "unknown"),
            api_url=api_url,
            api_endpoint=os.getenv("API_ENDPOINT"),
            collection_interval=int(os.getenv("COLLECTION_INTERVAL", "5")),
            buffer_file=os.getenv("BUFFER_FILE", "metrics_buffer.json"),
            max_retries=int(os.getenv("MAX_RETRIES", "3")),
            retry_delay=int(os.getenv("RETRY_DELAY", "5")),
        )
