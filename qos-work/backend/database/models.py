"""Database models for the QoS Supervision System."""
import os
from datetime import datetime
from typing import Optional, List
from sqlalchemy import Column, String, Float, Integer, DateTime, Boolean, Text, ForeignKey
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import relationship
import uuid
import logging

logger = logging.getLogger(__name__)

Base = declarative_base()


def generate_uuid() -> str:
    """Generate a unique identifier."""
    return str(uuid.uuid4())


class MetricModel(Base):
    """Database model for QoS metrics."""
    __tablename__ = "metrics"
    
    id = Column(String(36), primary_key=True, default=generate_uuid)
    agent_id = Column(String(100), nullable=False, index=True)
    location = Column(String(200), nullable=True)
    timestamp = Column(DateTime, nullable=False, index=True)
    
    # QoS Metrics
    latency = Column(Float, nullable=True)  # ms
    jitter = Column(Float, nullable=True)  # ms
    packet_loss = Column(Float, nullable=True)  # %
    throughput = Column(Float, nullable=True)  # Mbps
    cpu_usage = Column(Float, nullable=True)  # %
    ram_usage = Column(Float, nullable=True)  # %
    active_connections = Column(Integer, nullable=True)
    
    # Metadata
    created_at = Column(DateTime, default=datetime.utcnow)
    
    def to_dict(self) -> dict:
        """Convert model to dictionary."""
        return {
            'id': str(self.id),
            'agent_id': self.agent_id,
            'location': self.location,
            'timestamp': self.timestamp.isoformat() if self.timestamp else None,
            'latency': self.latency,
            'jitter': self.jitter,
            'packet_loss': self.packet_loss,
            'throughput': self.throughput,
            'cpu_usage': self.cpu_usage,
            'ram_usage': self.ram_usage,
            'active_connections': self.active_connections,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class AlertModel(Base):
    """Database model for system alerts."""
    __tablename__ = "alerts"
    
    id = Column(String(36), primary_key=True, default=generate_uuid)
    agent_id = Column(String(100), nullable=False, index=True)
    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=True)
    severity = Column(String(50), nullable=False, default='warning')  # info, warning, critical
    metric_type = Column(String(50), nullable=True)  # latency, packet_loss, etc.
    threshold_value = Column(Float, nullable=True)
    actual_value = Column(Float, nullable=True)
    source = Column(String(50), nullable=False, default='system')  # statistical, anomaly_detection, ml_prediction, system
    status = Column(String(50), default='open')  # open, resolved, acknowledged
    created_at = Column(DateTime, default=datetime.utcnow)
    resolved_at = Column(DateTime, nullable=True)
    
    def to_dict(self) -> dict:
        """Convert model to dictionary."""
        return {
            'id': str(self.id),
            'agent_id': self.agent_id,
            'title': self.title,
            'description': self.description,
            'severity': self.severity,
            'metric_type': self.metric_type,
            'threshold_value': self.threshold_value,
            'actual_value': self.actual_value,
            'source': self.source,
            'status': self.status,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'resolved_at': self.resolved_at.isoformat() if self.resolved_at else None,
        }


