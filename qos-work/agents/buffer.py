"""Buffer management for local metric storage when API is unavailable."""
import json
import os
import threading
from datetime import datetime
from typing import List, Dict, Any, Optional
from pathlib import Path


class MetricsBuffer:
    """Thread-safe buffer for storing metrics locally when API is unreachable."""
    
    def __init__(self, buffer_file: str = "metrics_buffer.json"):
        self.buffer_file = Path(buffer_file)
        self._lock = threading.Lock()
        self._ensure_file_exists()
    
    def _ensure_file_exists(self) -> None:
        """Ensure buffer file exists."""
        if not self.buffer_file.exists():
            self.buffer_file.parent.mkdir(parents=True, exist_ok=True)
            self._save_buffer([])
    
    def _load_buffer(self) -> List[Dict[str, Any]]:
        """Load buffered metrics from file."""
        try:
            with open(self.buffer_file, 'r') as f:
                return json.load(f)
        except (json.JSONDecodeError, FileNotFoundError):
            return []
    
    def _save_buffer(self, buffer: List[Dict[str, Any]]) -> None:
        """Save buffered metrics to file."""
        with open(self.buffer_file, 'w') as f:
            json.dump(buffer, f, indent=2)
    
    def add(self, metric: Dict[str, Any]) -> None:
        """Add a metric to the buffer."""
        with self._lock:
            buffer = self._load_buffer()
            metric['buffered_at'] = datetime.utcnow().isoformat()
            buffer.append(metric)
            self._save_buffer(buffer)
    
    def get_all(self) -> List[Dict[str, Any]]:
        """Get all buffered metrics."""
        with self._lock:
            return self._load_buffer()
    
    def clear(self) -> None:
        """Clear the buffer."""
        with self._lock:
            self._save_buffer([])
    
    def size(self) -> int:
        """Get number of buffered metrics."""
        with self._lock:
            return len(self._load_buffer())
    
    def get_and_clear(self) -> List[Dict[str, Any]]:
        """Get all metrics and clear the buffer atomically."""
        with self._lock:
            buffer = self._load_buffer()
            self._save_buffer([])
            return buffer
