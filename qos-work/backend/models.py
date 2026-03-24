"""
Router for database models and session management.
Redirects to consolidated modules in backend/database/ for better project structure.
"""
import logging
from .database.models import (
    Base,
    MetricModel,
    AlertModel,
    PredictionModel,
    AgentModel,
    OptimizationModel,
    UserModel,
    RoleModel,
    IncidentModel,
    AnomalyModel,
    SystemLogModel,
    generate_uuid
)
from .database.db_manager import db_manager, get_db

# Re-exporting for backward compatibility
logger = logging.getLogger(__name__)

__all__ = [
    'Base',
    'MetricModel',
    'AlertModel',
    'PredictionModel',
    'AgentModel',
    'OptimizationModel',
    'UserModel',
    'RoleModel',
    'IncidentModel',
    'AnomalyModel',
    'SystemLogModel',
    'generate_uuid',
    'db_manager',
    'get_db'
]
