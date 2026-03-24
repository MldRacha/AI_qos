#!/usr/bin/env python3
"""Multi-agent launcher for QoS supervision system."""

import os
import sys
import time
import signal
import threading
import logging
from typing import List, Dict

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Import direct pour éviter les problèmes de modules
try:
    from edge_agent import EdgeAgent
    from config import AgentConfig
except ImportError:
    logger.error("Failed to import agent modules. Using direct import...")
    # Import direct depuis le répertoire courant
    sys.path.insert(0, '/app/agents')
    from edge_agent import EdgeAgent
    from config import AgentConfig

class MultiAgentLauncher:
    """Launches and manages multiple edge agents."""
    
    def __init__(self):
        self.agents: List[EdgeAgent] = []
        self.agent_threads: List[threading.Thread] = []
        self.running = False
        
        # Define agent configurations for different locations
        self.agent_configs = [
            {
                "agent_id": "agent_algiers_01",
                "location": "Algiers",
                "api_url": "http://localhost:8000",
                "collection_interval": 5,
                "buffer_file": "metrics_buffer_algiers.json"
            },
            {
                "agent_id": "agent_paris_01", 
                "location": "Paris",
                "api_url": "http://localhost:8000",
                "collection_interval": 5,
                "buffer_file": "metrics_buffer_paris.json"
            },
            {
                "agent_id": "agent_london_01",
                "location": "London", 
                "api_url": "http://localhost:8000",
                "collection_interval": 5,
                "buffer_file": "metrics_buffer_london.json"
            },
            {
                "agent_id": "agent_berlin_01",
                "location": "Berlin",
                "api_url": "http://localhost:8000", 
                "collection_interval": 5,
                "buffer_file": "metrics_buffer_berlin.json"
            },
            {
                "agent_id": "agent_newyork_01",
                "location": "New York",
                "api_url": "http://localhost:8000",
                "collection_interval": 5,
                "buffer_file": "metrics_buffer_newyork.json"
            }
        ]
    
    def start(self):
        """Start all agents."""
        if self.running:
            logger.warning("Agents are already running")
            return
        
        logger.info("Starting multi-agent launcher...")
        self.running = True
        
        # Create and start agents
        for config_data in self.agent_configs:
            try:
                # Create agent configuration
                config = AgentConfig(
                    agent_id=config_data["agent_id"],
                    location=config_data["location"],
                    api_endpoint=config_data["api_url"] + "/api/metrics",
                    collection_interval=config_data["collection_interval"],
                    buffer_file=config_data["buffer_file"]
                )
                
                # Create agent
                agent = EdgeAgent(config)
                self.agents.append(agent)
                
                # Start agent in separate thread
                thread = threading.Thread(
                    target=agent.start,
                    name=f"Agent-{config.agent_id}",
                    daemon=True
                )
                self.agent_threads.append(thread)
                thread.start()
                
                logger.info(f"Started agent: {config.agent_id} at {config.location}")
                
                # Stagger agent starts to avoid overwhelming the API
                time.sleep(1)
                
            except Exception as e:
                logger.error(f"Failed to start agent {config_data['agent_id']}: {e}")
        
        logger.info(f"All {len(self.agents)} agents started")
        
        # Wait for threads
        try:
            while self.running:
                time.sleep(1)
                
                # Check if any thread has died
                for i, thread in enumerate(self.agent_threads):
                    if not thread.is_alive():
                        logger.warning(f"Agent thread {thread.name} has stopped")
                        
        except KeyboardInterrupt:
            logger.info("Received keyboard interrupt")
        finally:
            self.stop()
    
    def stop(self):
        """Stop all agents."""
        logger.info("Stopping all agents...")
        self.running = False
        
        # Stop all agents
        for agent in self.agents:
            try:
                agent.stop()
            except Exception as e:
                logger.error(f"Error stopping agent: {e}")
        
        # Wait for threads to finish
        for thread in self.agent_threads:
            try:
                thread.join(timeout=5)
            except Exception as e:
                logger.error(f"Error waiting for thread: {e}")
        
        logger.info("All agents stopped")
    
    def signal_handler(self, signum, frame):
        """Handle shutdown signals."""
        logger.info(f"Received signal {signum}, shutting down...")
        self.stop()


def main():
    """Main entry point."""
    launcher = MultiAgentLauncher()
    
    # Setup signal handlers
    signal.signal(signal.SIGINT, launcher.signal_handler)
    signal.signal(signal.SIGTERM, launcher.signal_handler)
    
    try:
        launcher.start()
    except Exception as e:
        logger.error(f"Fatal error: {e}")
        launcher.stop()
        sys.exit(1)


if __name__ == "__main__":
    main()
