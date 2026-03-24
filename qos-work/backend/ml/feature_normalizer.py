"""Feature Normalizer for LSTM models.

This module provides comprehensive feature normalization for LSTM-based
QoS prediction and anomaly detection models. It includes:
- Standard scaling with robust outlier handling
- Feature clipping to prevent extreme values
- Input validation and fallback handling
- Sequence normalization across time steps
"""
import numpy as np
import pickle
import logging
from typing import Dict, List, Any, Optional, Tuple
from pathlib import Path
from collections import deque
import pandas as pd

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class FeatureNormalizer:
    """
    Comprehensive feature normalizer for LSTM models.
    
    Provides robust normalization with:
    - MinMax scaling with configurable ranges
    - Standard scaling (z-score normalization)
    - Robust scaling using quantiles (IQR-based)
    - Feature clipping to prevent extreme values
    - Input validation and type coercion
    - Fallback handling for missing/invalid scalers
    """
    
    def __init__(self,
                 scaler_path: str = None,
                 feature_names: List[str] = None,
                 method: str = "standard",  # standard, minmax, robust
                 clip_percentiles: Tuple[float, float] = (1, 99),
                 fallback_value: float = 0.0):
        """
        Initialize the feature normalizer.
        
        Args:
            scaler_path: Path to pre-trained scaler (.pkl file)
            feature_names: List of feature names in order
            method: Normalization method - "standard", "minmax", or "robust"
            clip_percentiles: Percentiles for clipping (lower, upper)
            fallback_value: Default value when normalization fails
        """
        self.scaler_path = scaler_path
        self.feature_names = feature_names or []
        self.method = method
        self.clip_percentiles = clip_percentiles
        self.fallback_value = fallback_value
        
        self.scaler = None
        self._scaler_min = None
        self._scaler_max = None
        self._scaler_mean = None
        self._scaler_std = None
        self._scaler_q1 = None
        self._scaler_q3 = None
        self._is_fitted = False
        
        # Statistics for fallback normalization
        self._fallback_stats: Dict[str, Dict[str, float]] = {}
        
        # Load scaler if path provided
        if scaler_path:
            self._load_scaler()
    
    def _resolve_path(self, asset_path: str) -> Path:
        """Resolve asset path relative to this module."""
        path = Path(asset_path)
        if path.is_absolute():
            return path
        return (Path(__file__).resolve().parent / path).resolve()
    
    def _load_scaler(self) -> bool:
        """Load pre-trained scaler from pickle file."""
        if not self.scaler_path:
            return False
        
        path = self._resolve_path(str(self.scaler_path))
        if not path.exists():
            logger.warning(f"Scaler file not found: {path}")
            return False
        
        try:
            with open(path, 'rb') as f:
                self.scaler = pickle.load(f)
            
            # Extract scaler parameters
            self._extract_scaler_params()
            
            logger.info(f"Loaded scaler from {path}")
            return True
            
        except Exception as e:
            logger.error(f"Error loading scaler: {e}")
            self.scaler = None
            return False
    
    def _extract_scaler_params(self) -> None:
        """Extract parameters from loaded scaler."""
        if self.scaler is None:
            return
        
        # Try to extract feature names
        feature_names = getattr(self.scaler, "feature_names_in_", None)
        if feature_names is not None:
            self.feature_names = list(feature_names)
        
        # Extract scaling parameters based on scaler type
        if hasattr(self.scaler, 'data_min_') and hasattr(self.scaler, 'data_max_'):
            # MinMaxScaler
            self._scaler_min = np.array(self.scaler.data_min_)
            self._scaler_max = np.array(self.scaler.data_max_)
            self.method = "minmax"
            self._is_fitted = True
            
        elif hasattr(self.scaler, 'mean_') and hasattr(self.scaler, 'scale_'):
            # StandardScaler
            self._scaler_mean = np.array(self.scaler.mean_)
            self._scaler_std = np.array(self.scaler.scale_)
            self.method = "standard"
            self._is_fitted = True
            
        elif hasattr(self.scaler, 'center_') and hasattr(self.scaler, 'scale_'):
            # RobustScaler
            self._scaler_q1 = np.array(self.scaler.center_)  # median
            self._scaler_q3 = np.array(self.scaler.scale_)  # IQR
            self.method = "robust"
            self._is_fitted = True
        else:
            # Try generic approach
            self._is_fitted = True
    
    def _validate_input(self, X: np.ndarray) -> np.ndarray:
        """Validate and sanitize input data."""
        X = np.array(X, dtype=float)
        
        # Replace NaN with fallback value
        X = np.where(np.isnan(X), self.fallback_value, X)
        
        # Replace Inf with large but finite values
        X = np.where(np.isinf(X), np.finfo(float).max / 1e10, X)
        
        return X
    
    def fit(self, X: np.ndarray, feature_names: List[str] = None) -> 'FeatureNormalizer':
        """
        Fit the normalizer on training data.
        
        Args:
            X: Training data array (samples, features)
            feature_names: Optional list of feature names
        """
        if feature_names:
            self.feature_names = feature_names
        
        X = np.array(X, dtype=float)
        
        if X.ndim == 1:
            X = X.reshape(-1, 1)
        
        # Calculate statistics based on method
        if self.method == "minmax":
            self._scaler_min = np.nanmin(X, axis=0)
            self._scaler_max = np.nanmax(X, axis=0)
            # Avoid division by zero
            self._scaler_max = np.where(
                self._scaler_max == self._scaler_min,
                self._scaler_min + 1,
                self._scaler_max
            )
            
        elif self.method == "standard":
            self._scaler_mean = np.nanmean(X, axis=0)
            self._scaler_std = np.nanstd(X, axis=0)
            # Avoid division by zero
            self._scaler_std = np.where(self._scaler_std == 0, 1.0, self._scaler_std)
            
        elif self.method == "robust":
            self._scaler_q1 = np.nanpercentile(X, 25, axis=0)
            self._scaler_q3 = np.nanpercentile(X, 75, axis=0)
        
        # Calculate fallback statistics
        self._calculate_fallback_stats(X)
        
        self._is_fitted = True
        logger.info(f"Fit normalizer with method={self.method}, features={len(self.feature_names)}")
        
        return self
    
    def _calculate_fallback_stats(self, X: np.ndarray) -> None:
        """Calculate statistics for fallback normalization."""
        if X.ndim == 1:
            X = X.reshape(-1, 1)
        
        for i, name in enumerate(self.feature_names):
            if i >= X.shape[1]:
                break
            col = X[:, i]
            self._fallback_stats[name] = {
                'mean': float(np.nanmean(col)),
                'std': float(np.nanstd(col)),
                'min': float(np.nanmin(col)),
                'max': float(np.nanmax(col)),
                'median': float(np.nanmedian(col)),
                'p1': float(np.nanpercentile(col, 1)),
                'p99': float(np.nanpercentile(col, 99)),
            }
    
    def _clip_values(self, X: np.ndarray) -> np.ndarray:
        """Clip values to prevent extreme outliers."""
        if self.clip_percentiles is None:
            return X
        
        if X.ndim == 1:
            X = X.reshape(1, -1)
        
        lower, upper = self.clip_percentiles
        clipped = X.copy()
        
        # Calculate percentiles for each feature
        for i in range(X.shape[1]):
            col = X[:, i]
            if len(col) > 0:
                p1 = np.nanpercentile(col, lower) if not np.all(np.isnan(col)) else np.nanmin(col)
                p99 = np.nanpercentile(col, upper) if not np.all(np.isnan(col)) else np.nanmax(col)
                
                # Handle case where all values are the same
                if p1 == p99:
                    continue
                    
                # Clip to percentile range
                clipped[:, i] = np.clip(col, p1, p99)
        
        return clipped
    
    def transform(self, X: np.ndarray, validate: bool = True) -> np.ndarray:
        """
        Transform features using fitted scaler.
        
        Args:
            X: Input array (samples, features) or (features,)
            validate: Whether to validate input
            
        Returns:
            Normalized array
        """
        X = np.array(X, dtype=float)
        
        if validate:
            X = self._validate_input(X)
        
        # Handle different input shapes
        original_shape = X.shape
        if X.ndim == 1:
            X = X.reshape(1, -1)
        
        # Apply clipping first
        X = self._clip_values(X)
        
        # Try to use fitted scaler
        if self._is_fitted and self.scaler is not None:
            try:
                X_normalized = self._apply_scaling(X)
                return X_normalized.reshape(original_shape)
            except Exception as e:
                logger.warning(f"Scaler transform failed: {e}, using fallback")
        
        # Fallback normalization
        return self._fallback_transform(X).reshape(original_shape)
    
    def _apply_scaling(self, X: np.ndarray) -> np.ndarray:
        """Apply the fitted scaling method."""
        if self.method == "minmax" and self._scaler_min is not None:
            # MinMax scaling to [0, 1]
            return (X - self._scaler_min) / (self._scaler_max - self._scaler_min)
            
        elif self.method == "standard" and self._scaler_mean is not None:
            # Z-score normalization
            return (X - self._scaler_mean) / self._scaler_std
            
        elif self.method == "robust" and self._scaler_q1 is not None:
            # Robust scaling using IQR
            iqr = self._scaler_q3 - self._scaler_q1
            iqr = np.where(iqr == 0, 1.0, iqr)
            return (X - self._scaler_q1) / iqr
        
        # No scaler available, use fallback
        return self._fallback_transform(X)
    
    def _fallback_transform(self, X: np.ndarray) -> np.ndarray:
        """Fallback normalization using calculated statistics."""
        if not self._fallback_stats:
            # No statistics available, use simple scaling
            x_min = np.nanmin(X, axis=0)
            x_max = np.nanmax(X, axis=0)
            x_range = np.where(x_max == x_min, 1.0, x_max - x_min)
            return (X - x_min) / x_range
        
        # Use stored statistics
        result = X.copy()
        for i in range(X.shape[1]):
            if i < len(self.feature_names):
                name = self.feature_names[i]
                if name in self._fallback_stats:
                    stats = self._fallback_stats[name]
                    # Z-score with fallback stats
                    std = stats['std'] if stats['std'] > 0 else 1.0
                    result[:, i] = (X[:, i] - stats['mean']) / std
                else:
                    # Simple normalization
                    col = X[:, i]
                    col_min, col_max = np.nanmin(col), np.nanmax(col)
                    col_range = col_max - col_min if col_max != col_min else 1.0
                    result[:, i] = (col - col_min) / col_range
        
        return result
    
    def inverse_transform(self, X: np.ndarray) -> np.ndarray:
        """Inverse transform normalized features back to original scale."""
        X = np.array(X, dtype=float)
        original_shape = X.shape
        
        if X.ndim == 1:
            X = X.reshape(1, -1)
        
        # Try inverse scaling
        if self._is_fitted and self.scaler is not None:
            try:
                X_original = self._apply_inverse_scaling(X)
                return X_original.reshape(original_shape)
            except Exception as e:
                logger.warning(f"Scaler inverse transform failed: {e}")
        
        # Fallback inverse transform
        return self._fallback_inverse_transform(X).reshape(original_shape)
    
    def _apply_inverse_scaling(self, X: np.ndarray) -> np.ndarray:
        """Apply inverse scaling."""
        if self.method == "minmax" and self._scaler_min is not None:
            return X * (self._scaler_max - self._scaler_min) + self._scaler_min
            
        elif self.method == "standard" and self._scaler_mean is not None:
            return X * self._scaler_std + self._scaler_mean
            
        elif self.method == "robust" and self._scaler_q1 is not None:
            iqr = self._scaler_q3 - self._scaler_q1
            iqr = np.where(iqr == 0, 1.0, iqr)
            return X * iqr + self._scaler_q1
        
        return self._fallback_inverse_transform(X)
    
    def _fallback_inverse_transform(self, X: np.ndarray) -> np.ndarray:
        """Fallback inverse transform."""
        if not self._fallback_stats:
            return X
        
        result = X.copy()
        for i in range(X.shape[1]):
            if i < len(self.feature_names):
                name = self.feature_names[i]
                if name in self._fallback_stats:
                    stats = self._fallback_stats[name]
                    result[:, i] = X[:, i] * stats['std'] + stats['mean']
        
        return result


# Convenience factory functions
def create_qos_normalizer(scaler_path: str = "../models/qos_scaler.pkl") -> FeatureNormalizer:
    """Create a normalizer for QoS features."""
    feature_names = ['latency', 'packet_loss', 'throughput', 'jitter']
    return FeatureNormalizer(
        scaler_path=scaler_path,
        feature_names=feature_names,
        method="standard",
        clip_percentiles=(1, 99)
    )


def create_anomaly_normalizer(scaler_path: str = "../models/scaler.pkl") -> FeatureNormalizer:
    """Create a normalizer for anomaly detection features."""
    feature_names = [
        'packet_rate', 'byte_rate', 'connection_rate', 'unique_ports',
        'unique_ips', 'packet_size_avg', 'tcp_syn_ratio', 'udp_ratio',
        'icmp_ratio', 'error_rate'
    ]
    return FeatureNormalizer(
        scaler_path=scaler_path,
        feature_names=feature_names,
        method="robust",
        clip_percentiles=(1, 99)
    )

