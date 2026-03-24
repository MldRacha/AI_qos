"""System metrics collection module."""
import psutil
import time
import subprocess
import platform
import random
import math
from typing import Dict, Any, Optional
from datetime import datetime


class MetricsCollector:
    """Collects system and network metrics from the host machine."""
    
    def __init__(self, agent_id: str = "default", location: str = "unknown"):
        self.platform = platform.system()
        self.agent_id = agent_id
        self.location = location
        self.start_time = time.time()
    
    def collect_metrics(self) -> Dict[str, Any]:
        """Collect all system metrics with realistic variations."""
        current_time = time.time()
        elapsed = current_time - self.start_time
        
        # Base metrics with realistic patterns
        base_metrics = {
            'cpu_usage': self._get_cpu_usage(),
            'ram_usage': self._get_ram_usage(),
            'latency': self._get_latency(),
            'jitter': self._get_jitter(),
            'packet_loss': self._get_packet_loss(),
            'throughput': self._get_throughput(),
            'active_connections': self._get_active_connections(),
            'timestamp': int(current_time),
        }
        
        # Add location-based variations for multi-node simulation
        if self.location != "unknown":
            base_metrics = self._apply_location_variations(base_metrics, elapsed)
        
        return base_metrics
    
    def _get_cpu_usage(self) -> float:
        """Get CPU usage percentage."""
        return psutil.cpu_percent(interval=1)
    
    def _get_ram_usage(self) -> float:
        """Get RAM usage percentage."""
        return psutil.virtual_memory().percent
    
    def _get_latency(self) -> float:
        """Get network latency in ms (to 8.8.8.8)."""
        try:
            if self.platform == "Windows":
                result = subprocess.run(
                    ["ping", "-n", "1", "-w", "1000", "8.8.8.8"],
                    capture_output=True,
                    text=True,
                    timeout=5
                )
                output = result.stdout
                if "time=" in output:
                    # Extract time from: time=XXms
                    time_part = output.split("time=")[1].split("ms")[0]
                    return float(time_part)
            else:
                result = subprocess.run(
                    ["ping", "-c", "1", "-W", "1", "8.8.8.8"],
                    capture_output=True,
                    text=True,
                    timeout=5
                )
                output = result.stdout
                if "time=" in output:
                    time_part = output.split("time=")[1].split(" ms")[0]
                    return float(time_part)
        except (subprocess.TimeoutExpired, ValueError, IndexError):
            pass
        return 0.0
    
    def _get_jitter(self) -> float:
        """Calculate jitter by measuring variance in latency over 5 samples."""
        latencies = []
        for _ in range(5):
            lat = self._get_latency()
            if lat > 0:
                latencies.append(lat)
            time.sleep(0.1)
        
        if len(latencies) < 2:
            return 0.0
        
        # Calculate jitter as average of differences between consecutive samples
        diffs = [abs(latencies[i] - latencies[i-1]) for i in range(1, len(latencies))]
        return sum(diffs) / len(diffs)
    
    def _get_packet_loss(self) -> float:
        """Estimate packet loss percentage (simplified)."""
        try:
            if self.platform == "Windows":
                result = subprocess.run(
                    ["ping", "-n", "10", "-w", "1000", "8.8.8.8"],
                    capture_output=True,
                    text=True,
                    timeout=15
                )
                output = result.stdout
                if "Lost =" in output:
                    lost_part = output.split("Lost = ")[1].split("(")[0]
                    lost = int(lost_part)
                    return (lost / 10) * 100
            else:
                result = subprocess.run(
                    ["ping", "-c", "10", "-W", "1", "8.8.8.8"],
                    capture_output=True,
                    text=True,
                    timeout=15
                )
                output = result.stdout
                if "packet loss" in output or "% packet loss" in output:
                    loss_part = output.split("% packet loss")[0].split()[-1]
                    return float(loss_part)
        except (subprocess.TimeoutExpired, ValueError, IndexError):
            pass
        return 0.0
    
    def _get_throughput(self) -> float:
        """Get network throughput in Mbps."""
        try:
            # Get initial counters
            net_io_start = psutil.net_io_counters()
            bytes_sent_start = net_io_start.bytes_sent
            bytes_recv_start = net_io_start.bytes_recv
            
            time.sleep(1)
            
            # Get counters after 1 second
            net_io_end = psutil.net_io_counters()
            bytes_sent_end = net_io_end.bytes_sent
            bytes_recv_end = net_io_end.bytes_recv
            
            # Calculate throughput in Mbps
            bytes_per_sec = (bytes_sent_end - bytes_sent_start) + (bytes_recv_end - bytes_recv_start)
            mbps = (bytes_per_sec * 8) / (1024 * 1024)
            
            return round(mbps, 2)
        except Exception:
            return 0.0
    
    def _get_active_connections(self) -> int:
        """Get number of active network connections."""
        try:
            return len(psutil.net_connections())
        except (psutil.AccessDenied, Exception):
            return 0
    
    def _apply_location_variations(self, metrics: Dict[str, Any], elapsed: float) -> Dict[str, Any]:
        """Apply realistic location-based variations to simulate different network conditions."""
        # Simulate different network conditions based on location
        location_profiles = {
            "algiers": {
                "latency_base": 15,
                "latency_variation": 5,
                "bandwidth_base": 150,
                "packet_loss_base": 0.1,
                "jitter_base": 2
            },
            "paris": {
                "latency_base": 25,
                "latency_variation": 8,
                "bandwidth_base": 100,
                "packet_loss_base": 0.2,
                "jitter_base": 3
            },
            "london": {
                "latency_base": 30,
                "latency_variation": 10,
                "bandwidth_base": 80,
                "packet_loss_base": 0.3,
                "jitter_base": 4
            },
            "berlin": {
                "latency_base": 35,
                "latency_variation": 12,
                "bandwidth_base": 70,
                "packet_loss_base": 0.4,
                "jitter_base": 5
            },
            "new_york": {
                "latency_base": 80,
                "latency_variation": 20,
                "bandwidth_base": 60,
                "packet_loss_base": 0.5,
                "jitter_base": 8
            }
        }
        
        profile = location_profiles.get(self.location.lower(), location_profiles["algiers"])
        
        # Add time-based variations
        time_factor = math.sin(elapsed / 300) * 0.3 + 1.0  # 5-minute cycle
        
        # Apply variations
        metrics['latency'] = max(5, profile["latency_base"] + 
                                random.uniform(-profile["latency_variation"], profile["latency_variation"]) * time_factor)
        
        metrics['throughput'] = max(10, profile["bandwidth_base"] * time_factor + 
                                   random.uniform(-20, 20))
        
        metrics['packet_loss'] = max(0, profile["packet_loss_base"] * time_factor + 
                                     random.uniform(-0.1, 0.2))
        
        metrics['jitter'] = max(0.5, profile["jitter_base"] * time_factor + 
                               random.uniform(-1, 2))
        
        # Simulate connection patterns
        base_connections = 100 + int(50 * math.sin(elapsed / 600))  # 10-minute cycle
        metrics['active_connections'] = base_connections + random.randint(-20, 30)
        
        # CPU and RAM with realistic patterns
        metrics['cpu_usage'] = min(95, max(5, metrics['cpu_usage'] + random.uniform(-5, 10)))
        metrics['ram_usage'] = min(95, max(10, metrics['ram_usage'] + random.uniform(-3, 5)))
        
        return metrics