class PredictionModel(Base):
    """Database model for ML predictions."""
    __tablename__ = "predictions"
    
    id = Column(String(36), primary_key=True, default=generate_uuid)
    agent_id = Column(String(100), nullable=False, index=True)
    prediction_type = Column(String(100), nullable=False)  # congestion, anomaly, etc.
    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=True)
    predicted_at = Column(DateTime, nullable=False)
    expected_at = Column(DateTime, nullable=True)  # When the event is expected
    confidence = Column(Float, nullable=True)  # 0-1 confidence score
    status = Column(String(50), default='active')  # active, resolved, false_positive
    predicted_value = Column(Float, nullable=True)  # The predicted metric value
    metric_name = Column(String(100), nullable=True)  # The metric being predicted
    created_at = Column(DateTime, default=datetime.utcnow)
    
    def to_dict(self) -> dict:
        """Convert model to dictionary."""
        return {
            'id': str(self.id),
            'agent_id': self.agent_id,
            'prediction_type': self.prediction_type,
            'title': self.title,
            'description': self.description,
            'predicted_at': self.predicted_at.isoformat() if self.predicted_at else None,
            'expected_at': self.expected_at.isoformat() if self.expected_at else None,
            'confidence': self.confidence,
            'status': self.status,
            'predicted_value': self.predicted_value,
            'metric_name': self.metric_name,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class AgentModel(Base):
    """Database model for registered agents."""
    __tablename__ = "agents"
    
    id = Column(String(36), primary_key=True, default=generate_uuid)
    agent_id = Column(String(100), unique=True, nullable=False, index=True)
    name = Column(String(200), nullable=True)
    location = Column(String(200), nullable=True)
    ip_address = Column(String(50), nullable=True)
    description = Column(Text, nullable=True)
    is_enabled = Column(Boolean, default=True)
    uptime = Column(Float, nullable=True)  # seconds
    version = Column(String(50), nullable=True)
    status = Column(String(50), default='offline')  # online, offline, warning
    last_seen = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    
    def to_dict(self) -> dict:
        """Convert model to dictionary."""
        return {
            'id': str(self.id),
            'agent_id': self.agent_id,
            'name': self.name,
            'location': self.location,
            'ip_address': self.ip_address,
            'description': self.description,
            'is_enabled': self.is_enabled,
            'uptime': self.uptime,
            'version': self.version,
            'status': self.status,
            'last_seen': self.last_seen.isoformat() if self.last_seen else None,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class OptimizationModel(Base):
    """Database model for optimization recommendations."""
    __tablename__ = "optimizations"
    
    id = Column(String(36), primary_key=True, default=generate_uuid)
    agent_id = Column(String(100), nullable=False, index=True)
    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=True)
    optimization_type = Column(String(100), nullable=False)  # rerouting, load_balancing, traffic_prioritization
    category = Column(String(100), nullable=False)  # bandwidth, latency, routing, etc.
    priority = Column(Integer, default=1)  # 1-5 priority level
    expected_improvement = Column(Float, nullable=True)  # Expected % improvement
    status = Column(String(50), default='pending')  # pending, applied, rejected
    created_at = Column(DateTime, default=datetime.utcnow)
    applied_at = Column(DateTime, nullable=True)
    
    def to_dict(self) -> dict:
        """Convert model to dictionary."""
        return {
            'id': str(self.id),
            'agent_id': self.agent_id,
            'title': self.title,
            'description': self.description,
            'optimization_type': self.optimization_type,
            'category': self.category,
            'priority': self.priority,
            'expected_improvement': self.expected_improvement,
            'status': self.status,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'applied_at': self.applied_at.isoformat() if self.applied_at else None,
        }


class UserModel(Base):
    """Database model for users."""
    __tablename__ = "users"
    
    id = Column(String(36), primary_key=True, default=generate_uuid)
    username = Column(String(100), unique=True, nullable=False, index=True)
    email = Column(String(200), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    full_name = Column(String(200), nullable=True)
    role_id = Column(String(36), ForeignKey('roles.id'), nullable=True)
    is_active = Column(Boolean, default=True)
    last_login = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    
    # Relationship
    role = relationship("RoleModel", back_populates="users")
    
    def to_dict(self) -> dict:
        """Convert model to dictionary (excluding password)."""
        return {
            'id': self.id,
            'username': self.username,
            'email': self.email,
            'full_name': self.full_name,
            'role_id': self.role_id,
            'is_active': self.is_active,
            'last_login': self.last_login.isoformat() if self.last_login else None,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class RoleModel(Base):
    """Database model for user roles."""
    __tablename__ = "roles"
    
    id = Column(String(36), primary_key=True, default=generate_uuid)
    name = Column(String(100), unique=True, nullable=False, index=True)
    description = Column(Text, nullable=True)
    permissions = Column(Text, nullable=True)  # JSON string of permissions
    created_at = Column(DateTime, default=datetime.utcnow)
    
    # Relationship
    users = relationship("UserModel", back_populates="role")
    
    def to_dict(self) -> dict:
        """Convert model to dictionary."""
        return {
            'id': self.id,
            'name': self.name,
            'description': self.description,
            'permissions': self.permissions,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class IncidentModel(Base):
    """Database model for security incidents."""
    __tablename__ = "incidents"
    
    id = Column(String(36), primary_key=True, default=generate_uuid)
    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=True)
    severity = Column(String(50), nullable=False)  # low, medium, high, critical
    status = Column(String(50), default='open')  # open, investigating, resolved, closed
    incident_type = Column(String(100), nullable=False)  # security, performance, network
    affected_agents = Column(Text, nullable=True)  # JSON array of agent IDs
    assigned_to = Column(String(36), ForeignKey('users.id'), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    resolved_at = Column(DateTime, nullable=True)
    
    def to_dict(self) -> dict:
        """Convert model to dictionary."""
        return {
            'id': self.id,
            'title': self.title,
            'description': self.description,
            'severity': self.severity,
            'status': self.status,
            'incident_type': self.incident_type,
            'affected_agents': self.affected_agents,
            'assigned_to': self.assigned_to,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'resolved_at': self.resolved_at.isoformat() if self.resolved_at else None,
        }


class AnomalyModel(Base):
    """Database model for detected anomalies."""
    __tablename__ = "anomalies"
    
    id = Column(String(36), primary_key=True, default=generate_uuid)
    agent_id = Column(String(100), nullable=False, index=True)
    metric_type = Column(String(100), nullable=False)  # ddos, port_scan, bandwidth_spike, etc.
    actual_value = Column(Float, nullable=True)
    threshold_value = Column(Float, nullable=True)
    severity = Column(String(50), nullable=False, default='warning')  # low, medium, high, critical
    status = Column(String(50), default='open')  # open, resolved, false_positive
    description = Column(Text, nullable=True)
    confidence = Column(Float, nullable=True)  # 0-1 confidence score
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    
    def to_dict(self) -> dict:
        """Convert model to dictionary."""
        return {
            'id': self.id,
            'agent_id': self.agent_id,
            'metric_type': self.metric_type,
            'actual_value': self.actual_value,
            'threshold_value': self.threshold_value,
            'severity': self.severity,
            'status': self.status,
            'description': self.description,
            'confidence': self.confidence,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class SystemLogModel(Base):
    """Database model for system logs."""
    __tablename__ = "system_logs"
    
    id = Column(String(36), primary_key=True, default=generate_uuid)
    level = Column(String(20), nullable=False)  # DEBUG, INFO, WARNING, ERROR, CRITICAL
    message = Column(Text, nullable=False)
    module = Column(String(100), nullable=True)
    agent_id = Column(String(100), nullable=True)
    user_id = Column(String(36), ForeignKey('users.id'), nullable=True)
    metadata_data = Column(Text, nullable=True)  # JSON string of additional data
    timestamp = Column(DateTime, default=datetime.utcnow, index=True)
    
    def to_dict(self) -> dict:
        """Convert model to dictionary."""
        return {
            'id': self.id,
            'level': self.level,
            'message': self.message,
            'module': self.module,
            'agent_id': self.agent_id,
            'user_id': self.user_id,
            'metadata': self.metadata_data,
            'timestamp': self.timestamp.isoformat() if self.timestamp else None,
        }
