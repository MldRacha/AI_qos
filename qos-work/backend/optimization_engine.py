"""Intelligent Optimization Engine for QoS Management."""

import logging
from typing import Dict, List, Any, Optional, Tuple
from datetime import datetime, timedelta
from dataclasses import dataclass
from enum import Enum

from backend.models import get_db, OptimizationModel, AlertModel, MetricModel

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class OptimizationType(Enum):
    """Types of network optimizations."""
    REROUTING = "rerouting"
    LOAD_BALANCING = "load_balancing"
    TRAFFIC_PRIORITIZATION = "traffic_prioritization"
    BANDWIDTH_ALLOCATION = "bandwidth_allocation"
    CACHE_OPTIMIZATION = "cache_optimization"
    COMPRESSION = "compression"


class Priority(Enum):
    """Optimization priority levels."""
    LOW = 1
    MEDIUM = 2
    HIGH = 3
    CRITICAL = 4
    URGENT = 5


@dataclass
class OptimizationRecommendation:
    """Single optimization recommendation."""
    optimization_type: OptimizationType
    title: str
    description: str
    expected_improvement: float
    priority: Priority
    agent_id: str
    metrics: Dict[str, float]
    confidence: float
    implementation_steps: List[str]


class QoSOptimizationEngine:
    """
    Intelligent optimization engine for QoS management.
    Analyzes network conditions and recommends optimizations.
    """
    
    def __init__(self):
        self.thresholds = {
            'latency_critical': 100.0,  # ms
            'latency_warning': 50.0,
            'packet_loss_critical': 5.0,  # %
            'packet_loss_warning': 1.0,
            'bandwidth_utilization_critical': 90.0,  # %
            'bandwidth_utilization_warning': 75.0,
            'cpu_usage_critical': 85.0,  # %
            'cpu_usage_warning': 70.0,
            'ram_usage_critical': 85.0,  # %
            'ram_usage_warning': 70.0,
        }
        
        self.optimization_rules = self._initialize_optimization_rules()
    
    def _initialize_optimization_rules(self) -> Dict[str, Any]:
        """Initialize optimization rules based on network conditions."""
        return {
            'high_latency': {
                'threshold': 50.0,
                'optimizations': [
                    {
                        'type': OptimizationType.REROUTING,
                        'title': 'Optimisation de routage',
                        'description': 'Rediriger le trafic vers des chemins à latence plus faible',
                        'expected_improvement': 25.0,
                        'priority': Priority.HIGH,
                        'steps': [
                            'Analyser les tables de routage actuelles',
                            'Identifier les chemins alternatifs',
                            'Mettre à jour les routes BGP/OSPF',
                            'Surveiller les améliorations de latence'
                        ]
                    },
                    {
                        'type': OptimizationType.TRAFFIC_PRIORITIZATION,
                        'title': 'Priorisation du trafic critique',
                        'description': 'Donner la priorité au trafic temps réel (voix, vidéo)',
                        'expected_improvement': 15.0,
                        'priority': Priority.MEDIUM,
                        'steps': [
                            'Configurer QoS sur les routeurs',
                            'Définir les classes de trafic prioritaire',
                            'Appliquer les politiques de priorisation',
                            'Valider avec des tests de trafic'
                        ]
                    }
                ]
            },
            'high_packet_loss': {
                'threshold': 1.0,
                'optimizations': [
                    {
                        'type': OptimizationType.LOAD_BALANCING,
                        'title': 'Répartition de charge',
                        'description': 'Répartir le trafic sur plusieurs liens pour réduire la congestion',
                        'expected_improvement': 40.0,
                        'priority': Priority.CRITICAL,
                        'steps': [
                            'Analyser l\'utilisation des liens',
                            'Configurer les algorithmes de load balancing',
                            'Activer les liens de backup',
                            'Surveiller la répartition du trafic'
                        ]
                    },
                    {
                        'type': OptimizationType.BANDWIDTH_ALLOCATION,
                        'title': 'Allocation dynamique de bande passante',
                        'description': 'Augmenter la bande passante pour les services critiques',
                        'expected_improvement': 30.0,
                        'priority': Priority.HIGH,
                        'steps': [
                            'Identifier les services critiques',
                            'Allouer de la bande passante supplémentaire',
                            'Configurer les limites de débit',
                            'Monitorer les performances'
                        ]
                    }
                ]
            },
            'bandwidth_saturation': {
                'threshold': 75.0,
                'optimizations': [
                    {
                        'type': OptimizationType.CACHE_OPTIMIZATION,
                        'title': 'Optimisation du cache',
                        'description': 'Mettre en cache le contenu fréquemment accédé',
                        'expected_improvement': 35.0,
                        'priority': Priority.MEDIUM,
                        'steps': [
                            'Analyser les patterns de trafic',
                            'Configurer les serveurs cache',
                            'Définir les politiques de cache',
                            'Mesurer les taux de hit'
                        ]
                    },
                    {
                        'type': OptimizationType.COMPRESSION,
                        'title': 'Compression des données',
                        'description': 'Activer la compression pour réduire l\'utilisation de bande passante',
                        'expected_improvement': 20.0,
                        'priority': Priority.LOW,
                        'steps': [
                            'Activer la compression HTTP/HTTPS',
                            'Configurer les algorithmes de compression',
                            'Tester l\'impact sur les performances',
                            'Déployer progressivement'
                        ]
                    }
                ]
            }
        }
    
    def analyze_and_recommend(self, agent_id: str, metrics: Dict[str, Any]) -> List[OptimizationRecommendation]:
        """Analyze metrics and generate optimization recommendations."""
        recommendations = []
        
        try:
            # Analyze each metric category
            if 'latency' in metrics:
                recommendations.extend(self._analyze_latency(agent_id, metrics))
            
            if 'packet_loss' in metrics:
                recommendations.extend(self._analyze_packet_loss(agent_id, metrics))
            
            if 'throughput' in metrics and 'bandwidth_utilization' in metrics:
                recommendations.extend(self._analyze_bandwidth(agent_id, metrics))
            
            if 'cpu_usage' in metrics:
                recommendations.extend(self._analyze_cpu(agent_id, metrics))
            
            if 'ram_usage' in metrics:
                recommendations.extend(self._analyze_ram(agent_id, metrics))
            
            # Sort by priority and expected improvement
            recommendations.sort(key=lambda x: (x.priority.value, -x.expected_improvement))
            
        except Exception as e:
            logger.error(f"Error analyzing metrics for optimization: {e}")
        
        return recommendations
    
    def _analyze_latency(self, agent_id: str, metrics: Dict[str, Any]) -> List[OptimizationRecommendation]:
        """Analyze latency and generate recommendations."""
        recommendations = []
        latency = metrics.get('latency', 0)
        
        if latency > self.thresholds['latency_critical']:
            rule = self.optimization_rules['high_latency']
            for opt in rule['optimizations']:
                rec = OptimizationRecommendation(
                    optimization_type=opt['type'],
                    title=opt['title'],
                    description=opt['description'],
                    expected_improvement=opt['expected_improvement'],
                    priority=opt['priority'],
                    agent_id=agent_id,
                    metrics=metrics,
                    confidence=min(0.9, latency / self.thresholds['latency_critical']),
                    implementation_steps=opt['steps']
                )
                recommendations.append(rec)
        
        elif latency > self.thresholds['latency_warning']:
            # Lower priority recommendations for warning level
            rule = self.optimization_rules['high_latency']
            for opt in rule['optimizations']:
                if opt['priority'] in [Priority.MEDIUM, Priority.LOW]:
                    rec = OptimizationRecommendation(
                        optimization_type=opt['type'],
                        title=f"[AVERTISSEMENT] {opt['title']}",
                        description=opt['description'],
                        expected_improvement=opt['expected_improvement'] * 0.7,
                        priority=Priority.MEDIUM,
                        agent_id=agent_id,
                        metrics=metrics,
                        confidence=0.6,
                        implementation_steps=opt['steps']
                    )
                    recommendations.append(rec)
        
        return recommendations
    
    def _analyze_packet_loss(self, agent_id: str, metrics: Dict[str, Any]) -> List[OptimizationRecommendation]:
        """Analyze packet loss and generate recommendations."""
        recommendations = []
        packet_loss = metrics.get('packet_loss', 0)
        
        if packet_loss > self.thresholds['packet_loss_critical']:
            rule = self.optimization_rules['high_packet_loss']
            for opt in rule['optimizations']:
                rec = OptimizationRecommendation(
                    optimization_type=opt['type'],
                    title=f"[CRITIQUE] {opt['title']}",
                    description=opt['description'],
                    expected_improvement=opt['expected_improvement'],
                    priority=Priority.URGENT,
                    agent_id=agent_id,
                    metrics=metrics,
                    confidence=min(0.95, packet_loss / self.thresholds['packet_loss_critical']),
                    implementation_steps=opt['steps']
                )
                recommendations.append(rec)
        
        elif packet_loss > self.thresholds['packet_loss_warning']:
            rule = self.optimization_rules['high_packet_loss']
            for opt in rule['optimizations']:
                if opt['priority'] in [Priority.HIGH, Priority.MEDIUM]:
                    rec = OptimizationRecommendation(
                        optimization_type=opt['type'],
                        title=f"[AVERTISSEMENT] {opt['title']}",
                        description=opt['description'],
                        expected_improvement=opt['expected_improvement'] * 0.6,
                        priority=Priority.HIGH,
                        agent_id=agent_id,
                        metrics=metrics,
                        confidence=0.7,
                        implementation_steps=opt['steps']
                    )
                    recommendations.append(rec)
        
        return recommendations
    
    def _analyze_bandwidth(self, agent_id: str, metrics: Dict[str, Any]) -> List[OptimizationRecommendation]:
        """Analyze bandwidth utilization and generate recommendations."""
        recommendations = []
        
        # Calculate bandwidth utilization if not provided
        if 'bandwidth_utilization' not in metrics:
            throughput = metrics.get('throughput', 0)
            max_bandwidth = 1000  # Default 1 Gbps
            bandwidth_utilization = (throughput / max_bandwidth) * 100
        else:
            bandwidth_utilization = metrics['bandwidth_utilization']
        
        if bandwidth_utilization > self.thresholds['bandwidth_utilization_critical']:
            rule = self.optimization_rules['bandwidth_saturation']
            for opt in rule['optimizations']:
                rec = OptimizationRecommendation(
                    optimization_type=opt['type'],
                    title=f"[SATURATION] {opt['title']}",
                    description=opt['description'],
                    expected_improvement=opt['expected_improvement'],
                    priority=Priority.HIGH,
                    agent_id=agent_id,
                    metrics=metrics,
                    confidence=min(0.85, bandwidth_utilization / self.thresholds['bandwidth_utilization_critical']),
                    implementation_steps=opt['steps']
                )
                recommendations.append(rec)
        
        elif bandwidth_utilization > self.thresholds['bandwidth_utilization_warning']:
            rule = self.optimization_rules['bandwidth_saturation']
            for opt in rule['optimizations']:
                if opt['priority'] == Priority.LOW:
                    rec = OptimizationRecommendation(
                        optimization_type=opt['type'],
                        title=f"[OPTIMISATION] {opt['title']}",
                        description=opt['description'],
                        expected_improvement=opt['expected_improvement'] * 0.5,
                        priority=Priority.LOW,
                        agent_id=agent_id,
                        metrics=metrics,
                        confidence=0.5,
                        implementation_steps=opt['steps']
                    )
                    recommendations.append(rec)
        
        return recommendations
    
    def _analyze_cpu(self, agent_id: str, metrics: Dict[str, Any]) -> List[OptimizationRecommendation]:
        """Analyze CPU usage and generate recommendations."""
        recommendations = []
        cpu_usage = metrics.get('cpu_usage', 0)
        
        if cpu_usage > self.thresholds['cpu_usage_critical']:
            rec = OptimizationRecommendation(
                optimization_type=OptimizationType.LOAD_BALANCING,
                title="[CPU] Équilibrage de charge requis",
                description="Le CPU est saturé, répartir la charge sur d'autres nœuds",
                expected_improvement=30.0,
                priority=Priority.CRITICAL,
                agent_id=agent_id,
                metrics=metrics,
                confidence=min(0.9, cpu_usage / self.thresholds['cpu_usage_critical']),
                implementation_steps=[
                    'Identifier les processus gourmands',
                    'Migrer les services vers d autres serveurs',
                    'Configurer l\'auto-scaling',
                    'Surveiller les performances'
                ]
            )
            recommendations.append(rec)
        
        return recommendations
    
    def _analyze_ram(self, agent_id: str, metrics: Dict[str, Any]) -> List[OptimizationRecommendation]:
        """Analyze RAM usage and generate recommendations."""
        recommendations = []
        ram_usage = metrics.get('ram_usage', 0)
        
        if ram_usage > self.thresholds['ram_usage_critical']:
            rec = OptimizationRecommendation(
                optimization_type=OptimizationType.CACHE_OPTIMIZATION,
                title="[RAM] Optimisation mémoire requise",
                description="La mémoire est saturée, optimiser l'utilisation du cache",
                expected_improvement=25.0,
                priority=Priority.HIGH,
                agent_id=agent_id,
                metrics=metrics,
                confidence=min(0.85, ram_usage / self.thresholds['ram_usage_critical']),
                implementation_steps=[
                    'Vider les caches inutilisés',
                    'Optimiser les tailles de cache',
                    'Redémarrer les services critiques',
                    'Ajouter de la mémoire si nécessaire'
                ]
            )
            recommendations.append(rec)
        
        return recommendations
    
    def save_recommendations(self, recommendations: List[OptimizationRecommendation]) -> List[str]:
        """Save optimization recommendations to database."""
        saved_ids = []
        
        try:
            db = next(get_db())
            try:
                for rec in recommendations:
                    # Check if similar optimization already exists
                    existing = db.query(OptimizationModel).filter(
                        OptimizationModel.agent_id == rec.agent_id,
                        OptimizationModel.optimization_type == rec.optimization_type.value,
                        OptimizationModel.status == 'pending'
                    ).first()
                    
                    if not existing:
                        optimization = OptimizationModel(
                            agent_id=rec.agent_id,
                            title=rec.title,
                            description=rec.description,
                            optimization_type=rec.optimization_type.value,
                            category=self._get_category_from_type(rec.optimization_type),
                            priority=rec.priority.value,
                            expected_improvement=rec.expected_improvement,
                            status='pending'
                        )
                        db.add(optimization)
                        db.flush()
                        saved_ids.append(optimization.id)
                        
                        logger.info(f"Created optimization: {rec.title} for agent {rec.agent_id}")
                
                db.commit()
                
            finally:
                db.close()
                
        except Exception as e:
            logger.error(f"Error saving optimization recommendations: {e}")
        
        return saved_ids
    
    def _get_category_from_type(self, opt_type: OptimizationType) -> str:
        """Map optimization type to category."""
        category_mapping = {
            OptimizationType.REROUTING: 'routing',
            OptimizationType.LOAD_BALANCING: 'performance',
            OptimizationType.TRAFFIC_PRIORITIZATION: 'qos',
            OptimizationType.BANDWIDTH_ALLOCATION: 'bandwidth',
            OptimizationType.CACHE_OPTIMIZATION: 'performance',
            OptimizationType.COMPRESSION: 'bandwidth'
        }
        return category_mapping.get(opt_type, 'general')


# Global optimization engine instance
optimization_engine = QoSOptimizationEngine()
